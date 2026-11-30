# Connecting an AI to Vitrous

English · [Français](../CLIENTS_IA.md)

Vitrous exposes its tools through **MCP** (Model Context Protocol), a standard protocol. Any MCP client can connect to it, whether it runs a large hosted model (Claude, Gemini, GPT) or a local one (LM Studio, Ollama). The MCP server is the same in every case: `app/agents/server.py`, started by the client over `stdio`. It opens no port.

## Before you start

- **Start read-only.** Every example passes `--read-only`: the model sees the state, files, queue, history and calibrations, but no command tool exists for it. Remove `--read-only` only once reading works well.
- **Keep a confirmation for each physical action.** Claude Desktop, Claude Code, Codex, Antigravity, Gemini CLI and LM Studio can ask before running a tool; keep that on for control tools. On top of that, a print requested by an AI waits for you to confirm the plate and profile in the Vitrous interface, and the server blocks any retry after an uncertain answer.
- **No secret in the client configuration.** The printer's LAN code stays in Vitrous. If an [access token](../CONFIGURATION.md#jeton-daccès) is active, the MCP bridge reads it from the data folder; nothing to copy.
- **What goes to a provider.** With a hosted model, tool answers are sent to that provider: machine state, file names, notes, history. Camera images never go through MCP. With a local model, nothing leaves your network.

## Where does Vitrous run?

| Situation | Example to start from |
| --- | --- |
| Same Windows PC as the AI client | `*-local.json` (`py -3` command) |
| Same Linux or macOS computer | `mcp-local.json` or `ollmcp-local.json` (`python3` command) |
| Docker on a server, AI client on the PC | `*-ssh-docker.json` |
| Native install on a server, AI client on the PC | `lmstudio-ssh.json` / `mcp-ssh.json` |
| Docker on the same computer | `mcp-docker.json` |

In each example, replace the sample path with the real one, and `printer-host` with your server's SSH alias (defined in `~/.ssh/config`, with a dedicated key). SSH access that allows `docker compose exec` amounts to administrator access to the server: keep a key for this use only.

## Claude Desktop

Open **Settings → Developer → Edit config**, which opens `claude_desktop_config.json`, then merge the `vitrous` entry from [claude-desktop-local.json](../../app/agents/examples/claude-desktop-local.json) or [claude-desktop-ssh-docker.json](../../app/agents/examples/claude-desktop-ssh-docker.json) into `mcpServers`, without overwriting other servers. Restart Claude Desktop.

## Claude Code

One command. Windows, Vitrous on the same PC:

```sh
claude mcp add --scope user vitrous -- py -3 -B C:/path/vitrous/app/agents/server.py --stdio --read-only
```

Vitrous in Docker on a server:

```sh
claude mcp add --scope user vitrous -- ssh -T -o BatchMode=yes printer-host docker compose -f /opt/vitrous/compose.yaml exec -T app python3 -B agents/server.py --stdio --read-only
```

`claude mcp list` checks the connection.

## Codex (GPT)

One command, which writes the `[mcp_servers.vitrous]` table in `~/.codex/config.toml`:

```sh
codex mcp add vitrous -- py -3 -B C:/path/vitrous/app/agents/server.py --stdio --read-only
```

For a server, reuse the Claude Code SSH command above after `codex mcp add vitrous --`.

## Antigravity (Gemini)

In the agent panel, open **MCP Servers → Manage MCP Servers → View raw config**, which opens `mcp_config.json`, then merge the `vitrous` entry from [antigravity-local.json](../../app/agents/examples/antigravity-local.json) into `mcpServers`. The same file can go in a project's `.agents/mcp_config.json`. For a server, reuse the SSH command of [claude-desktop-ssh-docker.json](../../app/agents/examples/claude-desktop-ssh-docker.json): the `mcpServers` format is the same.

## Gemini CLI

Merge the `vitrous` entry from [gemini-cli-local.json](../../app/agents/examples/gemini-cli-local.json) into `mcpServers` in `~/.gemini/settings.json` (or `.gemini/settings.json` in a project). `gemini mcp list` checks the connection.

## LM Studio

See [LM_STUDIO.md](LM_STUDIO.md). The model is chosen in LM Studio; it must be able to call tools.

## Ollama

Ollama serves models but is not an MCP client itself. A client sits in between. The most direct one is [ollmcp](https://pypi.org/project/mcp-client-for-ollama/) (`mcp-client-for-ollama`), a terminal app that connects Ollama models to stdio MCP servers:

```sh
pip install --upgrade ollmcp
ollmcp --servers-json app/agents/examples/ollmcp-local.json --model <ollama-model>
```

Adjust the path in [ollmcp-local.json](../../app/agents/examples/ollmcp-local.json). ollmcp asks before each tool call ("Human-in-the-Loop"); `/hil` turns that off or on again: keep it on for control. Open WebUI can also use MCP servers, usually through the `mcpo` proxy for a stdio server like this one. Both are third-party projects: check their current documentation.

The Ollama integration already in Vitrous (**Automations** settings) is something else: an optional image review that never commands the printer.

## Two Vitrous servers in one client

A common setup keeps Vitrous on a server and slices on the PC: one MCP entry controls the printer over SSH, a second one runs the slicing companion with `--preparation-only` (see [PREPARATION.md](PREPARATION.md)). When the companion publishes to a remote server it only exposes `atelier_help`, `atelier_files` (the server's real library) and the five `atelier_slicer_*` tools, so tool names do not collide. If a client still sees duplicates, add `--tool-prefix prep_` to one of the entries.

The control server only offers the slicing tools when a slicer is installed next to it; otherwise it keeps `atelier_slicer_catalog` alone, which says to slice with the companion. In a trial on 30 November 2026, before this fix, `qwen/qwen3-coder-30b` called the slicing tools of the control server, which has no slicer, and looped on its refusals. After an update, reconnect both MCP entries in the client.

## Choosing a model

A model must call tools reliably. Large hosted models do this well. Locally, prefer a model advertised for tool calling and of reasonable size; a small model may pick the wrong tool or arguments. Vitrous refuses incomplete or inconsistent calls and tells the model which argument is wrong, but read-only is still the right way to evaluate a model.

A good first message:

> Use only the Vitrous tools. Start with atelier_help, then atelier_context and atelier_files. Tell me the printer's real state and how old the readings are. Do not send any command.

Check the calls that were actually made and their results, not only what the model says.

## Control

Once reading works, remove `--read-only` from the client configuration and restart it. The model then gets the print request, pause, resume, cancel, light, temperature and clear-plate tools. `atelier_print` only creates a request: you review the plate, profile, filament mapping and calibration options in Vitrous and confirm there before anything is sent. On printer models not yet checked on real hardware (Adventurer 5M, 5M Pro, AD5X), the server refuses control tools unless `ATELIER_UNVERIFIED_CONTROL` is set.

Sources checked on 29 and 30 November 2026: [mcp-client-for-ollama on PyPI](https://pypi.org/project/mcp-client-for-ollama/), [MCP in LM Studio](https://lmstudio.ai/docs/app/mcp), [Antigravity MCP](https://antigravity.google/docs/mcp), [Gemini CLI MCP](https://www.geminicli.com/docs/tools/mcp-server), [Codex MCP](https://developers.openai.com/codex/mcp).
