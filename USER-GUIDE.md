# Living Night City User Guide

## Requirements

### Cyberpunk gaming PC

- Cyberpunk 2077
- Vortex
- Cyber Engine Tweaks (CET)
- redscript
- Audioware 1.9.2 DEV_ONLY build used by the current probe
- Appearance Menu Mod and AMM Expressions Overhaul 1.1
- Python 3.10 or newer, or Miniconda with a compatible Python launcher
- A microphone for player speech

### AI PC

- Windows 11
- NVIDIA GPU recommended; the verified machine uses an RTX 3060 Ti
- Current NVIDIA driver
- Ollama
- Python 3.10 or newer, or Miniconda
- Private LAN connectivity to the gaming PC

The AI PC does not need a monitor, microphone, or speakers after setup.

## Install the AI PC

1. Copy `AI-PC` to a stable folder. The verified location is
   `%USERPROFILE%\LivingNightCity\AI-PC`.
2. Run `Setup AI PC.cmd` once.
3. Allow Ollama and Python through Windows Firewall on **Private networks only**.
4. Run `Start AI Services.cmd`.
5. Run `Check AI Services.cmd`. It should report Ollama, the requested model,
   Kokoro, 54 voices, and the CUDA provider.
6. Run `Enable Automatic Startup.cmd` if the machine should become ready whenever
   its Windows user signs in.

Ollama is independent of Living Night City's service scripts. Its own application
setting controls whether it launches with Windows. Living Night City's AI scripts
control only Kokoro.

## Install the gaming PC

1. Install `Mod\LivingNightCityProbe-0.0.21.zip` through Vortex and deploy mods.
2. Confirm the listed Cyberpunk framework dependencies are enabled.
3. Copy `Gaming-PC` to a stable folder. The verified location is
   `%USERPROFILE%\LivingNightCity\Gaming-PC`.
4. Run `Setup Gaming PC.cmd` once. Enter the AI PC hostname or LAN address when asked.
5. Accept installation of the local Living Night City certificate. It secures only
   the loopback connection at `127.0.0.1:8765`.
6. Run `Start Living Night City.cmd`, followed by `Check Living Night City.cmd`.
7. In CET Bindings, bind **Living Night City: Tap for NPC line / Hold to speak**.

The setup creates private virtual environments inside the package. It does not
modify or remove existing Conda environments.

## Controls

- Look directly at an ordinary NPC.
- Tap the Living Night City key for an NPC-generated line.
- Hold the key while speaking and release it for a reply to your words.
- The earlier expression-testing binding is intentionally absent from the release.

The verified installation uses numpad zero, but the binding can be changed in CET.

## Starting and stopping

### AI PC

- `Start AI Services.cmd` starts Kokoro.
- `Stop AI Services.cmd` stops Kokoro.
- `Check AI Services.cmd` reports Kokoro and Ollama availability.
- Ollama remains independently managed by the Ollama application.

### Gaming PC

- `Start Living Night City.cmd` starts dialogue and speech recognition together.
- `Stop Living Night City.cmd` stops both services and their child processes.
- `Check Living Night City.cmd` verifies the two local and two remote services.

The start scripts are safe to run when the corresponding ports are already occupied;
they do not intentionally create duplicate servers.

## Network ports

| Computer | Port | Service | Exposure |
|---|---:|---|---|
| Gaming PC | 8765 | Dialogue API over HTTPS | Loopback only |
| Gaming PC | 8766 | Speech recognition | Loopback only |
| AI PC | 11434 | Ollama | Private LAN |
| AI PC | 8770 | Kokoro | Private LAN |

If the AI PC receives a different IP address, using its hostname in the gaming-PC
configuration is preferred. Otherwise rerun gaming-PC setup with its new address.

## Memory and backups

Persistent NPC data is stored at:

`Gaming-PC\app\state\npc-memory.json`

To migrate it:

1. Stop Living Night City on the gaming PC.
2. Copy `npc-memory.json` into the new installation's `app\state` folder.
3. Start the new services.

Do not copy old certificates or virtual environments between computers.

## Configuration

- `Gaming-PC\app\config.json` controls AI addresses, model parameters, voice groups,
  microphone selection, timeouts, and the Audioware WAV slot.
- `AI-PC\app\config.json` controls Kokoro host, port, model files, and default voice.
- Set `microphone_device` to `null` for the Windows default input device, or use a
  SoundDevice numeric device index.

## Troubleshooting

### One of the services is offline

Run the appropriate `Check ... Services.cmd` first. Confirm the AI PC is awake, its
network profile is Private, and Ollama's **Expose Ollama to the network** setting is on.

### Text appears but no generated voice plays

Check the AI PC's Kokoro status, then inspect `Gaming-PC\app\logs`. Confirm
`audio_slot_path` in `Gaming-PC\app\config.json` points into the active Cyberpunk
installation and that the Audioware probe is enabled in Vortex.

### The wrong microphone is used

Stop the gaming-PC services, change `microphone_device` in `config.json`, and restart.

### An NPC asks the player to repeat something

The speech confidence was below the configured threshold. The uncertain transcript
is deliberately excluded from NPC memory.

### A self-signed-certificate warning appears in Firefox

Firefox may use its own certificate trust behavior. The game and Windows service
connection use the certificate installed in the current Windows user's trusted root
store. The local site is expected to be `https://127.0.0.1:8765` only.

### Logs and diagnostics

- Gaming PC: `Gaming-PC\app\logs`
- AI PC: `AI-PC\app\logs`

Do not distribute logs, state, certificates, `.venv*`, runtime PID files, or downloaded
models. They are machine-specific, private, or unnecessarily large.
