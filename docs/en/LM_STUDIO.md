# A local model in LM Studio

English · [Français](../LM_STUDIO.md)

The model is chosen **in LM Studio**. Vitrous exposes its tools through MCP and imposes no model family, quantisation or cloud provider. The model you pick must call tools reliably; having a model in LM Studio does not prove it does.

## First connection, read-only

LM Studio can host local or remote MCP servers. In the app, open **Program → Install → Edit mcp.json** and merge the `vitrous` entry into `mcpServers`, without replacing the other entries.

- **Vitrous on the same computer:** adapt [lmstudio-local.json](../../app/agents/examples/lmstudio-local.json) with the real absolute path of `app/agents/server.py`. The example calls `py -3`, the launcher installed by python.org on Windows; there, `python3` often points to the Microsoft Store alias and the MCP server does not start. On Linux or macOS, replace `py` and `-3` with `python3`.
- **Vitrous on a server:** adapt [lmstudio-ssh.json](../../app/agents/examples/lmstudio-ssh.json). `printer-host` is a private SSH alias you already set up; the remote path must match the installed copy.
- **Vitrous in Docker on a server, LM Studio on the PC:** adapt [lmstudio-ssh-docker.json](../../app/agents/examples/lmstudio-ssh-docker.json). The MCP bridge runs inside the container, which shares the host network and so reaches the loopback API. The SSH account must be able to run `docker compose exec`, which amounts to administrator access: use a dedicated key.
- **Docker on the same computer:** start from [mcp-docker.json](../../app/agents/examples/mcp-docker.json) with the real Compose path.

The MCP server must reach Vitrous's loopback API; a custom port needs the same setting for the MCP server (see the [configuration](../CONFIGURATION.md)). Keep `--read-only` for the first tries. No LAN code, QR code or printer token goes in `mcp.json`.

An entry in `mcp.json` does not mean the integration is switched on in the chat: check the **Integrations** panel of the conversation and the tools it lists. With two servers, give them clear names (control and preparation).

Then pick your local model and ask:

> Use only the Vitrous tools, read-only. Start with atelier_help, then atelier_context and atelier_files. Tell me the real state and how old the readings are. Do not command the printer.

Check the calls actually made and their results, not only what the model says. This stdio connection does not require exposing LM Studio's HTTP API on the network, and Vitrous never downloads or loads a model.

## Preparing without printer commands

Replace `--read-only` with `--preparation-only` and reconnect. This profile allows the five slicing tools, with no start, heating, pause, cancel or queue change. When the companion publishes to the same installation, it keeps the local read tools. When it publishes to another server, it exposes the guide, that server's library (`atelier_files`) and the slicing tools; state and spools are read on the separate control server. `atelier_help` reports `remote_companion: true` in that case.

To reuse a 3MF that is already sliced and published, use its identifier from the library. `atelier_slicer_stage` expects an unsliced source; refusing a ready file does not mean the import failed. Slice again only when the user wants different settings.

Slicing works offline from a target material and a planned slot approved by the user; the model must not present that slot as detected. Once the printer is connected, it reads `atelier_context.status.state.slots` and asks only for what is missing.

## Proven on a real print

On 29 November 2026, `qwen/qwen3-coder-30b` ran the whole chain: it read a server's library, sliced a part on the PC in ASA with tree supports, published the checked 3MF, started it when the owner asked and followed it to the end (185 layers). It also made mistakes: it chose quality and supports without asking, once invented a file identifier (refused by the schema), answered a status question from memory, and declared the plate clear without asking. Since then, a print requested by an AI waits for the owner's confirmation in Vitrous, and the agent guide covers the other cases. On 30 November, the same model sliced and requested multi-material prints that started only after that confirmation ([report](../essais/multimateriaux-et-vigie-2026-11-30.md), in French). This does not qualify other models or quantisations. The [trial report](../essais/lm-studio-qwen3-coder-30b-2026-11-29.md) (in French) has the raw readings.

## Two Vitrous connections in one chat

With LM Studio 0.4.29, enabling two servers that publish the same tool names failed with `trigger rules tool-calls-0 and tool-calls-21 must not share a start`. A companion that publishes to a remote server now exposes only names the control server does not use for reading. If a client still sees duplicates, add **`--tool-prefix prep_`** to the companion's arguments: it then exposes `prep_atelier_slicer_prepare` and so on. The prefix only renames tools; it grants nothing and does not replace `--read-only` or `--preparation-only`.

## Control

The full profile is obtained by removing `--read-only` once reading works; see [security](../../SECURITY.md). LM Studio can confirm each tool call; keep a confirmation for every physical action. A preparation, a model answer or a file choice does not confirm the plate.

`atelier_print` prepares a request to confirm in Vitrous; it does not start the machine. The model gives the private `approval_url` and waits for you to check and confirm. Do not give the model a browser to tick those boxes for you. After a command, the model reads the state again and never repeats an uncertain start: a server-side lock blocks new starts until the job is seen or you resolve it after checking the plate.

## Images and limits

The MCP bridge never sends camera images to the model, so a text-only model can read and control without vision. Vitrous's image review is a separate feature: Ollama on the server, or a worker on the PC that asks a vision model loaded in LM Studio. It never commands the printer.

Official sources checked on 28 November 2026: [MCP in LM Studio](https://lmstudio.ai/docs/app/mcp), [stdio and tool confirmations](https://lmstudio.ai/blog/lmstudio-v0.3.17). Using MCP through LM Studio's HTTP API is another path ([documentation](https://lmstudio.ai/docs/developer/core/mcp)), not needed here.
