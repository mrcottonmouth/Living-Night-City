Living Night City Probe 0.0.21 Context and Control Cleanup
============================================================

Tap the bound key for a spontaneous resident line. Hold it while speaking to
record player speech, then release it for transcription and an in-character reply.

Generated dialogue chooses one of the 35 silent Talking expressions
when Kokoro audio begins. The expression runs for the measured audio duration,
looks toward V, and will not immediately repeat the previous selection.

The completed Numpad 1 expression sampler and its CET binding have been removed.
Only the tap/hold conversation binding remains. The mod also forwards the safe
NPC attitude-group/affiliation value to the dialogue server when the game exposes
one, in addition to the existing display name, record, and appearance metadata.

AMM Expressions Overhaul 1.1 is required for the talking expressions.

Requirements
------------
- Audioware 1.9.2 DEV_ONLY build
- Living Night City Dialogue Server 0.7.2
- Existing Living Night City dependencies

Warning
-------
Audioware describes its development hot reload as best-effort and potentially
unstable. This is a pipeline experiment, not the final runtime-audio design.
