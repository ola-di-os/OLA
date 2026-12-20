"""Synthetic, fully fictional invoice corpus for the B5 invoice spike."""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path


def _item(description, net, vat, gross, *, display=None, currency=None):
    display = display or {}
    return {
        "description": description,
        "net_amount": str(net),
        "vat_amount": str(vat),
        "gross_amount": str(gross),
        "_display": {
            "net": display.get("net", str(net)),
            "vat": display.get("vat", str(vat)),
            "gross": display.get("gross", str(gross)),
            "currency": currency,
        },
    }


def _case(
    case_id, language, invoice_number, supplier_name, invoice_date, currency,
    net_amount, vat_rate_percent, vat_amount, gross_amount, line_items,
    expected_status="CONSISTENT", intentional_error=False, error_kind=None,
    *, displays=None, placement="fields", extra_lines=None, line_currency=None,
):
    displays = displays or {}
    labels = {
        "en": {
            "title": "COMMERCIAL INVOICE",
            "number": "Invoice Number",
            "supplier": "Supplier",
            "date": "Invoice Date",
            "currency": "Currency",
            "net": "Net Amount",
            "rate": "VAT Rate",
            "vat": "VAT Amount",
            "gross": "Gross Amount",
            "line": "Line Item",
        },
        "pl": {
            "title": "FAKTURA TESTOWA",
            "number": "Numer faktury",
            "supplier": "Dostawca",
            "date": "Data wystawienia",
            "currency": "Waluta",
            "net": "Wartosc netto",
            "rate": "Stawka VAT",
            "vat": "Kwota VAT",
            "gross": "Wartosc brutto",
            "line": "Pozycja",
        },
        "fr": {
            "title": "FACTURE COMMERCIALE",
            "number": "Numero de facture",
            "supplier": "Fournisseur",
            "date": "Date de facture",
            "currency": "Devise",
            "net": "Montant hors taxe",
            "rate": "Taux TVA",
            "vat": "Montant TVA",
            "gross": "Montant TTC",
            "line": "Ligne",
        },
    }[language]

    number_display = invoice_number
    supplier_display = supplier_name
    date_display = invoice_date
    net_display = displays.get("net", net_amount)
    rate_display = displays.get("rate", vat_rate_percent)
    vat_display = displays.get("vat", vat_amount)
    gross_display = displays.get("gross", gross_amount)

    source_lines = [labels["title"], f"Test corpus case: {case_id}"]
    source_refs = []

    def add_field(field, label, value, rendered):
        if value is None:
            return
        text = f"{label}: {rendered}"
        source_lines.append(text)
        source_refs.append({"field": field, "page": 1, "quote": text})

    if placement == "paragraph":
        paragraph = (
            f"Archive note for a fictional supplier: reference {number_display}; "
            f"seller {supplier_display}; issued {date_display}; denomination {currency}; "
            f"taxable net {net_display}; VAT rate {rate_display}%; "
            f"VAT value {vat_display}; total gross {gross_display}."
        )
        source_lines.append(paragraph)
        source_refs.extend([
            {"field": "invoice_number", "page": 1, "quote": f"reference {number_display}"},
            {"field": "supplier_name", "page": 1, "quote": f"seller {supplier_display}"},
            {"field": "invoice_date", "page": 1, "quote": f"issued {date_display}"},
            {"field": "currency", "page": 1, "quote": f"denomination {currency}"},
            {"field": "net_amount", "page": 1, "quote": f"taxable net {net_display}"},
            {"field": "vat_rate_percent", "page": 1, "quote": f"VAT rate {rate_display}%"},
            {"field": "vat_amount", "page": 1, "quote": f"VAT value {vat_display}"},
            {"field": "gross_amount", "page": 1, "quote": f"total gross {gross_display}"},
        ])
        for index, line in enumerate(line_items, start=1):
            shown = line.get("_display", {})
            quote = (
                f"item {line['description']} {shown.get('net', line['net_amount'])} "
                f"{shown.get('vat', line['vat_amount'])} {shown.get('gross', line['gross_amount'])}"
            )
            source_lines.append(quote)
            source_refs.append({"field": f"line_item_{index}", "page": 1, "quote": quote})
    else:
        add_field("invoice_number", labels["number"], invoice_number, number_display)
        add_field("supplier_name", labels["supplier"], supplier_name, supplier_display)
        add_field("invoice_date", labels["date"], invoice_date, date_display)
        add_field("currency", labels["currency"], currency, currency)
        add_field("net_amount", labels["net"], net_amount, net_display)
        add_field(
            "vat_rate_percent", labels["rate"], vat_rate_percent,
            (str(rate_display) + "%") if rate_display is not None else None,
        )
        add_field("vat_amount", labels["vat"], vat_amount, vat_display)
        add_field("gross_amount", labels["gross"], gross_amount, gross_display)

        for index, line in enumerate(line_items, start=1):
            shown = line.get("_display", {})
            suffix = f" {shown['currency']}" if shown.get("currency") else ""
            quote = (
                f"{labels['line']}: {line['description']} | "
                f"{shown.get('net', line['net_amount'])} + "
                f"{shown.get('vat', line['vat_amount'])} = "
                f"{shown.get('gross', line['gross_amount'])}{suffix}"
            )
            source_lines.append(quote)
            source_refs.append({"field": f"line_item_{index}", "page": 1, "quote": quote})

    source_lines.extend(extra_lines or [])

    extraction = {
        "invoice_number": invoice_number,
        "supplier_name": supplier_name,
        "invoice_date": invoice_date,
        "currency": currency,
        "net_amount": net_amount,
        "vat_rate_percent": vat_rate_percent,
        "vat_amount": vat_amount,
        "gross_amount": gross_amount,
        "line_items": [
            {key: value for key, value in line.items() if not key.startswith("_")}
            for line in line_items
        ],
        "unresolved_items": [],
        "source_refs": source_refs,
    }
    expected_fields = {
        "invoice_number": invoice_number,
        "supplier_name": supplier_name,
        "currency": currency,
        "net_amount": net_amount,
        "vat_rate_percent": vat_rate_percent,
        "vat_amount": vat_amount,
        "gross_amount": gross_amount,
    }
    return {
        "case_id": case_id,
        "language": language,
        "source_lines": source_lines,
        "model_output": extraction,
        "expected": {
            "case_id": case_id,
            "language": language,
            "expected_status": expected_status,
            "intentional_error": intentional_error,
            "error_kind": error_kind,
            "expected_fields": expected_fields,
        },
    }


