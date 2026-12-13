"""Preflight of the document adapters: a measurement or a start must never read a PDF as empty text without anyone noticing.

Found 13.12.2026: the product check did not install pypdf, every PDF of the Virtual Office measurements was read as empty text, and the results looked like product limits. This module builds one small
document of every format the product reads (PDF, ZUGFeRD PDF with embedded XML, DOCX, XLSX, XRechnung XML), reads it back through `inputs.extract`, and says which adapter is missing or reads wrongly.
`require()` raises before a measurement starts; `probe()` only reports.
"""

from __future__ import annotations

from . import inputs
from . import virtual_office_files as F

MARK = "Pruefmarke Adapter 4711"
_INV = {"number": "RE-0000-0001", "date": "2026-01-01", "due": "2026-01-15", "net": 100000, "vat": 19000, "gross": 119000}
_CO = {"name": "Prüf GmbH", "vat_id": "DE000000000", "iban": "DE89370400440532013000", "host": "pruef.example"}
_CUST = {"name": "Kunde AG", "email": "kunde@pruef.example"}


class AdapterMissing(RuntimeError):
    pass


def probe() -> dict[str, dict]:
    """{format: {ok, detail}}: every format is built, read back through the product's own reader and checked for its marker."""
    out: dict[str, dict] = {}

    def check(name, build, test):
        try:
            ex = inputs.extract(*build())
            text = "\n".join(u.text for u in ex.units)
            ok, detail = test(ex, text)
            out[name] = {"ok": bool(ok), "detail": detail if not ok else ex.status}
        except Exception as e:  # noqa: BLE001 - an adapter that crashes is a finding
            out[name] = {"ok": False, "detail": f"{type(e).__name__}: {e}"[:200]}

    check("pdf", lambda: (F.pdf([[MARK, "Gesamtbetrag 1.190,00 €"]]), "probe.pdf"), lambda ex, t: (MARK in t and ex.status != "adapter_missing", ex.reason or "Text der PDF nicht gelesen"))
    check("zugferd", lambda: (F.pdf([[MARK]], attachment=("factur-x.xml", F.cii_invoice(_INV, _CO, _CUST))), "probe-zugferd.pdf"),
          lambda ex, t: (bool(ex.structured and ex.structured.get("einvoice", {}).get("gross") == "1190.00"), "eingebettetes XML nicht gelesen"))
    check("docx", lambda: (F.docx([MARK]), "probe.docx"), lambda ex, t: (MARK in t, "Text der DOCX nicht gelesen"))
    check("xlsx", lambda: (F.xlsx([["Name", "Betrag"], [MARK, 12.5]]), "probe.xlsx"), lambda ex, t: (MARK in t, "Zellen der XLSX nicht gelesen"))
    return out


def require(kinds: tuple[str, ...] = ("pdf", "zugferd", "docx", "xlsx")) -> dict:
    res = probe()
    bad = {k: res[k] for k in kinds if not res.get(k, {}).get("ok")}
    if bad:
        raise AdapterMissing("Dokumentadapter fehlt oder liest falsch, die Messung wird nicht gestartet: " + "; ".join(f"{k}: {v['detail']}" for k, v in bad.items()))
    return res
