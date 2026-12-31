<p align="center"><img src="assets/mark.svg" width="88" height="88" alt="Vitrous"></p>

<h1 align="center">Vitrous</h1>

<p align="center">A local interface and MCP tools for Flashforge printers.</p>

<p align="center">English · <a href="README.fr.md">Français</a></p>

<p align="center"><b>v0.3.0</b> · Designed and developed by <a href="https://github.com/nktrois">nktrois</a> (Hugo Lefer). Planned as the final version: from here on, fixes only.</p>

<p align="center"><img src="docs/images/ghost-timelapse.webp" alt="Timelapse of the four-material ghost figurine printing on the Creator 5 Pro, zoomed on the part" width="440"> <img src="docs/images/ghost-cad.webp" alt="The ghost figurine CAD model turning: white body, black eyes and mouth, red tongue, grey base" width="440"></p>
<p align="center"><sub><b>Four materials, four toolheads, driven by a local model.</b> PLA body, ASA eyes and mouth, PETG tongue, TPU base. Qwen3 Coder, running in LM Studio on a PC, read the loaded spools, matched every part to its material, had Vitrous slice it and requested the print. That first attempt failed when the purge tower toppled; the same part and mapping were re-sliced through the same MCP tools with a stronger tower, and the owner confirmed the start in Vitrous. Left, the real timelapse of that print, zoomed on the part; right, the CAD model.</sub></p>

### How it works

<p align="center"><img src="docs/images/how-it-works-en-dark.png" alt="Diagram: an AI client talks MCP to the Vitrous bridge and to the slicing companion; Vitrous checks everything, waits for your confirmation in the browser, drives the printer over the LAN, sends camera frames to the vision review and alerts to your phone." width="900"></p>

A print requested by an AI, like the one at the top of this page:

1. The model reads the real state and the loaded spools through MCP.
2. It asks the companion to slice; the companion checks the file and publishes it to Vitrous, which checks it again.
3. It requests the print. Nothing starts: the request waits in Vitrous.
4. You review plate, profile, quality, supports and slots in the browser, then start it or decline it.
5. Vitrous uploads the file, starts it and follows it; the camera feeds the timelapse and the optional vision review, through LM Studio or Ollama. Everything can run on one machine or be split between a PC and a NAS, as in the run above.
6. Alerts reach your phone through ntfy; the history keeps the readings, the timelapse and the observations.

The model never talks to the printer. The web interface and the MCP bridge go through the same checks, and with a local model nothing leaves your network.

Vitrous is a small local web app for Flashforge printers that speak the LAN API. It shows the camera, the job, temperatures and loaded filaments, keeps a library of your files and a history of what was printed, records timelapses and sensor data, and exposes all of it to AI assistants through MCP. Claude, Gemini, GPT, or a local model in LM Studio or Ollama can read the printer's state, slice a part, prepare the queue, request a print for your review in Vitrous and follow an explicitly requested job.

It runs on a PC, a NAS or a home server, needs only Python, talks to no cloud, and treats every physical command as something to confirm rather than something to retry.

<p align="center"><img src="docs/images/assistant-dark.png" alt="Vitrous overview during a print: camera, built-in assistant with a confirmation card, progress and temperatures" width="900"></p>

## From a failed first try to a fix

<p align="center"><img src="docs/images/ghost-first-try.webp" alt="Low view of the first attempt: the ghost rising among tree supports while a toolhead passes in front" width="560"></p>
<p align="center"><sub>The first attempt, filmed at plate level.</sub></p>

The ghost did not work the first time, and that run is what made Vitrous better:

- **The purge tower came loose and toppled** at layer 109 of 193, leaving PETG strings on the plate; the owner cancelled. The tower is now wider, has a brim and stands out of the camera's view of the part.
- **The local vision review saw nothing.** A 4B vision model judged every frame "uncertain", and when LM Studio unloaded it, monitoring went silent without a warning. Vitrous now reports an unloaded vision model as an outage, sends a burst of four frames because the toolhead often hides the part, and uses a prompt that lists concrete signs. On the photo of the toppled tower, `qwen3.8-27b`, a model that reasons before answering, answered "check: the purge tower has fallen and red strings trail on the plate". The bigger the local model, the better it works: usable, but expect false alarms, and about two minutes per analysis.
- **The model chose "no supports" for a ball** without asking. The request still waited in Vitrous, which now shows quality and supports in the launch dialog and has a button to decline a request.

The second attempt was re-sliced through the same MCP tools with the stronger tower. The [trial report](docs/essais/multimateriaux-et-vigie-2026-11-30.md) (in French) has every step, mistakes included.

