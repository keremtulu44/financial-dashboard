"""Sağlayıcı testleri: .env yükleme, ApiWrapper ön ayarı, istek gövdesi, yeniden deneme."""

from __future__ import annotations

import io
import json
import urllib.error

import pytest

from financial_dashboard.ai_briefing.env_file import load_dotenv, parse_env_text
from financial_dashboard.ai_briefing.provider import (
    DEFAULT_MAX_OUTPUT_TOKENS,
    OpenAICompatibleProvider,
    ProviderError,
    load_provider_from_env,
)


# --- env_file -------------------------------------------------------------

def test_parse_env_text_handles_quotes_comments_and_export() -> None:
    text = """
    # yorum
    A=1
    export B="iki kelime"
    C='tek'
    BOZUK SATIR
    D=
    """
    values = parse_env_text(text)
    assert values == {"A": "1", "B": "iki kelime", "C": "tek", "D": ""}


def test_load_dotenv_does_not_override_existing(tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("AI_BRIEFING_MODEL=deep\nAI_BRIEFING_API_KEY=envden\n", encoding="utf-8")
    env: dict[str, str] = {"AI_BRIEFING_MODEL": "fast"}
    applied = load_dotenv(env_file, env=env)
    assert env["AI_BRIEFING_MODEL"] == "fast", "mevcut ortam değişkeni korunmalı"
    assert env["AI_BRIEFING_API_KEY"] == "envden"
    assert applied == {"AI_BRIEFING_API_KEY": "envden"}


# --- ApiWrapper ön ayarı --------------------------------------------------

def APIWRAPPER_ENV(**overrides) -> dict[str, str]:
    env = {
        "AI_BRIEFING_PROVIDER": "apiwrapper",
        "AI_BRIEFING_BASE_URL": "https://sunucu.example.com/v1",
        "AI_BRIEFING_API_KEY": "gizli-anahtar",
    }
    env.update(overrides)
    return env


def test_apiwrapper_preset_defaults_to_fleet_model() -> None:
    provider = load_provider_from_env(APIWRAPPER_ENV())
    assert isinstance(provider, OpenAICompatibleProvider)
    assert provider.provider_id == "apiwrapper"
    assert provider.model == "fleet"
    assert provider.endpoint == "https://sunucu.example.com/v1/chat/completions"
    assert provider.max_tokens == DEFAULT_MAX_OUTPUT_TOKENS


def test_apiwrapper_model_and_token_override() -> None:
    provider = load_provider_from_env(APIWRAPPER_ENV(AI_BRIEFING_MODEL="deep", AI_BRIEFING_MAX_TOKENS="4096"))
    assert provider is not None
    assert provider.model == "deep"
    assert provider.max_tokens == 4096


def test_missing_credentials_returns_none() -> None:
    assert load_provider_from_env({"AI_BRIEFING_PROVIDER": "apiwrapper"}) is None
    assert load_provider_from_env(APIWRAPPER_ENV(AI_BRIEFING_BASE_URL="")) is None


def test_placeholder_values_are_not_credentials() -> None:
    # `.env.example` yer tutucuları sağlayıcı kurmamalı
    env = APIWRAPPER_ENV(
        AI_BRIEFING_BASE_URL="https://<SUNUCU-ADRESINIZ>/v1",
        AI_BRIEFING_API_KEY="<APIWRAPPER_API_KEY>",
    )
    assert load_provider_from_env(env) is None


# --- İstek gövdesi --------------------------------------------------------

def test_build_payload_matches_apiwrapper_contract() -> None:
    provider = OpenAICompatibleProvider(
        base_url="https://x/v1", api_key="k", model="deep", max_tokens=4096
    )
    payload = provider.build_payload(system="SYS", user="USR", temperature=0.3)
    assert payload["model"] == "deep"
    assert payload["stream"] is False
    assert payload["max_tokens"] == 4096
    assert payload["messages"] == [
        {"role": "system", "content": "SYS"},
        {"role": "user", "content": "USR"},
    ]
    assert payload["temperature"] == 0.3


def test_build_payload_omits_max_tokens_when_disabled() -> None:
    provider = OpenAICompatibleProvider(base_url="https://x/v1", api_key="k", model="fleet", max_tokens=None)
    assert "max_tokens" not in provider.build_payload(system="s", user="u")


# --- Yeniden deneme -------------------------------------------------------

def _http_error(code: int, headers: dict[str, str] | None = None) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        "https://x/v1/chat/completions", code, "err", headers or {}, io.BytesIO(b"fail")
    )


def _fake_response(payload: dict) -> object:
    body = json.dumps(payload).encode("utf-8")

    class _Response:
        def read(self):
            return body

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    return _Response()


def test_complete_retries_transient_errors(monkeypatch) -> None:
    provider = OpenAICompatibleProvider(
        base_url="https://x/v1",
        api_key="k",
        model="fleet",
        retry_attempts=3,
        retry_backoff=0.01,
    )
    calls = {"n": 0}

    def fake_urlopen(request, timeout=None):
        calls["n"] += 1
        if calls["n"] < 3:
            raise _http_error(429, {"Retry-After": "0"})
        return _fake_response({"choices": [{"message": {"content": "tamam"}}]})

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    response = provider.complete(system="s", user="u")
    assert response.text == "tamam"
    assert calls["n"] == 3


def test_complete_raises_after_persistent_failure(monkeypatch) -> None:
    provider = OpenAICompatibleProvider(
        base_url="https://x/v1",
        api_key="k",
        model="fleet",
        retry_attempts=2,
        retry_backoff=0.01,
    )

    def fake_urlopen(request, timeout=None):
        raise _http_error(503)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    with pytest.raises(ProviderError) as excinfo:
        provider.complete(system="s", user="u")
    assert "503" in str(excinfo.value)


def test_complete_does_not_retry_client_errors(monkeypatch) -> None:
    provider = OpenAICompatibleProvider(
        base_url="https://x/v1",
        api_key="k",
        model="fleet",
        retry_attempts=3,
        retry_backoff=0.01,
    )
    calls = {"n": 0}

    def fake_urlopen(request, timeout=None):
        calls["n"] += 1
        raise _http_error(401)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    with pytest.raises(ProviderError):
        provider.complete(system="s", user="u")
    assert calls["n"] == 1, "401 gibi istemci hataları yeniden denenmemeli"
