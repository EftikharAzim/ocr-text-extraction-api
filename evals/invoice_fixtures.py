"""Synthetic invoice files and known answers for the staging OCR eval."""

from dataclasses import dataclass
from io import BytesIO

from PIL import Image, ImageDraw, ImageFilter, ImageFont


@dataclass(frozen=True)
class InvoiceFixture:
    name: str
    pages: tuple[tuple[str, ...], ...]
    expected: dict
    format: str = "PNG"
    blur: bool = False
    needs_bangla_font: bool = False
    total_page: int | None = None
    rejection_code: str | None = None

    @property
    def mime_type(self):
        return {"PNG": "image/png", "JPEG": "image/jpeg", "PDF": "application/pdf"}[self.format]

    @property
    def filename(self):
        return f"{self.name}.{self.format.lower()}"

    def render(self, bangla_font=None):
        if self.needs_bangla_font:
            title = ImageFont.truetype(bangla_font, 44, layout_engine=ImageFont.Layout.RAQM)
            body = ImageFont.truetype(bangla_font, 32, layout_engine=ImageFont.Layout.RAQM)
        else:
            title = ImageFont.load_default(size=44)
            body = ImageFont.load_default(size=32)
        images = []
        for lines in self.pages:
            image = Image.new("RGB", (1000, 680), "#fffdfa")
            canvas = ImageDraw.Draw(image)
            canvas.rectangle((0, 0, image.width, 20), fill="#243447")
            canvas.text((65, 68), lines[0], font=title, fill="#18222c")
            for index, line in enumerate(lines[1:]):
                canvas.text((65, 155 + index * 58), line, font=body, fill="#18222c")
            if self.blur:
                image = image.resize((650, 442), Image.Resampling.LANCZOS)
                image = image.rotate(-3, fillcolor="#e0d9cd").filter(ImageFilter.GaussianBlur(1.2))
            images.append(image)
        output = BytesIO()
        if self.format == "PDF":
            images[0].save(
                output, "PDF", save_all=True, append_images=images[1:],
                creationDate=None, modDate=None,
            )
        else:
            images[0].save(output, self.format)
        return output.getvalue()


def invoice_answers(vendor, number, date, currency, total):
    return dict(
        vendor_name=vendor, invoice_number=number, invoice_date=date,
        currency=currency, total=total,
    )


INVOICES = (
    InvoiceFixture(
        "printed-bdt",
        (("Lumen Office Supply", "Invoice number: LU-0042", "Invoice date: 2026-11-18",
          "Paper and folders", "Subtotal: BDT 800.00", "Tax: BDT 64.00", "Total: BDT 864.00"),),
        invoice_answers("Lumen Office Supply", "LU-0042", "2026-11-18", "BDT", "864.00"),
    ),
    InvoiceFixture(
        "blurred-photo",
        (("Juniper Cable", "Invoice number: JC-0283", "Invoice date: 2026-11-17",
          "Cable clips and connectors", "Total: BDT 1,425.75"),),
        invoice_answers("Juniper Cable", "JC-0283", "2026-11-17", "BDT", "1425.75"),
        format="JPEG", blur=True,
    ),
    InvoiceFixture(
        "missing-date",
        (("Fable Components", "Invoice number: FC-0004", "Gaskets", "Total: USD 240.50"),),
        invoice_answers("Fable Components", "FC-0004", None, "USD", "240.50"),
    ),
    InvoiceFixture(
        "missing-currency",
        (("Meadow Packaging", "Invoice number: MP-0024", "Invoice date: 2026-11-13",
          "Mailer boxes", "Total: 120.00"),),
        invoice_answers("Meadow Packaging", "MP-0024", "2026-11-13", None, "120.00"),
    ),
    InvoiceFixture(
        "zero-total",
        (("Quartz Repair", "Invoice number: QR-09", "Invoice date: 2026-11-16",
          "Warranty repair", "Amount due: BDT 0.00"),),
        invoice_answers("Quartz Repair", "QR-09", "2026-11-16", "BDT", "0.00"),
    ),
    InvoiceFixture(
        "short-pdf",
        (("Ivory Tools", "Invoice number: IT-0012", "Invoice date: 2026-11-08",
          "Measuring tape", "Total: BDT 700.00"),),
        invoice_answers("Ivory Tools", "IT-0012", "2026-11-08", "BDT", "700.00"),
        format="PDF", total_page=1,
    ),
    InvoiceFixture(
        "total-on-last-page",
        (("Harbor Fasteners", "Invoice number: HF-0119", "Invoice date: 2026-11-05",
          "Fastener order", "Subtotal: BDT 3,720.00"),
         ("Order continuation", "VAT: BDT 280.00", "Grand total: BDT 4,000.00")),
        invoice_answers("Harbor Fasteners", "HF-0119", "2026-11-05", "BDT", "4000.00"),
        format="PDF", total_page=2,
    ),
    InvoiceFixture(
        "pdf-over-page-limit",
        tuple((f"Invoice page {page}",) for page in range(1, 7)),
        {}, format="PDF", rejection_code="PDF_INCOMPLETE",
    ),
    InvoiceFixture(
        "bangla-printed",
        (("শাপলা কাগজ সরবরাহ", "চালান নম্বর: BN-056", "তারিখ: 2026-11-04",
          "প্রিন্টার কাগজ", "মোট: BDT ২,৪৮০.০০"),),
        invoice_answers("শাপলা কাগজ সরবরাহ", "BN-056", "2026-11-04", "BDT", "2480.00"),
        needs_bangla_font=True,
    ),
    InvoiceFixture(
        "bangla-mixed-pdf",
        (("মেঘনা অফিস পণ্য", "Invoice number: MO-0088", "Invoice date: 2026-11-15",
          "কলম এবং খাতা", "মোট: BDT ১,২৫,০০০.০০"),),
        invoice_answers("মেঘনা অফিস পণ্য", "MO-0088", "2026-11-15", "BDT", "125000.00"),
        format="PDF", needs_bangla_font=True, total_page=1,
    ),
)
