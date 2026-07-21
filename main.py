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
    """Try multiple regex patterns and return the first match."""
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        if match:
            return match.group(1).strip()
    return None


def parse_amount(value):
    if not value:
        return None

    value = value.replace(",", "")
    value = value.replace("₹", "")
    value = value.replace("Rs.", "")
    value = value.replace("Rs", "")
    value = value.replace("INR", "")
    value = value.strip()

    try:
        return float(value)
    except:
        return None


@app.post("/extract")
def extract(req: InvoiceRequest):

    text = req.invoice_text

    # -------------------------------
    # Invoice Number
    # -------------------------------

    invoice_no = search_patterns([
        r"Invoice\s*No\.?\s*[:#-]?\s*([A-Za-z0-9\/\-]+)",
        r"Invoice\s*Number\s*[:#-]?\s*([A-Za-z0-9\/\-]+)",
        r"Invoice\s*#\s*([A-Za-z0-9\/\-]+)",
        r"Inv\s*No\.?\s*[:#-]?\s*([A-Za-z0-9\/\-]+)",
        r"Bill\s*No\.?\s*[:#-]?\s*([A-Za-z0-9\/\-]+)",
        r"Reference\s*No\.?\s*[:#-]?\s*([A-Za-z0-9\/\-]+)"
    ], text)

    # -------------------------------
    # Vendor
    # -------------------------------

    vendor = search_patterns([
        r"Vendor\s*[:\-]\s*(.+)",
        r"Supplier\s*[:\-]\s*(.+)",
        r"Seller\s*[:\-]\s*(.+)",
        r"From\s*[:\-]\s*(.+)"
    ], text)

    if vendor:
        vendor = vendor.split("\n")[0].strip()

    # -------------------------------
    # Date
    # -------------------------------

    date_str = search_patterns([
        r"Invoice\s*Date\s*[:\-]\s*(.+)",
        r"Date\s*[:\-]\s*(.+)",
        r"Bill\s*Date\s*[:\-]\s*(.+)"
    ], text)

    date = None

    if date_str:
        date_str = date_str.split("\n")[0].strip()

        try:
            date = parser.parse(date_str, dayfirst=True).strftime("%Y-%m-%d")
        except:
            pass

    # -------------------------------
    # Amount (Subtotal)
    # -------------------------------

    amount = search_patterns([
        r"Subtotal\s*[:\-]?\s*(?:Rs\.?|INR|₹)?\s*([\d,]+\.\d{2})",
        r"Sub\s*Total\s*[:\-]?\s*(?:Rs\.?|INR|₹)?\s*([\d,]+\.\d{2})",
        r"Amount\s*Before\s*Tax\s*[:\-]?\s*(?:Rs\.?|INR|₹)?\s*([\d,]+\.\d{2})",
        r"Net\s*Amount\s*[:\-]?\s*(?:Rs\.?|INR|₹)?\s*([\d,]+\.\d{2})"
    ], text)

    amount = parse_amount(amount)

    # -------------------------------
    # Tax
    # -------------------------------

    tax = search_patterns([
        r"GST.*?(?:Rs\.?|INR|₹)?\s*([\d,]+\.\d{2})",
        r"CGST.*?(?:Rs\.?|INR|₹)?\s*([\d,]+\.\d{2})",
        r"SGST.*?(?:Rs\.?|INR|₹)?\s*([\d,]+\.\d{2})",
        r"IGST.*?(?:Rs\.?|INR|₹)?\s*([\d,]+\.\d{2})",
        r"VAT.*?(?:Rs\.?|INR|₹)?\s*([\d,]+\.\d{2})",
        r"Tax\s*[:\-]?\s*(?:Rs\.?|INR|₹)?\s*([\d,]+\.\d{2})"
    ], text)

    tax = parse_amount(tax)

    # -------------------------------
    # Currency
    # -------------------------------

    if "USD" in text.upper() or "$" in text:
        currency = "USD"
    elif "EUR" in text.upper() or "€" in text:
        currency = "EUR"
    elif "GBP" in text.upper() or "£" in text:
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
