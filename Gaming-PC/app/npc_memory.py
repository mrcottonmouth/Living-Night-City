from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
STATE_DIR = ROOT / "state"
STATE_FILE = STATE_DIR / "npc-memory.json"
LOCK = threading.Lock()
STATE: dict[str, dict[str, Any]] = {}
PROFILE_VERSION = 2

TEMPERAMENTS = (
    "cheerful", "curious", "calm", "playful", "confident", "thoughtful",
    "energetic", "easygoing", "earnest", "observant", "pragmatic",
    "reserved", "impatient", "wary", "weary", "hot-tempered",
)
STYLES = (
    "friendly and casual", "dryly funny", "animated and expressive",
    "warm but concise", "earnest and direct", "playfully teasing",
    "polished and articulate", "curious and conversational",
    "blunt without being hostile", "laid-back and colorful",
    "thoughtful and understated", "fast-talking and enthusiastic",
)
INTERESTS = (
    "street food", "music and nightlife", "cars and bikes", "new cyberware",
    "fashion and personal style", "braindances", "local sports",
    "friends and family", "pets and urban wildlife", "photography",
    "city architecture", "street art", "small business ideas",
    "neighborhood gossip", "old Night City stories", "tech and gadgets",
    "weekend plans", "a recent personal win", "travel beyond the city",
    "finding good places to relax",
)
OUTLOOKS = (
    "optimistic survivor", "content with the little things", "ambitious",
    "excited by change", "practical but hopeful", "independent-minded",
    "romantic beneath a tough exterior", "cautious realist",
    "restless skeptic", "cynical but not cruel",
)
SOCIAL_STANCES = (
    "welcomes harmless small talk", "friendly once acknowledged",
    "likes meeting unusual people", "polite but initially reserved",
    "curious about the player", "enjoys trading jokes",
    "comfortable chatting with strangers", "brief but respectful",
    "slow to trust but not automatically hostile", "easily distracted",
)
HUMOR_STYLES = (
    "lighthearted", "deadpan", "playful", "self-deprecating",
    "observational", "mischievous", "rare but sincere", "straight-faced",
)
LIFE_MODES = (
    "getting by with practiced resilience", "chasing the next opportunity",
    "protecting a few small comforts", "living for tonight",
    "focused on friends and chosen family", "keeping their head down",
    "trying to make something of themselves", "enjoying the city's chaos",
    "burned out but functional", "restless and overcaffeinated",
    "riding a streak of recent luck", "trying to stay out of trouble",
    "wired on street stimulants", "chemically mellow",
    "coming off a long shift", "taking the day as it comes",
)
CONVERSATION_IMPULSES = (
    "make a casual observation about the immediate moment",
    "share a small upbeat thought",
    "offer a harmless joke or playful remark",
    "mention something interesting noticed nearby",
    "briefly reveal an ordinary personal interest",
    "sound pleasantly distracted by current plans",
    "give a confident opinion about something mundane",
    "tell the fragment of a tiny everyday anecdote",
    "be curious without interrogating the player",
    "acknowledge the player in a relaxed way",
    "express anticipation about something enjoyable",
    "respond with calm practicality",
)


def _load() -> None:
    global STATE
    try:
        loaded = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            STATE = loaded
    except (OSError, json.JSONDecodeError):
        STATE = {}


