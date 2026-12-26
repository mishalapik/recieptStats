from datetime import date
from email.message import EmailMessage
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, Mock
from urllib.parse import urlsplit, parse_qs
from concurrent.futures import ThreadPoolExecutor
import base64
import json
from fastapi.testclient import TestClient
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from app import create_app
from db import Receipt, ReceiptItem, ProductRule, database, save_receipt
from receipt_parser import parse, parse_file
from mail_import import OAuth, MailError, gmail_messages, yandex_messages

HTML = """<html><table>
<tr><td>АО ТД Перекресток</td></tr>
<tr><td>Дата | Время</td><td>10.01.2026 | 12:15</td></tr>
<tr><td>КАССОВЫЙ ЧЕК</td></tr><tr><td>Приход</td></tr>
<tr><td>1.</td><td>[М+] Тестовый продукт А</td></tr>
<tr><td>Цена * Кол</td><td>150.25 * 2 шт. = 300.50</td></tr>
<tr><td>2.</td><td>Тестовый продукт Б</td></tr>
<tr><td>Цена * Кол</td><td>100.00 * 0.125 кг = 12.50</td></tr>
<tr><td>Итог</td><td>313.00</td></tr>
<tr><td>ФД</td><td>12345</td></tr>
<tr><td>ФН</td><td>1000000000000001</td></tr>
<tr><td>ФПД</td><td>1234567890</td></tr>
</table></html>"""

def email_bytes(html=HTML):
    msg=EmailMessage()
    msg["From"]="Билайн ОФД <ofdreceipt@beeline.ru>"
    msg["To"]="fixture@example.test"
    msg["Subject"]="Synthetic receipt"
    msg.set_content("Test")
    msg.add_alternative(html,subtype="html")
    return msg.as_bytes()

class ParserTests(TestCase):
    def test_exact_decimal(self):
        r=parse(HTML)
        self.assertEqual(r["total_kopecks"],31300)
        self.assertEqual(r["items"][1]["quantity"],"0.125")
        self.assertEqual(r["items"][1]["line_total_kopecks"],1250)
    def test_observed_merchants(self):
        for name in ['АО "ТД Перекресток"','ООО АГРОАСПЕКТ','ООО «АГРОТОРГ»']:
            self.assertEqual(parse(HTML.replace("АО ТД Перекресток",name))["merchant"],name)
    def test_merchant_aliases_and_subject(self):
        alternate = HTML.replace('АО ТД Перекресток', 'АО ТД "Перекресток"')
        self.assertEqual(parse(alternate)['merchant'], 'АО ТД "Перекресток"')
        no_header = HTML.replace('АО ТД Перекресток', '')
        r = parse(no_header, 'Чек, АО "ТОРГОВЫЙ ДОМ "ПЕРЕКРЕСТОК"')
        self.assertEqual(r['total_kopecks'], 31300)
        with self.assertRaises(ValueError):
            parse(no_header, 'Some other store')
    def test_mime_and_invalid(self):
        self.assertEqual(parse_file(email_bytes(),"test.eml"),parse(HTML))
        for bad in (HTML.replace("313.00","313.01"),HTML.replace("Приход","Возврат прихода"),HTML.replace("ФПД","unknown"),HTML.replace("2.","3.",1)):
            with self.assertRaises(ValueError):parse(bad)

class StorageTests(TestCase):
    def test_duplicate_and_atomic(self):
        with TemporaryDirectory() as td:
            engine,sessions=database(Path(td)/"test.sqlite3")
            try:
                r=parse(HTML)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    results=list(pool.map(lambda p:save_receipt(sessions,r,p),["google","yandex"]))
                self.assertEqual(sorted(results),[False,True])
                with sessions() as s:
                    self.assertEqual(s.scalar(select(func.count()).select_from(Receipt)),1)
                    self.assertEqual(s.scalar(select(func.count()).select_from(ReceiptItem)),2)
                bad=parse(HTML.replace("12345","54321"))
                bad["items"][1]["quantity"]="0"
                with self.assertRaises(IntegrityError):save_receipt(sessions,bad,"file")
                with sessions() as s:
                    self.assertEqual(s.scalar(select(func.count()).select_from(Receipt)),1)
                    self.assertEqual(s.scalar(select(func.count()).select_from(ReceiptItem)),2)
            finally:engine.dispose()