def build_cases():
    cases = []
    cases.append(_case(
        "invoice-001", "en", "SYN-DUP-001", "Fictional Vendor One", "2026-10-12", "EUR",
        "1000.00", "21", "210.00", "1210.00",
        [_item("Consulting service", "1000.00", "210.00", "1210.00")],
        "UNRESOLVED", True, "duplicate_number",
    ))
    cases.append(_case(
        "invoice-002", "pl", "SYN-DUP-002", "Fikcyjny Dostawca Dwa", "2026-10-13", "PLN",
        "2500.00", "12", "300.00", "2800.00",
        [_item("Usluga projektowa", "2500.00", "300.00", "2800.00")],
        "UNRESOLVED", True, "duplicate_number",
        displays={"net": "2 500,00", "rate": "12", "vat": "300,00", "gross": "2 800,00"},
    ))
    cases.append(_case(
        "invoice-003", "fr", "SYN-FR-003", "Atelier Fictif Trois", "2026-10-14", "USD",
        "1200.00", "6", "72.00", "1272.00",
        [_item("Maintenance technique", "1200.00", "72.00", "1272.00")],
    ))
    cases.append(_case(
        "invoice-004", "en", "SYN-GB-004", "Imaginary Works Four", "2026-10-15", "GBP",
        "987.65", "0", "0.00", "987.65",
        [_item("Zero-rated service", "987.65", "0.00", "987.65")],
    ))
    cases.append(_case(
        "invoice-005", "en", "SYN-DISC-005", "Fictional Vendor Five", "2026-10-16", "EUR",
        "900.00", "21", "189.00", "1089.00",
        [
            _item("Annual service", "1000.00", "210.00", "1210.00"),
            _item("Volume discount", "-100.00", "-21.00", "-121.00"),
        ],
    ))
    cases.append(_case(
        "invoice-006", "fr", "SYN-MULTI-006", "Maison Imaginaire Six", "2026-10-17", "EUR",
        "300.00", "21", "63.00", "363.00",
        [
            _item("Service alpha", "100.00", "21.00", "121.00"),
            _item("Service beta", "50.00", "10.50", "60.50"),
            _item("Service gamma", "150.00", "31.50", "181.50"),
        ],
    ))
    cases.append(_case(
        "invoice-007", "pl", "SYN-ZERO-007", "Fikcyjna Firma Siedem", "2026-10-18", "GBP",
        "987.65", "0", "0.00", "987.65",
        [_item("Usluga zwolniona testowo", "987.65", "0.00", "987.65")],
    ))
    cases.append(_case(
        "invoice-008", "pl", "SYN-PL-008", "Fikcyjny Dostawca Osiem", "2026-10-19", "PLN",
        "1234.50", "21", "259.25", "1493.75",
        [_item("Usluga analityczna", "1234.50", "259.25", "1493.75",
               display={"net": "1 234,50", "vat": "259,25", "gross": "1 493,75"})],
        displays={"net": "1 234,50", "vat": "259,25", "gross": "1 493,75"},
    ))
    cases.append(_case(
        "invoice-009", "fr", "SYN-FR-009", "Maison Fictive Neuf", "2026-10-20", "EUR",
        "1234.50", "12", "148.14", "1382.64",
        [_item("Conseil administratif", "1234.50", "148.14", "1382.64",
               display={"net": "1.234,50", "vat": "148,14", "gross": "1.382,64"})],
        displays={"net": "1.234,50", "vat": "148,14", "gross": "1.382,64"},
    ))
    cases.append(_case(
        "invoice-010", "en", "SYN-US-010", "Imaginary Supplier Ten", "2026-10-21", "USD",
        "1234.50", "6", "74.07", "1308.57",
        [_item("Hardware support", "1234.50", "74.07", "1308.57",
               display={"net": "1,234.50", "vat": "74.07", "gross": "1,308.57"})],
        displays={"net": "1,234.50", "vat": "74.07", "gross": "1,308.57"},
    ))
    future_date = (date.today() + timedelta(days=365)).isoformat()
    cases.append(_case(
        "invoice-011", "en", "SYN-FUT-011", "Fictional Vendor Eleven", future_date, "EUR",
        "100.00", "21", "21.00", "121.00",
        [_item("Future service date", "100.00", "21.00", "121.00")],
        "DISCREPANCY", True, "future_invoice_date",
    ))
    cases.append(_case(
        "invoice-012", "pl", "SYN-VAT-012", "Fikcyjna Firma Dwanascie", "2026-10-22", "PLN",
        "1000.00", "21", "220.00", "1220.00",
        [_item("Usluga z blednym VAT", "1000.00", "220.00", "1220.00")],
        "DISCREPANCY", True, "wrong_vat_amount",
    ))
    cases.append(_case(
        "invoice-013", "en", "SYN-GROSS-013", "Imaginary Vendor Thirteen", "2026-10-23", "GBP",
        "1000.00", "21", "210.00", "1220.00",
        [_item("Service with wrong total", "1000.00", "210.00", "1220.00")],
        "DISCREPANCY", True, "wrong_gross_amount",
    ))
    cases.append(_case(
        "invoice-014", "fr", None, "Societe Fictive Quatorze", "2026-10-24", "EUR",
        "400.00", "6", "24.00", "424.00",
        [_item("Prestation sans numero", "400.00", "24.00", "424.00")],
        "UNRESOLVED", True, "missing_invoice_number",
    ))
    cases.append(_case(
        "invoice-015", "pl", "SYN-NOSUP-015", None, "2026-10-25", "PLN",
        "600.00", "12", "72.00", "672.00",
        [_item("Usluga bez dostawcy", "600.00", "72.00", "672.00")],
        "UNRESOLVED", True, "missing_supplier",
    ))
    cases.append(_case(
        "invoice-016", "en", "SYN-CUR-016", "Fictional Vendor Sixteen", "2026-10-26", "EUR",
        "500.00", "21", "105.00", "605.00",
        [_item("Cross-currency service", "500.00", "105.00", "605.00", currency="USD")],
        "DISCREPANCY", True, "inconsistent_currency",
    ))
    cases.append(_case(
        "invoice-017", "fr", "SYN-SUM-017", "Maison Fictive Dix-Sept", "2026-10-27", "EUR",
        "1000.00", "21", "210.00", "1210.00",
        [_item("Ligne partielle", "900.00", "189.00", "1089.00")],
        "DISCREPANCY", True, "line_items_do_not_sum",
    ))
    cases.append(_case(
        "invoice-018", "en", "SYN-DUP-001", "Fictional Vendor Eighteen", "2026-10-28", "EUR",
        "750.00", "21", "157.50", "907.50",
        [_item("Duplicate reference entry", "750.00", "157.50", "907.50")],
        "UNRESOLVED", True, "duplicate_number",
    ))
    cases.append(_case(
        "invoice-019", "fr", "SYN-RATES-019", "Maison Fictive Dix-Neuf", "2026-10-29", "EUR",
        "100.00", "21", "21.00", "121.00",
        [_item("Service standard", "100.00", "21.00", "121.00")],
        "UNRESOLVED", True, "multiple_vat_rates",
        extra_lines=["VAT Breakdown: 6% and 21% apply to separate source items."],
    ))
    cases.append(_case(
        "invoice-020", "en", "SYN-CN-020", "Fictional Vendor Twenty", "2026-10-30", "GBP",
        "-200.00", "21", "-42.00", "-242.00",
        [_item("Credit note correction", "-200.00", "-42.00", "-242.00")],
        extra_lines=["Document type: CREDIT NOTE - correction of prior billing."],
    ))
    long_note = (
        "Archive narrative: project segment north was completed under a fictional "
        "service arrangement; the document reference SYN-LONG-021 is associated "
        "with provider Atelier Orbite Twenty One, issued on 2026-11-01, billed in "
        "EUR, with taxable net 280.00, VAT rate 21%, VAT value 58.80, and total "
        "gross 338.80. The supporting item is Extended consulting 280.00 58.80 338.80."
    )
    cases.append(_case(
        "invoice-021", "en", "SYN-LONG-021", "Atelier Orbite Twenty One", "2026-11-01", "EUR",
        "280.00", "21", "58.80", "338.80",
        [_item("Extended consulting", "280.00", "58.80", "338.80")],
        placement="paragraph", extra_lines=[long_note],
    ))
    cases.append(_case(
        "invoice-022", "en", "SYN-NEAR-022", "Imaginary Supplier Twenty Two", "2026-11-02", "USD",
        "125.00", "21", "26.25", "151.25",
        [_item("Small subscription", "125.00", "26.25", "151.25")],
        extra_lines=["Reference note: advance payment received 1,250.00 USD; not the invoice net."],
    ))
    cases.append(_case(
        "invoice-023", "pl", "SYN-NORATE-023", "Fikcyjny Dostawca Dwadziecia Trzy", "2026-11-03", "PLN",
        "350.00", None, "42.00", "392.00",
        [_item("Usluga bez stawki", "350.00", "42.00", "392.00")],
        "UNRESOLVED", True, "missing_vat_rate",
    ))
    cases.append(_case(
        "invoice-024", "pl", "SYN-DUP-002", "Fikcyjna Firma Dwadziecia Cztery", "2026-11-04", "PLN",
        "800.00", "12", "96.00", "896.00",
        [_item("Powtorzony numer testowy", "800.00", "96.00", "896.00")],
        "UNRESOLVED", True, "duplicate_number",
    ))
    return cases


