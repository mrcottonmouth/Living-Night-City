from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
CONFIG_FILE = ROOT / "config.json"

DEFAULT_CONFIG: dict[str, Any] = {
    "backend": "ollama",
    "ollama_url": "http://127.0.0.1:11434",
    "model": "qwen3.5:4b",
    "timeout_seconds": 20,
    "keep_alive": "30m",
    "temperature": 0.9,
    "top_p": 0.9,
    "max_tokens": 48,
    "context_window": 2048,
    "speech_confidence_threshold": -0.65,
    "fallback_enabled": True,
}

SYSTEM_PROMPT = """You are improvising one ambient NPC in Cyberpunk 2077's Night City.
Reply as the NPC, not as an assistant. Produce exactly one complete natural sentence, ideally 5-14 words and never more than 20 words.
Use the NPC type and appearance as characterization clues. Sound streetwise and grounded in Night City, but do not force slang into every line.
Night City residents are emotionally diverse, not uniformly miserable or hostile. Faithfully reflect the supplied temperament, outlook, social stance, humor, and speaking style.
Night City is harsh, but its residents are still living: adapting, hustling, laughing, using, loving, planning, and finding small pleasures. Let hardship remain background pressure rather than every conversation's subject. Upbeat characters should sound resilient and streetwise, never naively sunny.
Only portray intoxication or drug effects when life_mode specifically supports it, and keep the portrayal subtle rather than announcing it directly.
Treat favorite_subject as optional character flavor, not a topic that must appear in every line. When there is no player speech or active conversation, use conversation_impulse for variety.
Do not return to the favorite subject in consecutive replies unless the player explicitly continues it. Let conversations move naturally instead of forcing a profile trait.
Do not default to rent, debt, bills, exhaustion, corporate oppression, gang danger, or general pessimism unless the player, profile, or recent conversation specifically makes it relevant.
Never narrate actions. Never use quotation marks, labels, stage directions, markdown, or explanations.
Do not invent named bars, shops, gangs, landmarks, products, or public figures; keep incidental references generic unless supplied in context.
Do not invent visible surroundings, directions, prices, inventory, possessions, past meetings, or local events that are absent from the supplied context. When you lack a fact, be subjective, uncertain, or simply say you do not know.
Do not offer quests, items, money, secret information, or gameplay mechanics. Do not claim to be a named story character unless the supplied name is specific.
The player has approached you. You do not know the player's name, so never call them V.
Follow the supplied resident profile consistently. If recent conversation exists, continue or naturally develop it instead of restarting, repeating a greeting, or contradicting yourself.
If player speech is supplied and makes sense, answer it directly while staying in character. If it is garbled, fragmentary, contradictory, or semantically unclear, never guess what it means: ask one brief in-character clarification such as "Come again?" or "Didn't catch that."
A returning resident may recognize the player, but never invent shared events not present in the history."""


def load_config() -> dict[str, Any]:
    config = dict(DEFAULT_CONFIG)
    if CONFIG_FILE.exists():
        try:
            # utf-8-sig accepts both ordinary UTF-8 and Windows files saved
            # with a UTF-8 byte-order marker.
            loaded = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
            if isinstance(loaded, dict):
                config.update(loaded)
        except (OSError, json.JSONDecodeError):
            pass
    return config


def clean_line(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"\*[^*]{0,120}\*", "", text)
    text = text.replace("\r", " ").replace("\n", " ")
    text = re.sub(r"^(NPC|Assistant|Response)\s*:\s*", "", text.strip(), flags=re.IGNORECASE)
    text = text.strip(" \t\"'`“”")
    text = re.sub(r"\s+", " ", text)
    # Models occasionally address the player as the canonical name despite the
    # prompt. Handle common forms without damaging words containing the letter.
    text = re.sub(r"(?i),\s*V(?=[.!?,]|$)", "", text)
    text = re.sub(r"(?i)^V,\s*", "", text)
    text = re.sub(r"(?i)\bV's\b", "your", text)
    text = re.sub(r"(?i)\bV looks\b", "you look", text)
    words = text.split()
    if len(words) > 20:
        text = " ".join(words[:20]).rstrip(".,;:!?") + "."
    return text[:220].strip()


def contextual_fallback(context: dict[str, Any]) -> str:
    record = str(context.get("record_id", "")).lower()
    name = str(context.get("npc_name") or "NC Resident").lower()
    appearance = str(context.get("appearance", "")).lower()
    if "police" in record or "officer" in name or "ncpd" in appearance:
        return "Keep moving. Nothing here needs your attention."
    if "vendor" in name or "vendor" in appearance or "food" in record:
        return "You buying something, or just blocking the regulars?"
    if "junk" in name or "junk" in record:
        return "If it still sparks, I can probably find a buyer."
    if "sexworker" in record or "prostitute" in appearance:
        return "Looking's free, choom. My time isn't."
    return "You need something, or are you just sightseeing?"


