# Lathe Local Server API (`lathe serve`)

`lathe serve` exposes a local HTTP + WebSocket API around Lathe's existing orchestrator (`TaskRouter`, `Agent`, `DualAgent`) and `EventBus` so editor extensions, local web UIs, and scripts can drive Lathe safely.

## Installation & Starting the Server

Install the optional `[ui]` extra (`fastapi`, `uvicorn`, `websockets`):

```bash
uv tool install 'lathe-agent[ui]'
```

Launch the server (default port `7420`):

```bash
lathe serve --port 7420
```

At startup, Lathe prints the URL and a freshly generated random session token:

```text
Lathe Local Server listening on http://127.0.0.1:7420
Session Token: <RANDOM_TOKEN>
Pass via header `Authorization: Bearer <token>` or `?token=<token>`.
```

## Security Model

1. **Loopback Only:** Always binds to `127.0.0.1` (never `0.0.0.0`).
2. **Session Token Required:** Every REST request and WebSocket connection must present the startup token via one of:
   - Header: `Authorization: Bearer <token>`
   - Header: `X-Lathe-Token: <token>`
   - Query parameter: `?token=<token>`
   Missing or invalid tokens receive HTTP `401` (or WebSocket close code `1008`).
3. **Origin Lock:** If an `Origin` header is present, only localhost origins (`http://localhost:*`, `http://127.0.0.1:*`, `http://[::1]:*`) are accepted. Cross-site origins are rejected with HTTP `403`.
4. **Secret Masking:** `GET /config` never exposes API keys or token values.
5. **Project Sandbox:** `GET /files` allows read-only inspection strictly inside the target project folder (`..` and outside paths return `403`).

---

## REST Endpoints

Set `TOKEN=<your-session-token>` for the examples below.

### `GET /health`

Health check and server metadata.

```bash
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:7420/health
```

```json
{
  "status": "ok",
  "version": "1.3.0",
  "host": "127.0.0.1"
}
```

### `GET /config`

Returns the active configuration with all API keys and MCP environment secrets masked. Optionally pass `?session_id=<id>`.

```bash
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:7420/config
```

```json
{
  "settings": {
    "mode": "auto",
    "privacy": "local-only",
    "max_agent_steps": 25
  },
  "roles": {
    "coder": { "backend": "ollama", "model": "..." }
  },
  "keys": {
    "gemini": { "configured": false, "masked": "-", "source": "not set" },
    "groq": { "configured": true, "masked": "gsk_••••1234", "source": "keychain" }
  }
}
```

### `GET /sessions`

Lists active server sessions and saved sessions on disk.

```bash
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:7420/sessions
```

### `POST /sessions`

Creates a new session bound to a local project directory.

```bash
curl -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"path": "/path/to/my-project"}' \
  http://127.0.0.1:7420/sessions
```

```json
{
  "session_id": "a1b2c3d4e5",
  "path": "/path/to/my-project",
  "mode": "auto",
  "privacy": "local-only",
  "created_at": "2026-12-09T18:30:00+00:00",
  "updated_at": "2026-12-09T18:30:00+00:00",
  "message_count": 0
}
```

### `GET /sessions/{id}/diff`

Returns the unified git diff accumulated in the session workspace.

```bash
curl -H "Authorization: Bearer $TOKEN" \
  http://127.0.0.1:7420/sessions/a1b2c3d4e5/diff
```

### `POST /sessions/{id}/undo`

Restores the working tree to the latest session checkpoint.

```bash
curl -X POST \
  -H "Authorization: Bearer $TOKEN" \
  http://127.0.0.1:7420/sessions/a1b2c3d4e5/undo
```

### `GET /files?path=`

Read-only file/directory listing restricted to the project folder (pass optional `&session_id=<id>`).

```bash
curl -H "Authorization: Bearer $TOKEN" \
  "http://127.0.0.1:7420/files?session_id=a1b2c3d4e5&path=src"
```

---

## WebSocket Endpoint (`/sessions/{id}/ws`)

Connect with token in header or query param:

```text
ws://127.0.0.1:7420/sessions/a1b2c3d4e5/ws?token=<TOKEN>
```

### Client → Server Messages

Send a user prompt:

```json
{"type": "message", "text": "fix typo in @README.md"}
```

Reply to a tool permission prompt (`allow`, `deny`, or `always`):

```json
{"type": "permission_reply", "id": "3f9a1c02b8e1", "decision": "allow"}
```

Reply to a dual-mode plan checklist (`approve` / `reject`):

```json
{"type": "plan_reply", "decision": "approve"}
```

### Server → Client Events

All `EventBus` and interactive approval events stream as JSON:

| Event `type` | Fields | Description |
| --- | --- | --- |
| `thinking` | `content`, `step_index` | Step status or reasoning start |
| `token` | `delta`, `content`, `step_index` | Streamed output token delta |
| `tool_start` | `tool_id`, `tool_name`, `arguments`, `risk_level` | Tool execution starting |
| `tool_end` | `tool_id`, `tool_name`, `success`, `output`, `error`, `duration_ms` | Tool finished |
| `diff` | `path`, `diff`, `summary` | File modification unified diff |
| `plan_created` | `plan_goal`, `total_steps`, `steps`, `risks` | Dual-mode plan generated (waits for `plan_reply`) |
| `review` | `step_number`, `step_title`, `verdict`, `summary`, `issues` | Step code review verdict |
| `permission_request` | `id`, `tool_name`, `arguments`, `risk_level`, `command`, `path` | Interactive tool approval prompt (waits for `permission_reply`) |
| `final` | `content`, `total_steps` | Final response completed |
| `error` | `message` | Agent halt or error |
