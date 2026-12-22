# API Testing Tool — API Workspace

A standalone, local-first API testing workspace for Python developers. Run requests from the command line or use the original Tkinter desktop interface. The GUI and CLI share the same HTTP client, request models, collection runner, validations, history and logging.

It is designed to replace common **Postman REST workflow tasks** locally. It is not a complete feature-for-feature replacement for the commercial Postman platform. No SharePoint, API subscription, account or third-party Python package is needed.

![Actual API Workspace GUI](docs/GUI-preview.png)

![Actual collection runner after three iterations](docs/Runner-preview.png)

## Features

| Category | Included |
|---|---|
| HTTP | GET, POST, PUT, PATCH, DELETE, HEAD, OPTIONS and valid custom HTTP methods (except CONNECT) |
| Parameters | Query parameters, duplicate query keys, custom request headers |
| Body | JSON, raw text, GraphQL JSON, URL-encoded form, multipart form/file uploads, binary file |
| Authentication | None, Basic, Bearer, API key in header/query, OAuth2 client credentials |
| Sessions | In-memory cookie jar, clear cookies, optional reset at each iteration |
| Response | HTTP status, elapsed time, captured byte size, headers, pretty JSON with GUI syntax colours, raw capture export |
| Tests | Status, header, text, JSON pointer equality/existence, duration and body size; explicit expected error status |
| Collections | Native JSON files, add/update/remove requests, ordered runner, collection variables |
| Environments | Native JSON or Postman environment export, OS environment fallback, request variables |
| Loops | Iterations, CSV/JSON data rows, configurable delays, stop-on-failure, reset cookies, GUI stop between requests |
| Chaining | Capture a JSON pointer into an iteration-local variable for subsequent requests |
| Import | Common Postman collection v2.1 structures and OpenAPI 3 JSON operations (subset) |
| Sharing | Native collection JSON, JSON run report, POSIX cURL snippet templates |
| History | SQLite metadata-only history, 5000 entries retained, optional disable and clear |
| Reliability | Background GUI requests, socket timeouts, body caps, nonzero exit codes, TLS certificate checks |
| Logging | Daily logs, per-run CorrelationID, seven-calendar-day retention |
| Demo API | Loopback-only example server for local end-to-end practice |

## Project structure

```text
APITestingTool/
├── APITestingTool.py
├── APITestingToolGUI.py
├── README.md
├── requirements.txt
├── .gitignore
├── api_testing_tool/
│   ├── __init__.py
│   ├── __main__.py
│   ├── models.py         # Request, response and result data models
│   ├── client.py         # Shared HTTP transport, auth, cookies and body encoder
│   ├── assertions.py     # Declarative assertions and JSON pointers
│   ├── workspace.py      # Collections, imports, environment and iteration data
│   ├── runner.py         # Loops and sequential request chaining
│   ├── history.py        # Local SQLite request metadata
│   ├── snippets.py       # POSIX cURL template generator
│   ├── logging_setup.py  # Per-run CorrelationID and daily logs
│   ├── mock_server.py    # Loopback-only sample server
│   ├── cli.py            # CLI entry point
│   └── gui.py            # Tkinter workspace
├── examples/
│   ├── demo.collection.json
│   ├── demo.environment.json
│   ├── iteration-data.csv
│   └── request.json
├── tests/
│   └── test_api_tool.py
├── docs/
│   ├── GUI-preview.png
│   └── Runner-preview.png
├── Data/                 # Created at runtime (history SQLite)
└── Logs/                 # Created at runtime (daily logs)
```

## Install in python-scripts

Extract the ZIP. Place the entire `APITestingTool` folder in:

```text
D:\Projects\Git\python-scripts\Projects\APITestingTool
```

Keep the two launchers and shared package together. You do not need to move the GUI to DesktopApps.

**Windows PowerShell:**

```powershell
cd "D:\Projects\Git\python-scripts\Projects\APITestingTool"
python --version
python -m tkinter
pip install -r requirements.txt
python APITestingTool.py --help
```

Python 3.8+ is targeted, Python 3.12 recommended. Tkinter is normally included with the standard Windows Python installer. The Tk command opens a small test window; close it before continuing. On some Linux systems, install your distribution's Tkinter package (e.g. `python3-tk`). The CLI works without Tkinter.

The optional virtual environment can be created with `python -m venv .venv`. There are no third-party runtime packages, so it is fine to use your existing Python installation. On macOS/Linux use `python3` as appropriate.

## Quick start — desktop GUI

```powershell
python APITestingToolGUI.py
```

