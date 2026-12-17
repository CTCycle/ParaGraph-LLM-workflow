# Deployment
Last updated: 2026-12-17

## Supported Operation Model
- start_on_windows.bat is the supported Windows application entry point; it invokes setup_and_maintenance.ps1 -Launch. The PowerShell script provides the maintenance menu.
- The launcher runs a single backend process that serves the UI and API; there is no separate production frontend server.
- For development, the FastAPI backend and the Vite dev server can be started manually as separate processes.

## Limitations And Constraints
- No installer, standalone executable, or container image is produced by this repository.
- Long-running workflow execution uses background threads with poll and event-stream status updates.
- `PARAGRAPH_CLOUD_MODE=true` is a restricted deployment mode: executable Python tool collections are disabled. Use schema-only tool collections when workflows must run in that mode.
- Runtime-heavy folders such as `runtimes`, `app/server/.venv`, and `app/client/node_modules` are operational artifacts, not source-of-truth code.

## Operational Guidance
- Keep `settings/.env` local and derive it from `settings/.env.example` when needed.
- Do not commit generated runtime environments, dependency folders, logs, or user data.
- Keep these notes aligned with `setup_and_maintenance.ps1` and the manual startup commands.
