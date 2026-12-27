# AirHail customer portal

The place where a company that uses AirHail sets up voice control in its app, checks that it works,
and sees how it is doing. **Next.js (App Router) + React + TypeScript**, over the Python voice
server's `/portal/api` (FastAPI, `server/airhail_server/portal.py`).

It is separate from the AirHail team's dashboard (`/admin`, for the operator). A customer signs in
with their app key and password and only ever reaches their own app.

Customers sign up themselves at `/portal/signup/` (switch off with `AIRHAIL_SIGNUP=0`), get their key and
secret once, and sign in later with their email or app key.

| Page | What it has |
|---|---|
| Overview | key numbers for 7 days, chart, plan use, setup progress, latest failures |
| Usage | 1/7/30/90 days, chart or table, plan and rate limits, speed, what is used most, CSV download |
| Failures | why commands failed (with what to do), where it fails most, unsupported requests, latest failures |
| Setup & connection | live "is it working?" check, key and server, code for 5 frontends, token signing in 4 backends |
| Settings | voice on/off, allowed addresses, new secret (shown once), password, plan, what AirHail keeps |
| Activity | change log of the app's setup |
| Help | how a command works, safety, glossary, failure reasons, common problems |

## Run it

```powershell
npm ci
npm run build          # writes out/ — the Python server serves it at http://127.0.0.1:8780/portal/
npm run typecheck
```

Development with hot reload (start the voice server first, `python -m airhail_server`):

```powershell
npm run dev            # http://127.0.0.1:3100/portal/  — /portal/api is forwarded to :8780
```
Set `AIRHAIL_SERVER` if the voice server is not on `http://127.0.0.1:8780`.

## How it is put together

- `next build` makes a static site (`output: "export"`, `basePath: "/portal"`); there is no Node server
  in production. The Python server serves `out/` with its own security headers and handles Next's
  data-file names (`server/airhail_server/portal.py`, class `Pages`).
- Same origin as the API, so the sign-in cookie (`airhail_portal`, HttpOnly, SameSite=Strict, path
  `/portal`) just works and nothing is sent to another site.
- No UI library and no chart library: `app/globals.css` and `components/Chart.tsx`.
- `lib/api.ts` has the API shapes; `components/data.tsx` loads the app (every 15 s) and the numbers
  (every 30 s) and sends a signed-out person to the sign-in page.
