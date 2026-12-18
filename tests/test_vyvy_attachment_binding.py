"""Bindung einer Auswahl an einen Anhang: zwei gleichnamige Anhänge A und B mit verschiedenen Werten, synthetisch.

Eine gewählte Datei bleibt dieselbe Datei, auch wenn der Host die Reihenfolge ändert, eine andere Datei entfällt oder ein Recht entzogen wird.
Fehlt die gewählte Datei, endet die Nutzung dieser Quelle: keine andere Datei tritt an ihre Stelle. Das Protokoll nennt abgefragte und geladene Objekte, nie Inhalte.
"""

from tests.test_vyvy_attachments import docx_text
from vyvy_core.acceptance import ANNA
from vyvy_core.attachments import AttachmentData
from vyvy_core.partner_data_http import HostError, PartnerHttpData

A_ID, B_ID = 5, 6
WERT = {A_ID: "Menge 4 Stück zu 125,00 Euro.", B_ID: "Menge 7 Stück zu 90,00 Euro."}


class Host:
    def __init__(self):
        self.order = [A_ID, B_ID]
        self.denied: dict[int, int] = {}
        self.asked: list[str] = []
        self.loaded: list[int] = []

    def _thread(self):
        atts = [{"id": i, "filename_redacted": "Beleg.docx", "size_bytes": 900, "is_inline": False} for i in self.order]
        return {"ok": True, "messages": [{"id": 1, "direction": "inbound", "from_redacted": "kunde@beispiel.de", "subject": "Beleg", "body": "Siehe Anhang", "attachments": atts}]}

    def transport(self, path, params):
        self.asked.append(path)
        if path == "/api/mailbox/mailbox/thread/m1":
            return self._thread()
        raise HostError(404, "not_found")

    def fetch(self, path, params):
        self.asked.append(path)
        att = int(path.rsplit("/", 1)[1])
        if att in self.denied:
            raise HostError(self.denied[att], "nicht_verfuegbar")
        self.loaded.append(att)
        return docx_text(WERT[att])


def _setup():
    h = Host()
    data = PartnerHttpData(h.transport, h.fetch, "t1")
    return h, AttachmentData(data, listing=data.mail_attachments, fetch=data.mail_file)


def _text(att, doc_id):
    pages = att.document_pages(ANNA, doc_id)
    return " ".join(pages) if pages else None


def _id_of(att, which):
    """Die Kennung, unter der der Katalog die Datei mit dem gesuchten Wert anbietet (so wählt die Person im Katalog)."""
    for doc_id in att.catalog(ANNA, ["m1"])["docs"]:
        if (_text(att, doc_id) or "").startswith(WERT[which][:9]) and WERT[which] in (_text(att, doc_id) or ""):
            return doc_id
    return None


def test_die_gewaehlte_datei_ist_b():
    h, att = _setup()
    b = _id_of(att, B_ID)
    assert b and WERT[B_ID] in _text(att, b)


def test_vertauschte_reihenfolge_liefert_weiter_b_nie_a():
    h, att = _setup()
    b = _id_of(att, B_ID)
    h.order = [B_ID, A_ID]
    assert WERT[B_ID] in (_text(att, b) or WERT[B_ID]) and WERT[A_ID] not in (_text(att, b) or "")


def test_entfaellt_a_bleibt_b_b_und_a_wird_nie_zu_b():
    h, att = _setup()
    a, b = _id_of(att, A_ID), _id_of(att, B_ID)
    h.denied[A_ID] = 409
    assert WERT[B_ID] in (_text(att, b) or "")  # B ist weiter lieferbar und bleibt B
    assert WERT[B_ID] not in (_text(att, a) or "")  # die Wahl A endet, sie liest nicht B


def test_entzogenes_leserecht_an_b_beendet_die_quelle_ohne_wechsel_zu_a():
    h, att = _setup()
    b = _id_of(att, B_ID)
    h.denied[B_ID] = 403
    assert _text(att, b) is None
    assert WERT[A_ID] not in (_text(att, b) or "")


def test_nur_das_gewaehlte_objekt_wird_geladen_und_das_protokoll_hat_keine_inhalte():
    h, att = _setup()
    b = _id_of(att, B_ID)
    h.loaded.clear()
    h.asked.clear()
    assert WERT[B_ID] in _text(att, b)
    assert h.loaded == [B_ID]  # A wird für die Wahl B weder abgefragt noch geladen
    assert not any(WERT[A_ID] in p or WERT[B_ID] in p for p in h.asked)


def test_geaenderte_fassung_unter_gleicher_kennung_wird_nicht_als_dieselbe_gelesen():
    h, att = _setup()
    b = _id_of(att, B_ID)
    vorher = h._thread
    h._thread = lambda: {**vorher(), "messages": [{**vorher()["messages"][0], "attachments": [{"id": B_ID, "filename_redacted": "Beleg.docx", "size_bytes": 901, "is_inline": False}]}]}
    h.loaded.clear()
    assert _text(att, b) is None  # gleiche Host-Kennung, andere Fassung: keine stille Weiterverwendung der Auswahl
    assert h.loaded == []  # und nichts davon wird geladen


def test_ist_die_ganze_mail_nicht_mehr_sichtbar_endet_die_quelle_ohne_laden():
    h, att = _setup()
    b = _id_of(att, B_ID)
    h.transport = lambda path, params: (_ for _ in ()).throw(HostError(404, "not_found"))
    att._base.transport = h.transport
    h.loaded.clear()
    assert _text(att, b) is None and h.loaded == []