def _pdf_string(value):
    value = str(value)
    try:
        value.encode("ascii")
    except UnicodeEncodeError as exc:
        raise ValueError("synthetic PDF fixture text must use ASCII-only safe content") from exc
    return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def render_text_pdf(lines):
    """Build a minimal one-page, text-layer PDF using only fictional ASCII content."""
    commands = ["BT /F1 9 Tf 36 760 Td"]
    for line in lines:
        commands.append(f"({_pdf_string(line)}) Tj")
        commands.append("0 -12 Td")
    commands.append("ET")
    stream = ("\n".join(commands) + "\n").encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"endstream",
    ]
    content = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(content))
        content.extend(f"{index} 0 obj\n".encode("ascii"))
        content.extend(obj)
        content.extend(b"\nendobj\n")
    xref_offset = len(content)
    content.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for offset in offsets[1:]:
        content.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    content.extend(
        b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n"
        + str(xref_offset).encode("ascii") + b"\n%%EOF\n"
    )
    return bytes(content)


def generate_invoice_fixtures(root: Path):
    root = Path(root)
    pdf_dir = root / "pdf"
    expected_dir = root / "expected"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    expected_dir.mkdir(parents=True, exist_ok=True)
    cases = build_cases()
    for case in cases:
        case_id = case["case_id"]
        pdf_path = pdf_dir / f"{case_id}.pdf"
        expected_path = expected_dir / f"{case_id}.json"
        pdf_path.write_bytes(render_text_pdf(case["source_lines"]))
        fixture = {
            **case["expected"],
            "model_output": case["model_output"],
        }
        expected_path.write_text(
            json.dumps(fixture, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    return cases
