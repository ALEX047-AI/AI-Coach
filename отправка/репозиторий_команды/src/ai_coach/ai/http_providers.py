"""Провайдеры языковых моделей по HTTP: OpenAI-совместимый, Mistral и Ollama."""

from __future__ import annotations

import ipaddress
import json
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlsplit

import httpx

from ai_coach.ai.base import Cancelled, ChatMessage, ConnectionStatus
from ai_coach.domain.errors import AIProviderError, OperationCancelled

MAX_RESPONSE_CHARS = 40_000
MISTRAL_URL = "https://api.mistral.ai/v1"
OPENAI_URL = "https://api.openai.com/v1"
OLLAMA_URL = "http://127.0.0.1:11434"


def is_local_host(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _is_private_host(host: str) -> bool:
    try:
        return is_local_host(host) or ipaddress.ip_address(host).is_private
    except ValueError:
        return False


def validate_base_url(url: str) -> str:
    """HTTPS обязателен; незашифрованный HTTP допустим только для локальной сети."""
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise AIProviderError(f"недопустимый адрес {url!r}", user_message="Адрес сервиса указан неверно.")
    if parts.username or parts.password:
        raise AIProviderError("учётные данные в адресе", user_message="Не указывайте логин и пароль в адресе.")
    if parts.scheme == "http" and not _is_private_host(parts.hostname):
        raise AIProviderError(
            "HTTP без шифрования на внешний адрес",
            user_message="Для внешнего сервиса нужен адрес https://.",
            action="Незашифрованный http:// допустим только для этого компьютера и локальной сети.",
        )
    return url.strip().rstrip("/")


def _http_error(exc: httpx.HTTPError, title: str) -> AIProviderError:
    if isinstance(exc, httpx.TimeoutException):
        return AIProviderError(f"{title}: таймаут", code="AIC-AI-TIMEOUT", user_message="Сервис не ответил вовремя.")
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        text = {
            401: "Сервис отклонил ключ доступа.",
            402: "У этого ключа не подключена оплата или нет средств.",
            403: "Доступ к сервису запрещён для этого ключа.",
            404: "Адрес или модель не найдены.",
            429: "Превышен лимит запросов или закончился баланс.",
        }.get(status, f"Сервис вернул ошибку {status}.")
        return AIProviderError(f"{title}: HTTP {status}", code=f"AIC-AI-{status}", user_message=text)
    return AIProviderError(f"{title}: {type(exc).__name__}", code="AIC-AI-NET", user_message="Нет связи с сервисом.")


class _HttpProvider:
    name = ""
    title = ""
    is_language_model = True

    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        api_key: str | None = None,
        timeout_s: float = 30.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = validate_base_url(base_url)
        self.model = model.strip()
        self.is_external = not is_local_host(urlsplit(self.base_url).hostname or "")
        if api_key and not (api_key.isascii() and api_key.isprintable()):
            raise AIProviderError(
                f"{self.title}: ключ содержит недопустимые символы",
                code="AIC-AI-KEY",
                user_message="Ключ доступа содержит недопустимые символы.",
                action="Скопируйте ключ заново в «Настройки → Языковая модель».",
            )
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        # Перенаправления отключены: иначе ключ мог бы уйти на другой адрес.
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout_s, connect=min(timeout_s, 10.0)),
            headers=headers,
            transport=transport,
            follow_redirects=False,
        )

    def close(self) -> None:
        self._client.close()

    def _models(self) -> list[str]:
        raise NotImplementedError

    def check(self) -> ConnectionStatus:
        """Проверка связи списком моделей: текст пользователя не отправляется, генерации нет."""
        try:
            models = self._models()
        except AIProviderError as exc:
            return ConnectionStatus(False, exc.user_message)
        if self.model and self.model not in models and models:
            return ConnectionStatus(False, f"Связь есть, но модели «{self.model}» нет в списке.", tuple(models))
        return ConnectionStatus(True, f"Связь есть, доступно моделей: {len(models)}.", tuple(models))

    def _get_json(self, path: str) -> Any:
        try:
            r = self._client.get(f"{self.base_url}{path}")
            r.raise_for_status()
            return r.json()
        except httpx.HTTPError as exc:
            raise _http_error(exc, self.title) from exc
        except ValueError as exc:
            raise AIProviderError(
                f"{self.title}: ответ не JSON", user_message="Сервис вернул непонятный ответ."
            ) from exc

    def _payload(self, messages: list[ChatMessage]) -> dict[str, Any]:
        return {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": True,
        }

    def _lines(self, path: str, payload: dict[str, Any], cancelled: Cancelled | None) -> Iterator[str]:
        if not self.model:
            raise AIProviderError(
                f"{self.title}: модель не выбрана",
                user_message="Не выбрана модель.",
                action="Укажите модель в «Настройки → Языковая модель».",
            )
        try:
            with self._client.stream("POST", f"{self.base_url}{path}", json=payload) as r:
                r.raise_for_status()
                for line in r.iter_lines():
                    if cancelled and cancelled():
                        raise OperationCancelled("запрос к AI отменён")
                    yield line
        except httpx.HTTPError as exc:
            raise _http_error(exc, self.title) from exc

    @staticmethod
    def _limited(parts: Iterator[str]) -> Iterator[str]:
        total = 0
        for part in parts:
            total += len(part)
            yield part
            if total > MAX_RESPONSE_CHARS:
                return