### In real life

<table>
<tr>
<td width="50%"><img src="docs/images/ghost-photo.webp" alt="The finished ghost figurine: white PLA body, black ASA eyes and mouth, red PETG tongue, grey TPU base"></td>
<td width="50%"><img src="docs/images/ghost-on-plate.webp" alt="The ghost figurine just off the printer, on the plate with its tree supports"></td>
</tr>
<tr>
<td><b>The ghost, finished.</b> PLA body, ASA eyes and mouth, PETG tongue, TPU base: 193 layers on four toolheads, no printer error.</td>
<td><b>Straight off the plate</b>, with the tree supports still attached under the arms.</td>
</tr>
<tr>
<td width="50%"><img src="docs/images/proof-two-colour.webp" alt="Printed token: PLA disc with a PETG V inlay held by a dovetail"></td>
<td width="50%"><img src="docs/images/proof-tower.webp" alt="Camera frame of the first ghost attempt: the purge tower lies on its side with red strings on the plate"></td>
</tr>
<tr>
<td><b>PLA and PETG in one part.</b> The two barely bond, so the PETG V is held by a dovetail through the PLA disc. Sliced and requested by Qwen3 Coder, started after the owner confirmed it in Vitrous.</td>
<td><b>What the vision review must catch.</b> The toppled purge tower of the first ghost attempt. With the current prompt, <code>qwen3.8-27b</code> answers <i>check: the purge tower has fallen and red strings trail on the plate</i>.</td>
</tr>
</table>

<p align="center"><img src="docs/images/proof-alerts.png" alt="Phone notifications: visual monitoring unavailable, then back to normal" width="520"></p>
<p align="center"><sub>Alerts received on the owner's phone: monitoring down because the vision model was unloaded, back to normal, and the end of the ghost print.</sub></p>

## Four colours driven by GPT

<p align="center"><img src="docs/images/saturn-four-colours.webp" alt="Timelapse of a four-colour Saturn tray printing on the Creator 5 Pro, next to its purge tower" width="440"> <img src="docs/images/saturn-cad.webp" alt="The four-colour Saturn tray CAD model turning: ocean-blue planet, violet rings, pink moon, red stars" width="440"></p>
<p align="center"><sub><b>Four colours, four toolheads, driven by an AI.</b> GPT sliced this four-colour Saturn tray and started it through the Vitrous MCP tools, each colour mapped to a loaded PLA slot. The printer finished it in 1 h 19. Left, the real timelapse from the printer's camera, zoomed on the part; right, the CAD model rendered from the same four STL files.</sub></p>

<p align="center"><img src="docs/images/proof-saturn.webp" alt="The finished four-colour Saturn tray holding brass heat-set inserts" width="520"></p>
<p align="center"><sub>The finished tray, in use.</sub></p>

## A local model printed this part

<p align="center"><img src="docs/images/local-model-print.webp" alt="Timelapse of an ASA part with tree supports printed on the Creator 5 Pro" width="400"> <img src="docs/images/local-model-cad.webp" alt="The CAD model of that part turning: a blue cylindrical part with a slotted top" width="400"></p>
<p align="center"><sub>Left, the real timelapse; right, the STL the model sliced. Nothing in this chain left the local network.</sub></p>

On 29 November 2026 a model running on an ordinary Windows PC drove the whole chain on a real Creator 5 Pro:

1. An STL was added to the Vitrous library on a home server running Docker.
2. `qwen/qwen3-coder-30b` in LM Studio found it, sliced it on the PC with OrcaSlicer in ASA, standard quality and tree supports, and published the checked 3MF back to the server.
3. After the owner asked for it, the model started the print and followed it through the MCP tools.
4. The printer reported 185 of 185 layers and a finished job after 29 minutes of printing; the timelapse recorded 196 frames.

That run also exposed a weakness: the model declared the plate clear without asking. Starts requested by an AI now wait for the owner to confirm the plate and profile in Vitrous itself. The full account, mistakes included, is in [the trial report](docs/essais/lm-studio-qwen3-coder-30b-2026-11-29.md) (in French).

## See it work

<table>
<tr>
<td width="58%"><img src="docs/images/replay.webp" alt="Replay page: the planned toolpath of a two-colour token turning in 3D next to the recorded nozzle temperature"></td>
<td><b>Replay.</b> Every print keeps its sensor readings. Vitrous lines them up with the sliced toolpath: scrub through the layers, turn the part, see what each head and the bed were doing at that moment. Here, a two-colour token sliced by the MCP companion.</td>
</tr>
<tr>
<td><img src="docs/images/model-preview.webp" alt="3D preview of a 24-tooth gear in the library"></td>
<td><b>Library with 3D preview.</b> STL, STEP and 3MF files, with dimensions, versions and parts. STL and 3MF files, sliced or not, open in a 3D view you turn with the mouse or a finger.</td>
</tr>
</table>