1. Click **New request**.
2. Enter a name, select the HTTP method, and type the endpoint URL.
3. Configure **Headers**, **Params**, **Body**, **Auth**, **Tests / captures**, **Environment**, and **Options** as needed.
4. Click **Send request**. Mutating methods and uploads ask for confirmation.
5. Inspect the response tabs: Body, Headers, Tests, Run results, and History.
6. Click **Add / update** to stage the request in the collection sidebar. Create additional requests with **New request**. Collection execution uses staged requests, not un-staged editor changes.
7. Choose **Save as** to persist collection JSON. Exports use new filenames and refuse to overwrite existing files.
8. Choose **Run collection** for iteration count, data file, delay, stop-on-failure, or cookie reset options.

**Open the supplied example collection:**

```powershell
python APITestingToolGUI.py --collection examples/demo.collection.json
```

Use the Environment tab's Load environment button and select `examples/demo.environment.json`. Start the local demo server first in another terminal.

## Local demonstration server

In a separate PowerShell window:

```powershell
python APITestingTool.py mock --port 8765
```

This binds only to `127.0.0.1`; endpoints simulate a small API. They do not implement a complete server-side database, real authorization or production GraphQL execution.

| Endpoint | Demonstration |
|---|---|
| `GET /health` | HTTP 200 JSON |
| `GET /users` | List users |
| `POST /users` | Return simulated new ID 42 |
| `GET /users/42` | Retrieve simulated user |
| `GET /auth` | Bearer token `demo-token` |
| `POST /token` | Simulated OAuth token response |
| `GET /cookie` / `GET /cookie-check` | In-memory cookie session |
| `POST /graphql` | Simulated GraphQL response |
| `/echo` | Echo method, body and query |
| `/status/404` | Expected HTTP error |

Stop the server with Ctrl+C.

## CLI examples

Run commands from the project folder. The initial set uses the local demo API.

### GET, POST and query parameters

```powershell
python APITestingTool.py send GET http://127.0.0.1:8765/health
python APITestingTool.py send GET http://127.0.0.1:8765/echo -P "name=Ruchik" -P "page=1"
python APITestingTool.py send GET http://127.0.0.1:8765/health --expect-status 200 --expect-ms 1000 --summary
python APITestingTool.py send-spec examples/request.json
```

For portable Windows shell quoting, save JSON request body in a file (for example `body.local.json` with `{"name":"Ruchik"}`) and run:

```powershell
python APITestingTool.py send POST http://127.0.0.1:8765/users --body-type json --body-file body.local.json --expect-status 201
```

Headers use `-H "Name: value"`, query parameters use `-P "name=value"`. For sensitive headers use a template and an environment variable rather than literal credentials in your terminal history.

### Authentication

An auth JSON file can be supplied with `--auth-file` or included in a request spec. Examples:

```json
{"type":"bearer","token":"{{API_TOKEN}}"}
```

```json
{"type":"basic","username":"{{API_USER}}","password":"{{API_PASSWORD}}"}
```

```json
{"type":"api_key","name":"X-API-Key","value":"{{API_KEY}}","in":"header"}
```

API key placement may be `header` or `query`. Prefer headers if the API permits; query keys can be written to server logs. The app also supports OAuth2 **client credentials**, exchanging client ID and secret with HTTP Basic at the token endpoint and using the returned bearer token in the target request:

```json
{
  "type":"oauth2",
  "token_url":"{{TOKEN_URL}}",
  "client_id":"{{CLIENT_ID}}",
  "client_secret":"{{CLIENT_SECRET}}",
  "scope":"read"
}
```

OAuth token endpoints must use HTTPS except for loopback demos. Tokens are not cached between requests. OAuth authorization code/PKCE, device codes and refresh-token management are not implemented.

Example local test using a real PowerShell environment variable (the token below is only the public demo token):

```powershell
$env:API_TOKEN = "demo-token"
python APITestingTool.py send GET http://127.0.0.1:8765/auth -H 'Authorization: Bearer {{API_TOKEN}}'
```

Use `--env path.json` to load a local environment file, or use the process environment for secret placeholders. Never commit real secrets to Git. Native collections can contain literal data if you explicitly save it, and are not encrypted.

### HTTP response assertions

All checks are declarative JSON. No arbitrary JavaScript/Python is executed.

```json
[
  {"type":"status","equals":200},
  {"type":"header","name":"Content-Type","equals":"application/json"},
  {"type":"contains","text":"success"},
  {"type":"json","pointer":"/data/0/id","equals":42},
  {"type":"exists","pointer":"/data"},
  {"type":"max_ms","value":1000},
  {"type":"max_bytes","value":100000}
]
```

