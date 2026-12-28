"""A thin wrapper around Claude. Tests use a fake in its place, so they cost nothing."""
from __future__ import annotations

import os
from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)
MODEL = os.getenv("COUNT_ON_CANADA_MODEL", "claude-haiku-5-5")


class LLM(Protocol):
    def fill(self, system: str, user: str, form: type[T]) -> T: ...


class Claude:
    def __init__(self, model: str = MODEL):
        import anthropic

        self._client = anthropic.Anthropic(timeout=30, max_retries=2)
        self._model = model

    def fill(self, system: str, user: str, form: type[T]) -> T:
        reply = self._client.messages.create(
            model=self._model,
            max_tokens=1000,
            system=system,
            messages=[{"role": "user", "content": user}],
            tools=[{"name": "submit", "description": "Submit the completed form.", "input_schema": form.model_json_schema()}],
            tool_choice={"type": "tool", "name": "submit"},
        )
        return form.model_validate(next(b for b in reply.content if b.type == "tool_use").input)