## What you get

- **Live view.** Camera, progress, remaining time, layers, temperatures per head, bed and chamber, door, light, loaded materials with their colours.
- **Library and queue.** STL, STEP, 3MF and G-code files with slicer estimates, parts and versions, favourites, a trash bin, and a queue that never starts on its own: a print starts later only if you schedule it yourself. The visible library refreshes automatically when files are imported through MCP.
- **Printing with checks.** A sliced 3MF is sent only after you confirm the plate is clear, the slicer profile matches and each filament is mapped to a loaded slot of the same material.
- **Scheduled prints.** Choose a start time or a target finish when confirming a print. A finish target includes a preparation allowance as well as the slicer estimate. The printer, queue and loaded materials are checked again before sending. One schedule at a time, kept across restarts and cancellable from the overview; starts more than 15 minutes late are abandoned.
- **Automatic lighting.** The light turns on when Vitrous sees a new print begin (on by default, adjustable in Automations). For a print confirmed in Vitrous, the light is turned on and checked before the file is sent. An unconfirmed light command is reported and never retried automatically. Light-off after completion, cancellation or an error is independent; its default delay is 1 minute.
- **Preparation estimates.** Heating and calibration are separate from the slicer time. Comparable observed starts provide an indicative range; when they are missing, you choose an allowance for a target finish. `atelier_estimate` exposes the same estimates to MCP clients without commanding the printer. [How estimates work](docs/PREPARATION_TIMING.md).
- **History and records.** Observed jobs, filament use per spool, calibration log, timelapses, a replay that lines up toolpaths with recorded temperatures, and a ZIP export of a finished print.
- **Built-in assistant.** A chat panel beside the camera, answered by your own model in LM Studio or Ollama on the private network. It reads the printer, files and queue; each action waits for your click on a card. [Setup](docs/en/ASSISTANT.md).
- **AI through MCP.** One stdio server for every MCP client, with read-only and preparation-only profiles, schema-checked tools, no shell and no raw G-code.
- **Optional extras.** Push notifications through your own ntfy server, image review by a local vision model (Ollama on the server, or LM Studio on a PC through a worker; advisory only, never stops a print), and a small embeddable widget.

The interface is in English and French (it follows your browser; the FR/EN button switches), with light, dark and system themes.

<p align="center"><img src="docs/images/files-dark.png" alt="Library with sliced 3MF files ready to print and an STL to slice" width="900"></p>

## Supported printers

| Printer | Status |
| --- | --- |
| Creator 5 Pro | Tested on a real machine. Monitoring and control. |
| Adventurer 5M, 5M Pro, AD5X | Same LAN protocol, written from the community documentation and tested on simulated data. **Monitoring only** by default; control with `ATELIER_UNVERIFIED_CONTROL=1`, at your own risk. |

Other brands (Bambu Lab, Prusa, Klipper, OctoPrint) use different protocols and are not supported. Vitrous is an independent project, not affiliated with Flashforge.

## Quality and support preparation

The optional companion slices an STL/3MF for the Creator 5 Pro with independent choices: **standard, fine or strong**, and **no supports, normal or tree supports**. It preserves part-to-slot assignments, checks the generated file and archives the source, recipe and validation on the server. Preparation never starts a print.

To turn it on, on the Windows PC where Vitrous runs:

