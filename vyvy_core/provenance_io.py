"""Carrying the AI mark into files and mails, reading it back, and noticing when it was lost or the content changed (Art. 50 Abs. 2 AI Act: machine-readable marking; see docs/ai-act-product-contract.md).

The mark itself is made by `ai_act.provenance` / `ai_act.document_properties` / `ai_act.mail_headers`. This module puts it where a file format can hold it and checks it after export, re-saving,
conversion and human editing:
  * Office packages (docx, xlsx, pptx): custom document properties part `docProps/custom.xml`, registered in `[Content_Types].xml` and `_rels/.rels` (survives a re-save by any tool that keeps custom properties);
  * e-mail (eml): headers `X-Vyvy-AI-*`;
  * PDF: the document information dictionary (needs `pypdf`; without it the function says so, nothing is silently skipped);
  * HTML: `<meta name="vyvy-ai-...">`;
  * plain text and markdown cannot carry a mark inside: a sidecar file `<name>.vyvy-ai.json` carries it, and the limit is stated by `can_embed`.
`check_export` is the test of a delivered file: mark present, same origin, and the text matches the marked text or the mark says `human_edited` (or says nothing was changed). A format conversion
that drops the mark (docx to txt, copy to a clipboard, a converter that ignores custom properties) is reported as `lost`, never passed. Limits: a mark is metadata; anyone can remove it, and
this module cannot make a removed mark reappear. Whether metadata is an effective technique in the sense of the Code of Practice on marking (final text of 10.06.2026) is NOT decided here: the code
of practice was not read; the form is exchangeable.
"""

from __future__ import annotations

import email
import email.policy
import hashlib
import io
import json
import re
import zipfile
from xml.etree import ElementTree as ET

from . import ai_act, inputs

CUSTOM_NS = "http://schemas.openxmlformats.org/officeDocument/2006/custom-properties"
VT_NS = "http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
CUSTOM_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/custom-properties"
CUSTOM_CT = "application/vnd.openxmlformats-officedocument.custom-properties+xml"
OPC = {"docx", "xlsx", "pptx", "docm", "xlsm", "pptm"}
TEXT_ONLY = {"txt", "md", "csv", "json"}


def text_hash(text: str) -> str:
    """Hash of the text with whitespace collapsed: a re-save may reflow lines, it must not change words."""
    return hashlib.sha256(" ".join(text.split()).encode()).hexdigest()


def _props(prov: dict, text: str) -> dict[str, str]:
    props = ai_act.document_properties(prov)
    if props:
        props["Vyvy-AI-Text-SHA256"] = text_hash(text)
    return props


def can_embed(kind: str) -> bool:
    return kind in OPC or kind in {"eml", "pdf", "html"}


