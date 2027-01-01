"""Background worker for **Maya** chat turns (Gemini + transcript context)."""

from __future__ import annotations

from dataclasses import dataclass
from ai.gemini_client import maya_chat_reply
from engine.worker import BaseWorker


@dataclass(frozen=True)
class MayaChatRequest:
    transcript: str
    history: list[tuple[str, str]]
    user_message: str


class MayaChatWorker(BaseWorker):
    def __init__(self, request: MayaChatRequest, parent=None) -> None:
        super().__init__(parent)
        self._request = request

    def do_work(self) -> str:
        req = self._request
        return maya_chat_reply(
            req.transcript,
            req.history,
            req.user_message,
        )
