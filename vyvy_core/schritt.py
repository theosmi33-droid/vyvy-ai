"""Der schriftliche Schritt des Modells (JSON im Schema von kern.SCHEMA_KOPF oder aus dem nativen Funktionsaufruf) als pydantic-Modell: eine Stelle liest und bereinigt ihn, der Schleifenkopf
von kern.loese bekommt nur Werte. Das Modell ist nachsichtig wie vorher (Zahlen werden zu Text, fehlende Listen sind leer, ein kaputter weiterer Aufruf fällt weg, höchstens zwei), aber ein
Schritt ohne Aktion oder kein Objekt ist ein ValueError (pydantic.ValidationError) statt eines Absturzes."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, field_validator

ARTEN = ("wissen", "daten", "rechnung")


def _texte(v) -> list[str]:
    return [str(x) for x in (v or [])]


class Aufruf(BaseModel):
    model_config = ConfigDict(extra="ignore")
    aktion: str
    args: list[str] = []

    @field_validator("aktion", mode="before")
    @classmethod
    def _aktion(cls, v):
        return str(v)

    @field_validator("args", mode="before")
    @classmethod
    def _args(cls, v):
        return _texte(v)


class Schritt(Aufruf):
    weitere: list[Aufruf] = []
    art: str = ""
    text: str = ""

    @field_validator("weitere", mode="before")
    @classmethod
    def _weitere(cls, v):
        return [w for w in (v or []) if isinstance(w, dict) and w.get("aktion")][:2]  # a broken further call is dropped, never the whole step

    @field_validator("art", "text", mode="before")
    @classmethod
    def _text(cls, v):
        return str(v or "")


def lies(raw: str) -> Schritt:
    """Der Schritt aus dem Text des Modells; ValueError (auch pydantic.ValidationError, json.JSONDecodeError), wenn er keiner ist."""
    return Schritt.model_validate_json(raw)
