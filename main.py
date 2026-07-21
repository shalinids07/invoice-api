import os
import re
import json
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dateutil import parser

from google import genai


# ----------------------------
# Logging
# ----------------------------
logging.basicConfig(level=logging.INFO)

# ----------------------------
# Gemini
# ----------------------------
API_KEY = os.getenv("GEMINI_API_KEY")

client = None

if API_KEY:
    try:
        client = genai.Client(api_key=API_KEY)
        logging.info("Gemini client initialized.")
    except Exception as e:
        logging.exception("Failed to initialize Gemini: %s", e)

# ----------------------------
# FastAPI
# ----------------------------
app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ----------------------------
# Request Model
# ----------------------------
class InvoiceRequest(BaseModel):
    invoice_text: str
# ----------------------------
# Helper Functions
# ----------------------------

def search_patterns(patterns, text):
    for pattern in patterns:
        m = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        if m:
            return m.group(1).strip()
    return None


def normalize_date(value):

    if not value:
        return None

    try:
        return parser.parse(value, dayfirst=True).strftime("%Y-%m-%d")
    except:
        return None


def extract_money(text):

    m = re.search(
        r'(?:₹|Rs\.?|INR|USD|\$|EUR|GBP)?\s*([\d,]+(?:\.\d+)?)',
        text,
        re.I
    )

    if not m:
        return None

    try:
        value = float(m.group(1).replace(",", ""))

        if value.is_integer():
            return int(value)

        return round(value, 2)

    except:
        return None


# ----------------------------
# Regex Extraction
# ----------------------------

def regex_extract(text):

    invoice_no = None
    vendor = None
    date = None
    amount = None
    tax = None
    total = None

    # ---------------- Invoice Number ----------------

    invoice_no = search_patterns([

        r'Invoice\s*No\.?\s*[:#=\-]?\s*([A-Za-z0-9/_-]+)',

        r'Invoice\s*Number\s*[:#=\-]?\s*([A-Za-z0-9/_-]+)',

        r'Invoice\s*#\s*([A-Za-z0-9/_-]+)',

        r'Inv\s*No\.?\s*[:#=\-]?\s*([A-Za-z0-9/_-]+)',

        r'Inv\s*#\s*([A-Za-z0-9/_-]+)',

        r'Bill\s*No\.?\s*[:#=\-]?\s*([A-Za-z0-9/_-]+)',

        r'Document\s*No\.?\s*[:#=\-]?\s*([A-Za-z0-9/_-]+)',

        r'Ref(?:erence)?\s*[:#=\-]?\s*([A-Za-z0-9/_-]+)',

    ], text)

    if invoice_no is None:

        m = re.search(r'\b[A-Z]{1,6}-\d{2,10}\b', text)

        if m:
            invoice_no = m.group(0)

    # ---------------- Date ----------------

    date = normalize_date(search_patterns([

        r'Invoice\s*Date\s*[:\-]\s*(.+)',

        r'Date\s*[:\-]\s*(.+)',

        r'Issued\s*[:\-]\s*(.+)',

        r'Dated\s*[:\-]\s*(.+)',

        r'Bill\s*Date\s*[:\-]\s*(.+)',

    ], text))

    # ---------------- Vendor ----------------

    vendor = search_patterns([

        r'Vendor\s*[:\-]\s*(.+)',

        r'Supplier\s*[:\-]\s*(.+)',

        r'Seller\s*[:\-]\s*(.+)',

        r'Company\s*[:\-]\s*(.+)',

        r'From\s*[:\-]\s*(.+)',

    ], text)

    if vendor:
        vendor = vendor.splitlines()[0].strip()

    # ---------------- Amounts ----------------

    lines = text.splitlines()

    for line in lines:

        value = extract_money(line)

        if value is None:
            continue

        lower = line.lower()

        if any(x in lower for x in [

            "subtotal",

            "taxable value",

            "basic amount",

            "assessable value",

            "amount before tax",

            "basic value",

            "sub total"

        ]):

            amount = value
            continue

        if any(x in lower for x in [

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

        if any(x in lower for x in [

            "grand total",

            "invoice total",

            "invoice value",

            "total due",

            "amount due",

            "gross amount"

        ]):

            total = value
            continue

        if re.match(r'^\s*total\b', lower):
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

        "currency": currency

    }
# -----------------------------
# Gemini Extraction
# -----------------------------

def gemini_extract(text):

    if client is None:
        return None

    prompt = f"""
Extract the following fields from the invoice.

Return ONLY valid JSON.

{{
    "invoice_no": string or null,
    "date": "YYYY-MM-DD" or null,
    "vendor": string or null,
    "amount": number or null,
    "tax": number or null,
    "currency": string or null
}}

Rules:
- amount = subtotal before tax.
- tax = tax only.
- Convert date to YYYY-MM-DD.
- Return only JSON.

Invoice:

{text}
"""

    try:

        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt
        )

        txt = response.text.strip()

        txt = txt.replace("```json", "")
        txt = txt.replace("```", "").strip()

        return json.loads(txt)

    except Exception as e:
        print("Gemini Error:", e)
        return None


# -----------------------------
# Validate
# -----------------------------

def validate(data):

    if data is None:
        return None

    return {

        "invoice_no": data.get("invoice_no"),

        "date": normalize_date(data.get("date")),

        "vendor": data.get("vendor"),

        "amount": data.get("amount"),

        "tax": data.get("tax"),

        "currency": data.get("currency") or "INR"

    }


# -----------------------------
# API
# -----------------------------

@app.post("/extract")
def extract(req: InvoiceRequest):

    text = req.invoice_text

    result = validate(gemini_extract(text))

    if result:
        return result

    return regex_extract(text)