Header equality matches any header of the supplied name exactly. JSON pointers support arrays and RFC 6901 escaping for slashes and tildes. Body checks fail if capture is truncated. Without an explicit successful status check, HTTP 4xx/5xx are failures. Expected 404/401 etc. can pass if a matching status check passes. Returned 3xx responses are considered successful by default unless checks require another status.

### Body formats

Native request templates use `body.type` and the associated fields:

```json
{"type":"json","content":{"name":"{{name}}"}}
```

```json
{"type":"graphql","content":{"query":"query { hello }","variables":{}}}
```

```json
{"type":"form","fields":[["name","Ruchik"],["category","demo"]]}
```

```json
{"type":"multipart","fields":[
  {"name":"description","type":"text","value":"Example"},
  {"name":"file","type":"file","path":"D:/Projects/example.txt"}
]}
```

```json
{"type":"binary","path":"D:/Projects/example.txt"}
```

For CLI form/multipart, pass the JSON array of fields as `--body-file` with the appropriate body type. For binary, pass the actual file as `--body-file`. Relative file paths resolve from the application's working directory. Review imported upload paths; sending uploads transmits local file contents.

### Loops, collection runner and data-driven testing

The supplied demo includes six requests, including user ID capture and reuse.

**Run one iteration:**

```powershell
python APITestingTool.py run examples/demo.collection.json --env examples/demo.environment.json --yes
```

**Run three iterations, one per CSV row:**

```powershell
python APITestingTool.py run examples/demo.collection.json --env examples/demo.environment.json --data examples/iteration-data.csv --report run-report.json --yes
```

This sends 18 requests (6 requests × 3 rows). Explicit count overrides the data row count; if count exceeds rows, rows cycle. With no data, default iterations is one. A JSON data file may be an array of scalar-value objects, e.g. `[{"name":"Alice"},{"name":"Bob"}]`.

**Run ten loops and stop after the first failure:**

```powershell
python APITestingTool.py run examples/demo.collection.json --env examples/demo.environment.json --iterations 10 --delay-ms 250 --stop-on-failure --reset-cookies --yes
```

Use `--yes` only after reviewing all collection URLs, methods, credentials, and file uploads. Repeated requests can create, update or delete API resources. No automatic retry is performed.

**Capture values for request chaining:** on a successful earlier request, add:

```json
"captures": [{"name":"userId","pointer":"/id"}]
```

Then use `{{userId}}` in the next request's URL, body, params or headers. Captures are in-memory and reset per iteration; they are not persisted to reports. Variable precedence (highest first): captured variables, reserved `iteration`, data row, active environment/CLI override, collection variables, OS environment fallback. Replacement is single-pass. For JSON string bodies containing placeholders, supply valid JSON after substitution; structured JSON content is preferred for safe string escaping.

GUI stop uses a cancellation flag checked between requests; it cannot undo a request already delivered or interrupt a blocking HTTP call. The configurable delay is at most 60 seconds. Runs are sequential, not load tests. Limit is 50,000 requests per run and 10,000 iterations. Reports retain response metadata and test results, not all response bodies.

### Import and share

Export your existing Postman collection as JSON. Then:

```powershell
python APITestingTool.py import-postman "D:\Exports\postman.json" imported.collection.json
python APITestingTool.py import-openapi "D:\Exports\openapi.json" api.collection.json
python APITestingTool.py curl examples/request.json
```

The GUI **Import** button detects Postman collection or OpenAPI 3 JSON. Imports are templates only: they do not send any requests. Review warnings and each imported request before running.

Postman v2.1 folder items are flattened into names like `folder/request`. Common methods, URL, query, headers, body modes, collection variables and supported authentication are converted. Disabled params/headers are skipped. Duplicate headers are collapsed with warnings. JavaScript tests, pre-request scripts, workflows, dynamic built-in variables, unsupported authentication and unsupported body formats require manual migration. Unsupported auth/body is blocked, rather than silently sending unauthenticated or with an empty body.

OpenAPI 3 JSON imports common HTTP operations, scalar parameter defaults/examples, path placeholders, and JSON examples. External/local references, complex schemas, alternative server overrides and declared security schemes require review; no ref resolution or schema generation. YAML input is not supported. Conversion does not guarantee a runnable collection until you configure variables/security.

