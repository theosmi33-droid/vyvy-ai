"""DACH-Kennungen deterministisch prüfen: öffentliche Beispielnummern, selbst erzeugte synthetische Nummern, Einzelziffernfehler, und die Anbindung an die E-Rechnung (formale Prüfung, nie Korrektur)."""

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core import dach_ids as D  # noqa: E402
from vyvy_core import einvoice  # noqa: E402


def test_public_example_numbers_are_valid_and_a_changed_last_digit_is_not():
    assert D.iban_valid("DE89 3704 0044 0532 0130 00") and D.iban_valid("AT611904300234573201") and D.iban_valid("CH9300762011623852957")
    assert not D.iban_valid("DE89370400440532013001") and not D.iban_valid("DE8937040044053201300") and not D.iban_valid("")
    assert D.de_ustidnr_valid("DE136695976") and not D.de_ustidnr_valid("DE136695977") and not D.de_ustidnr_valid("DE036695976")
    assert D.at_uid_valid("ATU13585627") and not D.at_uid_valid("ATU13585628") and not D.at_uid_valid("AT13585627")
    assert D.ch_uid_valid("CHE-116.281.710 MWST") and D.ch_uid_valid("CHE-116.281.710") and not D.ch_uid_valid("CHE-116.281.711")
    assert D.qr_reference_valid("21 00000 00003 13947 14300 09017") and not D.qr_reference_valid("210000000003139471430009018")
    assert D.is_qr_iban("CH4431999123000889012") and not D.is_qr_iban("CH9300762011623852957") and not D.is_qr_iban("DE89370400440532013000")


def _make_de(r):
    body = [r.randint(1, 9)] + [r.randint(0, 9) for _ in range(7)]
    product = 10
    for x in body:
        t = (x + product) % 10 or 10
        product = (2 * t) % 11
    c = 11 - product
    return "DE" + "".join(map(str, body)) + str(0 if c == 10 else c)


def _make_at(r):
    d = [r.randint(0, 9) for _ in range(7)]
    q = lambda x: 2 * x if 2 * x < 10 else 2 * x - 9  # noqa: E731
    total = d[0] + q(d[1]) + d[2] + q(d[3]) + d[4] + q(d[5]) + d[6]
    return "ATU" + "".join(map(str, d)) + str((10 - (total + 4) % 10) % 10)


def _make_ch(r):
    while True:
        d = [r.randint(0, 9) for _ in range(8)]
        total = sum(w * x for w, x in zip((5, 4, 3, 2, 7, 6, 5, 4), d))
        c = 11 - total % 11
        if c != 10:
            last = "".join(map(str, d[6:])) + str(0 if c == 11 else c)
            return "CHE-%s.%s.%s" % ("".join(map(str, d[:3])), "".join(map(str, d[3:6])), last)


def test_synthetic_numbers_made_by_the_procedure_are_valid_and_every_single_digit_error_is_caught():
    r = random.Random(7)
    for make, ok in ((_make_de, D.de_ustidnr_valid), (_make_at, D.at_uid_valid), (_make_ch, D.ch_uid_valid)):
        for _ in range(40):
            n = make(r)
            assert ok(n), n
            digits = [i for i, ch in enumerate(n) if ch.isdigit()]
            i = r.choice(digits)
            wrong = n[:i] + str((int(n[i]) + r.randint(1, 9)) % 10) + n[i + 1:]
            assert not ok(wrong), (n, wrong)
    for _ in range(40):
        body = "".join(str(r.randint(0, 9)) for _ in range(26))
        ref = body + str(D.qr_reference_check_digit(body))
        assert D.qr_reference_valid(ref) and not D.qr_reference_valid(body + str((int(ref[-1]) + 1) % 10))


def test_the_national_procedures_stay_apart_and_other_countries_are_not_judged():
    assert D.vat_id_country("ATU13585627") == "AT" and D.vat_id_country("CHE-116.281.710 MWST") == "CH" and D.vat_id_country("DE136695976") == "DE" and D.vat_id_country("FR12345678901") is None
    assert D.vat_id_valid("FR12345678901") is None and D.vat_id_valid("DE136695977") is False and D.vat_id_valid("ATU13585627") is True
    assert not D.at_uid_valid("DE136695976") and not D.de_ustidnr_valid("ATU13585627")


CII = """<?xml version="1.0"?><rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100" xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100">
<rsm:ExchangedDocument><ram:ID>R-1</ram:ID><ram:IssueDateTime><ram:DateTimeString format="102">20261209</ram:DateTimeString></ram:IssueDateTime></rsm:ExchangedDocument>
<rsm:SupplyChainTradeTransaction><ram:ApplicableHeaderTradeAgreement><ram:SellerTradeParty><ram:Name>Muster GmbH</ram:Name>
<ram:SpecifiedTaxRegistration><ram:ID schemeID="FC">12/345/67890</ram:ID></ram:SpecifiedTaxRegistration><ram:SpecifiedTaxRegistration><ram:ID schemeID="VA">{vat}</ram:ID></ram:SpecifiedTaxRegistration></ram:SellerTradeParty>
<ram:BuyerTradeParty><ram:Name>Kunde AG</ram:Name></ram:BuyerTradeParty></ram:ApplicableHeaderTradeAgreement>
<ram:ApplicableHeaderTradeSettlement><ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode><ram:SpecifiedTradeSettlementPaymentMeans><ram:PayeePartyCreditorFinancialAccount><ram:IBANID>{iban}</ram:IBANID></ram:PayeePartyCreditorFinancialAccount></ram:SpecifiedTradeSettlementPaymentMeans>
<ram:SpecifiedTradeSettlementHeaderMonetarySummation><ram:TaxBasisTotalAmount>100.00</ram:TaxBasisTotalAmount><ram:TaxTotalAmount>19.00</ram:TaxTotalAmount><ram:GrandTotalAmount>119.00</ram:GrandTotalAmount><ram:DuePayableAmount>119.00</ram:DuePayableAmount></ram:SpecifiedTradeSettlementHeaderMonetarySummation>
</ram:ApplicableHeaderTradeSettlement></rsm:SupplyChainTradeTransaction></rsm:CrossIndustryInvoice>"""


def test_an_e_invoice_with_valid_identifiers_has_no_identifier_problem_and_a_wrong_check_digit_is_named_not_corrected():
    good = einvoice.parse(CII.format(vat="DE136695976", iban="DE89370400440532013000").encode())
    assert good.seller_vat_id == "DE136695976" and good.payee_iban == "DE89370400440532013000" and good.problems == []  # the tax number (scheme FC) is not taken for the VAT number
    bad = einvoice.parse(CII.format(vat="DE136695977", iban="DE89370400440532013001").encode())
    assert any("Umsatzsteuer-Identifikationsnummer" in p for p in bad.problems) and any("IBAN" in p for p in bad.problems)
    assert bad.seller_vat_id == "DE136695977"  # kept as written
    other = einvoice.parse(CII.format(vat="FR12345678901", iban="FR7630006000011234567890189").encode())
    assert not any("Umsatzsteuer" in p for p in other.problems)  # another country: not judged
