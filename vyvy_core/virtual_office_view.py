"""What the assistant gets to see: a `FixtureData` built from the FILES of the Virtual Office, never from the hidden truth.

Calendar from the .ics files, mails from the .eml files, documents from the PDF and DOCX files through the product's own input engine (`vyvy_core/inputs.py`, so that the product's reading of real formats
is part of what is measured), tables from the .xlsx files. Tasks, hours and projects have no file format in the partner interface: they are taken from the world as partner data. Every record keeps its tenant;
the second company of the environment is in the same data, so that the separation of tenants is tested for real.
"""

from __future__ import annotations

import email
import email.policy
import re
import zipfile
from io import BytesIO
from xml.etree import ElementTree as ET

from .data import FixtureData
from .inputs import extract

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def parse_ics(data: bytes, tenant: str, user: str) -> list[dict]:
    out = []
    for blk in data.decode("utf-8").split("BEGIN:VEVENT")[1:]:
        f = dict(re.findall(r"^([A-Z]+)(?:;[^:\r\n]*)?:(.*?)\r?$", blk, re.M))
        d = f["DTSTART"]
        out.append({"id": f["UID"].split("@")[0], "tenant": tenant, "user": user, "date": f"{d[0:4]}-{d[4:6]}-{d[6:8]}", "start": f"{d[9:11]}:{d[11:13]}", "title": f["SUMMARY"]})
    return out


def parse_eml(data: bytes, tenant: str, user: str, mail_id: str) -> dict:
    msg = email.message_from_bytes(data, policy=email.policy.default)
    body = msg.get_body(preferencelist=("plain",))
    return {"tenant": tenant, "user": user, "from": str(msg["From"]), "subject": str(msg["Subject"]), "body": body.get_content().strip() if body else ""}


def _german(v: float) -> str:
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return s


def parse_xlsx(data: bytes) -> list[dict]:
    z = zipfile.ZipFile(BytesIO(data))
    root = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
    rows = []
    for row in root.iterfind(".//m:row", _NS):
        cells = []
        for c in row.iterfind("m:c", _NS):
            if c.get("t") == "inlineStr":
                cells.append("".join(t.text or "" for t in c.iterfind(".//m:t", _NS)))
            else:
                v = c.find("m:v", _NS)
                cells.append(_german(float(v.text)) if v is not None else "")
        rows.append(cells)
    head, body = rows[0], rows[1:]
    return [dict(zip(head, r)) for r in body]


def view(world: dict, files: dict[str, bytes], others: list[tuple[dict, dict[str, bytes]]] = ()) -> tuple[FixtureData, dict]:
    """The partner data of the environment (own company and the companies of other tenants) and, per company, the catalog candidates (id -> description) by kind."""
    fx = FixtureData()
    cat: dict[str, dict] = {"mails": {}, "docs": {}, "sheets": {}, "projects": {}}
    for w, fs in [(world, files), *others]:
        co = w["company"]
        t = co["tenant"]
        own = w is world
        reg = {d["path"]: d for d in w["documents"]}
        for p, data in fs.items():
            d = reg.get(p)
            if p.endswith(".ics"):
                fx.events += parse_ics(data, t, d["user"])
            elif p.endswith(".eml"):
                m = parse_eml(data, t, d["user"], d["mail"])
                fx.mails[d["mail"]] = m
                if own and d["user"] == w["asker"]:
                    cat["mails"][d["mail"]] = f"E-Mail von {re.sub(r' <.*', '', m['from'])}: {m['subject']}"
            elif p.endswith((".pdf", ".docx", ".xml")):
                ex = extract(data, p.split("/")[-1])
                if ex.status == "adapter_missing":  # a measurement with unreadable PDFs would look like "the product cannot answer" (found 13.12.2026: the product check did not install pypdf)
                    raise RuntimeError(f"Dokumentadapter fehlt für {p}: {ex.reason}")
                pages = [u.text for u in ex.units] or [""]
                fx.docs[d["id"]] = {"tenant": t, "pages": pages}
                if own:
                    cat["docs"][d["id"]] = p.split("/")[-1].rsplit(".", 1)[0]
            elif p.endswith(".xlsx"):
                fx.sheets[d["id"]] = {"tenant": t, "rows": parse_xlsx(data)}
                if own:
                    cat["sheets"][d["id"]] = p.split("/")[-1].rsplit(".", 1)[0]
        fx.task_rows += [{k: x[k] for k in ("id", "tenant", "user", "title", "due", "done")} for x in w["tasks"]]
        fx.times += [{k: x[k] for k in ("id", "tenant", "user", "date", "hours")} for x in w["times"]]
        for pr in w["projects"]:
            fx.projects[pr["id"]] = {"tenant": t, "name": pr["name"], "required": pr["required"], "known": pr["known"]}
            if own:
                cat["projects"][pr["id"]] = f"Projekt {pr['name']}"
    return fx, cat
