from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dateutil import parser
import re

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class InvoiceRequest(BaseModel):
    invoice_text: str


def search_patterns(patterns, text):
    for p in patterns:
        m = re.search(p, text, re.IGNORECASE | re.MULTILINE)
        if m:
            return m.group(1).strip()
    return None


def extract_money(text):
    m = re.search(r'(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d+)?)', text, re.I)
    if not m:
        return None
    try:
        value = float(m.group(1).replace(",", ""))
        if value.is_integer():
            return int(value)
        return value
    except:
        return None


@app.post("/extract")
def extract(req: InvoiceRequest):

    text = req.invoice_text

    # ---------------- Invoice Number ----------------

    invoice_no = search_patterns([
        r'Invoice\s*Number\s*[:#-]?\s*([A-Za-z0-9/-]+)',
        r'Invoice\s*No\.?\s*[:#-]?\s*([A-Za-z0-9/-]+)',
        r'Invoice\s*#\s*([A-Za-z0-9/-]+)',
        r'Inv\s*No\.?\s*[:#-]?\s*([A-Za-z0-9/-]+)',
        r'Bill\s*No\.?\s*[:#-]?\s*([A-Za-z0-9/-]+)',
        r'Reference\s*No\.?\s*[:#-]?\s*([A-Za-z0-9/-]+)',
    ], text)

    # fallback
    if invoice_no is None:
        m = re.search(r'\b[A-Z]{1,5}-\d{2,}\b', text)
        if m:
            invoice_no = m.group()

    # ---------------- Date ----------------

    date = None

    date_str = search_patterns([
        r'Invoice\s*Date\s*[:\-]\s*(.+)',
        r'Date\s*[:\-]\s*(.+)',
        r'Bill\s*Date\s*[:\-]\s*(.+)',
        r'Dated\s*[:\-]\s*(.+)',
    ], text)

    if date_str:
        date_str = date_str.splitlines()[0]
        try:
            date = parser.parse(date_str, dayfirst=True).strftime("%Y-%m-%d")
        except:
            pass

    if date is None:
        m = re.search(r'\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b', text)
        if m:
            try:
                date = parser.parse(m.group(), dayfirst=True).strftime("%Y-%m-%d")
            except:
                pass

    # ---------------- Vendor ----------------

    vendor = search_patterns([
        r'Vendor\s*[:\-]\s*(.+)',
        r'Supplier\s*[:\-]\s*(.+)',
        r'Seller\s*[:\-]\s*(.+)',
        r'From\s*[:\-]\s*(.+)',
        r'Company\s*[:\-]\s*(.+)',
    ], text)

    if vendor:
        vendor = vendor.splitlines()[0].strip()

    # ---------------- Amounts ----------------

    amount = None
    tax = None
    total = None

    lines = text.splitlines()

    for line in lines:

        l = line.lower()

        value = extract_money(line)

        if value is None:
            continue

        # subtotal / taxable amount

        if any(k in l for k in [
            "subtotal",
            "sub total",
            "taxable value",
            "basic amount",
            "amount before tax",
            "net amount",
            "assessable value",
            "value before tax",
            "taxable",
            "basic value"
        ]):
            amount = value
            continue

        # tax

        if any(k in l for k in [
            "gst",
            "cgst",
            "sgst",
            "igst",
            "vat",
            "tax"
        ]):
            if tax is None:
                tax = value
            else:
                tax += value
            continue

        # grand total

        if any(k in l for k in [
            "grand total",
            "invoice total",
            "amount due",
            "total amount",
            "gross amount",
            "invoice value"
        ]):
            total = value
            continue

        # plain TOTAL
        if re.match(r'^\s*total\b', l):
            total = value

    # fallback 1
    if amount is None and total is not None and tax is not None:
        amount = total - tax

    # fallback 2
    if tax is None and total is not None and amount is not None:
        tax = total - amount

    # fallback 3
    if amount is None:
        candidates = []
        for line in lines:
            v = extract_money(line)
            if v is not None:
                candidates.append(v)

        if len(candidates) >= 2:
            candidates = sorted(candidates)
            amount = candidates[-2]

    if isinstance(amount, float):
        amount = round(amount, 2)

    if isinstance(tax, float):
        tax = round(tax, 2)

    # ---------------- Currency ----------------

    upper = text.upper()

    if "USD" in upper or "$" in text:
        currency = "USD"
    elif "EUR" in upper or "€" in text:
        currency = "EUR"
    elif "GBP" in upper or "£" in text:
        currency = "GBP"
    else:
        currency = "INR"

    return {
        "invoice_no": invoice_no,
        "date": date,
        "vendor": vendor,
        "amount": amount,
        "tax": tax,
        "currency": currency
    }
