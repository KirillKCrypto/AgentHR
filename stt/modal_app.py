"""Modal-обёртка STT-сервиса GigaAM.

Деплой из корня репозитория:

    modal secret create agenthr-stt STT_SHARED_SECRET=<секрет>
    modal deploy stt/modal_app.py

Проверка:

    modal app logs agenthr-stt
    curl https://<адрес-из-deploy>/health
"""

import os
from pathlib import Path

import modal

APP_NAME = "agenthr-stt"
MODEL_NAME = os.getenv("GIGAAM_MODEL", "v3_e2e_ctc")

# CPU-сборка torch: на Modal не нужен CUDA для GigaAM.
image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("ffmpeg", "git")
    .pip_install(
        "fastapi==0.115.6",
        "uvicorn[standard]==0.34.0",
        "python-multipart==0.0.20",
    )
    .pip_install(
        "torch",
        "torchaudio",
        index_url="https://download.pytorch.org/whl/cpu",
    )
    .run_commands(
        "git clone --depth 1 https://github.com/salute-developers/GigaAM.git /opt/GigaAM",
        "pip install -e '/opt/GigaAM[torch]'",
    )
    .add_local_dir(Path(__file__).parent, remote_path="/app")
    .env(
        {
            "GIGAAM_MODEL": MODEL_NAME,
            "GIGAAM_CACHE": "/models/gigaam",
            "PYTHONPATH": "/app",
        }
    )
)

# Модель скачивается один раз и переживает холодные старты.
volume = modal.Volume.from_name("agenthr-stt-models", create_if_missing=True)
modal_app = modal.App(APP_NAME)


@modal_app.function(
    image=image,
    cpu=2,
    memory=4096,
    timeout=900,
    scaledown_window=120,
    max_containers=1,
    volumes={"/models": volume},
    secrets=[modal.Secret.from_name("agenthr-stt")],
)
@modal.asgi_app()
def web():
    """Отдаёт существующее FastAPI-приложение из stt/app.py."""
    import sys

    sys.path.insert(0, "/app")
    from app import MODEL_NAME as app_model_name
    from app import _ensure_model_files
    from app import app as fastapi_app

    _ensure_model_files(app_model_name)
    volume.commit()
    return fastapi_app