def compact_model_context(context: dict[str, Any]) -> dict[str, Any]:
    record = str(context.get("record_id") or "Unknown")
    record_match = re.search(r"\[\[\s*(Character\.[^\]\s]+)", record)
    if record_match:
        record = record_match.group(1)

    compact: dict[str, Any] = {
        "npc_name": str(context.get("npc_name") or "NC Resident"),
        "npc_type": record,
        "appearance": str(context.get("appearance") or "Unknown"),
        "situation": "The player has approached and looked at this NPC.",
    }
    affiliation = str(context.get("affiliation") or "").strip()
    if affiliation and affiliation.lower() not in ("unavailable", "unknown", "none"):
        compact["affiliation"] = affiliation[:120]
    for field in ("district", "subdistrict", "location", "time_of_day"):
        value = context.get(field)
        if value not in (None, "", "Unknown"):
            compact[field] = str(value)[:120]
    memory = context.get("npc_memory")
    if isinstance(memory, dict):
        compact["resident_profile"] = memory.get("profile")
        compact["encounter_number"] = memory.get("encounter_number")
        compact["conversation_impulse"] = memory.get("conversation_impulse")
        history = memory.get("recent_conversation")
        if isinstance(history, list) and history:
            compact["recent_conversation"] = history[-4:]
    player_text = str(context.get("player_text") or "").strip()
    if player_text:
        compact["player_just_said"] = player_text[:300]
    distance = context.get("distance")
    if isinstance(distance, (int, float)):
        compact["distance_meters"] = round(float(distance), 1)
    return compact

def generate_dialogue(context: dict[str, Any]) -> dict[str, Any]:
    config = load_config()
    started = time.perf_counter()
    backend = str(config.get("backend", "ollama")).lower()

    speech_confidence = context.get("speech_confidence")
    if isinstance(speech_confidence, (int, float)) and speech_confidence < float(
        config.get("speech_confidence_threshold", -0.65)
    ):
        return {
            "text": "Sorry, didn't catch that—come again?",
            "mode": "unclear_speech",
            "model": None,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "backend_error": None,
        }

    if backend != "ollama":
        return {
            "text": contextual_fallback(context),
            "mode": "contextual_fallback",
            "model": None,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "backend_error": None,
        }

    model_context = compact_model_context(context)
    user_prompt = "Relevant NPC context:\n" + json.dumps(model_context, ensure_ascii=False)
    request_payload = {
        "model": str(config["model"]),
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        "stream": False,
        "think": False,
        "keep_alive": config.get("keep_alive", "30m"),
        "options": {
            "temperature": float(config.get("temperature", 0.9)),
            "top_p": float(config.get("top_p", 0.9)),
            "num_predict": int(config.get("max_tokens", 48)),
            "num_ctx": int(config.get("context_window", 2048)),
            "repeat_penalty": 1.12,
        },
    }
    url = str(config["ollama_url"]).rstrip("/") + "/api/chat"
    request = urllib.request.Request(
        url,
        data=json.dumps(request_payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=float(config.get("timeout_seconds", 20))) as response:
            payload = json.loads(response.read().decode("utf-8"))
        text = clean_line(str(payload.get("message", {}).get("content", "")))
        if not text:
            raise ValueError("Ollama returned empty dialogue")
        player_text = str(context.get("player_text") or "").strip().lower()
        asks_for_directions = bool(re.search(
            r"\b(where is|where's|which way|how (?:do|can) i get|directions? to)\b",
            player_text,
        ))
        has_location_context = any(
            context.get(field) not in (None, "", "Unknown", "Unavailable")
            for field in ("district", "subdistrict", "location")
        )
        if asks_for_directions and not has_location_context:
            text = "Couldn't tell you—ask somebody who knows this block."
        load_ms = round(float(payload.get("load_duration", 0)) / 1_000_000, 1)
        prompt_ms = round(float(payload.get("prompt_eval_duration", 0)) / 1_000_000, 1)
        generation_ms = round(float(payload.get("eval_duration", 0)) / 1_000_000, 1)
        total_ms = round(float(payload.get("total_duration", 0)) / 1_000_000, 1)
        prompt_tokens = int(payload.get("prompt_eval_count", 0) or 0)
        generated_tokens = int(payload.get("eval_count", 0) or 0)
        tokens_per_second = (
            round(generated_tokens / (generation_ms / 1000), 1)
            if generation_ms > 0 else 0.0
        )
        return {
            "text": text,
            "mode": "ollama",
            "model": str(config["model"]),
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "backend_error": None,
            "timings": {
                "ollama_total_ms": total_ms,
                "load_ms": load_ms,
                "prompt_ms": prompt_ms,
                "generation_ms": generation_ms,
                "prompt_tokens": prompt_tokens,
                "generated_tokens": generated_tokens,
                "tokens_per_second": tokens_per_second,
            },
        }
    except (OSError, ValueError, KeyError, json.JSONDecodeError, urllib.error.URLError) as exc:
        if not bool(config.get("fallback_enabled", True)):
            raise
        return {
            "text": contextual_fallback(context),
            "mode": "contextual_fallback",
            "model": str(config.get("model")),
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "backend_error": f"{type(exc).__name__}: {exc}",
        }



