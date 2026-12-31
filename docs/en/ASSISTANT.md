# Built-in assistant

English · [Français](../ASSISTANT.md)

A chat panel appears beside the camera when a model server is chosen. The model can run on another computer than Vitrous: a small server keeps the app, the history and the confirmations, while a stronger PC runs the model.

<p align="center"><img src="../images/assistant-dark.png" alt="Assistant panel beside the camera, with a confirmation card" width="900"></p>

## Setup

1. On the PC, load a model that can call tools in LM Studio or Ollama, with a context of at least 32,000 tokens.
2. Start its local server and allow it on the private network (Tailscale preferred). Without a token, any device on that network can use the model.
3. In Vitrous, open **Automations**, **Assistant** card: pick the software, check the address, then **Save and test**. No address is provided in advance: each installation chooses its own server.

`ATELIER_CHAT_URL` gives the same address at startup, for example `http://10.42.7.21:1234`; the choice made in the interface replaces it.

`ATELIER_CHAT_MODEL` sets the default model; otherwise Vitrous picks the one already loaded in LM Studio. `ATELIER_CHAT_KEY` holds the model server's token, if it asks for one.

An address with a prefix works too, for example `http://10.42.7.21:10100/inference/v1` for Magnitude; a trailing `/v1` is optional.

The address must be local, private or Tailscale: messages and the data read are not sent to a hosted service.

## Use

The assistant reads the state, library, queue, history, calibrations and diagnostics without asking. Every action becomes a **Confirm / Refuse** card showing the exact command. A card works once and expires after five minutes. Pause, resume, cancel and temperature cards are dropped if the current print changed. To print an STL, the assistant first proposes to slice it, then to prepare the print request. A print request then goes through the usual plate and profile check.

Choosing a model that is not loaded makes LM Studio load it, which can take a while. The conversation stays in Vitrous's data until you press **Clear**.

## Limits

The assistant cannot see the camera. It slices when OrcaSlicer is [configured](PREPARATION.md) on the computer running Vitrous, or on another computer running `python3 -B tools/slicer_worker.py --data PREPARATION_FOLDER`, in one material per part. That program calls the server, opens no port and cannot start anything. Otherwise, or for several materials, use the preparation companion from an MCP client. If the PC is off, the panel says so and the rest of Vitrous keeps working. A model can be wrong in what it writes: rely on the card and the displayed state.

## Model on the same machine as Vitrous

With Ollama on the NAS and the provided `compose.yaml` (`host` network), the address is `http://127.0.0.1:11434`. If the container has its own network, `127.0.0.1` means the container: use the name of the Ollama container on a shared network, for example `http://ollama:11434`, or `http://host.docker.internal:11434` with `extra_hosts: ["host.docker.internal:host-gateway"]`.

Vitrous lists only the Ollama models that can call tools, asks for a 16,384-token context and keeps the model in memory for 10 minutes. Without a graphics card, an answer can take several minutes, especially the first one, while the model loads; the panel shows the elapsed time. To wait less, give the full file name with its extension: Vitrous then has only that file read. A small model makes more mistakes: read each card before confirming.

Trial of 22 December 2026, simulated printer and slicer, `qwen2.5:3b` on a small server without a graphics card: status, light, print request, slicing and missing file all complete. Expect 2 to 5 minutes for the first answer, then 20 seconds to two and a half minutes per request. This model sometimes answers a French request in English.

The same day, the same model was connected to the real slicer of the PC, still with a simulated printer. It had a part sliced and prepared the print request in a single card, but it then only added a file to the queue instead of requesting its print, and did not switch the light off. **`qwen2.5:3b` is therefore not enough for everyday use**: it shows that the chat runs without a graphics card, not that it can be relied on. When it is wrong, nothing starts without a confirmation.

With Qwen 4 35B (`qwen4-35b-a3b`, Q4_K_M quantisation) in LM Studio on a PC with a graphics card, the chat works well according to the owner: a PETG part was sliced, requested from the chat and then started on a real Creator 5 Pro. On 31 December, a single sentence was enough to slice an STL in PLA and prepare its print request, which the owner then started. This is the recommended model size when the hardware allows it.
