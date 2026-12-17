# Changelog

## [1.1.1] - 2026-12-17

Security update for backend packages. If you use Hugging Face models in embedding nodes, update from 1.1.0 or earlier.

### Security

- Updated backend packages with known vulnerabilities, including Transformers, PyTorch, Authlib, filelock, and Soup Sieve. The Transformers update closes a flaw that let a malicious Hugging Face model run code when an embedding node loaded it.
- orjson and ChromaDB still have advisories without a fixed release. The orjson ones affect only workflows that use a remote Chroma, Pinecone, or Milvus store, so connect those only to servers you trust; see ISSUE-006 in the [project status ledger](assets/docs/project_status_ledger.md).

## [1.1.0] - 2026-12-17

Adds output restore after a refresh, makes the Windows launcher more reliable, and updates dependencies with known vulnerabilities.

### Upgrading

Git checkouts launched with 1.0.1 contain local changes to two tracked files that block `git pull`. Stop the app, then run this before pulling:

```powershell
git restore app/server/uv.lock settings/configurations.json
```

The first launch then updates dependencies and rebuilds the frontend. Saved workflows, settings, and run history are kept.

### Added

- The workflow editor shows the last run's output again after a page refresh. Importing a workflow or loading a template clears it.
- Compilation diagnostics appear in a panel that can be collapsed.
- `start_on_windows.bat -RebuildFrontend` forces a frontend rebuild before launch.

### Changed

- The launcher compares file contents instead of timestamps, so it rebuilds the frontend only when its sources, dependencies, or built files require it.
- Cleanup in `setup_and_maintenance.ps1` is faster.

### Fixed

- The launcher no longer fails now and then because the backend window closed during startup, and a slow window no longer counts as a failed start.
- Stopping or cleaning up one installation no longer stops backends that belong to other applications or other copies of ParaGraph.
- Launching after an update installs changed backend packages; previously the old ones stayed in place.
- Launching no longer modifies tracked files in a Git checkout.
- The backend serves the interface to clients that do not send a `text/html` Accept header.
- The locked backend install works again: `uv.lock` had an outdated project version.

### Security

- Updated frontend packages, including Vite and React Router; `npm audit` reports no known vulnerabilities.
- Updated backend packages that handle uploads, web requests, and TLS, including Starlette, python-multipart, pypdf, Pillow, urllib3, and cryptography. Advisories remain in other, mostly indirect, backend packages; see the [project status ledger](assets/docs/project_status_ledger.md).

## [1.0.1] - 2026-11-10

Patch release with launcher, configuration, node, and documentation updates since 1.0.0.

- The launcher now runs a single backend process that serves the built frontend, the `/api` path, and the execution WebSocket from one origin; the Vite preview server is no longer started.
- `start_on_windows.bat` launches the app (PowerShell 7 required); `setup_and_maintenance.ps1` provides the maintenance menu, with safer cleanup and uninstall and launch timing reporting.
- Provider settings save automatically and can be stored as named profiles; the SQLite database can be switched from the Configurations page.
- CORS policy and runtime settings are configurable through `settings/.env`.
- Local text-safety, text-transformation, HTML-to-text, retrieval, and vector-store nodes were validated and several node contract defects fixed.
- Custom node import validation is stricter and its UI feedback clearer.
- README refreshed with screenshots; known limitations are unchanged and tracked in the [project status ledger](assets/docs/project_status_ledger.md).

## [1.0.0] - 2026-10-18

First stable local web application release.

- Includes the visual workflow editor, node catalog and templates, deterministic local execution, run history, SQLite persistence, and Windows launcher.
- Documents clone, configuration, startup, usage, and troubleshooting for a local Windows setup.
- Corrects the manual backend startup instructions and aligns frontend package metadata to version 1.0.0.
- Updates vulnerable frontend dependencies and records the exact dependency tree in the lockfile.
- Provider execution and several external node families remain dependent on configured services and have limited validation; see the [project status ledger](assets/docs/project_status_ledger.md).