The cURL generator emits **POSIX shell** commands with safe shell quoting and unresolved `{{variables}}`. It does not execute commands, fetch OAuth tokens or substitute secrets. Literal data in templates can still appear in generated commands. Use the GUI cURL button to copy a template. PowerShell requires appropriate quoting/variable substitution or use `curl.exe` with adapted arguments.

### History and reports

```powershell
python APITestingTool.py history --limit 20
python APITestingTool.py history --json
python APITestingTool.py clear-history --yes
python APITestingTool.py --no-history send GET http://127.0.0.1:8765/health --summary
python APITestingTool.py send GET http://127.0.0.1:8765/health --save-response health.json
```

SQLite records timestamp, request name, method, origin (scheme+host+port), status, timing, byte size, iteration, outcome, and CorrelationID. It does **not** record raw request/response bodies, URLs including paths/query strings, headers, bearer tokens or cookie contents. Names and origins can still be sensitive. The GUI shows the most recent 200 entries; CLI can show up to 5000. Use `--no-history` before the command to disable storage. History is metadata, not automatic request replay. Saved collections support replay.

Responses are captured to at most 5 MiB by default, configurable from 1 byte to 50 MiB. The GUI preview is limited to 250,000 characters; raw export saves captured bytes, not necessarily the entire response. Compressed responses are not decompressed automatically; binary/compressed data can be exported. TLS verification is always enabled. HTTP socket timeouts are per blocking operation, not strict whole-run deadlines. Same-origin GET/HEAD redirects can be enabled; cross-origin redirects and mutating-method redirects are not automatically followed. Direct connection is used (system/proxy configuration is not automatically used). Custom Host, framing and proxy headers are disallowed.

## Logging, errors and exit codes

```powershell
python APITestingTool.py --verbose --log-dir "D:\APILogs" send GET http://127.0.0.1:8765/health
python APITestingTool.py --data-dir "D:\APIData" history
```

Daily log files such as `Logs/APITestingTool-2026-12-22.log` contain a shared per-launch CorrelationID. The handler switches files at local midnight and removes expired tool logs outside the seven-calendar-date retention window at startup/rotation. Unrelated files are not removed. Request/response bodies, raw header values, URL query strings and credentials are not written to logs.

Exit codes: 0 success; 1 validation/transport/assertion/HTTP failure or cancellation; 2 invalid CLI arguments; 130 Ctrl+C. Collection results may be partially complete if stopped. A transport failure or timeout does not guarantee the server did not receive the request.

## Verification

```powershell
python -m unittest discover -s tests -v
python -m compileall -q APITestingTool.py APITestingToolGUI.py api_testing_tool tests
```

24 automated tests exercise request models, query encoding, methods, auth, OAuth token exchange, cookie sessions, GraphQL/form/binary/multipart bodies, response limits, redirects, timeout, assertions, chaining, CSV and collection loops, history, Postman/OpenAPI imports, snippets and CLI. Tests use temporary local HTTP servers and files with no external internet dependency.

A separate live Tkinter GUI smoke test loaded the sample collection, sent a real GET request to a temporary loopback HTTP server, confirmed response/history, and displayed a successful 18-request (three-iteration) report. Actual screenshots are in `docs/`. Tested on Linux using Python 3.12/Tk 9.0 with a virtual graphical display. Windows-specific Tk themes, hosted endpoints, older Python runtimes, all third-party auth configurations, and all import variants have not been exhaustively tested.

## Scope compared with Postman

This version is a substantial local HTTP/REST/GraphQL-over-HTTP workspace, not the proprietary interface or a complete Postman platform clone. Features not included: cloud collaboration/sync, public hosted mocks/monitors/documentation, built-in AI, OAuth authorization-code/PKCE and refresh management, digest/NTLM/AWS SigV4 authentication, arbitrary Postman JavaScript execution, Newman-compatible exact collection runner, full Postman/OpenAPI import/export fidelity, gRPC/WebSocket/SSE streaming, proxy/client-certificate configuration, load testing, and encrypted secret vault. The bundled mock is a local practice server with fixed endpoints, not a general hosted mock builder.

Use only APIs you own or are authorized to test. Review requests, especially loops, credentials, file paths and destructive methods, before sending.

## Repository conventions

- SYNOPSIS / DESCRIPTION / EXAMPLE / NOTES module docstrings.
- CLI and GUI share the application core.
- pathlib paths, self-contained requirements, daily CorrelationID logs and clear error exit codes.
- README with sample commands and actual test scope.
- Regenerate your existing repository's generated INDEX.md using its generate_index.py workflow after committing the project.
