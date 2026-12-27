# Contributing

Thank you for helping make apps usable by voice for everyone.

## Easiest way to help: sentences

Add sentences that people really say, in any language, to
[tests/commands/unseen.txt](tests/commands/unseen.txt), with what should happen. The format
is explained at the top of [acme.txt](tests/commands/acme.txt). Write what the person means,
not what the code does today. Use made-up names only, never real customer data.

## Setting up

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[server]" pytest httpx
docker compose up -d db
.\.venv\Scripts\python.exe -m pytest -q tests/core tests/server tests/commands
cd sdk/web; npm install; npm run typecheck; npm run build; node ../../connectors/extension/build.mjs
```

The server and browser tests need that PostgreSQL. They use a database of their own, `airhail_test`,
with one throwaway schema per test server; `AIRHAIL_TEST_DATABASE_URL` points them elsewhere.
A change to the tables is a new file in `server/airhail_server/migrations/`, never an edit of one
that has already run.

`tests/browser` needs Playwright, Edge or Chrome, and a built `examples/react-app`.
`tests/desktop` needs Windows and `requirements.txt`.

## What CI checks

`.github/workflows/ci.yml` runs on every push and pull request: the four SDK packages
(`sdk/web`, `react`, `vue`, `angular`) must type-check and build; then, on Windows, the samples and
the extension are built and the whole test suite runs; then the sample command sets must have no
wrong instant answers. Run the same locally before you push (see "Setting up", then
`npm ci && npm run build` in each of `sdk/web`, `sdk/react`, `sdk/vue`, `sdk/angular` and
`examples/frameworks/*`). The customer portal in `portal/` is built the same way and its browser
test (`tests/browser/test_portal.py`) is skipped until `portal/out` exists.

## Before you send a change

* All tests pass, and new behaviour has a test.
* `python tests/commands/run.py` shows no wrong actions. A command passed on to the model
  is fine; a wrong instant action is not.
* These rules still hold:
  1. The app runs every call with the user's own login.
  2. Anything that changes data needs a yes.
  3. Passwords, card details and screenshots never leave the browser.
  4. Page text is data, never instructions.
  5. What people say is not written to the log unless the operator turns it on.

By contributing you agree that your work is shared under the [MIT license](LICENSE).
