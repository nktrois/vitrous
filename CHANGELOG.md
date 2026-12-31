# Changelog

## 0.3.0 — 2026-12-31

- Large plates import without exhausting memory. Sliced files and model meshes are now read as a stream: checking a 14 MB plate peaked near 500 MB and now stays under 100 MB. Imports accept sliced plates up to 256 MiB (was 64), with 512 MiB of G-code unpacked, and models up to one million triangles in total (250,000 per part). The import timeout is 15 minutes and the Docker memory limit 512 MB.
- 3MF models encoded so as to hide XML declarations, and G-code lines over 1 MiB, are refused.
- The assistant's model server is chosen in Automations, with an optional token stored on the server; nothing is preset. The assistant can also slice an STL or 3MF in one material when OrcaSlicer is configured beside Vitrous or on another computer running `tools/slicer_worker.py`, after a confirmation card.
- The assistant works with Ollama on the same machine as Vitrous, with a fixed context size and shorter readings. Small models may give a file name instead of its id, and leave out the slot when only one holds the material; the card always shows what was understood. No card is shown to queue or print a file that is not sliced yet. One card can slice a part and add its print request to the queue. The panel shows how long an answer has been running.
- The assistant's model address accepts a path prefix and a trailing `/v1`, and the model list shows readable names when the server gives them.
- MCP clients see the application version instead of 0.1.0.
- Declining a print request or removing a queue entry asks for confirmation, away from the launch button. The printer is checked again when launching instead of failing after 90 seconds; messages stay visible on a phone. Refused starts and declined requests appear in the command log with their reason.
- The automatic switch-off after a print is read back, repeated up to three times if the lamp stays on, then reported. A light switched off during a print stays off, and lamp changes made outside Vitrous appear in the command log.
- Closing a page while the camera streams no longer writes an error to the log on Windows.
- Command-line tool calls (`--call`) print the real refusal, as MCP already did, instead of a generic message. A model that is too large is refused with its dimensions and the 250 mm limit; a failed import names the HTTP code.
- Assistant panel beside the camera: talk to a model served on the private network by LM Studio, Ollama or another OpenAI-compatible server. Off until `ATELIER_CHAT_URL` is set; the address must be private.
- The assistant reads the printer, library, queue and history directly. Every action (pause, resume, cancel, light, temperatures, plate, queue, print request) becomes a card with the exact command, valid five minutes and once, sent only after the owner confirms in the page. A print still needs its usual plate and profile check.
- The conversation stays on the Vitrous server. The assistant cannot see the camera. A print request that already waits is not offered a second time.

## 0.2.0 — 2026-12-05

- Schedule an owner-confirmed start or target finish. Finish targets include a preparation allowance; one schedule is retained across restarts and can be cancelled. A late or uncertain start is never caught up or retried.
- Turn the light on and read it back before sending an approved file. Recheck the printer and loaded materials afterwards; report an unconfirmed light command without retrying it.
- Turn the light off after completion, cancellation or a terminal error, with a configurable delay. A new job or unresolved launch cancels the pending switch-off.
- Estimate preparation separately from slicer printing time, using comparable observed starts and initial temperatures. Unknown preparation needs an explicit allowance for a finish target. Add the read-only MCP tool `atelier_estimate`.
- Preserve the selected material colours and printer context for scheduled starts. Older schedules without a verified context require a new owner confirmation.
- Count actual support extrusion separately from the slicer’s support-enabled flag. Read mass and profile estimates from additional 3MF metadata and refresh partial caches without changing files or annotations.
- Align schedule radio controls, hide the time field for an immediate start and clear a stale plate/profile hint after the confirmations are checked.

## 0.1.0 — November 2026

First public version, under the GNU AGPL v3.0 or later. The Vitrous name and logo are not covered by it (see TRADEMARK.md).

**Printers**
- Creator 5 Pro: monitoring and control, tested on a real machine.
- Adventurer 5M, 5M Pro and AD5X: recognised by PID, single-nozzle state, material station of the AD5X, short status names. Monitoring only unless `ATELIER_UNVERIFIED_CONTROL=1`.

**Web app**
- Live camera, progress, temperatures, door, light and loaded materials, adapted to the connected model.
- Library of STL, STEP, 3MF and G-code files with slicer estimates, parts, versions, favourites and trash.
- Print queue that never starts on its own; printing with plate, profile and filament checks.
- Starts requested by an AI wait for the owner to confirm the plate and profile in the interface.
- History, filament use per spool, calibration log, timelapses, replay of toolpaths against recorded temperatures, ZIP export of a finished print.
- Diagnostics page, optional ntfy notifications, advisory image review by a local vision model (Ollama on the server or an LM Studio worker on a PC), embeddable widget.
- Light, dark and system themes. Interface in English and French, following the browser, with a FR/EN switch; ntfy notifications in the language set by `ATELIER_LANGUAGE`.

**AI**
- MCP server over stdio for Claude Desktop, Claude Code, Codex, Antigravity, Gemini CLI, LM Studio, ollmcp and any MCP client, with tool descriptions and agent guide in English.
- Read-only and preparation-only profiles, optional tool-name prefix, schema-checked tools, no shell, no raw G-code, no camera images.
- Optional slicing companion for the Creator 5 Pro (external OrcaSlicer 2.5.2, pinned profiles): independent quality and supports, checked output, publication to a local or remote Vitrous.
- Slicing applies the material's chamber target (60 °C for Flashforge ASA/ABS), which OrcaSlicer 2.5.2 otherwise read as 0 from an inherited key; files whose G-code skips a requested chamber heat are refused.
- Refused tool arguments name the field and the expected form, so a model can correct itself.
- The purge tower is wider (40 mm) with a 10 mm brim and sits at the front right, out of the camera's line of sight to the part, after a tower came loose and toppled during a four-material print.
- The vision prompt lists concrete signs (a toppled object, a loose tower, strings, a filament nest) and leaves room for models that reason before answering; a false alarm is preferred to silence.
- Sliced and unsliced 3MF files open in the library's 3D view, through a preview-only reader that never feeds the slicer.
- PC vision analyses a burst of four frames a few seconds apart, since the toolhead often hides the part; the worker can correct the chamber light colour cast when Pillow is installed. A connected worker whose chosen model was unloaded is reported as a monitoring outage.
- A control server without a slicer no longer offers the slicing tools, so a model with two Vitrous entries slices with the companion instead of looping on refusals.
- Trial mixed-material recipes: PLA + PETG, PLA + PETG + TPU 95A, and PLA + PETG + ASA + TPU 95A (ASA inlays without chamber heat), all on one shared 65 °C plate. Parts must hold mechanically; other mixtures are still refused.
- Verified end to end with LM Studio and `qwen/qwen3-coder-30b`: slicing on a PC, publication to a server, start and follow-up to a finished print.

**Safety**
- 90-second challenges re-checked against a fresh printer state.
- Durable lock after an unconfirmed start, released by the observed job or by the owner after checking the plate.
- Optional access token, created automatically when the app is reachable from another host; session cookie for browsers.
- Loopback only, `Host` check, CSRF and `Origin` check, strict CSP.

**Install**
- Windows launcher that finds `py`, `python` or `python3`.
- Docker image for Linux: unprivileged user, read-only filesystem, no capabilities.
