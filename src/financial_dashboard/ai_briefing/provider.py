"""LLM sağlayıcı soyutlaması.

`LLMProvider` arayüzü sağlayıcıdan bağımsızdır; kullanıcının kendi ücretsiz/toplu
sağlayıcı deposu da OpenAI-uyumlu bir uç nokta sunuyorsa `OpenAICompatibleProvider`
ile doğrudan bağlanır. API anahtarları ortam değişkenlerinde durur; koda gömülmez.

Sözleşme: docs/ai_briefing_contract.md §8
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol, Sequence, runtime_checkable


class ProviderError(RuntimeError):
    """LLM çağrısı başarısız olduğunda yükseltilir."""


@dataclass(frozen=True, slots=True)
class ProviderResponse:
    text: str
    provider_id: str
    model: str
    usage: Mapping[str, Any] | None = None


@runtime_checkable
class LLMProvider(Protocol):
    provider_id: str
    model: str

    def complete(self, *, system: str, user: str, temperature: float = 0.2) -> ProviderResponse:
        """Sistem+kullanıcı promptunu gönder, metin yanıtı döndür."""
        ...


@dataclass
class ScriptedProvider:
    """Test ve kuru çalışma sağlayıcısı: hazır yanıtları sırayla döndürür."""

    responses: Sequence[str] = ()
    provider_id: str = "scripted"
    model: str = "scripted-model"
    calls: list[dict[str, Any]] = field(default_factory=list)
    _responder: Callable[[str, str], str] | None = None

    def complete(self, *, system: str, user: str, temperature: float = 0.2) -> ProviderResponse:
        self.calls.append({"system": system, "user": user, "temperature": temperature})
        if self._responder is not None:
            text = self._responder(system, user)
        elif self.responses:
            text = self.responses[0]
            self.responses = tuple(self.responses[1:])
        else:
            raise ProviderError("ScriptedProvider yanıt listesi tükendi")
        return ProviderResponse(text=text, provider_id=self.provider_id, model=self.model)


def scripted_from_callable(responder: Callable[[str, str], str]) -> ScriptedProvider:
    provider = ScriptedProvider()
    provider._responder = responder
    return provider


class OpenAICompatibleProvider:
    """OpenAI `/chat/completions` şemasını konuşan her sağlayıcı için istemci."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 180.0,
        provider_id: str = "openai_compatible",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.provider_id = provider_id

    @property
    def endpoint(self) -> str:
        return f"{self.base_url}/chat/completions"

    def complete(self, *, system: str, user: str, temperature: float = 0.2) -> ProviderResponse:
        body = json.dumps(
            {
                "model": self.model,
                "temperature": temperature,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            self.endpoint,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:500]
            raise ProviderError(f"LLM çağrısı HTTP {error.code}: {detail}") from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise ProviderError(f"LLM çağrısı başarısız: {error}") from error
        except json.JSONDecodeError as error:
            raise ProviderError(f"LLM yanıtı JSON olarak çözümlenemedi: {error}") from error

        try:
            text = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise ProviderError(f"LLM yanıtında content alanı yok: {payload!r}"[:500]) from error
        if not isinstance(text, str):
            raise ProviderError("LLM content alanı metin değil")
        return ProviderResponse(
            text=text,
            provider_id=self.provider_id,
            model=self.model,
            usage=payload.get("usage") if isinstance(payload, dict) else None,
        )


def load_provider_from_env(env: Mapping[str, str] | None = None) -> LLMProvider | None:
    """Ortam değişkenlerinden sağlayıcı kurar; yapılandırma yoksa None döndürür."""

    source = os.environ if env is None else env
    kind = (source.get("AI_BRIEFING_PROVIDER") or "openai_compatible").strip().lower()
    if kind == "scripted":
        return ScriptedProvider(responses=())
    base_url = (source.get("AI_BRIEFING_BASE_URL") or "").strip()
    api_key = (source.get("AI_BRIEFING_API_KEY") or "").strip()
    model = (source.get("AI_BRIEFING_MODEL") or "").strip()
    if not (base_url and api_key and model):
        return None
    return OpenAICompatibleProvider(base_url=base_url, api_key=api_key, model=model)
