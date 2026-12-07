import pytest

from vyvy_core.auth import Identity
from vyvy_core.cache import TenantCache
from vyvy_core.vision import ImageTask, ModelHost, ModelSpec, ResourceRefused, arithmetic, choose_path, read_document, strict_check

WHO = Identity("anna", "t1", frozenset({"office"}))
GOOD = {"rechnungsnummer": "RE-2026-6305", "datum": "05.07.2026", "brutto": "7.004,74", "netto": "5.886,34", "ust": "1.118,40"}


class Ocr:
    def __init__(self, fields, confidence=0.95):
        self.fields, self.confidence, self.calls = fields, confidence, 0

    def read(self, image):
        self.calls += 1
        return dict(self.fields), self.confidence


class Vision:
    def __init__(self, fields):
        self.fields, self.calls = fields, 0

    def read(self, image, fields):
        self.calls += 1
        return dict(self.fields)


def host(budget=4_000_000_000, ocr=300_000_000, vision=3_800_000_000, base=0, log=None):
    log = log if log is not None else []
    return ModelHost(budget, [ModelSpec("ocr", ocr, lambda: log.append("+ocr"), lambda: log.append("-ocr")), ModelSpec("vision", vision, lambda: log.append("+vision"), lambda: log.append("-vision"))], base)


def test_task_decides_the_path():
    assert choose_path("invoice") == "ocr" and choose_path("handwriting") == "vision" and choose_path("chart") == "vision"


def test_clean_invoice_stays_on_the_fast_path_and_never_loads_the_vision_model():
    h, o, v = host(), Ocr(GOOD), Vision(GOOD)
    r = read_document(ImageTask("invoice", b"img"), WHO, ocr=o, vision=v, host=h)
    assert r.status == "verified" and r.path == "ocr" and v.calls == 0 and "vision" not in h.loaded


def test_missing_field_or_low_confidence_escalates_to_the_deep_path_and_swaps_models_under_the_budget():
    log = []
    h = host(log=log)
    r = read_document(ImageTask("invoice", b"img"), WHO, ocr=Ocr({**GOOD, "brutto": None}), vision=Vision(GOOD), host=h)
    assert r.status == "verified" and r.path == "both" and h.used() <= h.budget
    r2 = read_document(ImageTask("invoice", b"img2"), WHO, ocr=Ocr(GOOD, confidence=0.5), vision=Vision(GOOD), host=h)
    assert r2.path == "both" and ("-ocr" in log or "-vision" in log)  # 0.3 + 3.8 GB do not fit the 4 GB budget together: one is unloaded for the other


def test_disagreement_on_a_critical_field_is_a_conflict_with_both_readings_not_a_silent_pick():
    r = read_document(ImageTask("invoice", b"x"), WHO, ocr=Ocr({**GOOD, "brutto": "7.004,71"}, 0.5), vision=Vision(GOOD), host=host())
    assert r.status == "conflict" and r.readings["ocr"]["brutto"] == "7.004,71" and r.readings["vision"]["brutto"] == "7.004,74" and r.fields == {}


def test_strict_amount_check_is_not_hidden_by_loose_reading():
    assert strict_check({"brutto": "7004,74"}) and not strict_check({"brutto": "7.004,74"}) and strict_check({"brutto": "7.004,7"}) and strict_check({"datum": "5.7.2026"})
    r = read_document(ImageTask("invoice", b"y"), WHO, ocr=Ocr({**GOOD, "brutto": "7004,74"}), vision=Vision({**GOOD, "brutto": "7004,74"}), host=host())
    assert r.status == "needs_confirmation" and any("brutto" in n for n in r.notes)


def test_arithmetic_mismatch_is_not_verified():
    assert arithmetic(GOOD) is True and arithmetic({**GOOD, "brutto": "7.004,71"}) is False and arithmetic({"brutto": "1,00"}) is None
    r = read_document(ImageTask("invoice", b"z"), WHO, ocr=Ocr({**GOOD, "brutto": "7.004,71"}), vision=Vision({**GOOD, "brutto": "7.004,71"}), host=host())
    assert r.status == "needs_confirmation" and any("net + VAT" in n for n in r.notes)


def test_deep_task_goes_straight_to_the_vision_model():
    o, v = Ocr(GOOD), Vision({"description": "Balkendiagramm"})
    r = read_document(ImageTask("chart", b"c", required=()), WHO, ocr=o, vision=v, host=host())
    assert r.path == "vision" and o.calls == 0 and r.status == "needs_confirmation"


def test_budget_is_enforced_with_numbers_and_in_use_models_are_not_evicted():
    with pytest.raises(ResourceRefused, match="free for it"):
        with host(budget=3_000_000_000).acquire("vision"):
            pass
    h = host(budget=4_000_000_000, ocr=1_000_000_000, vision=3_500_000_000)
    with h.acquire("ocr"):
        with pytest.raises(ResourceRefused, match="does not fit"):
            with h.acquire("vision"):
                pass
    with h.acquire("vision"):
        pass
    assert h.loaded == ["vision"] and ("unload", "ocr") in h.events


def test_refused_when_nothing_fits_and_ocr_result_is_kept_as_unconfirmed_when_vision_cannot_load():
    r = read_document(ImageTask("invoice", b"w"), WHO, ocr=Ocr({**GOOD, "brutto": None}), vision=Vision(GOOD), host=host(vision=9_000_000_000))
    assert r.status == "needs_confirmation" and r.path == "ocr"


def test_verified_extraction_is_reused_from_the_tenant_cache_and_dies_with_the_right():
    epochs = {"t1": 1}
    cache = TenantCache(lambda t: epochs[t], lambda who, obj: True)
    o, v, h = Ocr(GOOD), Vision(GOOD), host()
    t = ImageTask("invoice", b"same-image")
    assert read_document(t, WHO, ocr=o, vision=v, host=h, cache=cache).path == "ocr"
    again = read_document(t, WHO, ocr=o, vision=v, host=h, cache=cache)
    assert again.path == "cache" and o.calls == 1
    epochs["t1"] += 1  # a right was revoked
    assert read_document(t, WHO, ocr=o, vision=v, host=h, cache=cache).path == "ocr" and o.calls == 2
    other = Identity("bob", "t2", frozenset({"office"}))
    epochs["t2"] = 1
    assert read_document(t, other, ocr=o, vision=v, host=h, cache=cache).path == "ocr" and o.calls == 3  # another tenant never hits it


def test_unverified_reading_is_not_cached():
    cache = TenantCache(lambda t: 1, lambda who, obj: True)
    read_document(ImageTask("invoice", b"q"), WHO, ocr=Ocr({**GOOD, "brutto": "7.004,71"}), vision=Vision({**GOOD, "brutto": "7.004,71"}), host=host(), cache=cache)
    assert len(cache) == 0