# ---- Office packages --------------------------------------------------------------------------------------------------------------------------------------------------------
def _rewrite(data: bytes, changes: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename not in changes:
                zout.writestr(item, zin.read(item.filename))
        for name, content in changes.items():
            zout.writestr(name, content)
    return out.getvalue()


def embed_opc(data: bytes, prov: dict, text: str) -> bytes:
    props = _props(prov, text)
    if not props:
        return data
    root = ET.Element(f"{{{CUSTOM_NS}}}Properties")
    for pid, (k, v) in enumerate(sorted(props.items()), 2):
        p = ET.SubElement(root, f"{{{CUSTOM_NS}}}property", {"fmtid": "{D5CDD505-2E9C-101B-9397-08002B2CF9AE}", "pid": str(pid), "name": k})
        ET.SubElement(p, f"{{{VT_NS}}}lpwstr").text = v
    ET.register_namespace("", CUSTOM_NS)
    ET.register_namespace("vt", VT_NS)
    custom = ET.tostring(root, xml_declaration=True, encoding="UTF-8")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        ct = ET.fromstring(z.read("[Content_Types].xml")) if "[Content_Types].xml" in names else ET.Element(f"{{{CT_NS}}}Types")
        rels = ET.fromstring(z.read("_rels/.rels")) if "_rels/.rels" in names else ET.Element(f"{{{REL_NS}}}Relationships")
    ET.register_namespace("", CT_NS)
    if not any(e.get("PartName") == "/docProps/custom.xml" for e in ct):
        ET.SubElement(ct, f"{{{CT_NS}}}Override", {"PartName": "/docProps/custom.xml", "ContentType": CUSTOM_CT})
    ET.register_namespace("", REL_NS)
    if not any(r.get("Type") == CUSTOM_REL for r in rels):
        ET.SubElement(rels, f"{{{REL_NS}}}Relationship", {"Id": "rIdVyvyAI", "Type": CUSTOM_REL, "Target": "docProps/custom.xml"})
    return _rewrite(data, {"docProps/custom.xml": custom, "[Content_Types].xml": ET.tostring(ct, xml_declaration=True, encoding="UTF-8"), "_rels/.rels": ET.tostring(rels, xml_declaration=True, encoding="UTF-8")})


def read_opc(data: bytes) -> dict[str, str]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if "docProps/custom.xml" not in z.namelist():
                return {}
            root = ET.fromstring(z.read("docProps/custom.xml"))
    except (zipfile.BadZipFile, ET.ParseError):
        return {}
    return {p.get("name", ""): "".join(c.text or "" for c in p) for p in root if p.tag.endswith("}property") and (p.get("name") or "").startswith("Vyvy-AI-")}


# ---- mail ------------------------------------------------------------------------------------------------------------------------------------------------------------------
def embed_eml(data: bytes, prov: dict, text: str) -> bytes:
    msg = email.message_from_bytes(data, policy=email.policy.default)
    headers = ai_act.mail_headers(prov)
    if not headers:
        return data
    for k in [h for h in msg.keys() if h.lower().startswith("x-vyvy-ai-")]:
        del msg[k]
    for k, v in headers.items():
        msg[k] = v
    msg["X-Vyvy-AI-Text-SHA256"] = text_hash(text)
    return msg.as_bytes()


def read_eml(data: bytes) -> dict[str, str]:
    msg = email.message_from_bytes(data, policy=email.policy.default)
    return {k: str(v) for k, v in msg.items() if k.lower().startswith("x-vyvy-ai-")}


# ---- html, pdf, sidecar ---------------------------------------------------------------------------------------------------------------------------------------------------
def embed_html(data: bytes, prov: dict, text: str) -> bytes:
    props = _props(prov, text)
    metas = "".join(f'<meta name="{k.lower()}" content="{v}">' for k, v in props.items())
    s = data.decode("utf-8", "replace")
    s = re.sub(r"<meta name=\"vyvy-ai-[^>]*>", "", s)
    return (re.sub(r"(<head[^>]*>)", r"\1" + metas, s, count=1, flags=re.I) if re.search(r"<head", s, re.I) else f"<head>{metas}</head>" + s).encode("utf-8")


def read_html(data: bytes) -> dict[str, str]:
    return {m.group(1): m.group(2) for m in re.finditer(r'<meta name="(vyvy-ai-[^"]+)" content="([^"]*)"', data.decode("utf-8", "replace"))}


def embed_pdf(data: bytes, prov: dict, text: str) -> bytes:
    from pypdf import PdfReader, PdfWriter  # not part of the runtime requirements: the PDF adapter brings it

    props = _props(prov, text)
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
    w.add_metadata({"/" + k.replace("-", ""): v for k, v in props.items()})
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def read_pdf(data: bytes) -> dict[str, str]:
    from pypdf import PdfReader

    meta = PdfReader(io.BytesIO(data)).metadata or {}
    return {"Vyvy-AI-" + k[len("/VyvyAI"):]: str(v) for k, v in meta.items() if k.startswith("/VyvyAI")}


def sidecar(prov: dict, text: str) -> tuple[str, bytes]:
    return ".vyvy-ai.json", json.dumps(_props(prov, text), ensure_ascii=False, indent=1).encode("utf-8")


# ---- generic --------------------------------------------------------------------------------------------------------------------------------------------------------------
def embed(data: bytes, name: str, prov: dict, text: str) -> bytes:
    kind, _ = inputs.detect(data, name)
    if kind in OPC:
        return embed_opc(data, prov, text)
    return {"eml": embed_eml, "html": embed_html, "pdf": embed_pdf}[kind](data, prov, text) if kind in {"eml", "html", "pdf"} else data


def read_mark(data: bytes, name: str = "") -> dict[str, str]:
    kind, _ = inputs.detect(data, name)
    if kind in OPC:
        return read_opc(data)
    return {"eml": read_eml, "html": read_html, "pdf": read_pdf}.get(kind, lambda _d: {})(data)


def _current_text_hash(kind: str, data: bytes, name: str) -> str | None:
    if kind == "eml":  # the body of the message, not the header block that the input engine shows as its first unit
        body = email.message_from_bytes(data, policy=email.policy.default).get_body(preferencelist=("plain", "html"))
        return text_hash(body.get_content()) if body is not None else None
    ex = inputs.extract(data, name)
    return text_hash(ex.text()) if ex.status in ("ok", "partial") and ex.units else None


def check_export(data: bytes, name: str, prov: dict) -> dict:
    """Test of a delivered file against the mark that belongs to its content. `lost`: no mark at all; `wrong_origin`: the file says something else; `unmarked_change`: the text changed while the mark
    still says `ai_generated` (the person edited and saved without the partner application updating the mark: it must become `human_edited`)."""
    if prov["origin"] == "deterministic":
        return {"ok": True, "state": "no_mark_needed"}
    mark = read_mark(data, name)
    if not mark:
        return {"ok": False, "state": "lost", "problem": "Kennzeichnung fehlt in der Datei"}
    origin = mark.get("Vyvy-AI-Origin") or mark.get("X-Vyvy-AI-Origin") or mark.get("vyvy-ai-origin")
    if origin != prov["origin"]:
        return {"ok": False, "state": "wrong_origin", "problem": f"Datei sagt {origin}, erwartet {prov['origin']}"}
    kind, _ = inputs.detect(data, name)
    now = _current_text_hash(kind, data, name)
    marked = mark.get("Vyvy-AI-Text-SHA256") or mark.get("X-Vyvy-AI-Text-SHA256") or mark.get("vyvy-ai-text-sha256")
    if origin == "ai_generated" and now and marked and now != marked:
        return {"ok": False, "state": "unmarked_change", "problem": "Text verändert, Kennzeichnung sagt weiter ai_generated: sie muss human_edited werden"}
    return {"ok": True, "state": "intact", "kind": kind}
