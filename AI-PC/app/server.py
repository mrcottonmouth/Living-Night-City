from __future__ import annotations

import io
import json
import logging
import os
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import soundfile as sf
import onnxruntime as ort

# kokoro-onnx reads this setting while constructing its ONNX session.
CONFIG_PREVIEW = json.loads((Path(__file__).resolve().parent / "config.json").read_text(encoding="utf-8-sig"))
EXECUTION_PROVIDER = str(CONFIG_PREVIEW.get("execution_provider", "CPUExecutionProvider"))
if EXECUTION_PROVIDER == "CUDAExecutionProvider":
    ort.preload_dlls(directory="")
    os.environ["ONNX_PROVIDER"] = EXECUTION_PROVIDER

from kokoro_onnx import Kokoro

VERSION = "0.2.0"
ROOT = Path(__file__).resolve().parent
CONFIG_FILE = ROOT / "config.json"
LOG_DIR = ROOT / "logs"
LOG_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.FileHandler(LOG_DIR / "tts-server.log", encoding="utf-8"),
        logging.StreamHandler(),
    ],
)


def load_config() -> dict[str, Any]:
    return json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))


CONFIG = load_config()
MODEL_PATH = ROOT / str(CONFIG["model"])
VOICES_PATH = ROOT / str(CONFIG["voices"])

logging.info("Loading Kokoro model %s", MODEL_PATH)
MODEL = Kokoro(str(MODEL_PATH), str(VOICES_PATH))
MODEL_LOCK = threading.Lock()
AVAILABLE_VOICES = MODEL.get_voices()
ACTIVE_PROVIDERS = MODEL.sess.get_providers()
logging.info("Kokoro ready with %s voices; providers=%s", len(AVAILABLE_VOICES), ACTIVE_PROVIDERS)


class TTSHandler(BaseHTTPRequestHandler):
    server_version = f"LivingNightCityTTS/{VERSION}"

    def log_message(self, format_string: str, *args: Any) -> None:
        logging.info("%s - %s", self.client_address[0], format_string % args)

    def send_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/health":
            self.send_json({
                "status": "ok",
                "service": "living-night-city-tts",
                "version": VERSION,
                "engine": "kokoro-onnx",
                "providers": ACTIVE_PROVIDERS,
                "default_voice": CONFIG["default_voice"],
                "voice_count": len(AVAILABLE_VOICES),
            })
            return
        if self.path == "/voices":
            self.send_json({"voices": AVAILABLE_VOICES})
            return
        self.send_json({"error": "not_found"}, HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        if self.path != "/synthesize":
            self.send_json({"error": "not_found"}, HTTPStatus.NOT_FOUND)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 16 * 1024:
                raise ValueError("Request body must be between 1 byte and 16 KiB")
            request = json.loads(self.rfile.read(length).decode("utf-8"))
            text = str(request.get("text") or "").strip()
            if not text or len(text) > 500:
                raise ValueError("text must contain between 1 and 500 characters")
            voice = str(request.get("voice") or CONFIG["default_voice"])
            if voice not in AVAILABLE_VOICES:
                raise ValueError(f"Unknown voice: {voice}")
            speed = float(request.get("speed", CONFIG["default_speed"]))
            speed = max(0.7, min(1.4, speed))
        except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            self.send_json({"error": "invalid_request", "detail": str(exc)}, HTTPStatus.BAD_REQUEST)
            return

        started = time.perf_counter()
        try:
            with MODEL_LOCK:
                samples, sample_rate = MODEL.create(
                    text,
                    voice=voice,
                    speed=speed,
                    lang=str(CONFIG.get("language", "en-us")),
                )
            audio = io.BytesIO()
            sf.write(audio, samples, sample_rate, format="WAV", subtype="PCM_16")
            body = audio.getvalue()
            latency_ms = round((time.perf_counter() - started) * 1000, 1)
            duration_ms = round(len(samples) / float(sample_rate) * 1000, 1)
            logging.info(
                "Synthesized voice=%s chars=%s latency_ms=%s duration_ms=%s",
                voice, len(text), latency_ms, duration_ms,
            )
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-TTS-Engine", "kokoro-onnx")
            self.send_header("X-TTS-Voice", voice)
            self.send_header("X-TTS-Latency-Ms", str(latency_ms))
            self.send_header("X-Audio-Duration-Ms", str(duration_ms))
            self.send_header("X-Audio-Sample-Rate", str(sample_rate))
            self.end_headers()
            self.wfile.write(body)
        except Exception as exc:
            logging.exception("Synthesis failed")
            self.send_json(
                {"error": "synthesis_failed", "detail": f"{type(exc).__name__}: {exc}"},
                HTTPStatus.INTERNAL_SERVER_ERROR,
            )


def main() -> None:
    host = str(CONFIG.get("host", "0.0.0.0"))
    port = int(CONFIG.get("port", 8770))
    server = ThreadingHTTPServer((host, port), TTSHandler)
    logging.info("Living Night City TTS v%s listening at http://%s:%s", VERSION, host, port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logging.info("Shutdown requested")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
