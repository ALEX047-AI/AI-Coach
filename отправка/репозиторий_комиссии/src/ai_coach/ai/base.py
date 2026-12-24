"""Единый интерфейс AI-провайдеров."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Literal, Protocol

Cancelled = Callable[[], bool]


@dataclass(frozen=True, slots=True)
class ChatMessage:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True, slots=True)
class ConnectionStatus:
    ok: bool
    message: str
    models: tuple[str, ...] = ()


class AIProvider(Protocol):
    """Провайдер ответа.

    ``is_language_model`` отличает языковую модель от помощника на правилах: интерфейс обязан
    показывать это пользователю.
    """

    name: str
    title: str
    is_language_model: bool
    is_external: bool
    """Данные покидают компьютер пользователя."""

    def check(self) -> ConnectionStatus: ...

    def stream(self, messages: list[ChatMessage], *, cancelled: Cancelled | None = None) -> Iterator[str]: ...

    def close(self) -> None: ...
