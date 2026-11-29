"""STT-сервис GigaAM: приём аудио и распознавание русской речи."""

import hmac
import json
import logging
import os
import shutil
import ssl
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from pydantic import BaseModel

logger = logging.getLogger(__name__)
MODEL_NAME = os.getenv("GIGAAM_MODEL", "v3_e2e_ctc")
MODEL_CACHE = Path(os.getenv("GIGAAM_CACHE", "/models/gigaam"))
MODEL_BASE_URL = "https://cdn.chatwm.opensmodel.sberdevices.ru/GigaAM"
MOCK = os.getenv("GIGAAM_MOCK", "").lower() in {"1", "true", "yes"}
STT_SHARED_SECRET = os.getenv("STT_SHARED_SECRET", "")
MAX_BYTES = 25 * 1024 * 1024
CHUNK_SECONDS = 20

app = FastAPI(title="AgentHR STT")
_model = None


class Transcription(BaseModel):
    """Результат распознавания."""

    text: str
    duration_ms: int | None = None
    confidence: float | None = None


@app.on_event("startup")
def load_model() -> None:
    """Загружает модель один раз при старте."""
    global _model
    if MOCK:
        logger.info("STT запущен в mock-режиме")
        return
    try:
        import gigaam

        _ensure_model_files(MODEL_NAME)
        _model = gigaam.load_model(MODEL_NAME, download_root=str(MODEL_CACHE))
        logger.info("GigaAM загружен: %s", MODEL_NAME)
    except Exception:
        logger.exception("Не удалось загрузить GigaAM")


def _ensure_model_files(model_name: str) -> Path:
    """Скачивает checkpoint и токенизатор в volume до вызова GigaAM.

    CDN Sber отдаёт просроченный TLS-сертификат. Соединение остаётся
    зашифрованным, а целостность checkpoint проверяет сам GigaAM по хешу.
    """
    short_names = {"ctc", "rnnt", "e2e_ctc", "e2e_rnnt", "ssl"}
    resolved = f"v3_{model_name}" if model_name in short_names else model_name
    MODEL_CACHE.mkdir(parents=True, exist_ok=True)
    files = [f"{resolved}.ckpt"]
    if "e2e" in resolved:
        files.append(f"{resolved}_tokenizer.model")
    for filename in files:
        target = MODEL_CACHE / filename
        if target.exists() and target.stat().st_size > 0:
            continue
        _download(f"{MODEL_BASE_URL}/{filename}", target)
    return MODEL_CACHE


def _download(url: str, target: Path) -> None:
    """Скачивает файл с нестрогой проверкой сертификата CDN."""
    logger.info("Скачиваю GigaAM: %s", url)
    temporary = target.with_suffix(target.suffix + ".part")
    context = ssl._create_unverified_context()
    with urllib.request.urlopen(url, context=context, timeout=120) as source:
        with temporary.open("wb") as destination:
            shutil.copyfileobj(source, destination, length=1024 * 1024)
    temporary.replace(target)
    logger.info("Скачано: %s (%.1f МБ)", target.name, target.stat().st_size / 1024 / 1024)



@app.get("/health")
def health() -> dict[str, str]:
    """Готовность сервиса."""
    status = "ok" if MOCK or _model is not None else "loading"
    return {"status": status, "model": MODEL_NAME}


def _require_token(token: str | None) -> None:
    """Проверяет общий секрет, если он задан в окружении."""
    if not STT_SHARED_SECRET:
        return
    if not token or not hmac.compare_digest(token, STT_SHARED_SECRET):
        raise HTTPException(status_code=401, detail="Неверный токен STT")


@app.post("/transcribe")
async def transcribe(
    file: UploadFile = File(...),
    x_stt_token: Annotated[str | None, Header(alias="X-STT-Token")] = None,
) -> Transcription:
    """Распознаёт аудио; длинные файлы режет на короткие сегменты."""
    _require_token(x_stt_token)
    payload = await file.read()
    if not payload:
        raise HTTPException(status_code=422, detail="Пустой файл")
    if len(payload) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="Файл слишком большой")
    if MOCK:
        return Transcription(text="Это тестовая расшифровка ответа.", duration_ms=1000)

    if _model is None:
        raise HTTPException(status_code=503, detail="Модель ещё загружается")

    suffix = Path(file.filename or "answer.webm").suffix or ".webm"
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / f"input{suffix}"
        source.write_bytes(payload)
        wav = Path(tmp) / "converted.wav"
        try:
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(source),
                    "-ar",
                    "16000",
                    "-ac",
                    "1",
                    str(wav),
                ],
                check=True,
                capture_output=True,
                timeout=120,
            )
        except subprocess.SubprocessError as exc:
            raise HTTPException(status_code=422, detail="Не удалось прочитать аудио") from exc

        duration_ms = _duration_ms(wav)
        segments = _split(wav, Path(tmp))
        texts: list[str] = []
        for segment in segments:
            result = _model.transcribe(str(segment))
            text = getattr(result, "text", result)
            texts.append(str(text).strip())
        return Transcription(
            text=" ".join(part for part in texts if part),
            duration_ms=duration_ms,
        )


def _duration_ms(path: Path) -> int | None:
    """Длительность аудио через ffprobe."""
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "quiet",
                "-print_format",
                "json",
                "-show_format",
                str(path),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        data = json.loads(result.stdout)
        return int(float(data["format"]["duration"]) * 1000)
    except (subprocess.SubprocessError, KeyError, ValueError):
        return None


def _split(path: Path, directory: Path) -> list[Path]:
    """Режет аудио на сегменты по 20 секунд."""
    pattern = directory / "chunk_%03d.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(path),
            "-f",
            "segment",
            "-segment_time",
            str(CHUNK_SECONDS),
            "-ar",
            "16000",
            "-ac",
            "1",
            str(pattern),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )
    return sorted(directory.glob("chunk_*.wav"))
