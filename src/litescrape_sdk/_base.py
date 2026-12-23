"""What every request class builds on: the request base and the value coercions."""

from __future__ import annotations

import json
import re
from typing import Annotated, Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

TimeoutSeconds = Annotated[float, Field(gt=0, le=180, allow_inf_nan=False, strict=True)]


def _as_query(value: Any) -> str:
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, list | tuple | dict):
        return json.dumps(value, separators=(",", ":"))
    return str(value)


def _stringify(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float):
        return str(value)
    return value


def _as_int(value: Any) -> Any:
    if isinstance(value, str) and re.fullmatch(r"[+-]?\d+", value.strip()):
        return int(value)
    return value


class ChatMessage(BaseModel):
    """One text message for a chat completion endpoint."""

    model_config = ConfigDict(extra="forbid")
    role: Literal["system", "user", "assistant"]
    content: Annotated[str, Field(min_length=1, max_length=32000)]

    @model_validator(mode="after")
    def _check_content(self) -> ChatMessage:
        if not self.content.strip():
            raise ValueError("content must not be blank")
        return self


class ScrapeRequest(BaseModel):
    """Base of every endpoint request. Subclasses set ``path`` and the ``endpoint`` literal.

    ``method`` is ``GET`` for endpoints that take query parameters and ``POST`` for endpoints whose
    requests carry arrays or nested objects, which are sent as a JSON body (see ``body``).
    """

    model_config = ConfigDict(
        extra="forbid", coerce_numbers_to_str=True, populate_by_name=True, protected_namespaces=()
    )
    path: ClassVar[str]
    method: ClassVar[str] = "GET"
    timeout: TimeoutSeconds | None = None

    def query_params(self) -> dict[str, str]:
        dumped = self.model_dump(exclude_none=True, exclude={"endpoint"}, by_alias=True)
        return {name: _as_query(value) for name, value in dumped.items()}

    def body(self) -> dict[str, Any]:
        """The request as a JSON object with native types, as sent by ``POST`` endpoints."""
        return self.model_dump(mode="json", exclude_none=True, exclude={"endpoint"}, by_alias=True)
