from __future__ import annotations

import json
import logging
import threading
import time
import uuid
import wave
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel


HOST = "127.0.0.1"
PORT = 8766
VERSION = "0.2.0"
ROOT = Path(__file__).resolve().parent
CONFIG_FILE = ROOT / "config.json"
MODEL_DIR = ROOT / "models" / "whisper"
LOG_DIR = ROOT / "logs"
WAV_FILE = LOG_DIR / "latest-player-speech.wav"
SAMPLE_RATE = 16000
BLOCK_SIZE = 480
try:
    CONFIG = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
except (OSError, json.JSONDecodeError):
    CONFIG = {}
INPUT_DEVICE = CONFIG.get("microphone_device")
WHISPER_MODEL = "base.en"
NIGHT_CITY_VOCABULARY = (
    "Cyberpunk 2077. Night City. V. Choom. Eddies. Cyberware. Braindance. "
    "Netrunner. Ripperdoc. NCPD. Arasaka. Militech. Aldecaldos. Afterlife. "
    "Watson. Kabuki. Japantown. Heywood. Pacifica. Dogtown. Maelstrom. "
    "Tyger Claws. Valentinos. Trauma Team. MaxTac."
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
LOCK = threading.Lock()
MODEL: WhisperModel | None = None
STREAM: sd.InputStream | None = None
FRAMES: list[np.ndarray] = []
SESSION_ID: str | None = None
STARTED_AT = 0.0


def audio_callback(indata: np.ndarray, frames: int, timing: object, status: object) -> None:
    if status:
        logging.warning("Microphone status: %s", status)
    with LOCK:
        if SESSION_ID is not None:
            FRAMES.append(indata[:, 0].copy())


def start_recording() -> dict[str, Any]:
    global STREAM, FRAMES, SESSION_ID, STARTED_AT
    with LOCK:
        if SESSION_ID is not None:
            return {"ok": False, "error": "already_recording"}
        FRAMES = []
        SESSION_ID = uuid.uuid4().hex
        STARTED_AT = time.perf_counter()
        session_id = SESSION_ID
    try:
        stream = sd.InputStream(
            samplerate=SAMPLE_RATE,
            blocksize=BLOCK_SIZE,
            device=INPUT_DEVICE,
            channels=1,
            dtype="int16",
            callback=audio_callback,
        )
        stream.start()
        with LOCK:
            STREAM = stream
        logging.info("Recording started session=%s", session_id)
        return {"ok": True, "session_id": session_id, "status": "recording"}
    except Exception:
        with LOCK:
            SESSION_ID = None
            STREAM = None
        raise


def finish_recording(transcribe: bool) -> dict[str, Any]:
    global STREAM, FRAMES, SESSION_ID, STARTED_AT
    with LOCK:
        session_id = SESSION_ID
        stream = STREAM
        started_at = STARTED_AT
        SESSION_ID = None
        STREAM = None
    if session_id is None:
        return {"ok": False, "error": "not_recording"}
    if stream is not None:
        stream.stop()
        stream.close()
    with LOCK:
        blocks = FRAMES
        FRAMES = []
    audio = np.concatenate(blocks) if blocks else np.zeros(0, dtype=np.int16)
    duration_ms = round(len(audio) / SAMPLE_RATE * 1000, 1)
    if not transcribe:
        logging.info("Recording cancelled session=%s duration_ms=%s", session_id, duration_ms)
        return {"ok": True, "status": "cancelled", "duration_ms": duration_ms}

    LOG_DIR.mkdir(exist_ok=True)
    with wave.open(str(WAV_FILE), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(SAMPLE_RATE)
        output.writeframes(audio.astype(np.int16).tobytes())

    transcription_started = time.perf_counter()
    segments, info = MODEL.transcribe(
        str(WAV_FILE),
        language="en",
        beam_size=1,
        best_of=1,
        vad_filter=True,
        condition_on_previous_text=False,
        initial_prompt=NIGHT_CITY_VOCABULARY,
    )
    segment_list = list(segments)
    text = " ".join(segment.text.strip() for segment in segment_list).strip()
    average_log_probability = (
        round(sum(segment.avg_logprob for segment in segment_list) / len(segment_list), 3)
        if segment_list else None
    )
    transcription_ms = round((time.perf_counter() - transcription_started) * 1000, 1)
    logging.info(
        "Transcribed session=%s duration_ms=%s transcription_ms=%s text=%r",
        session_id, duration_ms, transcription_ms, text,
    )
    return {
        "ok": bool(text),
        "status": "complete",
        "text": text,
        "duration_ms": duration_ms,
        "transcription_ms": transcription_ms,
        "language": info.language,
        "average_log_probability": average_log_probability,
        "session_id": session_id,
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format_string: str, *args: Any) -> None:
        logging.info("%s - %s", self.client_address[0], format_string % args)

    def send_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/health":
            with LOCK:
                recording = SESSION_ID is not None
            self.send_json({"status": "ok", "version": VERSION, "recording": recording})
            return
        self.send_json({"error": "not_found"}, HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        try:
            if self.path == "/record/start":
                self.send_json(start_recording())
            elif self.path == "/record/stop":
                result = finish_recording(True)
                self.send_json(result, HTTPStatus.OK if result.get("ok") else HTTPStatus.UNPROCESSABLE_ENTITY)
            elif self.path == "/record/cancel":
                self.send_json(finish_recording(False))
            else:
                self.send_json({"error": "not_found"}, HTTPStatus.NOT_FOUND)
        except Exception as exc:
            logging.exception("Speech request failed")
            self.send_json({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)


def main() -> None:
    global MODEL
    logging.info("Loading Whisper %s on CPU...", WHISPER_MODEL)
    MODEL = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8", download_root=str(MODEL_DIR))
    logging.info("Living Night City speech service v%s ready on http://%s:%s", VERSION, HOST, PORT)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
