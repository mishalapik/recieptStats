"""Read-only Google Gmail API and Yandex IMAP OAuth integrations."""
import base64
import hashlib
import imaplib
import json
import os
import re
import secrets
import ssl
import time
from datetime import datetime, timedelta, timezone
from email.utils import parseaddr
from pathlib import Path
from threading import Lock
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from dotenv import dotenv_values
from db import MailSyncState, mail_checkpoint, save_checkpoint
from receipt_parser import SENDER, mime_body, parse, MAX_BYTES

PROVIDERS = {
    "google": ("https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token", "https://www.googleapis.com/auth/gmail.readonly"),
    "yandex": ("https://oauth.yandex.ru/authorize", "https://oauth.yandex.ru/token", "mail:imap_ro"),
}
BASE = "http://localhost:8000"
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me/"
MAX_MESSAGES = 2000

class MailError(Exception):
    pass

def request_json(url, *, token=None, data=None):
    if not (url.startswith(GMAIL) or url in [p[1] for p in PROVIDERS.values()]):
        raise MailError("invalid_endpoint")
    headers = {"Accept":"application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if data is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    try:
        with urlopen(Request(url, data=urlencode(data).encode() if data is not None else None, headers=headers), timeout=30) as resp:
            return json.load(resp)
    except HTTPError as exc:
        # Never pass provider response bodies, redirect URLs or tokens to logs.
        raise MailError(f"provider_http_{exc.code}") from None
    except (URLError, TimeoutError, ValueError):
        raise MailError("provider_connection_error") from None

class OAuth:
    def __init__(self, root: Path, token_dir: Path):
        self.root, self.token_dir = root, token_dir
        self.pending = {}
        self.lock = Lock()

    def config(self, provider):
        if provider not in PROVIDERS:
            raise MailError("unsupported_provider")
        auth_url, token_url, scope = PROVIDERS[provider]
        redirect = f"{BASE}/auth/{provider}/callback"
        if provider == "google":
            env = dotenv_values(self.root / ".env")
            selected = env.get("GOOGLE_CLIENT_FILE")
            files = [self.root / selected] if selected else list(self.root.glob("client_secret_*.json"))
            if len(files) != 1 or not files[0].is_file():
                raise MailError("google_client_not_configured")
            try:
                raw = json.loads(files[0].read_text(encoding="utf-8-sig"))["web"]
                ident, secret = raw["client_id"], raw["client_secret"]
                if redirect not in raw.get("redirect_uris", []):
                    raise MailError("google_redirect_not_configured")
                if raw.get("token_uri") != token_url:
                    raise MailError("invalid_google_token_endpoint")
            except (OSError, ValueError, KeyError, TypeError):
                raise MailError("invalid_google_client_config") from None
        else:
            env = dotenv_values(self.root / ".env")
            ident = os.getenv("YANDEX_CLIENT_ID") or env.get("YANDEX_CLIENT_ID") or env.get("CLIENT_ID")
            secret = os.getenv("YANDEX_CLIENT_SECRET") or env.get("YANDEX_CLIENT_SECRET") or env.get("CLIENT_SECRET")
            if not ident or not secret:
                raise MailError("yandex_client_not_configured")
        return ident, secret, redirect, auth_url, token_url, scope

    def begin(self, provider, email=None):
        ident, _, redirect, auth, _, scope = self.config(provider)
        if provider == "yandex" and (not email or not re.fullmatch(r"[^\s@\x00-\x1f]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", email)):
            raise MailError("yandex_email_required")
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        with self.lock:
            self.pending = {k:v for k,v in self.pending.items() if v["expires"] > time.monotonic()}
            self.pending[state] = dict(provider=provider, email=email, verifier=verifier, expires=time.monotonic()+600)
        params = dict(client_id=ident, redirect_uri=redirect, response_type="code", scope=scope,
                      state=state, code_challenge=challenge, code_challenge_method="S256")
        if provider == "google":
            params.update(access_type="offline", prompt="consent select_account")
        else:
            params.update(login_hint=email, force_confirm="yes")
        return auth + "?" + urlencode(params), state

    def finish(self, provider, state, cookie, code):
        if not state or not cookie or not secrets.compare_digest(state, cookie) or not code:
            raise MailError("invalid_oauth_state")
        with self.lock:
            pending = self.pending.pop(state, None)
        if not pending or pending["provider"] != provider or pending["expires"] < time.monotonic():
            raise MailError("expired_oauth_state")
        ident, secret, redirect, _, url, scope = self.config(provider)
        token = request_json(url, data=dict(grant_type="authorization_code", code=code, client_id=ident, client_secret=secret,
                                                 redirect_uri=redirect, code_verifier=pending["verifier"]))
        if not token.get("access_token") or (token.get("scope") and scope not in token["scope"].split()):
            raise MailError("required_scope_not_granted")
        token["email"] = pending["email"]
        self.save(provider, token)

    def path(self, provider):
        if provider not in PROVIDERS:
            raise MailError("unsupported_provider")
        return self.token_dir / (provider + ".json")

    def load(self, provider):
        try:
            return json.loads(self.path(provider).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            raise MailError("local_token_error") from None

    def save(self, provider, token):
        path = self.path(provider)
        self.token_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        token = dict(token)
        token["expires_at"] = time.time() + int(token.get("expires_in", 3600))
        tmp = path.with_name(path.name + "." + secrets.token_hex(4) + ".tmp")
        try:
            fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(token, f)
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)

    def access(self, provider):
        token = self.load(provider)
        if not token:
            raise MailError("not_connected")
        if token.get("expires_at", 0) <= time.time()+60:
            refresh = token.get("refresh_token")
            if not refresh:
                raise MailError("reauthorization_required")
            ident, secret, _, _, url, _ = self.config(provider)
            new = request_json(url, data=dict(grant_type="refresh_token", refresh_token=refresh, client_id=ident, client_secret=secret))
            if not new.get("access_token"):
                raise MailError("reauthorization_required")
            token.update(new)
            self.save(provider, token)
        return token["access_token"], token.get("email")

    def disconnect(self, provider):
        self.path(provider).unlink(missing_ok=True)

def date_window(start, end):
    # Mail may arrive after purchase; use one day buffer and filter actual receipt date.
    return start - timedelta(days=1), end + timedelta(days=2)

MOSCOW = timezone(timedelta(hours=3))

def gmail_messages(token, start, end, cursor=None):
    lo, hi = date_window(start, end)
    since = datetime.combine(lo, datetime.min.time(), MOSCOW)
    stop_id = None
    if cursor is not None:
        stop_id = cursor.last_message_id
        hi = end + timedelta(days=1)
        since = datetime.combine(start, datetime.min.time(), MOSCOW)
        if cursor.last_synced_at:
            since = cursor.last_synced_at.replace(tzinfo=MOSCOW) - timedelta(days=1)
    before = datetime.combine(hi, datetime.min.time(), MOSCOW)
    q = f"from:{SENDER} after:{int(since.timestamp()) - 1} before:{int(before.timestamp())}"
    page = None
    count = 0
    while True:
        params = {"q":q,"maxResults":min(100,MAX_MESSAGES-count)}
        if page:
            params["pageToken"]=page
        listing=request_json(GMAIL+"messages?"+urlencode(params), token=token)
        for row in listing.get("messages", []):
            if stop_id and row.get("id") == stop_id:
                return
            if cursor is not None and count == 0:
                cursor.last_message_id = row.get("id")
            if count >= MAX_MESSAGES:
                raise MailError("message_limit_reached_reduce_period")
            count += 1
            try:
                message=request_json(GMAIL+"messages/"+quote(row["id"],safe="")+"?format=raw", token=token)
                encoded=message["raw"]
                if len(encoded)>MAX_BYTES*2:
                    yield count, None
                    continue
                yield count, base64.urlsafe_b64decode(encoded+"="*(-len(encoded)%4))
            except (KeyError, ValueError):
                yield count, None
        page=listing.get("nextPageToken")
        if not page:
            return
        if count>=MAX_MESSAGES:
            raise MailError("message_limit_reached_reduce_period")

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
def imap_date(value):
    return f"{value.day:02}-{MONTHS[value.month-1]}-{value.year}"

def yandex_messages(token, email, start, end, cursor=None):
    if not email:
        raise MailError("yandex_email_required")
    lo,hi=date_window(start,end)
    mail=None
    try:
        mail=imaplib.IMAP4_SSL("imap.yandex.ru",993,ssl_context=ssl.create_default_context(),timeout=30)
        auth=f"user={email}\x01auth=Bearer {token}\x01\x01".encode()
        mail.authenticate("XOAUTH2",lambda _:auth)
        status,_=mail.select("INBOX",readonly=True)
        if status!="OK":
            raise MailError("imap_select_failed")
        previous = cursor.last_uid if cursor else None
        if previous:
            criteria = ("UID", f"{previous + 1}:*")
        else:
            if cursor is not None:
                lo, hi = start, end + timedelta(days=1)
            criteria = ("SINCE", imap_date(lo), "BEFORE", imap_date(hi))
        status,data=mail.uid("search",None,"FROM",f'"{SENDER}"',*criteria)
        if status!="OK":
            raise MailError("imap_search_failed")
        ids=data[0].split()
        if cursor is not None:
            # IMAP N:* may include the current maximum even if N is greater.
            ids = [uid for uid in ids if int(uid) > (previous or 0)]
            if ids:
                cursor.last_uid = max(map(int, ids))
        for i,uid in enumerate(reversed(ids),1):
            if i>MAX_MESSAGES:
                raise MailError("message_limit_reached_reduce_period")
            status,data=mail.uid("fetch",uid,"(RFC822.SIZE BODY.PEEK[])")
            if status!="OK":
                yield i,None
                continue
            raw=next((x[1] for x in data if isinstance(x,tuple) and isinstance(x[1],bytes)), None)
            yield i,raw
    except (imaplib.IMAP4.error,OSError,TimeoutError):
        raise MailError("yandex_imap_error") from None
    finally:
        if mail:
            try:mail.logout()
            except (imaplib.IMAP4.error,OSError):pass

def sync_mail(oauth, sessions, provider, saver):
    started = datetime.now(MOSCOW).replace(tzinfo=None)
    state, latest = mail_checkpoint(sessions, provider)
    cursor = state or MailSyncState(provider=provider)
    start = latest.date() if latest else datetime(1970, 1, 1).date()
    result = import_mail(oauth, sessions, provider, start, started.date(), saver, cursor)
    if not result["partial"]:
        cursor.last_synced_at = started
        save_checkpoint(sessions, cursor)
    result["last_synced_at"] = cursor.last_synced_at
    return result


def import_mail(oauth, session_factory, provider, start, end, saver, cursor=None):
    token,email=oauth.access(provider)
    result={"scanned":0,"added":0,"duplicates":0,"outside_period":0,"errors":[],"partial":False}
    # A partial first run must not advance MAX(purchased_at) past unread mail.
    bootstrap = cursor is not None and cursor.last_synced_at is None
    pending = []
    options = {} if cursor is None else {"cursor": cursor}
    if provider == "google":
        iterator = gmail_messages(token, start, end, **options)
    else:
        iterator = yandex_messages(token, email, start, end, **options)
    try:
        for index,raw in iterator:
            result["scanned"]+=1
            try:
                if raw is None:
                    raise ValueError("unreadable_message")
                msg,body=mime_body(raw)
                if parseaddr(str(msg.get("From","")))[1].lower()!=SENDER:
                    raise ValueError("sender_mismatch")
                receipt=parse(body, str(msg.get("Subject", "")))
                d=datetime.fromisoformat(receipt["purchased_at"]).date()
                if cursor is None and (d < start or d > end):
                    result["outside_period"]+=1
                elif bootstrap:
                    pending.append(receipt)
                elif saver(session_factory,receipt,provider):
                    result["added"]+=1
                else:
                    result["duplicates"]+=1
            except ValueError as exc:
                result["errors"].append({"message_index":index,"reason":str(exc)[:100]})
    except MailError as exc:
        result["partial"]=True
        result["provider_error"]=str(exc)
    if result["errors"]:
        result["partial"]=True
    if not result["partial"]:
        for receipt in sorted(pending, key=lambda row: row["purchased_at"]):
            added = saver(session_factory, receipt, provider)
            result["added" if added else "duplicates"] += 1
    return result
