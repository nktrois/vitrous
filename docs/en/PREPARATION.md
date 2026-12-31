# Preparing a print with an AI

English · [Français](../PREPARATION.md)

Quality and supports belong to **slicing**. Changing them means starting again from the STL or the unsliced 3MF; starting an existing file never changes its toolpaths.

The Vitrous companion adds five tools to the same MCP server. It uses **OrcaSlicer 2.5.2, installed separately**, ships no slicer binary or vendor profile in the repository and never starts the printer. For now it prepares models for a **Creator 5 Pro with four 0.4 mm nozzles and a textured PEI plate**. Monitoring other models does not make slicing profiles available for them.

## Setup on the Windows PC

Install the official portable [OrcaSlicer 2.5.2](https://github.com/OrcaSlicer/OrcaSlicer/releases/tag/v2.5.2), then, from the Vitrous folder:

```powershell
py -3 -B tools/configure_slicer.py --executable C:/Applications/OrcaSlicer/orca-slicer.exe --download-profiles
```

Replace the path with yours. The script checks the checksums of the executable and its library, then downloads only 33 profile files, pinned by version and checksum, from the official repository. Inherited profiles are resolved locally. To work without downloading, pass `--profile-root C:/Applications/OrcaSlicer/resources/profiles` instead of `--download-profiles`.

Configuration, profiles, incoming models and preparations go in the private `preparation` folder of the Vitrous data, outside the code. Another folder can be chosen with `--data` and given to the MCP client through `VITROUS_PREPARATION_DATA`. Never commit that folder. The model never chooses the executable, and calls never go through a shell.

Reconnect the MCP server in your client: the five tools appear. `atelier_slicer_catalog` returning `configured:true` means the companion is installed; checksums are checked again at each preparation.

## App on a server, slicer on the PC

The app and its data can stay in Docker on a server while the companion runs on the PC where OrcaSlicer is installed. Use a second MCP entry with `--stdio --preparation-only`: it exposes no printer command. The control MCP stays reachable over SSH.

When configuring the companion, add `--server-url https://printer.example.test` and `--token-file C:/configuration/vitrous-token.txt`, replacing these examples. The file holds the Vitrous access token entered by the operator; never give it to the model. On Windows PowerShell, write it as ASCII (`Out-File -Encoding ascii`): the default UTF-16 is refused. Only HTTPS or a loopback tunnel is accepted, redirects and environment proxies are refused, and the server does not need to be public.

That entry then keeps only `atelier_help`, `atelier_files` (the server's real library) and the five slicing tools; state and spools are read with the control entry, with no duplicate tool names. The server re-checks every file it receives with its own slice check, so the companion cannot publish a file the server would not accept.

Example second entry for LM Studio, Claude Desktop, Antigravity or Gemini CLI: [preparation-local.json](../../app/agents/examples/preparation-local.json). Its folder variable must match `--data`. The example starts read-only; remove `--read-only` once the catalogue looks right to allow staging, slicing and publishing.

The Vitrous container ships no slicer. A Linux install can use an external OrcaSlicer with an `--engine-sha256` provided and checked by the operator; building and running that Linux engine is not validated yet. Docker does not need it when the PC slices.

## Independent choices

| Setting | Values | Effect |
| --- | --- | --- |
| `quality` | `standard` | 0.20 mm layers, 3 walls, 15 % infill |
| `quality` | `fine` | 0.12 mm layers, slower outer surfaces |
| `quality` | `strong` | 0.20 mm layers, 5 walls, 40 % infill |
| `supports` | `none` | No supports |
| `supports` | `normal` | Classic automatic supports |
| `supports` | `tree` | Automatic tree supports |
| `support_on_build_plate_only` | `true` / `false` | Whether supports may start only from the plate |

These are starting recipes, not a guarantee of quality or strength. Automatic supports are added only where the geometry needs them; the result distinguishes the requested `supports` from the `supports_generated` observed in the file. Supports use the part's material; no soluble-support recipe is qualified.

## Several colours or materials

- **One file, several parts.** An STL is one part. For several colours, use a 3MF whose build holds **one object made of components**, one component per part. `atelier_slicer_inspect` lists them as `part-001`, `part-002`… and each part gets its own slot, profile and colour.
- **Parts that start above the plate** (a logo or an inlay on top) are fine: their tool only receives the regular temperature, never the first-layer one.
- **Mixing materials needs a recipe.** Two colours of the same material always work. Mixing families is accepted only when the catalogue holds a recipe for that pair, which sets one shared plate temperature. Three exist, all with one shared 65 °C plate, no chamber heat and the lid open for the PLA: **PLA + PETG**, **PLA + PETG + TPU 95A**, and **PLA + PETG + ASA + TPU 95A**, where ASA is only for small inlays held inside the PLA, away from the plate, printed without the hot chamber its profile asks for. PLA and PETG barely bond: every part must hold mechanically (a dovetailed inlay, a captive part). ASA releases styrene: ventilate the room. Recipes stay marked `trial` until a real print has validated them. Other mixtures are still refused.
- **Slots at slicing time are planned, not detected.** When starting the print, each tool is mapped again to a slot that is actually loaded with the right material.

## Chamber temperature

Profiles that ask for chamber heat (60 °C for Flashforge ASA and ABS) get it in the G-code: Vitrous copies the material's target into the key OrcaSlicer 2.5.2 reads, and the slice check refuses a file whose G-code skips a requested chamber heat. On a real Creator 5 Pro, the chamber went from 28 to 60 °C in about 14 minutes with the plate at 110 °C, and deposition started at 58–59 °C.

## Tool sequence

1. `atelier_slicer_catalog`: grades, layers and supports available.
2. `atelier_slicer_stage` with a real `file_id`: fetch an unsliced model from the library. Or drop a model yourself in `incoming`, then use `atelier_slicer_inspect` with its relative name.
3. Read the part identifiers. Assign each part once to a confirmed slot, grade and colour. An unknown colour is never invented.
4. `atelier_slicer_prepare`: choose quality and supports explicitly, assign parts and confirm materials. The result gives estimated time and mass, the effective choices and the checks.
5. `atelier_slicer_publish`: archive source, recipe and validation on the server and get the real ready-to-print `file_id`. Starts neither the machine nor the queue.
6. Printing stays separate: `atelier_print` creates a request, and the owner confirms plate, profile and filament mapping in Vitrous. Read the real state afterwards.

Example, after inspection and material confirmation:

```json
{
  "request_id": "token-two-colours-01",
  "model": "token.3mf",
  "quality": "standard",
  "supports": "none",
  "materials_confirmed": true,
  "assignments": [
    {"part_id": "part-001", "slot": 1, "profile": "pla", "color": "#FFFFFF"},
    {"part_id": "part-002", "slot": 2, "profile": "pla", "color": "#2E54DD"}
  ]
}
```

`request_id` and `run_id` use lowercase letters, digits, `-` and `_`. Refusals name the check or argument that failed, so a model can correct itself.

Sources are limited to 32 MiB, 250,000 triangles per part and one million in total, 64 parts and 250 mm per axis. A sliced plate can be up to 256 MiB, with 512 MiB of G-code once unpacked; it is checked as a stream. On a small server, importing a large plate can take several minutes. The 3D replay stays limited to 128 MiB of G-code. Only closed STL files and assembled 3MF files in millimetres are accepted. Settings and G-code inside a source project are never executed. A finished request is reused only if model, arguments, profiles and engine checksums match.

## Records

The companion keeps `source`, `recipe.json`, `ready.3mf`, `result.json`, the local log and the import receipt under `runs`. The server keeps source, sliced file, recipe and recomputed validation in `print-preparations`, outside the repository. The ZIP export of a print finds its preparation through the checksum of the sliced file. Importing again does not duplicate anything and sends no machine command. Archive limit: 10 GiB and 1,000 preparations; going over refuses the import without deleting older data.

No print result, surface quality or part temperature is inferred from a successful slice. Support settings come from the [official OrcaSlicer documentation](https://github.com/OrcaSlicer/OrcaSlicer/wiki/support). Profile files stay under the upstream project's licence; see [PROVENANCE.md](../PROVENANCE.md).