def _save() -> None:
    STATE_DIR.mkdir(exist_ok=True)
    temporary = STATE_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(STATE, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(STATE_FILE)


def identity_key(context: dict[str, Any]) -> str:
    """Identify a recurring resident by game template, deliberately sharing duplicates."""
    appearance = str(context.get("appearance") or "unknown").strip().lower()
    record = str(context.get("record_id") or "unknown").strip().lower()
    entity_hash = str(context.get("entity_hash") or "").strip().lower()
    raw = "|".join((appearance, record, entity_hash))
    return "resident-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _pick(seed: bytes, offset: int, choices: tuple[str, ...]) -> str:
    return choices[seed[offset] % len(choices)]


def _role(context: dict[str, Any]) -> str:
    clues = " ".join(
        str(context.get(k) or "").lower()
        for k in ("npc_name", "record_id", "appearance", "affiliation")
    )
    if any(word in clues for word in ("vendor", "food", "bartender", "merchant")):
        return "street vendor"
    if any(word in clues for word in ("police", "ncpd", "officer")):
        return "police officer"
    if any(word in clues for word in ("gang", "tyger", "maelstrom", "valentino", "sixthstreet")):
        return "gang-affiliated local"
    if any(word in clues for word in ("aldecaldo", "nomad")):
        return "nomad resident"
    if "mechanic" in clues:
        return "local mechanic"
    if any(word in clues for word in ("junkie", "addict")):
        return "chemically impaired street resident"
    if any(word in clues for word in ("homeless", "unhoused")):
        return "unhoused resident"
    if any(word in clues for word in ("musician", "guitar")):
        return "street musician"
    if any(word in clues for word in ("worker", "corpo", "business")):
        return "working resident"
    return "ordinary Night City resident"


def _build_profile(context: dict[str, Any], seed: bytes) -> dict[str, str]:
    return {
        "role": _role(context),
        "temperament": _pick(seed, 0, TEMPERAMENTS),
        "speaking_style": _pick(seed, 1, STYLES),
        "favorite_subject": _pick(seed, 2, INTERESTS),
        "outlook": _pick(seed, 3, OUTLOOKS),
        "social_stance": _pick(seed, 4, SOCIAL_STANCES),
        "humor_style": _pick(seed, 5, HUMOR_STYLES),
        "life_mode": _pick(seed, 6, LIFE_MODES),
        "attitude_to_player": "unfamiliar",
    }


def prepare_context(context: dict[str, Any], history_ttl_seconds: int = 900) -> dict[str, Any]:
    now = time.time()
    key = identity_key(context)
    seed = hashlib.sha256(key.encode("utf-8")).digest()
    with LOCK:
        card = STATE.get(key)
        if card is None:
            card = {
                "identity": key,
                "profile_version": PROFILE_VERSION,
                "profile": _build_profile(context, seed),
                "encounters": 0,
                "history": [],
            }
            STATE[key] = card
        elif int(card.get("profile_version", 1)) < PROFILE_VERSION:
            previous_attitude = str(
                card.get("profile", {}).get("attitude_to_player") or "unfamiliar"
            )
            card["profile"] = _build_profile(context, seed)
            card["profile"]["attitude_to_player"] = previous_attitude
            card["profile_version"] = PROFILE_VERSION

        card["encounters"] = int(card.get("encounters", 0)) + 1
        encounters = card["encounters"]
        card["profile"]["attitude_to_player"] = (
            "recognizes the player" if encounters >= 2 else "unfamiliar"
        )
        history = [
            item for item in card.get("history", [])
            if now - float(item.get("epoch", 0)) <= history_ttl_seconds
        ][-4:]
        card["history"] = history
        card["last_seen_epoch"] = now
        impulse_index = (seed[7] + encounters - 1) % len(CONVERSATION_IMPULSES)
        _save()
        return {
            "identity": key,
            "profile": dict(card["profile"]),
            "encounter_number": encounters,
            "conversation_impulse": CONVERSATION_IMPULSES[impulse_index],
            "recent_conversation": [
                {"speaker": item.get("speaker", "npc"), "text": item.get("text", "")}
                for item in history
            ],
        }


def remember_line(identity: str, speaker: str, text: str) -> None:
    if not identity or not text:
        return
    with LOCK:
        card = STATE.get(identity)
        if card is None:
            return
        history = list(card.get("history", []))
        history.append({"speaker": speaker, "text": text, "epoch": time.time()})
        card["history"] = history[-8:]
        _save()


_load()
