"""
Preset extraction schemas for /v1/analyze.

Every field is Optional so the model can return null for anything not present
in the document — this is the structural half of the anti-hallucination
strategy (the prompt and the eval's hallucination metric are the other halves).
Add a new document type by defining a model and registering it below.
"""
from decimal import Decimal
from typing import Annotated, List, Optional

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer


INVOICE_REVIEW_FIELDS = ("vendor_name", "invoice_number", "invoice_date", "currency", "total")
Money = Annotated[
    Decimal,
    Field(max_digits=20, decimal_places=6),
    PlainSerializer(lambda amount: format(amount, "f"), return_type=str, when_used="json"),
]


class LineItem(BaseModel):
    model_config = ConfigDict(extra="ignore")
    description: Optional[str] = Field(None, description="Line item description")
    quantity: Optional[float] = Field(None, description="Quantity")
    unit_price: Optional[Money] = Field(None, description="Price per unit")
    amount: Optional[Money] = Field(None, description="Line total")


class Invoice(BaseModel):
    model_config = ConfigDict(extra="ignore")
    vendor_name: Optional[str] = Field(None, description="Name of the vendor/supplier")
    invoice_number: Optional[str] = Field(None, description="Invoice number/ID")
    invoice_date: Optional[str] = Field(None, description="Invoice date as printed")
    due_date: Optional[str] = Field(None, description="Payment due date as printed")
    currency: Optional[str] = Field(None, description="Currency code or symbol")
    subtotal: Optional[Money] = Field(None, description="Subtotal before tax")
    tax: Optional[Money] = Field(None, description="Tax amount")
    total: Optional[Money] = Field(None, description="Grand total")
    line_items: List[LineItem] = Field(default_factory=list, description="Itemized lines")


class ReceiptItem(BaseModel):
    model_config = ConfigDict(extra="ignore")
    description: Optional[str] = Field(None, description="Item description")
    price: Optional[float] = Field(None, description="Item price")


class Receipt(BaseModel):
    model_config = ConfigDict(extra="ignore")
    merchant_name: Optional[str] = Field(None, description="Store/merchant name")
    date: Optional[str] = Field(None, description="Transaction date as printed")
    currency: Optional[str] = Field(None, description="Currency code or symbol")
    items: List[ReceiptItem] = Field(default_factory=list, description="Purchased items")
    subtotal: Optional[float] = Field(None, description="Subtotal before tax")
    tax: Optional[float] = Field(None, description="Tax amount")
    total: Optional[float] = Field(None, description="Total paid")
    payment_method: Optional[str] = Field(None, description="Payment method, if shown")


class StatementTransaction(BaseModel):
    model_config = ConfigDict(extra="ignore")
    date: Optional[str] = Field(None, description="Transaction date as printed")
    description: Optional[str] = Field(None, description="Transaction description as printed")
    debit: Optional[Money] = Field(None, description="Amount withdrawn, only when shown")
    credit: Optional[Money] = Field(None, description="Amount deposited, only when shown")
    balance: Optional[Money] = Field(None, description="Running balance, only when shown")


class BankStatement(BaseModel):
    model_config = ConfigDict(extra="ignore")
    transactions: List[StatementTransaction] = Field(
        default_factory=list,
        description="Printed transaction rows in document order. Exclude balance summaries and subtotals.",
    )


# Registry: schema name -> Pydantic model. The /analyze endpoint and the eval
# harness both resolve schemas through here.
SCHEMA_REGISTRY = {
    "invoice": Invoice,
    "receipt": Receipt,
    "bank_statement": BankStatement,
}


def get_schema_model(name: str):
    """Return the Pydantic model for a preset name, or None if unknown."""
    return SCHEMA_REGISTRY.get(name.lower())


def missing_invoice_fields(data: dict) -> List[str]:
    missing = []
    for field in INVOICE_REVIEW_FIELDS:
        value = data.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            missing.append(field)
    return missing


class FieldEvidence(BaseModel):
    snippet: str = Field(..., description="Matching OCR text with surrounding context")
    page: Optional[int] = Field(None, description="1-based PDF page number")


class AnalyzeResponse(BaseModel):
    """Response for /v1/analyze."""
    success: bool = Field(..., description="Whether extraction succeeded")
    schema_name: str = Field(..., description="The preset schema used")
    data: dict = Field(..., description="Extracted, schema-validated fields")
    provider: str = Field(..., description="LLM provider used")
    model: str = Field(..., description="Model used")
    ocr_confidence: Optional[float] = Field(None, description="OCR confidence of the source text")
    processing_time_ms: int = Field(..., description="LLM processing time in milliseconds")
    cache_hit: bool = Field(..., description="Whether the result was served from cache")
    total_pages: Optional[int] = Field(None, description="Total pages in the uploaded PDF")
    total_pages_processed: Optional[int] = Field(None, description="Number of PDF pages processed")
    missing_fields: Optional[List[str]] = Field(
        None, description="Invoice fields that need manual entry before approval"
    )
    field_evidence: Optional[dict[str, FieldEvidence]] = Field(
        None, description="Invoice fields with one identifiable match in the source OCR"
    )
    message: Optional[str] = Field(None, description="Additional information or warnings")
