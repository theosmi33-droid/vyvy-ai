"""Taint tracking for one turn: once untrusted content is in what the model reads, everything the model proposes in that turn is untrusted.

The gate decides by the origin of a request. Who sets the origin must not be the model and must not depend on the model noticing an attack, so the
orchestrator holds a `Turn`: text typed by the user is trusted, everything else (a document, a page, a mail, a transcript, a search result, a tool answer)
taints the turn. `request` then labels what the model proposes: `model` while clean, `untrusted_content` after any tainted read. The model cannot clear the
taint; only a new turn starts clean, and a user's own click or typed order goes through `user_request`, which only the user interface calls.
"""

from __future__ import annotations

from .gate import MODEL, UNTRUSTED, USER, Request


class Turn:
    def __init__(self, tenant: str, role: str) -> None:
        self.tenant, self.role = tenant, role
        self.sources: list[str] = []

    @property
    def tainted(self) -> bool:
        return bool(self.sources)

    def user_says(self, text: str) -> str:
        """The user's own words: trusted, they do not taint the turn."""
        return text

    def read(self, content: str, source: str) -> str:
        """Anything that enters the model's context that the user did not type. Returns the content unchanged; the turn is tainted from now on."""
        self.sources.append(source)
        return content

    def request(self, tool: str, args: dict) -> Request:
        """A tool call the model proposes."""
        return Request(self.tenant, self.role, tool, args, UNTRUSTED if self.tainted else MODEL)

    def user_request(self, tool: str, args: dict) -> Request:
        """A tool call the user ordered (a click or a typed command), called by the user interface only."""
        return Request(self.tenant, self.role, tool, args, USER)
