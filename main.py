from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dateutil import parser
from google import genai
import json
import os
import re

# -----------------------------
# Gemini Configuration
# -----------------------------
API_KEY = os.getenv("GEMINI_API_KEY")

client = None
if API_KEY:
    client = genai.Client(api_key=API_KEY)

# -----------------------------
# FastAPI
# -----------------------------
app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# -----------------------------
# Request Model
# -----------------------------
class InvoiceRequest(BaseModel):
    invoice_text: str


# -----------------------------
# Helper Functions
# -----------------------------
def search_patterns(patterns, text):
    for pattern in patterns:
        m = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        if m:
            return m.group(1).strip()
    return None


def extract_money(text):
    m = re.search(r"(?:₹|Rs\.?|INR|USD|\$|EUR|GBP)?\s*([\d,]+(?:\.\d+)?)", text)

    if not m:
        return None

    try:
        val = float(m.group(1).replace(",", ""))

        if val.is_integer():
            return int(val)

        return round(val, 2)

    except:
        return None


def normalize_date(date_string):

    if not date_string:
        return None

    try:
        return parser.parse(date_string, dayfirst=True).strftime("%Y-%m-%d")
    except:
        return None


def regex_extract(text):

    invoice_no = None
    date = None
    vendor = None
    amount = None
    tax = None
    total = None

    invoice_no = search_patterns([
        r'Invoice\s*No\.?\s*[:#-]?\s*([A-Za-z0-9/-]+)',
        r'Invoice\s*Number\s*[:#-]?\s*([A-Za-z0-9/-]+)',
        r'Ref(?:erence)?\s*[:#-]?\s*([A-Za-z0-9/-]+)',
        r'Bill\s*No\.?\s*[:#-]?\s*([A-Za-z0-9/-]+)',
    ], text)

    date = normalize_date(
        search_patterns([
            r'Invoice\s*Date\s*[:\-]\s*(.+)',
            r'Date\s*[:\-]\s*(.+)',
            r'Issued\s*[:\-]\s*(.+)',
            r'Dated\s*[:\-]\s*(.+)',
        ], text)
    )

    vendor = search_patterns([
        r'Vendor\s*[:\-]\s*(.+)',
        r'Supplier\s*[:\-]\s*(.+)',
        r'Company\s*[:\-]\s*(.+)',
        r'Seller\s*[:\-]\s*(.+)',
    ], text)

    lines = text.splitlines()

    for line in lines:

        value = extract_money(line)

        if value is None:
            continue

        l = line.lower()

        if any(k in l for k in [
            "subtotal",
            "taxable value",
            "assessable value",
            "basic amount",
            "amount before tax",
            "basic value"
        ]):
            amount = value

        elif any(k in l for k in [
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

        elif any(k in l for k in [
            "grand total",
            "total due",
            "invoice total",
            "invoice value",
            "amount due",
            "total"
        ]):
            total = value

    if amount is None and total is not None and tax is not None:
        amount = round(total - tax, 2)

    if tax is None and total is not None and amount is not None:
        tax = round(total - amount, 2)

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
        "currency": currency,
    }
# -----------------------------
# Gemini Extraction
# -----------------------------

def gemini_extract(text):

    if client is None:
        return None

    prompt = f"""
You are an invoice information extraction engine.

Extract these fields from the invoice.

Return ONLY valid JSON.

{{
    "invoice_no": string or null,
    "date": "YYYY-MM-DD" or null,
    "vendor": string or null,
    "amount": number or null,
    "tax": number or null,
    "currency": string or null
}}

IMPORTANT

- amount = subtotal BEFORE tax.
- tax = tax amount only.
- total is NOT amount.
- If a field is missing return null.
- Convert date into YYYY-MM-DD.
- Return ONLY JSON.

Invoice:

{text}
"""

    try:

        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
        )

        result = response.text.strip()

        # remove markdown if present
        result = result.replace("```json", "")
        result = result.replace("```", "").strip()

        data = json.loads(result)

        return data

    except Exception:
        return None


# -----------------------------
# Validation
# -----------------------------

def validate(data):

    if data is None:
        return None

    output = {}

    output["invoice_no"] = data.get("invoice_no")

    output["vendor"] = data.get("vendor")

    output["currency"] = data.get("currency") or "INR"

    # date
    try:
        output["date"] = normalize_date(data.get("date"))
    except:
        output["date"] = None

    # amount
    try:
        if data.get("amount") is not None:
            output["amount"] = round(float(data["amount"]), 2)
        else:
            output["amount"] = None
    except:
        output["amount"] = None

    # tax
    try:
        if data.get("tax") is not None:
            output["tax"] = round(float(data["tax"]), 2)
        else:
            output["tax"] = None
    except:
        output["tax"] = None

    return output


# -----------------------------
# API
# -----------------------------

@app.post("/extract")
def extract(req: InvoiceRequest):

    text = req.invoice_text

    # Try Gemini first
    gemini_result = gemini_extract(text)

    validated = validate(gemini_result)

    if validated is not None:
        return validated

    # Fallback to regex
    return regex_extract(text)
