from __future__ import annotations

import json
import logging
import ssl
import threading
import time
import uuid
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from dialogue_backend import generate_dialogue, load_config
from npc_memory import prepare_context, remember_line
from tts_backend import synthesize_to_slot


HOST = "127.0.0.1"
PORT = 8765
VERSION = "0.7.2"
ROOT = Path(__file__).resolve().parent
LOG_DIR = ROOT / "logs"
REQUEST_LOG = LOG_DIR / "dialogue-requests.jsonl"
CERT_DIR = ROOT / "certificates"
CERT_FILE = CERT_DIR / "living-night-city-local.crt"
KEY_FILE = CERT_DIR / "living-night-city-local.key"

LOG_DIR.mkdir(exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.FileHandler(LOG_DIR / "server.log", encoding="utf-8"),
        logging.StreamHandler(),
    ],
)

JOBS: dict[str, dict[str, Any]] = {}
JOBS_LOCK = threading.Lock()
JOB_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="lnc-dialogue")
JOB_TTL_SECONDS = 300
STT_URL = "http://127.0.0.1:8766"


STATUS_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Living Night City Dialogue Server</title>
  <style>
    :root { color-scheme: dark; font-family: Inter, Segoe UI, sans-serif; }
    body { margin: 0; min-height: 100vh; display: grid; place-items: center;
           background: radial-gradient(circle at top, #173344, #071015 60%); }
    main { width: min(720px, calc(100% - 40px)); padding: 32px;
           border: 1px solid #2e6574; border-radius: 16px;
           background: rgba(7, 20, 26, .92); box-shadow: 0 20px 70px #0008; }
    h1 { margin: 0 0 8px; color: #67e8f9; }
    .online { display: inline-flex; align-items: center; gap: 8px; color: #86efac; }
    .dot { width: 10px; height: 10px; border-radius: 50%; background: #22c55e;
           box-shadow: 0 0 16px #22c55e; }
    code { color: #fde047; }
    button { margin-top: 16px; padding: 10px 14px; border: 1px solid #3b8294;
             border-radius: 8px; color: #e6fbff; background: #123541; cursor: pointer; }
    pre { white-space: pre-wrap; padding: 14px; border-radius: 8px; background: #02080b; }
  </style>
</head>
<body>
  <main>
    <div class="online"><span class="dot"></span>Server online</div>
    <h1>Living Night City</h1>
    <p>Local dialogue server <strong>v0.7.0 Resident Variety</strong></p>
    <p>Listening only on this PC at <code>https://127.0.0.1:8765</code>.</p>
    <p>Dialogue and Kokoro speech generation run on the configured AI PC.</p>
    <button id="test">Test dialogue endpoint</button>
    <pre id="result">Ready.</pre>
  </main>
  <script>
    document.querySelector("#test").onclick = async () => {
      const result = document.querySelector("#result");
      result.textContent = "Contacting server...";
      const submitted = await fetch("/dialogue", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          npc_name: "Browser Test NPC",
          record_id: "Character.Test",
          distance: 2.0
        })
      });
      const job = await submitted.json();
      result.textContent = JSON.stringify(job, null, 2);
      while (job.status === "pending" || job.status === "processing") {
        await new Promise(resolve => setTimeout(resolve, 250));
        const response = await fetch("/dialogue/" + job.job_id);
        Object.assign(job, await response.json());
        result.textContent = JSON.stringify(job, null, 2);
      }
    };
  </script>
</body>
</html>
"""


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def prune_jobs() -> None:
    cutoff = time.time() - JOB_TTL_SECONDS
    with JOBS_LOCK:
        expired = [
            job_id
            for job_id, job in JOBS.items()
            if float(job.get("created_epoch", 0)) < cutoff
        ]
        for job_id in expired:
            JOBS.pop(job_id, None)


def call_speech_service(path: str, timeout: float = 15.0) -> dict[str, Any]:
    request = urllib.request.Request(
        STT_URL + path,
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Speech service returned HTTP {exc.code}: {detail}") from exc


def create_dialogue_job(request_data: dict[str, Any], client: str) -> dict[str, Any]:
    entry = {"received_at": utc_timestamp(), "client": client, "context": request_data}
    with REQUEST_LOG.open("a", encoding="utf-8") as log_file:
        log_file.write(json.dumps(entry, ensure_ascii=False) + "\n")
    prune_jobs()
    job_id = uuid.uuid4().hex
    job = {
        "job_id": job_id,
        "status": "pending",
        "npc_name": str(request_data.get("npc_name") or "NPC"),
        "server_version": VERSION,
        "created_epoch": time.time(),
    }
    with JOBS_LOCK:
        JOBS[job_id] = job
    JOB_EXECUTOR.submit(run_dialogue_job, job_id, request_data)
    return {
        "job_id": job_id,
        "status": "pending",
        "npc_name": job["npc_name"],
        "player_text": request_data.get("player_text"),
        "server_version": VERSION,
    }


def run_dialogue_job(job_id: str, request_data: dict[str, Any]) -> None:
    # Close the game's submit connection before contacting Ollama.
    time.sleep(0.15)
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is None:
            return
        job["status"] = "processing"

    npc_name = str(request_data.get("npc_name") or "NPC")
    config = load_config()
    memory = prepare_context(request_data, int(config.get("memory_ttl_seconds", 900)))
    request_data = dict(request_data)
    request_data["npc_identity"] = memory["identity"]
    request_data["npc_memory"] = memory
    player_text = str(request_data.get("player_text") or "").strip()
    speech_confidence = request_data.get("speech_confidence")
    unclear_speech = (
        isinstance(speech_confidence, (int, float))
        and speech_confidence < float(config.get("speech_confidence_threshold", -0.65))
    )
    if player_text and not unclear_speech:
        remember_line(memory["identity"], "player", player_text)
    result = generate_dialogue(request_data)
    remember_line(memory["identity"], "npc", result["text"])
    tts_result = synthesize_to_slot(result["text"], config, job_id, request_data)
    play_audio = bool(tts_result.get("ok"))
    timings = result.get("timings") or {}
    response = {
        "job_id": job_id,
        "status": "complete",
        "request_id": f"lnc-{datetime.now().strftime('%Y%m%d%H%M%S%f')}",
        "text": result["text"],
        "audio_event": (
            "living_night_city_probe_greeting_v001"
            if play_audio
            else None
        ),
        "play_audio": play_audio,
        "tts": tts_result,
        "npc_name": npc_name,
        "npc_identity": memory["identity"],
        "resident_profile": memory["profile"],
        "encounter_number": memory["encounter_number"],
        "mode": result["mode"],
        "model": result["model"],
        "latency_ms": result["latency_ms"],
        "backend_error": result["backend_error"],
        "timings": result.get("timings"),
        "server_version": VERSION,
    }
    with JOBS_LOCK:
        if job_id in JOBS:
            JOBS[job_id].update(response)

    logging.info(
        "Dialogue job=%s generated mode=%s model=%s latency_ms=%s "
        "ollama_total_ms=%s load_ms=%s prompt_ms=%s generation_ms=%s "
        "prompt_tokens=%s generated_tokens=%s tokens_per_second=%s error=%s",
        job_id,
        result.get("mode"),
        result.get("model"),
        result.get("latency_ms"),
        timings.get("ollama_total_ms"),
        timings.get("load_ms"),
        timings.get("prompt_ms"),
        timings.get("generation_ms"),
        timings.get("prompt_tokens"),
        timings.get("generated_tokens"),
        timings.get("tokens_per_second"),
        result.get("backend_error"),
    )
    logging.info(
        "TTS job=%s engine=%s voice=%s group=%s latency_ms=%s duration_ms=%s "
        "sample_rate=%s channels=%s error=%s",
        job_id,
        tts_result.get("engine"),
        tts_result.get("voice"),
        tts_result.get("voice_group"),
        tts_result.get("latency_ms"),
        tts_result.get("duration_ms"),
        tts_result.get("sample_rate"),
        tts_result.get("channels"),
        tts_result.get("error"),
    )


class DialogueHandler(BaseHTTPRequestHandler):
    server_version = f"LivingNightCity/{VERSION}"

    def log_message(self, format_string: str, *args: Any) -> None:
        logging.info("%s - %s", self.client_address[0], format_string % args)

    def send_bytes(
        self,
        body: bytes,
        content_type: str,
        status: HTTPStatus = HTTPStatus.OK,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def send_json(
        self,
        payload: dict[str, Any],
        status: HTTPStatus = HTTPStatus.OK,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_bytes(body, "application/json; charset=utf-8", status)

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()

    def do_GET(self) -> None:
        if self.path == "/":
            self.send_bytes(STATUS_PAGE.encode("utf-8"), "text/html; charset=utf-8")
            return
        if self.path == "/health":
            self.send_json(
                {
                    "status": "ok",
                    "service": "living-night-city-dialogue",
                    "version": VERSION,
                    "time": utc_timestamp(),
                    "backend": load_config().get("backend"),
                    "model": load_config().get("model"),
                }
            )
            return
        if self.path.startswith("/dialogue/"):
            job_id = self.path.removeprefix("/dialogue/").split("?", 1)[0]
            prune_jobs()
            with JOBS_LOCK:
                job = dict(JOBS.get(job_id, {}))
            if not job:
                self.send_json({"error": "job_not_found"}, HTTPStatus.NOT_FOUND)
                return
            job.pop("created_epoch", None)
            self.send_json(job)
            return
        self.send_json({"error": "not_found"}, HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        if self.path == "/speech/start":
            try:
                self.send_json(call_speech_service("/record/start"))
            except Exception as exc:
                self.send_json({"ok": False, "error": str(exc)}, HTTPStatus.SERVICE_UNAVAILABLE)
            return
        if self.path == "/speech/cancel":
            try:
                self.send_json(call_speech_service("/record/cancel"))
            except Exception as exc:
                self.send_json({"ok": False, "error": str(exc)}, HTTPStatus.SERVICE_UNAVAILABLE)
            return
        if self.path not in ("/dialogue", "/speech/stop"):
            self.send_json({"error": "not_found"}, HTTPStatus.NOT_FOUND)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 64 * 1024:
                raise ValueError("Request body must be between 1 byte and 64 KiB")
            request_data = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(request_data, dict):
                raise ValueError("JSON body must be an object")
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            self.send_json(
                {"error": "invalid_request", "detail": str(exc)},
                HTTPStatus.BAD_REQUEST,
            )
            return

        if self.path == "/speech/stop":
            try:
                speech = call_speech_service("/record/stop")
            except Exception as exc:
                self.send_json({"error": "speech_service_failed", "detail": str(exc)}, HTTPStatus.SERVICE_UNAVAILABLE)
                return
            player_text = str(speech.get("text") or "").strip()
            if not player_text:
                self.send_json({"error": "no_speech_recognized", "speech": speech}, HTTPStatus.UNPROCESSABLE_ENTITY)
                return
            request_data["player_text"] = player_text
            request_data["speech_confidence"] = speech.get("average_log_probability")
            request_data["speech_timings"] = {
                "recorded_ms": speech.get("duration_ms"),
                "transcription_ms": speech.get("transcription_ms"),
            }
            logging.info("Player speech recognized text=%r timings=%s", player_text, request_data["speech_timings"])

        response = create_dialogue_job(request_data, self.client_address[0])
        self.send_json(response, HTTPStatus.ACCEPTED)


def main() -> None:
    if not CERT_FILE.exists() or not KEY_FILE.exists():
        raise SystemExit(
            "HTTPS certificate not found. Run Setup Living Night City Certificate.bat first."
        )

    server = ThreadingHTTPServer((HOST, PORT), DialogueHandler)
    tls_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls_context.minimum_version = ssl.TLSVersion.TLSv1_2
    tls_context.load_cert_chain(certfile=CERT_FILE, keyfile=KEY_FILE)
    server.socket = tls_context.wrap_socket(server.socket, server_side=True)
    logging.info(
        "Living Night City dialogue server v%s listening at https://%s:%s",
        VERSION,
        HOST,
        PORT,
    )
    config = load_config()
    if bool(config.get("warmup_on_start", True)):
        logging.info("Warming Ollama model %s on the configured AI PC...", config.get("model"))
        warmup = generate_dialogue({
            "npc_name": "Warmup",
            "record_id": "Character.Warmup",
            "appearance": "server_startup",
        })
        logging.info(
            "Warmup complete mode=%s latency_ms=%s timings=%s error=%s",
            warmup.get("mode"),
            warmup.get("latency_ms"),
            warmup.get("timings"),
            warmup.get("backend_error"),
        )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logging.info("Shutdown requested")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()







