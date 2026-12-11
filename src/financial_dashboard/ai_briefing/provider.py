"""LLM sağlayıcı soyutlaması + ApiWrapper/OpenAI-uyumlu istemci.

`LLMProvider` arayüzü sağlayıcıdan bağımsızdır. ApiWrapper (OpenAI uyumlu
`/chat/completions` uç noktası) doğrudan `OpenAICompatibleProvider` ile çalışır;
`AI_BRIEFING_PROVIDER=apiwrapper` yalnızca varsayılanları ayarlar (model: `fleet`).

Yapılandırma önceliği: kabuk ortam değişkeni > `.env` dosyası > varsayılanlar.
API anahtarları `.env` içinde durur (`.gitignore` ile repo dışında); belgelere
veya commit'lere asla yazılmaz. Sözleşme: docs/ai_briefing_contract.md §8
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol, Sequence, runtime_checkable

from financial_dashboard.ai_briefing.env_file import load_dotenv

# ApiWrapper dokümanına göre ortak azami yanıt sınırı; NVIDIA modellerinde 4096.
DEFAULT_MAX_OUTPUT_TOKENS = 8192
DEFAULT_RETRY_ATTEMPTS = 4
RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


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
    """OpenAI `/chat/completions` şemasını konuşan her sağlayıcı için istemci.

    ApiWrapper, Groq, NVIDIA, Cloudflare, Gemini (OpenAI köprüsü) ve kendi
    sunucunuz aynı şemayı kullandığı için tek istemci yeterlidir. İstek gövdesi
    ApiWrapper kurallarına uygundur: `stream: false`, isteğe bağlı `max_tokens`,
    429/5xx durumlarında üstel geri çekilme ile yeniden deneme.
    """

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 240.0,
        provider_id: str = "openai_compatible",
        max_tokens: int | None = DEFAULT_MAX_OUTPUT_TOKENS,
        retry_attempts: int = DEFAULT_RETRY_ATTEMPTS,
        retry_backoff: float = 1.5,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.provider_id = provider_id
        self.max_tokens = max_tokens
        self.retry_attempts = max(1, retry_attempts)
        self.retry_backoff = retry_backoff

    @property
    def endpoint(self) -> str:
        return f"{self.base_url}/chat/completions"

    def build_payload(self, *, system: str, user: str, temperature: float = 0.2) -> dict[str, Any]:
        """İstek gövdesini üretir (testlenebilir, ağdan bağımsız)."""

        payload: dict[str, Any] = {
            "model": self.model,
            "temperature": temperature,
            "stream": False,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if self.max_tokens is not None:
            payload["max_tokens"] = int(self.max_tokens)
        return payload

    def complete(self, *, system: str, user: str, temperature: float = 0.2) -> ProviderResponse:
        body = json.dumps(self.build_payload(system=system, user=user, temperature=temperature)).encode("utf-8")
        request = urllib.request.Request(
            self.endpoint,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
        )

        last_error: Exception | None = None
        for attempt in range(self.retry_attempts):
            if attempt:
                time.sleep(self._backoff_seconds(attempt))
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    payload = json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as error:
                last_error = error
                if error.code in RETRYABLE_STATUS_CODES and attempt + 1 < self.retry_attempts:
                    retry_after = self._retry_after_seconds(error)
                    if retry_after is not None:
                        time.sleep(retry_after)
                    continue
                detail = error.read().decode("utf-8", errors="replace")[:500]
                raise ProviderError(f"LLM çağrısı HTTP {error.code}: {detail}") from error
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                last_error = error
                if attempt + 1 < self.retry_attempts:
                    continue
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

        raise ProviderError(f"LLM çağrısı tüm yeniden denemelerde başarısız: {last_error}")

    def _backoff_seconds(self, attempt: int) -> float:
        return min(30.0, self.retry_backoff * (2 ** (attempt - 1)))

    @staticmethod
    def _retry_after_seconds(error: urllib.error.HTTPError) -> float | None:
        header = error.headers.get("Retry-After") if getattr(error, "headers", None) else None
        if header is None:
            return None
        try:
            return max(0.0, min(60.0, float(header)))
        except ValueError:
            return None


def load_provider_from_env(env: Mapping[str, str] | None = None) -> LLMProvider | None:
    """Ortam + `.env` değişkenlerinden sağlayıcı kurar; yapılandırma yoksa None.

    Değişkenler (docs/ai_briefing_contract.md §8):
    - `AI_BRIEFING_PROVIDER`  `apiwrapper` | `openai_compatible` | `scripted`
    - `AI_BRIEFING_BASE_URL`  uç nokta kökü (ör. `https://<SUNUCU-ADRESİNİZ>/v1`)
    - `AI_BRIEFING_API_KEY`   Bearer anahtar (ApiWrapper erişim anahtarı)
    - `AI_BRIEFING_MODEL`     `fleet` (varsayılan) | `fast` | `deep` | `code` | ...
    - `AI_BRIEFING_MAX_TOKENS` (varsayılan 8192; NVIDIA modelleri için 4096)
    """

    if env is None:
        load_dotenv()  # kabuk değişkenlerinin üzerine yazılmaz
        source: Mapping[str, str] = os.environ
    else:
        source = env

    kind = (source.get("AI_BRIEFING_PROVIDER") or "openai_compatible").strip().lower()
    if kind == "scripted":
        return ScriptedProvider(responses=())

    def _real_value(raw: str | None) -> str:
        value = (raw or "").strip()
        # `.env.example` yer tutucuları (ör. `<APIWRAPPER_API_KEY>`,
        # `https://<SUNUCU-ADRESINIZ>/v1`) yapılandırma sayılmaz.
        if re.search(r"<[^<>]+>", value):
            return ""
        return value

    base_url = _real_value(source.get("AI_BRIEFING_BASE_URL"))
    api_key = _real_value(source.get("AI_BRIEFING_API_KEY"))
    if not (base_url and api_key):
        return None

    is_apiwrapper = kind == "apiwrapper"
    default_model = "fleet" if is_apiwrapper else ""
    model = _real_value(source.get("AI_BRIEFING_MODEL")) or default_model
    if not model:
        return None

    raw_max_tokens = (source.get("AI_BRIEFING_MAX_TOKENS") or "").strip()
    max_tokens: int | None = DEFAULT_MAX_OUTPUT_TOKENS
    if raw_max_tokens:
        try:
            max_tokens = max(1, int(raw_max_tokens))
        except ValueError:
            max_tokens = DEFAULT_MAX_OUTPUT_TOKENS

    return OpenAICompatibleProvider(
        base_url=base_url,
        api_key=api_key,
        model=model,
        provider_id="apiwrapper" if is_apiwrapper else "openai_compatible",
        max_tokens=max_tokens,
    )
