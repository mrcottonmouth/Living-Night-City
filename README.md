# Living Night City 0.8.0

Living Night City gives ordinary Cyberpunk 2077 NPCs generated dialogue and
spoken voices. NPCs retain stable resident personalities, remember recent
encounters, react to player speech, look toward V, and use varied talking
expressions while their spatial audio plays in the game world.

The system is local and does not require a cloud API key.

> **Experimental and unsupported:** This is a personal reference implementation
> shared as-is. It was tested only on the documented two-PC configuration. No
> installation support, hardware compatibility, or future game-version updates
> are promised. You are welcome to study, fork, and adapt it.

## Current installation

| Computer | Responsibility | Permanent folder |
|---|---|---|
| Gaming PC | Cyberpunk mod, microphone, memory, dialogue coordinator, audio delivery | `%USERPROFILE%\LivingNightCity\Gaming-PC` |
| AI PC | Ollama language model and Kokoro voice synthesis | `%USERPROFILE%\LivingNightCity\AI-PC` |

The AI PC runs Ollama on port `11434` and Kokoro on port `8770`. The gaming PC runs the
local HTTPS dialogue service on port `8765` and speech recognition on `8766`.

## Everyday use

The AI PC can start the Kokoro service automatically when its Windows
user signs in. Ollama has its own independent automatic-start setting.

On the gaming PC:

1. Run `Gaming-PC\Start Living Night City.cmd`.
2. Run `Gaming-PC\Check Living Night City.cmd` if you want to verify all four services.
3. Launch Cyberpunk normally.
4. Aim at an NPC and use the configured Living Night City CET binding.
   - Tap: ask the NPC for a contextual line.
   - Hold, speak, and release: send your speech and receive a conversational reply.
5. After playing, run `Gaming-PC\Stop Living Night City.cmd` if desired.

On the AI PC, `Stop AI Services.cmd` and `Start AI Services.cmd` control Kokoro only.
They do not stop or start Ollama.

## First installation on another system

See [USER-GUIDE.md](USER-GUIDE.md) for installation, Vortex requirements,
configuration, backups, health checks, and troubleshooting. See
[ARCHITECTURE.md](ARCHITECTURE.md) for the request pipeline and component layout.

## Package contents

- `Mod/` - the Vortex-ready Cyberpunk mod ZIP.
- `Gaming-PC/` - dialogue, microphone, memory, certificate, and audio-delivery services.
- `AI-PC/` - Ollama and Kokoro support services.
- `USER-GUIDE.md` - setup and operating instructions.
- `ARCHITECTURE.md` - technical overview for maintenance and future development.

## Source and releases

This project is primarily script-based rather than a conventional compiled
application:

- Python runs the dialogue, memory, speech-recognition, and voice services.
- PowerShell creates environments and starts, stops, and checks services.
- Cyber Engine Tweaks interprets the Lua integration.
- redscript compiles the `.reds` sources when Cyberpunk starts.

`Mod-Source` contains the readable game-mod source. `scripts/Build-Release.ps1`
packages that source, creates the silent WAV slot required by Audioware, and
produces the installable ZIP. Generated builds belong in GitHub Releases rather
than source control.

## Important data

NPC identity and conversation history live in:

`Gaming-PC\app\state\npc-memory.json`

Back up that file before replacing or moving an established installation. Do not
publish it with a shared release because it contains the player's local NPC history.

## Verified reference system

Version 0.8.0 was verified on August 1, 2026 with Cyberpunk 2077 on a gaming PC
and an RTX 3060 Ti AI PC. The production test completed NPC selection,
Ollama dialogue generation, persistent memory, Kokoro GPU synthesis, Audioware
playback, eye contact, randomized expressions, and push-to-talk speech input.

## Development acknowledgment

Living Night City was developed as a human-directed, AI-implemented project.
Mr. Cottonmouth originated the concept, established the creative direction,
made the design decisions, supplied the test environment, and performed the
iterative in-game testing. OpenAI Codex, powered primarily by GPT-5, produced
the implementation, integration scripts, packaging, troubleshooting changes,
and project documentation through that collaborative development process.

The project is shared in part as a demonstration of what sustained cooperation
between a person and an AI coding agent can accomplish.
