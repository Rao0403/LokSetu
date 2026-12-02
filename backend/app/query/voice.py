from __future__ import annotations

import io
import os
import wave

from fastapi import APIRouter, HTTPException, Request
from openai import APIError
from starlette.concurrency import run_in_threadpool

from app.core.locales import Locale
from app.core.critical_values import critical_values
from app.llm.gateway import ProviderUnavailable


MAX_SECONDS = 20
SAMPLE_RATE = 16000
MAX_BYTES = MAX_SECONDS * SAMPLE_RATE * 2 + 44
MODEL = "gpt-transcribe"


def validate_recording(audio: bytes) -> float:
    try:
        with wave.open(io.BytesIO(audio), "rb") as recording:
            frames = recording.getnframes()
            duration = frames / SAMPLE_RATE
            if (len(audio) > MAX_BYTES or recording.getframerate() != SAMPLE_RATE
                    or recording.getnchannels() != 1 or recording.getsampwidth() != 2
                    or not 0.25 <= duration <= MAX_SECONDS or len(recording.readframes(frames)) != frames * 2):
                raise ValueError
            return duration
    except (wave.Error, ValueError, EOFError):
        raise HTTPException(422, "Record between a quarter second and 20 seconds in the workspace.") from None


def transcribe(client, audio: bytes, locale: Locale):
    try:
        result = client.with_options(timeout=22, max_retries=0).audio.transcriptions.create(
            model=MODEL, file=("question.wav", audio, "audio/wav"),
            extra_body={"languages": list(dict.fromkeys([locale, "en", "hi", "mr", "kn"])),
                        "keywords": ["MahaDBT", "Aaple Sarkar", "Nadakacheri", "PM-KISAN", "Tumakuru"]},
        )
    except APIError:
        raise ProviderUnavailable("Voice transcription is temporarily unavailable. You can continue by typing.") from None
    text = result.text.strip()
    detected = [item["code"] for item in (getattr(result, "languages", None) or []) if isinstance(item, dict) and "code" in item]
    values = critical_values(text[:3000])
    return {"text": text[:3000], "detected_languages": detected,
            "needs_review": True, "uncertain": not text or not detected or len(text) > 3000 or any(item["value"] is None for item in values),
            "critical_values": values}


def voice_enabled():
    return bool(os.getenv("OPENAI_API_KEY")) and os.getenv("LOKSETU_VOICE", "1") != "0"


def create_voice_router(accounts, get_gateway):
    router = APIRouter(prefix="/voice")

    @router.get("/status")
    def status():
        return {"available": voice_enabled(), "maximum_seconds": MAX_SECONDS}

    @router.post("/transcribe")
    async def recording(locale: Locale, request: Request):
        owner = await run_in_threadpool(accounts.require, request)
        if not voice_enabled():
            raise HTTPException(503, "Voice is unavailable. Continue by typing.")
        if request.headers.get("content-type", "").split(";")[0] != "audio/wav":
            raise HTTPException(415, "Use the microphone recorder in this workspace.")
        audio = bytearray()
        async for chunk in request.stream():
            if len(audio) + len(chunk) > MAX_BYTES:
                raise HTTPException(413, "The recording exceeds 20 seconds.")
            audio.extend(chunk)
        validate_recording(audio)
        await run_in_threadpool(accounts.limit_auth, owner.id, "voice")
        try:
            result = await run_in_threadpool(lambda: transcribe(get_gateway().client, bytes(audio), locale))
        except ProviderUnavailable as exc:
            raise HTTPException(503, str(exc)) from None
        from fastapi.responses import JSONResponse

        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    return router
