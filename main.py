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


def extract_field(pattern, text):
    match = re.search(pattern, text, re.IGNORECASE)
    return match.group(1).strip() if match else None


@app.post("/extract")
def extract(req: InvoiceRequest):

    text = req.invoice_text

    invoice_no = extract_field(r"Invoice\s*No[:\s]*([A-Za-z0-9\-\/]+)", text)

    vendor = extract_field(r"Vendor[:\s]*(.+)", text)

    subtotal = extract_field(r"Subtotal[:\s]*Rs\.?\s*([\d,]+\.\d+)", text)

    tax = extract_field(r"GST.*?Rs\.?\s*([\d,]+\.\d+)", text)

    date_str = extract_field(r"Date[:\s]*(.+)", text)

    date = None
    if date_str:
        try:
            date = parser.parse(date_str).strftime("%Y-%m-%d")
        except:
            pass

    amount = float(subtotal.replace(",", "")) if subtotal else None
    tax_amount = float(tax.replace(",", "")) if tax else None

    return {
        "invoice_no": invoice_no,
        "date": date,
        "vendor": vendor,
        "amount": amount,
        "tax": tax_amount,
        "currency": "INR"
    }
