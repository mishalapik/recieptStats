"""Parse the observed Beeline OFD X5 receipt format, without executing HTML."""
from datetime import datetime
from decimal import Decimal
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
import re

MAX_BYTES = 5 * 1024 * 1024
SENDER = "ofdreceipt@beeline.ru"

class Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        if not self.skip and tag in ("td", "th", "tr", "br", "p", "div", "li", "table"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        if not self.skip and tag in ("td", "th", "tr", "p", "div", "li", "table"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)

def normalize(text):
    if re.search(r"<(?:html|table|div|tr|td|body|p)\b", text, re.I):
        p = Text()
        p.feed(text)
        p.close()
        text = "".join(p.parts)
    else:
        text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
        text = text.replace("**", "").replace(r"\|", "|").replace(r"\*", "*").replace("|", "\n")
    lines = (re.sub(r"[\s\u200b\u200c\u200d\ufeff]+", " ", line).strip() for line in text.splitlines())
    return "\n".join(line for line in lines if line and not re.fullmatch(r"[\s:-]+", line))

M = r"\d+(?:[ \u00a0]\d{3})*(?:[.,]\d{1,2})?"
Q = r"\d+(?:[.,]\d{1,6})?"
MERCHANT_NAME = r'(?:АО\s+["«]?(?:ТД|ТОРГОВЫЙ\s+ДОМ)\s+["«]?Перекр[её]сток["»]{0,2}|ООО\s+["«]?(?:АГРОАСПЕКТ|АГРОТОРГ)["»]?)'
MERCHANT = rf'(?im)^{MERCHANT_NAME}[ \t]*$'

def dec(s):
    return Decimal(s.replace(" ", "").replace("\u00a0", "").replace(",", "."))

def kopeck(s):
    return int(dec(s) * 100)

def product_key(name):
    name = re.sub(r"^\s*\[М\+?\]\s*", "", name, flags=re.I)
    return " ".join(name.casefold().split())

def parse(text, subject=None):
    t = normalize(text)
    start = re.search(r"(?im)^КАССОВЫЙ ЧЕК\s*$", t)
    if not start:
        raise ValueError("not_receipt")
    head, body = t[:start.start()], t[start.end():]
    if not re.match(r"\s*Приход\s*(?:\n|$)", body, re.I):
        raise ValueError("unsupported_operation")
    dt = re.search(r"(?i)Дата\s*(?:[|]\s*)?Время\s*[:\s]+(\d{2}\.\d{2}\.\d{4})\s*(?:[|]\s*)?(\d{2}:\d{2}(?::\d{2})?)", head)
    merchant = re.search(MERCHANT, head)
    if not merchant and subject:
        merchant = re.search(MERCHANT_NAME, subject, re.I)
    if not dt or not merchant:
        raise ValueError("unrecognized_receipt_header")
    total = re.search(rf"(?im)^Итог\s*[:\s]+({M})(?![\d.,])", body)
    if not total:
        raise ValueError("missing_total")
    chunks = re.split(r"(?m)^(\d+)\.(?=\s|$)\s*", body[:total.start()])
    items = []
    for i in range(1, len(chunks), 2):
        chunk = chunks[i+1]
        if int(chunks[i]) != len(items) + 1:
            raise ValueError("incomplete_item_sequence")
        price = re.search(rf"(?i)Цена\s*[*×xх]\s*Кол(?:ичество)?\.?\s*[:\s]+({M})\s*[*×xх]\s*({Q})\s*([^\n=]*?)\s*=\s*({M})(?![\d.,])", chunk)
        if not price:
            raise ValueError("incomplete_item")
        name = " ".join(chunk[:price.start()].split())
        quantity = dec(price[2])
        if not name or quantity <= 0:
            raise ValueError("invalid_item")
        items.append(dict(name=name, quantity=str(quantity), unit=price[3].strip(),
                          unit_price_kopecks=kopeck(price[1]), line_total_kopecks=kopeck(price[4])))
    total_kopecks = kopeck(total[1])
    if not items or sum(i["line_total_kopecks"] for i in items) != total_kopecks:
        raise ValueError("total_mismatch")
    def field(name):
        m = re.search(rf"(?im)^{re.escape(name)}\s*[:\s]+(\d+)\s*$", t)
        if not m:
            raise ValueError("missing_fiscal_field")
        return m[1]
    fn, fd, fp = map(field, ("ФН", "ФД", "ФПД"))
    return dict(merchant=merchant[0].strip(), purchased_at=datetime.strptime(dt[1]+" "+dt[2], "%d.%m.%Y %H:%M" if len(dt[2]) == 5 else "%d.%m.%Y %H:%M:%S").isoformat(),
                total_kopecks=total_kopecks, items=items, fiscal_key=(fn, fd, fp))

def mime_body(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError("file_too_large")
    message = BytesParser(policy=policy.default).parsebytes(raw)
    part = message.get_body(preferencelist=("html", "plain"))
    if part is None:
        raise ValueError("missing_message_body")
    try:
        body = part.get_content()
    except (LookupError, UnicodeError):
        raise ValueError("unsupported_encoding") from None
    if not isinstance(body, str):
        raise ValueError("missing_message_body")
    return message, body

def parse_file(raw, filename):
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("invalid_file_size")
    if filename.lower().endswith(".eml"):
        message, body = mime_body(raw)
    elif filename.lower().endswith((".html", ".htm")):
        try:
            body = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            body = raw.decode("cp1251")
    else:
        raise ValueError("unsupported_file_type")
    return parse(body, str(message.get('Subject', ''))) if filename.lower().endswith('.eml') else parse(body)