class OpenAICompatibleProvider(_HttpProvider):
    name = "openai"
    title = "OpenAI-совместимый сервис"

    def _models(self) -> list[str]:
        data = self._get_json("/models")
        rows = data.get("data", []) if isinstance(data, dict) else data
        if not isinstance(rows, list):
            raise AIProviderError("список моделей имеет неизвестный формат")
        return sorted({str(m["id"]) for m in rows if isinstance(m, dict) and "id" in m})

    def stream(self, messages: list[ChatMessage], *, cancelled: Cancelled | None = None) -> Iterator[str]:
        return self._limited(self._sse(messages, cancelled))

    def _sse(self, messages: list[ChatMessage], cancelled: Cancelled | None) -> Iterator[str]:
        for line in self._lines("/chat/completions", self._payload(messages), cancelled):
            if not line.startswith("data:"):
                continue
            body = line[5:].strip()
            if body == "[DONE]":
                return
            try:
                event = json.loads(body)
            except ValueError as exc:
                raise AIProviderError(
                    f"{self.title}: повреждённый поток", user_message="Ответ сервиса прервался."
                ) from exc
            if not isinstance(event, dict):
                continue
            if event.get("error"):
                raise AIProviderError(f"{self.title}: ошибка в потоке", user_message="Сервис прервал ответ.")
            choices = event.get("choices")
            for choice in choices if isinstance(choices, list) else []:
                delta = choice.get("delta") if isinstance(choice, dict) else None
                content = delta.get("content") if isinstance(delta, dict) else None
                if isinstance(content, str) and content:
                    yield content
                elif isinstance(content, list):  # Mistral может присылать список фрагментов
                    for part in content:
                        if isinstance(part, dict) and part.get("type") == "text" and part.get("text"):
                            yield str(part["text"])


class MistralProvider(OpenAICompatibleProvider):
    name = "mistral"
    title = "Mistral API"

    def __init__(self, model: str, *, base_url: str = MISTRAL_URL, **kwargs: Any) -> None:
        super().__init__(base_url, model, **kwargs)


class OllamaProvider(_HttpProvider):
    """Локальная Ollama. Собственный протокол: поток JSON-строк."""

    name = "ollama"
    title = "Ollama"

    def __init__(self, model: str, *, base_url: str = OLLAMA_URL, **kwargs: Any) -> None:
        super().__init__(base_url, model, **kwargs)

    def _models(self) -> list[str]:
        data = self._get_json("/api/tags")
        rows = data.get("models", []) if isinstance(data, dict) else []
        return sorted(str(m["name"]) for m in rows if isinstance(m, dict) and "name" in m)

    def stream(self, messages: list[ChatMessage], *, cancelled: Cancelled | None = None) -> Iterator[str]:
        return self._limited(self._ndjson(messages, cancelled))

    def _ndjson(self, messages: list[ChatMessage], cancelled: Cancelled | None) -> Iterator[str]:
        for line in self._lines("/api/chat", self._payload(messages), cancelled):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except ValueError as exc:
                raise AIProviderError("Ollama: повреждённый поток", user_message="Ответ Ollama прервался.") from exc
            if not isinstance(event, dict):
                continue
            if event.get("error"):
                raise AIProviderError(f"Ollama: {event['error']}", user_message="Ollama сообщила об ошибке.")
            message = event.get("message")
            content = message.get("content") if isinstance(message, dict) else None
            if content:
                yield str(content)
            if event.get("done"):
                return
