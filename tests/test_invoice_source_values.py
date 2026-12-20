from app.invoice_contract import detect_multiple_vat_rates, source_value_supported


def test_source_value_match_accepts_common_decimal_separators():
    assert source_value_supported("1234.50", "Net amount: 1 234,50 EUR")
    assert source_value_supported("1234.50", "Net amount: 1.234,50 EUR")
    assert source_value_supported("1234.50", "Net amount: 1,234.50 USD")
    assert source_value_supported("2500.00", "Wartosc netto: 2 500,00 PLN")


def test_source_value_match_does_not_accept_a_nearby_different_amount():
    assert not source_value_supported("1234.50", "Net amount: 1 234,51 EUR")


def test_multiple_vat_rates_are_detected_but_single_rate_is_supported():
    assert detect_multiple_vat_rates(["VAT Breakdown: 6% and 21% apply."])
    assert detect_multiple_vat_rates(["TVA taux reduit 6%; TVA taux normal 21%."])
    assert not detect_multiple_vat_rates(["VAT Rate: 21%"])
    assert not detect_multiple_vat_rates(["Total 21.00 EUR; no VAT breakdown present."])
