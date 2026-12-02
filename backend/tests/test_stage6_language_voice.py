import io
import json
from pathlib import Path
from unittest.mock import Mock
import wave

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from test_goals import workspace

from app.cases.fact_assistance import local_fact
from app.core.accounts import Accounts
from app.core.locales import LANGUAGES, retrieval_query
from app.llm.gateway import ModelReply
from app.query.discovery import discover_services
from app.query.localized_answer import explain
from app.query.voice import create_voice_router, validate_recording
from app.query.workflow import academic_year


SCENARIOS = json.loads((Path(__file__).resolve().parents[2] / "data/eval/stage6-r10-text.json").read_text(encoding="utf-8"))


def test_r10_matched_discovery(workspace):
    _, goals, _ = workspace
    for scenario in SCENARIOS:
        for locale in LANGUAGES:
            result = discover_services(scenario[locale], goals.cases.corpus, locale)
            actual = result["candidates"][0]["id"] if result["candidates"] else None
            assert actual == scenario["expected"], (scenario["id"], locale, actual)


def test_localized_values_preserve_amount_year_and_original_query():
    assert academic_year("शैक्षणिक वर्ष २०२६-२७") == "2026-27"
    assert academic_year("ಶೈಕ್ಷಣಿಕ ವರ್ಷ ೨೦೨೬-೨೭") == "2026-27"
    assert local_fact("parent_guardian_annual_income", "₹१,२५,०००") == 125000
    assert local_fact("district", "ತುಮಕೂರಿನಲ್ಲಿ") == "Tumakuru"
    query = "ಮಹಾರಾಷ್ಟ್ರದಲ್ಲಿ ಆದಾಯ ಪ್ರಮಾಣಪತ್ರ · Anika Rao · ₹125,000 · 2026-27"
    assert retrieval_query(query).splitlines() == [query, "maharashtra income certificate"]


def test_translation_keeps_numbers_references_and_falls_back_on_altered_output():
    gateway = Mock()
    source = "PM-KISAN lists ₹6,000 per year [1]."
    gateway.respond.return_value = ModelReply([], text='{"text":"⟦VAA⟧ में प्रति वर्ष ⟦VAB⟧ सूचीबद्ध हैं ⟦VAC⟧।"}')
    translated, _ = explain(source, "hi", gateway, timeout=10)
    assert all(value in translated for value in ("PM-KISAN", "₹6,000", "[1]"))
    gateway.respond.return_value = ModelReply([], text='{"text":"सरकार ₹9,000 देती है।"}')
    assert explain(source, "hi", gateway, timeout=10)[0] is None


def wav_bytes(seconds=1):
    output = io.BytesIO()
    with wave.open(output, "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", ""))
        stream.writeframes(b"\0" * int(seconds * 32000))
    return output.getvalue()


def test_audio_contract_and_no_automatic_action(workspace, monkeypatch):
    client, goals, _ = workspace
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-voice-key")
    monkeypatch.setenv("LOKSETU_VOICE", "1")
    provider = Mock()
    provider.with_options.return_value = provider
    provider.audio.transcriptions.create.return_value = Mock(text="Anika Rao 2026-27 ₹125,000", languages=[])
    client.app.include_router(create_voice_router(Accounts(goals.store.database), lambda: Mock(client=provider)))
    audio = wav_bytes()
    url = "/voice/transcribe?locale=mr"
    headers = {"Content-Type": "audio/wav"}
    with TestClient(client.app, base_url="http://localhost") as unsigned:
        assert unsigned.post(url, content=audio, headers=headers).status_code == 401
    assert client.post(url, content=b"invalid", headers=headers).status_code == 422
    assert client.post(url, content=wav_bytes(21), headers=headers).status_code == 413
    assert client.post(url, content=audio).status_code == 415
    assert provider.audio.transcriptions.create.call_count == 0
    result = client.post(url, content=audio, headers=headers)
    assert result.status_code == 200
    transcript = result.json()
    assert transcript["text"] == "Anika Rao 2026-27 ₹125,000"
    assert transcript["detected_languages"] == [] and transcript["needs_review"] and transcript["uncertain"]
    assert [(item["field"], item["value"]) for item in transcript["critical_values"]] == [("year", "2026-27"), ("amount", 125000)]
    assert result.headers["cache-control"] == "no-store"
    assert provider.audio.transcriptions.create.call_args.kwargs["model"] == "gpt-transcribe"
    assert client.get("/cases").json()["cases"] == [] and client.get("/goals").json()["goals"] == []
    monkeypatch.setenv("LOKSETU_VOICE", "0")
    assert client.post(url, content=audio, headers=headers).status_code == 503


def test_truncated_wave_rejected():
    with pytest.raises(HTTPException) as problem:
        validate_recording(wav_bytes()[:-2])
    assert problem.value.status_code == 422
