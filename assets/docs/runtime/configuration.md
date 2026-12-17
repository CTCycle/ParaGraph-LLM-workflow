# Configuration
Last updated: 2026-12-17

## Shared Configuration Sources
- Shared environment keys are loaded from `settings/.env`.
- Database connection settings live in `<RESOURCES_ROOT>/database_config.json`.
- User-facing backend application settings are stored in the currently active database.
- Deployment runtime values, including API paths, listener addresses and ports, and CORS policy, are supplied through `settings/.env`.
- The UI-driven `/configurations` bundle accepts only session-scoped provider configurations; the API rejects other fields.

## Default Local Values
- `.env.example` provides defaults such as:
  - `FASTAPI_HOST=127.0.0.1`
  - `FASTAPI_PORT=5002`
  - `UI_HOST=127.0.0.1`
  - `UI_PORT=8002`
  - `VITE_API_BASE_URL=/api`
  - `CORS_ALLOWED_ORIGINS=` (blank disables cross-origin browser access)
  - `CORS_ALLOW_CREDENTIALS=false`
  - `CORS_ALLOWED_METHODS=GET,POST,PUT,PATCH,DELETE,OPTIONS`
  - `CORS_ALLOWED_HEADERS=Authorization,Content-Type`
  - `RELOAD=false`
- `PARAGRAPH_RESOURCES_DIR` is blank by default, which keeps shared resource data under `data`.
- Set `PARAGRAPH_RESOURCES_DIR` to an absolute path or a path relative to the repository root to relocate resource data, including the embedded SQLite database.

## Runtime Settings
- Launcher option `2` creates or refreshes dependencies and the frontend build. Option `3` explicitly rebuilds the frontend. Application launch repairs missing or outdated dependencies independently, then serves the existing build when its content fingerprint is current.
- The Providers section in `/config` automatically saves provider-specific endpoint, credential, and model metadata edits to the active database after a 400 ms debounce. These are user provider settings; the frontend API path and server listener endpoints are supplied through `.env`. Blur and page exit flush pending edits; subsequent provider operations read the saved values without an application restart. Successful saves are acknowledged inline, and failed saves remain visible while the edited values stay on screen.
- Named configuration profiles are optional snapshots. Saving a profile does not gate ordinary settings persistence; loading one replaces the active provider configuration, including its stored credentials, in the current database.
- The Database section in `/config` keeps edits as a draft. **Test Connection** validates a draft without changing the active database. **Apply** is the only settings confirmation: the backend validates and prepares the target schema before activating it, then atomically writes `<RESOURCES_ROOT>/database_config.json`. A failed switch leaves the previous database active.
- PostgreSQL and MySQL remain supported by workflow database nodes only; they are not internal application database backends.
- On upgrade, the old `DATABASE_INSERT_BATCH_SIZE` value is imported into the database configuration file once and removed from `.env`. Legacy `settings/configurations.json` values are imported transactionally into the initial database and removed after commit.
- Internal application persistence always uses embedded SQLite. PostgreSQL settings belong only to user-configured workflow database nodes and are not used for application records.
- Provider credentials and endpoint overrides are persisted as canonical
  `provider_configurations` records.
- Ollama is represented by one provider configuration with an optional
  `base_url` and `metadata.chat_model` / `metadata.embedding_model`. DeepSeek,
  LM Studio, and llama.cpp use the same provider-configuration contract.
- Default provider endpoints:
  - DeepSeek: `https://api.deepseek.com`
  - LM Studio: `http://localhost:1234/v1`
  - llama.cpp: `http://localhost:8080/v1`

## Cross-Runtime Communication
- Frontend to backend communication targets the relative API base path `/api`.
- `VITE_API_BASE_URL` selects that frontend API path at build time. `FASTAPI_HOST`, `FASTAPI_PORT`, `UI_HOST`, and `UI_PORT` configure the backend and frontend listeners. Optional CORS origins, methods, headers, and credential policy are configured with `CORS_ALLOWED_ORIGINS`, `CORS_ALLOWED_METHODS`, `CORS_ALLOWED_HEADERS`, and `CORS_ALLOW_CREDENTIALS` in `settings/.env`.
- In development, the Vite dev server proxies `/api` to the backend and strips the prefix. In launcher/production mode, the backend itself strips the `VITE_API_BASE_URL` prefix, serves the built files under `runtimes/cache/frontend-dist`, and returns `index.html` for browser navigations (`Accept: text/html`) so client routes such as `/nodes` survive a reload; `/docs`, `/redoc`, and `/openapi.json` remain backend pages.
- WebSocket execution streaming uses `/api/executions/ws/runs/{run_id}` derived from the current origin.
- The Windows launcher starts uvicorn, waits for `/docs` and the application root, then opens the backend URL.

## Frontend Build Freshness
- The launcher records a SHA-256 fingerprint at `runtimes/cache/frontend-dist/.paragraph-build-fingerprint` after a successful `npm run build`.
- The fingerprint includes every file under `app/client/src` (except unit tests and test setup) and `app/client/public`, `index.html`, `package.json`, `package-lock.json`, `tsconfig.json`, `tsconfig.node.json`, `vite.config.ts`, the pinned Node version, and the effective `VITE_API_BASE_URL` exposed to the frontend bundle. A separate inventory, `.paragraph-build-artifacts`, lists the built files so that a missing output file is detected.
- A missing output, missing or malformed fingerprint, changed content, or changed `VITE_API_BASE_URL` triggers a rebuild. A source timestamp change without a content change does not.
- Dependency repair is independent of the build fingerprint: a SHA-256 stamp tracks the frontend package files and Node version, and `uv sync --check` compares the Python environment with `uv.lock`.
- `FASTAPI_HOST`, `FASTAPI_PORT`, `UI_HOST`, `UI_PORT`, `RELOAD`, and CORS settings are runtime-only values. Changing them does not invalidate a current compiled bundle; the launcher applies listener settings when starting uvicorn (`UI_HOST`/`UI_PORT` apply only to the Vite dev server), and the backend applies CORS settings at startup. `VITE_API_BASE_URL` is build-time input and is included in the frontend fingerprint.
- A failed or interrupted build does not receive a new fingerprint. The next launch therefore rebuilds.

## Shared Runtime Data
- Shared runtime data lives under `PARAGRAPH_RESOURCES_DIR` when configured, or under `data` by default. This includes `database_config.json`, the selected SQLite database, logs, artifacts, node assets, workflow templates, and model assets. The active workflow graph remains in browser storage and JSON exports.
- The launcher imports `settings/.env` into the process environment before starting either process. `FASTAPI_HOST`, `FASTAPI_PORT`, `UI_HOST`, `UI_PORT`, and `RELOAD` are required (the UI values only matter for development); missing or invalid runtime values fail fast rather than selecting hidden port fallbacks. CORS settings are optional and read by the backend from the same environment file; an empty `CORS_ALLOWED_ORIGINS` leaves cross-origin access disabled.
- All disposable runtime, test, tool, browser, and generated frontend-build data is kept under `runtimes/cache`. This hierarchy is separate from persistent application runtime data and user resources under the configured resource root.
- Database switching is live for the supported single-worker backend: active workflow jobs must finish or be cancelled, and current database sessions are drained before activation. Changing `PARAGRAPH_RESOURCES_DIR` or using multiple backend workers requires a restart so every process reads the same configuration.