1. Download the portable [OrcaSlicer 2.5.2](https://github.com/OrcaSlicer/OrcaSlicer/releases/tag/v2.5.2) and unzip it, for example in `C:\Applications\OrcaSlicer`.
2. In the Vitrous folder, run once:
   ```powershell
   py -3 -B tools/configure_slicer.py --executable C:/Applications/OrcaSlicer/orca-slicer.exe --download-profiles
   ```
   It checks the slicer's checksum and downloads 33 official, checksum-pinned profiles.
3. Reconnect the MCP server with `--preparation-only` instead of `--read-only` to enable all five `atelier_slicer_*` tools without printer commands.

Then ask, for example: *“Prepare the Benchy in PLA, fine quality, tree supports, slot 1.”* To keep the app on a server while the PC slices, give the companion the server's HTTPS address and a token file, as described in the [companion setup guide](docs/en/PREPARATION.md); this is the setup used for the print above. Other Flashforge models do not have preparation recipes yet.

Slicing also works before a printer is connected. Material and slot choices are then preparation targets, not detected spools. When connected, the AI reads the reported slots first and asks only for missing details such as the exact grade.

## Install

### Windows

1. Install [Python](https://www.python.org/downloads/) 3.11 or newer.
2. Download or clone this repository.
3. Double-click **Start-Vitrous.cmd**.

The browser opens on `http://localhost:8771`. Data is kept in `%LOCALAPPDATA%\Vitrous\data`, outside the source folder. Keep the window open while you use the app; Ctrl+C stops it.

### Linux with Docker

<img src="docs/images/phone-dark.png" alt="Vitrous on a phone" width="220" align="right">

```sh
docker compose up -d --build
```

The container runs as an unprivileged user on a read-only filesystem, with host networking so it can reach the printer. The app listens on `127.0.0.1:8771` only. To use it from your phone, put it behind your own VPN or authenticated reverse proxy and set `ATELIER_PUBLIC_URL`; an access token is then created automatically:

```sh
docker compose exec app python3 -B access.py --show
```

### Any system, by hand

```sh
python3 -B tools/start.py
```

No package to install: Vitrous uses the Python standard library only.

<br clear="right">

## Connect the printer

1. Put the printer and the computer running Vitrous on the same network.
2. On the printer's screen, open the network settings and note its IP address. Turn on **LAN only** mode when you are ready: the printer then shows its access code, and the Flashforge cloud app stops working with it. Menu names vary with the model and firmware.
3. In Vitrous, open **Connection**, enter the IP and the code. The serial number is read automatically.

If you only want the camera and prefer to keep the cloud app, choose **Use the camera only**.

**Starting from an AI requires your review in Vitrous.** The MCP creates a pending request with its filament mappings and calibration options. You check the plate and profile in the interface before the file is sent; the model cannot start it by claiming those checks are done.

## Connect an AI

Every client starts the same MCP server, `app/agents/server.py`, over stdio. Start in read-only mode; remove `--read-only` once you trust the setup.

| Client | Model | Example config |
| --- | --- | --- |
| Claude Desktop | Claude | [claude-desktop-local.json](app/agents/examples/claude-desktop-local.json) |
| Claude Code | Claude | `claude mcp add --scope user vitrous -- py -3 -B C:/path/vitrous/app/agents/server.py --stdio --read-only` |
| Codex | GPT | `codex mcp add vitrous -- py -3 -B C:/path/vitrous/app/agents/server.py --stdio --read-only` |
| Antigravity | Gemini | [antigravity-local.json](app/agents/examples/antigravity-local.json) |
| Gemini CLI | Gemini | [gemini-cli-local.json](app/agents/examples/gemini-cli-local.json) |
| LM Studio | any local model with tool use | [lmstudio-local.json](app/agents/examples/lmstudio-local.json) |
| ollmcp | any Ollama model with tool use | [ollmcp-local.json](app/agents/examples/ollmcp-local.json) |
| Vitrous on a server | any of the above, over SSH | [lmstudio-ssh-docker.json](app/agents/examples/lmstudio-ssh-docker.json) |

Claude, Gemini (in Antigravity) and GPT have all been tried with these tools. A good first message:

> Use only the Vitrous tools. Start with atelier_help, then atelier_context and atelier_files. Tell me the printer's real state and how old the readings are. Do not send any command.

With a hosted model (Claude, Gemini, GPT), what the tools return (state, file names, notes) goes to the provider; camera images never do. With LM Studio or Ollama nothing leaves your network. Details in [AI clients](docs/en/AI_CLIENTS.md) and [LM Studio](docs/en/LM_STUDIO.md).

## Safety

A printer heats to 300 °C and moves on its own, so Vitrous is built to stop rather than guess.

- Commands require confirmation fields and are checked against a fresh printer reading. The AI client must enforce the owner’s actual permission; a boolean alone does not prove it.
- A start that gets no clear answer locks further starts until the job is seen or you check the plate yourself. Nothing is retried automatically.
- A scheduled print is confirmed by you when you schedule it, then checked again against the printer at the chosen time. If anything changed, or the time passed more than 15 minutes ago (server stopped), nothing is sent and an alert says why. The plate must stay clear until then: Vitrous cannot see what was put on it.
- The printer's code stays on the server. The API listens on loopback, checks `Host`, CSRF and `Origin`, and can be closed with an access token.
- AI tools have no shell, no file paths, no raw G-code, no firmware access, and a read-only profile with no command tool at all.
- Models not yet checked on real hardware stay in monitoring mode.

The full threat model, including what Vitrous does not protect, is in [SECURITY.md](SECURITY.md).

## Configuration

Settings are environment variables; the useful ones:

| Variable | Default | Purpose |
| --- | --- | --- |
| `ATELIER_DATA` | `%LOCALAPPDATA%\Vitrous\data` with the Windows launcher, `/data` in Docker | Where everything is stored |
| `ATELIER_PORT` | `8771` | Loopback port |
| `ATELIER_PUBLIC_URL` | `http://localhost:8771` | Address used by the browser; another host turns on the access token |
| `ATELIER_ALLOWED_HOSTS` | empty | Extra host names accepted |
| `ATELIER_CHAT_URL` | empty | Model server (LM Studio, Ollama) of the built-in assistant, on the private network; empty hides the assistant |
| `ATELIER_UNVERIFIED_CONTROL` | empty | `1` allows commands on unverified printer models |
| `ATELIER_LANGUAGE` | `fr` | Language of the ntfy notifications sent by the server: `fr` or `en` |

The complete list, the access token and the optional services are described in [docs/CONFIGURATION.md](docs/CONFIGURATION.md) (in French). The guides for [AI clients](docs/en/AI_CLIENTS.md), [LM Studio](docs/en/LM_STUDIO.md), [slicing](docs/en/PREPARATION.md) and the [agent guide](app/agents/GUIDE_AGENTS.md) are in English.

## How it fits together

See the diagram at the top of this page.

The web interface and the MCP bridge use the same server API, so there is one set of checks for people and for models. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Documentation

- [Installation](docs/INSTALLATION.md), [configuration](docs/CONFIGURATION.md) and [migration](docs/MIGRATION.md)
- [AI clients](docs/en/AI_CLIENTS.md), [LM Studio](docs/en/LM_STUDIO.md), [built-in assistant](docs/en/ASSISTANT.md), [slicing with an AI](docs/en/PREPARATION.md), [MCP tools](docs/MCP.md) (French) and the [agent guide](app/agents/GUIDE_AGENTS.md)
- [Security](SECURITY.md), [architecture](docs/ARCHITECTURE.md), [provenance](docs/PROVENANCE.md), [roadmap](docs/ROADMAP.md)

## Development

```sh
python3 -B tools/check.py
```

Runs the full test suite on synthetic data (no network beyond loopback), checks JavaScript syntax and the MCP catalogue. Node.js is needed for the JavaScript checks.

## Status

**v0.3.0, 31 December 2026.** Built-in assistant beside the camera, using your own model, and large plates imported without exhausting memory. v0.2.0 had added scheduled starts, preparation estimates and automatic lighting, tried on a real Creator 5 Pro. See the [release notes](docs/releases/v0.3.0.md) for verification and what is still to be tried.

- **End to end with a local model:** LM Studio and `qwen/qwen3-coder-30b` sliced a part on a PC, published it to Vitrous in Docker on a home server, started it and followed it to a finished print on a real Creator 5 Pro (see above).
- **Running in Docker on a home server**, replacing an earlier private tool without losing its files, timelapses, history or dashboard widget.
- **362 Python scenarios pass on Windows and Linux**, with JavaScript, translation (1,195 strings), library, widget and MCP discovery checks. Automated tests use synthetic data and refuse non-loopback connections.
- **Four-colour print driven by a hosted model:** GPT sliced a four-colour model and started it on the four toolheads through MCP; the job finished on the real machine (the Saturn tray at the top).
- MCP tools also used with Claude and Gemini.
- **Multi-material and owner confirmation on real prints:** a PLA + PETG token and a four-material figurine, sliced and requested by a local model and started only after confirmation in Vitrous; the PC vision worker ran against the NAS during both (see the [report](docs/essais/multimateriaux-et-vigie-2026-11-30.md)).
- Still to verify: vision on a series of real incidents, ollmcp, the Linux slicer, and the Adventurer 5M, 5M Pro and AD5X on real hardware.

The [trial report](docs/essais/lm-studio-qwen3-coder-30b-2026-11-29.md) gives the raw readings and the model's mistakes. These results cover the tested paths, not every model, filament or installation.

## Licence

Copyright © 2026 nktrois (Hugo Lefer).

Vitrous is free software under the [GNU Affero General Public License v3.0 or later](LICENSE). You may use it, study it, modify it and share it. If you distribute a modified version, or let people use one over a network, you must offer them its source code under the same licence. It comes without any warranty: you stay responsible for what your printer does.

The Vitrous name and logo are not covered by the licence; see [TRADEMARK.md](TRADEMARK.md). OrcaSlicer and its profiles stay under their own licence; see [PROVENANCE.md](docs/PROVENANCE.md).
