# Living Night City Architecture

## Request path

```text
Cyberpunk NPC target and game context
               |
               v
CET/redscript LivingNightCityProbe
               |
               v
Gaming PC dialogue coordinator (HTTPS 127.0.0.1:8765)
       |                              |
       |                              +--> persistent NPC identity and memory
       v
AI PC Ollama (LAN 11434) --> generated line
       |
       v
AI PC Kokoro/CUDA (LAN 8770) --> generated WAV
       |
       v
Gaming PC Audioware slot --> spatial NPC playback and expression
```

For player speech, the mod starts and stops the gaming PC speech service on port
`8766`. Whisper transcribes the recording, and the transcript joins the same
dialogue request before the NPC reply is generated.

## Design decisions

- The Cyberpunk mod is lightweight and backend-agnostic.
- Heavy LLM and voice work runs on a separate GPU computer.
- Dialogue submission and result polling are separated so the game does not block.
- NPC cards use stable game-derived identity keys; repeated character templates may
  intentionally share a resident identity.
- Voice selection is stable per resident and constrained by inferred presentation.
- Short-term memory keeps successive lines coherent without attempting to rewrite quests.
- Generated dialogue cannot grant items, quests, money, or mechanical advantages.
- Audioware supplies spatial playback; AMM expression assets provide randomized visual speech.

## Main components

### Gaming-PC application

- `server.py` - HTTPS request API, asynchronous jobs, orchestration, and audio delivery.
- `dialogue_backend.py` - prompt construction and Ollama communication.
- `npc_memory.py` - resident cards, encounter state, and recent conversation memory.
- `stt_service.py` - local microphone recording and faster-whisper transcription.
- `tts_backend.py` - Kokoro requests, voice selection, WAV handling, and SAPI fallback.
- `generate_certificate.py` - machine-local loopback certificate creation.

### AI-PC application

- Ollama with `qwen3.5:4b` - dialogue generation.
- Kokoro ONNX server - speech synthesis.
- CUDA Execution Provider - RTX acceleration with CPU fallback.

### Cyberpunk integration

- CET supplies the user binding and runtime game access.
- redscript identifies the viewed NPC, supplies game context, and polls dialogue jobs.
- Audioware plays the generated WAV from the selected NPC.
- AMM Expressions Overhaul supplies facial animations selected during playback.

## Extension points

The coordinator boundary makes it possible to add ambient conversations, automatic
event reactions, other OpenAI-compatible model servers, alternative TTS engines,
longer named-character memory, or richer district and scanner context without
embedding those systems inside the game process.
