"""Claude access behind one narrow interface, so the pipeline can be tested without the API.

Replies are JSON that follows a schema (structured outputs, `output_config.format`). The request is
streamed because output limits here are large and include the model's thinking; the SDK refuses
long non-streaming requests.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol, TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """A model call failed. The next call may still work."""


class LLMFatal(LLMError):
    """A model call failed in a way that every further call would too (bad key, unknown model, bad request)."""


class LLMRefused(LLMError):
    pass


class LLMTruncated(LLMError):
    pass


class LLMInvalid(LLMError):
    pass


@dataclass(frozen=True)
class Reply:
    text: str
    stop_reason: str | None
    input_tokens: int = 0
    output_tokens: int = 0


class LLM(Protocol):
    def ask(self, *, model: str, system: str, user: str, schema: dict[str, Any], max_tokens: int) -> Reply: ...


class UsageMeter:
    """Thread-safe token totals per model."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._totals: dict[str, list[int]] = {}

    def add(self, model: str, reply: Reply) -> None:
        with self._lock:
            row = self._totals.setdefault(model, [0, 0, 0])
            row[0] += 1
            row[1] += reply.input_tokens
            row[2] += reply.output_tokens

    def rows(self) -> list[tuple[str, int, int, int]]:
        with self._lock:
            return [(model, *row) for model, row in sorted(self._totals.items())]

    def describe(self) -> str:
        rows = self.rows()
        if not rows:
            return "no model calls"
        return "; ".join(f"{model}: {calls} calls, {inp:,} input + {out:,} output tokens" for model, calls, inp, out in rows)


def schema_for(model: type[BaseModel]) -> dict[str, Any]:
    """The model's JSON schema, rewritten by the SDK into the subset the API accepts."""
    return anthropic.transform_schema(model)


class ClaudeLLM:
    def __init__(self, api_key: str, *, effort: str = "high", client: anthropic.Anthropic | None = None):
        self._client = client or anthropic.Anthropic(api_key=api_key, max_retries=4)
        self.effort = effort
        self.usage = UsageMeter()

    def ask(self, *, model: str, system: str, user: str, schema: dict[str, Any], max_tokens: int) -> Reply:
        try:
            with self._client.messages.stream(
                model=model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": schema}},
            ) as stream:
                message = stream.get_final_message()
        except anthropic.APIStatusError as exc:
            detail = f"Claude API returned {exc.status_code} for model {model}: {exc.message}"
            if exc.status_code in (400, 401, 403, 404):
                raise LLMFatal(detail) from exc
            raise LLMError(detail) from exc
        except anthropic.APIError as exc:
            raise LLMError(f"the Claude request for model {model} did not complete ({type(exc).__name__})") from exc
        text = "".join(block.text for block in message.content if block.type == "text")
        reply = Reply(
            text=text,
            stop_reason=message.stop_reason,
            input_tokens=message.usage.input_tokens or 0,
            output_tokens=message.usage.output_tokens or 0,
        )
        self.usage.add(model, reply)
        return reply

    def can_use(self, model: str) -> tuple[bool, str]:
        """Check that the key works and the model is available to it."""
        try:
            self._client.models.retrieve(model)
        except anthropic.APIStatusError as exc:
            return False, f"{exc.status_code}: {exc.message}"
        except anthropic.APIError as exc:
            return False, type(exc).__name__
        return True, "ok"


def _brief(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        errors = exc.errors()[:3]
        return "; ".join(f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in errors)
    return str(exc)[:300]


def structured(
    llm: LLM,
    *,
    model: str,
    system: str,
    user: str,
    output: type[T],
    max_tokens: int,
    schema: dict[str, Any] | None = None,
    check: Callable[[T], T] | None = None,
) -> T:
    """Ask for a reply of type `output`. `check` may clean the parsed value or raise ValueError.
    A reply that fails validation is retried once with the reason attached."""
    schema = schema if schema is not None else schema_for(output)
    prompt = user
    problem = ""
    for _attempt in range(2):
        reply = llm.ask(model=model, system=system, user=prompt, schema=schema, max_tokens=max_tokens)
        if reply.stop_reason == "refusal":
            raise LLMRefused("the model declined to answer")
        if reply.stop_reason == "max_tokens":
            raise LLMTruncated(f"the reply was cut off at the {max_tokens:,}-token output limit")
        if reply.stop_reason == "model_context_window_exceeded":
            raise LLMTruncated("the request did not fit in the model's context window")
        if reply.stop_reason != "end_turn":
            raise LLMError(f"unexpected stop reason {reply.stop_reason!r}")
        try:
            parsed = output.model_validate_json(reply.text)
            return check(parsed) if check else parsed
        except ValueError as exc:  # pydantic's ValidationError is a ValueError
            problem = _brief(exc)
            prompt = f"{user}\n\nYour previous reply was rejected: {problem}\nReply again with that fixed."
    raise LLMInvalid(f"the reply failed validation twice: {problem}")
