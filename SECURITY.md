# Security

Vitrous drives a machine that heats to 300 °C and moves on its own. It is built to fail closed: when something is uncertain, it stops and asks a person.

## Reporting a problem

Please open a private security advisory on the repository (Security → Report a vulnerability) rather than a public issue. Include the version, how to reproduce it with synthetic data, and what you expected. Do not test against a printer that someone else owns.

## What Vitrous protects

**The printer credentials.** The LAN access code and serial number are stored in the data folder (`config/printer.json`, mode 0600) and are never sent back to the browser, the MCP client or the logs.

**The HTTP API.**
- The server listens on `127.0.0.1` only. Reaching it from another device needs a reverse proxy or VPN you run yourself.
- The `Host` header must match a configured name, which blocks DNS rebinding.
- Every state-changing request needs a CSRF token and a same-origin `Origin`.
- An optional access token closes every `/api/` and `/camera/` route. It is created automatically when `ATELIER_PUBLIC_URL` or `ATELIER_ALLOWED_HOSTS` points to another host. Browsers get an `HttpOnly`, `SameSite=Strict` session cookie derived from the token, never the token itself.
- A strict Content Security Policy (no inline script), `nosniff`, `no-referrer`, and same-origin resource policy on every response.

**Physical commands.**
- Every command goes through a challenge that expires after 90 seconds and is checked again against a fresh printer state.
- An MCP print call only creates an owner-reviewed queue request. It does not upload or start a file. The owner opens Vitrous, checks the plate and profile, reviews materials and calibration options and explicitly confirms in the web interface.
- The resulting start still requires a sliced single-plate 3MF and a mapping matching the printer's freshly reported filaments. The MCP bridge cannot mint a start challenge; its legacy plate/profile booleans cannot authorise a start.
- If a start command gets no clear answer, a durable lock (SQLite, survives restarts) blocks any new start until the job is seen running or the owner resolves it after checking the plate. Nothing is retried automatically.
- Temperature targets are bounded per printer model.
- Printer models that have not been checked on real hardware are monitoring-only unless `ATELIER_UNVERIFIED_CONTROL=1`.

**AI clients (MCP).**
- The bridge runs over stdio, opens no port, and calls a fixed list of local API routes. It has no shell, no file path argument, no raw G-code and no firmware access.
- The `--read-only` profile exposes no command tool at all.
- Tool arguments are validated against their schema, then again by the server.
- File names, notes and metadata are marked as data, not instructions, in the instructions given to the model.
- Camera images are never returned through MCP.
- The bridge file is pinned by SHA-256 in `app/agents/binding.json`; a modified bridge is refused.

**Built-in assistant (off by default).**
- The model only receives reading tools and proposals. An action runs after a click on a card built by the server from checked arguments; the model's own text cannot confirm anything. A card works once, expires after five minutes and is dropped if the current print changed.
- The chat routes need a CSRF token and a same-origin `Origin`, and the MCP bridge cannot call them.
- The model server must be at a loopback, private or Tailscale address. It receives the conversation and what the tools read, including file names. Use a token or restrict access to that server: Vitrous does not protect it.

**Files.**
- Uploads are size-limited and stored under random identifiers.
- 3MF archives are checked for entry count, total size and compression ratio, and XML with DTD or entities is ignored.
- Names sent to the printer are reduced to `[A-Za-z0-9_.-]`.
- CSV exports escape formula characters.

**Outbound connections.** Vitrous only talks to the printer at a private IPv4 address, to optional ntfy and Ollama services on loopback, and to the assistant's model server on the private network when one is chosen in the interface or with `ATELIER_CHAT_URL`. Redirects and environment proxies are ignored for these connections.

## What Vitrous does not protect

- **Anyone who can read the data folder** has the printer code and the access token. Protect the machine and its backups.
- **Without an access token**, any program that can reach the port can read the state and send commands. On a single-user PC with loopback only this is usually acceptable; on a shared server, create a token.
- **Other MCP confirmations are attestations.** `requested_by_user: true` proves that the client sent it, not that a person agreed. Keep tool-call confirmation enabled for command tools. Starts use the separate owner-review workflow because a local-model test supplied a plate-clear boolean without asking the owner.
- **Administrators and general API clients remain trusted operators.** The owner-review separation constrains the MCP tool interface; it cannot stop a program with general server/API or browser access from impersonating an operator. Do not give an untrusted model those extra capabilities.
- **A hosted AI model** receives what the tools return (state, file names, notes, history). Use a local model if that matters to you.
- **The printer's own LAN protocol** is plain HTTP on your network, authenticated by a static code. Vitrous cannot make it stronger; keep the printer on a network you trust.
- **No user accounts.** One token, one owner. Vitrous is not a multi-tenant print farm manager.

## Running it safely

1. Keep the default loopback binding. For phone access, use a VPN or an authenticated reverse proxy, and set `ATELIER_PUBLIC_URL` so the token is created.
2. Start AI clients with `--read-only`. Remove it only once you trust the model and the client asks before each command.
3. Stay near the printer the first time you use a command from a new client or on a newly supported model.
4. Back up the data folder; it holds your library and history as well as the credentials.

## Development rules

The test suite (`python3 -B tools/check.py`) uses synthetic data and refuses any non-loopback network connection. Never point the tests at a real printer.
