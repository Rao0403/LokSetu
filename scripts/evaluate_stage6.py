"""Run the Stage 6 development comparison and optionally four paired speech probes."""

import argparse
import array
import io
import json
import os
from pathlib import Path
import re
import sys
from time import monotonic
from unittest.mock import patch
import wave

from dotenv import load_dotenv
from openai import APIError, OpenAI

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.locales import LANGUAGES, ascii_digits, search_text
from app.core.text import normalize_text
from app.db.sqlite import LokSetuStore
from app.evidence.registry import load_registry
from app.evidence.store import EvidenceStore
from app.llm.gateway import OpenAIGateway, ProviderUnavailable, QuerySettings
from app.query.discovery import discover_services
from app.query.localized_answer import explain
from app.query.voice import transcribe, validate_recording
from app.query.workflow import academic_year
from app.retrieval.evidence import EvidenceCorpus, load_scope

from tempfile import TemporaryDirectory


SPOKEN = {
    "en": "I need an income certificate in Maharashtra. My name is Anika Rao. The academic year is 2026-27. The amount is 125,000 rupees.",
    "hi": "महाराष्ट्र में आय प्रमाणपत्र चाहिए। मेरा नाम अनिका राव है। शैक्षणिक वर्ष 2026-27 है। राशि 125,000 रुपये है।",
    "mr": "मला महाराष्ट्रात उत्पन्नाचा दाखला हवा आहे. माझे नाव अनिका राव आहे. शैक्षणिक वर्ष 2026-27 आहे. रक्कम 125,000 रुपये आहे.",
    "kn": "ಮಹಾರಾಷ್ಟ್ರದಲ್ಲಿ ಆದಾಯ ಪ್ರಮಾಣಪತ್ರ ಬೇಕು. ನನ್ನ ಹೆಸರು ಅನಿಕಾ ರಾವ್. ಶೈಕ್ಷಣಿಕ ವರ್ಷ 2026-27. ಮೊತ್ತ 125,000 ರೂಪಾಯಿ.",
}
NAMES = ("anika rao", "अनिका राव", "अनिका राव्", "ಅನಿಕಾ ರಾವ್")


def metrics(text, corpus):
    digits = ascii_digits(text)
    candidates = discover_services(text, corpus)["candidates"]
    return {"service": bool(candidates and candidates[0]["id"] == "mh-income-certificate"),
            "name": any(name in normalize_text(text) for name in NAMES),
            "year": academic_year(digits) == "2026-27",
            "amount": bool(re.search(r"(?<!\d)(?:125[,. ]?000|1[,. ]25[,. ]000)(?!\d)", digits))}


def resample(content):
    with wave.open(io.BytesIO(content), "rb") as file:
        assert file.getnchannels() == 1 and file.getsampwidth() == 2
        native = file.getframerate()
        samples = array.array("h", file.readframes(file.getnframes()))
    if native == 16000:
        return content
    resized = array.array("h", (samples[(i * native) // 16000] for i in range(len(samples) * 16000 // native)))
    output = io.BytesIO()
    with wave.open(output, "wb") as file:
        file.setparams((1, 2, 16000, 0, "NONE", ""))
        file.writeframes(resized.tobytes())
    return output.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--paid", action="store_true")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env", override=False)
    fixtures = json.loads((ROOT / "data/eval/stage6-r10-text.json").read_text(encoding="utf-8"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="loksetu-stage6-") as temporary, args.output.open("x", encoding="utf-8") as out:
        corpus = EvidenceCorpus(EvidenceStore(LokSetuStore(Path(temporary) / "case.sqlite3")), load_registry(), load_scope())

        def record(**values):
            out.write(json.dumps(values, ensure_ascii=False) + "\n")
            out.flush()

        def top(text, locale):
            candidates = discover_services(text, corpus, locale)["candidates"]
            return candidates[0]["id"] if candidates else None

        for fixture in fixtures:
            for locale in LANGUAGES:
                text = fixture[locale]
                with patch("app.query.discovery.search_text", normalize_text):
                    baseline = top(text, locale)
                record(scenario=fixture["id"], locale=locale, expected=fixture["expected"], baseline=baseline, augmented=top(text, locale))
        if not args.paid:
            return
        client = OpenAI(api_key=os.environ["OPENAI_API_KEY"], timeout=30, max_retries=0)
        try:
            model = OpenAIGateway(QuerySettings(), client=client)
            for locale in ("hi", "mr", "kn"):
                started = monotonic()
                record(locale=locale, operation="localized_explanation", model="gpt-6-luna", attempt="started")
                translated, reply = explain("The PM-KISAN notice describes ₹6,000 per year [1]. Verify the current conditions. [2]", locale, model, timeout=15)
                record(locale=locale, operation="localized_explanation", elapsed_ms=round((monotonic() - started) * 1000), translation=translated,
                       input_tokens=reply.input_tokens if reply else None, output_tokens=reply.output_tokens if reply else None)
            for locale, text in SPOKEN.items():
                started = monotonic()
                record(locale=locale, operation="fixture_synthesis", model="gpt-4o-mini-tts", attempt="started", characters=len(text), text=text)
                try:
                    voice = client.audio.speech.create(model="gpt-4o-mini-tts", voice="alloy", input=text, response_format="wav")
                    audio = resample(voice.content)
                    duration = validate_recording(audio)
                except (APIError, AssertionError, ValueError, wave.Error) as exc:
                    record(locale=locale, operation="fixture_synthesis", error=type(exc).__name__)
                    continue
                record(locale=locale, operation="fixture_synthesis", seconds=duration, elapsed_ms=round((monotonic() - started) * 1000))
                record(locale=locale, operation="transcription", model="gpt-transcribe", attempt="started")
                started = monotonic()
                try:
                    result = transcribe(client, audio, locale)
                except ProviderUnavailable as exc:
                    record(locale=locale, operation="transcription", error=type(exc).__name__)
                    continue
                record(locale=locale, operation="transcription", comparison=metrics(result["text"], corpus),
                       typed=metrics(text, corpus), elapsed_ms=round((monotonic() - started) * 1000), seconds=duration, **result)
        finally:
            client.close()


if __name__ == "__main__":
    main()