class APITests(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.a=create_app(root=self.root,testing=True)
        self.client=TestClient(self.a)
        self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None)
        self.tmp.cleanup()
    def test_upload_and_dates(self):
        c=self.client
        self.assertEqual(c.get("/health").json(),{"status":"ok"})
        r=c.post("/api/receipts/import",files={"file":("test.html",HTML.encode(),"text/html")})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["added"],1)
        r=c.post("/api/receipts/import",files={"file":("test.eml",email_bytes(),"message/rfc822")})
        self.assertEqual(r.json()["duplicates"],1)
        rows=c.get("/api/items?from=2026-01-10&to=2026-01-10").json()
        self.assertEqual(rows["total_items"],2)
        self.assertEqual(sum(r["line_total_kopecks"] for r in rows["items"]),31300)
        self.assertEqual(c.get("/api/items?to=2026-01-09").json()["total_items"],0)
        self.assertEqual(c.get("/api/items?from=2026-01-11&to=2026-01-10").status_code,422)
        self.assertEqual(c.post("/api/receipts/import",files={"file":("bad.html",HTML.replace("313.00","0.00").encode(),"text/html")}).status_code,422)
        # Unknown names are kept rather than dropped. Editing a rule updates the product.
        from classifier import OTHER
        self.assertEqual(rows["items"][0]["category"], OTHER)
        item_id = rows["items"][0]["id"]
        self.assertEqual(c.patch(f"/api/items/{item_id}", json={"category":"Бакалея","is_impulsive":False}).status_code,200)
        self.assertEqual(c.get("/api/items").json()["items"][0]["category"],"Бакалея")
        self.assertEqual(c.get("/api/items", params={"category":"Бакалея","from":"2026-01-10","to":"2026-01-10"}).json()["total_items"],1)
        self.assertEqual(c.get("/api/items", params={"category":"Бакалея","to":"2026-01-09"}).json()["total_items"],0)
        self.assertIn("Бакалея", c.get("/api/categories").json()["categories"])
        self.assertEqual(c.patch(f"/api/items/{item_id}", json={"is_impulsive":True}).json()["category"],"Бакалея")
        self.assertEqual(c.patch(f"/api/items/{item_id}", json={"category":"unlisted"}).status_code,422)
        self.assertEqual(c.patch("/api/items/999999", json={"is_impulsive":False}).status_code,404)
        self.assertEqual(c.post("/api/receipts/import",json={"provider":"google","from":"2026-01-01","to":"2026-01-31"}).status_code,401)
        self.assertEqual(c.post("/api/receipts/import",headers={"Origin":"https://unrelated.example"},json={}).status_code,403)
    def test_google_sync(self):
        c = self.client
        url = "/api/receipts/sync"
        body = {"provider": "google"}
        self.assertEqual(c.post(url, json={"provider": "bad"}).status_code, 422)
        self.assertEqual(c.post(url, json=body).status_code, 401)
        self.a.state.oauth.save("google", {"access_token":"fake", "expires_in":3600})
        save_receipt(self.a.state.sessions, parse(HTML), "google")
        status = c.get("/api/connections").json()
        self.assertEqual(status["google"]["last_synced_at"], "2026-01-10T12:15:00")
        self.assertIsNone(status["yandex"]["last_synced_at"])
        message = {"raw": base64.urlsafe_b64encode(email_bytes()).decode()}
        page = {"messages": [{"id":"old"}]}
        with patch("mail_import.request_json", side_effect=[page, message]) as api:
            first = c.post(url, json=body).json()
            self.assertEqual(first["duplicates"], 1)
            query = parse_qs(urlsplit(api.call_args_list[0].args[0]).query)["q"][0]
            self.assertIn("after:1767992399", query)
        newer = {"messages":[{"id":"new"}, {"id":"old"}]}
        with patch("mail_import.request_json", side_effect=[newer, {}]):
            partial = c.post(url, json=body).json()
            self.assertTrue(partial["partial"])
            self.assertEqual(partial["last_synced_at"], first["last_synced_at"])
        with patch("mail_import.request_json", side_effect=[newer, message, newer]):
            self.assertEqual(c.post(url, json=body).json()["scanned"], 1)
            final = c.post(url, json=body).json()
            self.assertEqual(final["scanned"], 0)
            self.assertEqual(c.get("/api/connections").json()["google"]["last_synced_at"],
                             final["last_synced_at"])

    def test_yandex_sync(self):
        self.a.state.oauth.save("yandex", {"access_token":"fake", "email":"fixture@yandex.ru","expires_in":3600})
        mail = Mock()
        mail.select.return_value = ("OK", [b"1"])
        mail.uid.side_effect = [("OK", [b"123"]), ("OK", [(b"metadata", email_bytes())]),
                                ("OK", [b"123 127"]), ("OK", [(b"metadata", email_bytes())]),
                                ("OK", [b"127"])]
        with patch("mail_import.imaplib.IMAP4_SSL", return_value=mail):
            def sync():
                return self.client.post("/api/receipts/sync", json={"provider":"yandex"}).json()
            self.assertEqual(sync()["added"], 1)
            self.assertEqual(sync()["duplicates"], 1)
            self.assertEqual(sync()["scanned"], 0)
        self.assertEqual(mail.uid.call_args_list[2].args[-2:], ("UID", "124:*"))
        self.assertEqual(mail.uid.call_args_list[4].args[-2:], ("UID", "128:*"))

    def test_mock_mail_both_providers(self):
        c=self.client
        self.a.state.oauth.save("google",{"access_token":"fake_test_token","expires_in":3600})
        self.a.state.oauth.save("yandex",{"access_token":"fake_test_token","email":"fixture@yandex.ru","expires_in":3600})
        for provider,fn,expected in [("google","gmail_messages",1),("yandex","yandex_messages",0)]:
            with patch("mail_import."+fn,return_value=iter([(1,email_bytes())])):
                response=c.post("/api/receipts/import",json={"provider":provider,"from":"2026-01-01","to":"2026-01-31"})
                self.assertEqual(response.status_code,200)
                self.assertEqual(response.json()["added"],expected)
                self.assertEqual(response.json()["duplicates"],1-expected)
        with patch("mail_import.gmail_messages",return_value=iter([(1,b"bad")])):
            r=c.post("/api/receipts/import",json={"provider":"google","from":"2026-01-01","to":"2026-01-31"})
            self.assertTrue(r.json()["partial"])
        self.assertEqual(c.delete("/api/connections/google").json(),{"connected":False})

