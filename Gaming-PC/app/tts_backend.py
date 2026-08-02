from __future__ import annotations

import base64
import hashlib
import json
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
SAPI_SCRIPT = ROOT / "synthesize_sapi.ps1"
CACHE_DIR = ROOT / "audio-cache"


def _audio_details(path: Path) -> dict[str, Any]:
    with wave.open(str(path), "rb") as audio:
        return {
            "duration_ms": round(audio.getnframes() / float(audio.getframerate()) * 1000, 1),
            "sample_rate": audio.getframerate(),
            "channels": audio.getnchannels(),
        }


def _stable_voice(context: dict[str, Any], config: dict[str, Any]) -> tuple[str, str]:
    appearance = str(context.get("appearance") or "").lower()
    record_id = str(context.get("record_id") or "")
    # Cyberpunk crowd appearances commonly encode woman/man body types as
    # WA/WB and MA/MB. Preserve record capitalization: lowercasing the record
    # "LowlifeMale" would misleadingly produce the substring "female".
    if any(marker in appearance for marker in ("_wa_", "_wb_")):
        group = "female"
    elif any(marker in appearance for marker in ("_ma_", "_mb_")):
        group = "male"
    elif "Woman" in record_id or "Female" in record_id:
        group = "female"
    elif "Man" in record_id or "Male" in record_id:
        group = "male"
    else:
        group = "neutral"

    defaults = {
        "female": ["af_bella", "af_heart", "af_nicole", "af_sarah", "af_sky"],
        "male": ["am_adam", "am_echo", "am_eric", "am_fenrir", "am_liam", "am_michael", "am_onyx"],
        "neutral": ["af_heart", "af_sky", "am_echo", "am_liam"],
    }
    configured = config.get("kokoro_voice_groups") or {}
    voices = configured.get(group) or defaults[group]
    stable_id = str(context.get("npc_identity") or "") or "|".join((
        str(context.get("entity_hash") or context.get("npc_name") or ""),
        str(context.get("appearance") or ""),
        str(context.get("record_id") or ""),
    ))
    digest = hashlib.sha256(stable_id.encode("utf-8")).digest()
    return str(voices[int.from_bytes(digest[:4], "big") % len(voices)]), group


def _synthesize_kokoro(
    text: str,
    config: dict[str, Any],
    output_path: Path,
    voice: str,
    voice_group: str,
) -> dict[str, Any]:
    started = time.perf_counter()
    endpoint = str(config.get("kokoro_url") or "").rstrip("/") + "/synthesize"
    payload = json.dumps({
        "text": text,
        "voice": voice,
        "speed": float(config.get("kokoro_speed", 1.05)),
    }).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(
            request,
            timeout=float(config.get("kokoro_timeout_seconds", 12)),
        ) as response:
            body = response.read()
            output_path.write_bytes(body)
            details = _audio_details(output_path)
            return {
                "ok": True,
                "engine": "kokoro_onnx",
                "voice": response.headers.get("X-TTS-Voice", voice),
                "voice_group": voice_group,
                "latency_ms": round((time.perf_counter() - started) * 1000, 1),
                "remote_latency_ms": response.headers.get("X-TTS-Latency-Ms"),
                **details,
                "error": None,
            }
    except (OSError, ValueError, wave.Error, urllib.error.URLError) as exc:
        return {
            "ok": False,
            "engine": "kokoro_onnx",
            "voice": voice,
            "voice_group": voice_group,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "duration_ms": None,
            "error": f"{type(exc).__name__}: {exc}",
        }


def _synthesize_sapi(text: str, config: dict[str, Any], output_path: Path) -> dict[str, Any]:
    started = time.perf_counter()
    encoded_text = base64.b64encode(text.encode("utf-8")).decode("ascii")
    command = [
        "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", str(SAPI_SCRIPT), "-TextBase64", encoded_text,
        "-OutputPath", str(output_path),
        "-VoiceName", str(config.get("tts_voice") or "Microsoft Zira Desktop"),
        "-Rate", str(int(config.get("tts_rate", 1))),
        "-Volume", str(int(config.get("tts_volume", 100))),
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=float(config.get("tts_timeout_seconds", 10)),
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "Unknown SAPI error").strip()
            raise RuntimeError(detail)
        return {
            "ok": True,
            "engine": "windows_sapi",
            "voice": str(config.get("tts_voice") or "Microsoft Zira Desktop"),
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            **_audio_details(output_path),
            "error": None,
        }
    except (OSError, RuntimeError, subprocess.SubprocessError, wave.Error) as exc:
        return {
            "ok": False,
            "engine": "windows_sapi",
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "duration_ms": None,
            "error": f"{type(exc).__name__}: {exc}",
        }


def synthesize_to_slot(
    text: str,
    config: dict[str, Any],
    job_id: str,
    npc_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not bool(config.get("tts_enabled", False)):
        return {"ok": False, "engine": None, "latency_ms": 0.0,
                "duration_ms": None, "error": "TTS disabled"}

    slot_value = str(config.get("audio_slot_path") or "").strip()
    if not slot_value:
        return {"ok": False, "engine": None, "latency_ms": 0.0,
                "duration_ms": None, "error": "audio_slot_path is not configured"}
    slot_path = Path(slot_value)
    if not slot_path.parent.exists():
        return {"ok": False, "engine": None, "latency_ms": 0.0,
                "duration_ms": None, "error": f"Audio slot folder not found: {slot_path.parent}"}

    CACHE_DIR.mkdir(exist_ok=True)
    temporary_path = CACHE_DIR / f"{job_id}.wav"
    primary_error = None
    try:
        if bool(config.get("kokoro_enabled", True)):
            voice, voice_group = _stable_voice(npc_context or {}, config)
            result = _synthesize_kokoro(text, config, temporary_path, voice, voice_group)
            if result["ok"]:
                shutil.copyfile(temporary_path, slot_path)
                result["fallback_used"] = False
                return result
            primary_error = result.get("error")

        if bool(config.get("sapi_fallback_enabled", True)):
            result = _synthesize_sapi(text, config, temporary_path)
            result["fallback_used"] = True
            result["primary_error"] = primary_error
            if result["ok"]:
                shutil.copyfile(temporary_path, slot_path)
            return result

        return {"ok": False, "engine": "kokoro_onnx", "latency_ms": 0.0,
                "duration_ms": None, "fallback_used": False, "error": primary_error}
    finally:
        try:
            temporary_path.unlink(missing_ok=True)
        except OSError:
            pass
