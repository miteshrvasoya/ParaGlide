# AirHail

Voice control for business web apps: a voice server (Python, FastAPI), a web SDK with React, Vue
and Angular packages, a browser extension, and a customer portal (Next.js).

## Where things are

- `core/airhail_core/` — instant matcher (`intents.py`), planner, protocol
- `server/airhail_server/` — server, portal API, PostgreSQL access, `migrations/`
- `sdk/web/` — the SDK and voice panel; `sdk/{react,vue,angular}/` wrap it
- `connectors/extension/` — Chrome/Edge extension; `connectors/desktop/` — Windows agent
- `portal/` — customer portal, served by the server at `/portal`
- `tests/`, `examples/` (practice apps), `docs/` and `website/` (build with `python website/build.py`)

## Build and test

Linux (cloud sessions; `scripts/cloud-setup.sh` has already installed and built everything):

    .venv/bin/python -m pytest -q -p no:cacheprovider tests/core tests/server tests/commands tests/browser
    .venv/bin/python -m airhail_server

Windows: see `CONTRIBUTING.md`. `tests/desktop` runs on Windows only. The extension's browser
tests need Microsoft Edge and are skipped without it, so a change to the extension must be checked
by CI (Windows) or on a Windows computer.

- After changing `sdk/*/src` or `connectors/extension/src`, rebuild and commit `dist/` too:
  `npm run typecheck && npm run build` in the package, `node connectors/extension/build.mjs`.
- A database change is a new numbered file in `server/airhail_server/migrations/`.

## Rules

- Payments, transfers and trades are never run by voice.
- English only for now.
- What can't be taken back, what others will see (send, post, delete, submit, connect) and account
  security need a yes from the person. Typing, saving, adding and updating don't (owner's decision,
  29 December 2026).
- The repository is public: no keys, passwords, personal details or real customer data in it.
  Test data is made up.
- Tests use a scripted model. A real one needs `GEMINI_API_KEY`; without it, say the check was not run.