class OAuthTests(TestCase):
    def test_state_scope_refresh(self):
        with TemporaryDirectory() as td:
            root=Path(td)
            (root/"client_secret_fixture.json").write_text(json.dumps({"web":{"client_id":"test-id","client_secret":"test-secret","token_uri":"https://oauth2.googleapis.com/token","redirect_uris":["http://localhost:8000/auth/google/callback"]}}))
            (root/".env").write_text("CLIENT_ID=test-id\nCLIENT_SECRET=test-secret\n")
            o=OAuth(root,root/"tokens")
            for provider,email,scope in [("google",None,"https://www.googleapis.com/auth/gmail.readonly"),("yandex","fixture@yandex.ru","mail:imap_ro")]:
                url,state=o.begin(provider,email)
                q=parse_qs(urlsplit(url).query)
                self.assertEqual(q["scope"],[scope])
                self.assertEqual(q["code_challenge_method"],["S256"])
                with self.assertRaises(MailError):o.finish(provider,state,"wrong","code")
                with patch("mail_import.request_json",return_value={"access_token":"test","refresh_token":"refresh","expires_in":0,"scope":scope}):
                    o.finish(provider,state,state,"synthetic-code")
                with self.assertRaises(MailError):o.finish(provider,state,state,"synthetic-code")
                with patch("mail_import.request_json",return_value={"access_token":"test-refreshed","expires_in":3600}) as mocked:
                    self.assertEqual(o.access(provider)[0],"test-refreshed")
                    self.assertEqual(mocked.call_args.kwargs["data"]["grant_type"],"refresh_token")
                self.assertEqual(o.load(provider)["refresh_token"],"refresh")

class ProviderTests(TestCase):
    def test_gmail_pages(self):
        original=email_bytes()
        raw=base64.urlsafe_b64encode(original).decode().rstrip("=")
        responses=[{"messages":[{"id":"a"}],"nextPageToken":"next"},{"raw":raw},{"messages":[{"id":"b"}]},{"raw":raw}]
        with patch("mail_import.request_json",side_effect=responses) as client:
            records=list(gmail_messages("fake",date(2026,1,1),date(2026,1,31)))
        self.assertEqual(len(records),2)
        self.assertEqual(records[0][1],original)
        q=parse_qs(urlsplit(client.call_args_list[0].args[0]).query)["q"][0]
        self.assertIn("from:ofdreceipt@beeline.ru",q)
        self.assertIn("pageToken=next",client.call_args_list[2].args[0])
    def test_yandex_readonly(self):
        mail=Mock()
        mail.select.return_value=("OK",[b"1"])
        mail.uid.side_effect=[("OK",[b"123"]),("OK",[(b"metadata",email_bytes())])]
        with patch("mail_import.imaplib.IMAP4_SSL",return_value=mail):
            records=list(yandex_messages("fake","fixture@yandex.ru",date(2026,1,1),date(2026,1,31)))
        self.assertEqual(len(records),1)
        mail.select.assert_called_once_with("INBOX",readonly=True)
        self.assertIn("BODY.PEEK[]",mail.uid.call_args_list[1].args[2])
        self.assertEqual(mail.authenticate.call_args.args[0],"XOAUTH2")
        mail.logout.assert_called_once()
