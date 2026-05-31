# v2.0 — Running the new Next.js frontend against the Flask backend

The v2 stack is now live. Two processes:

```
┌────────────────────────┐         ┌────────────────────────┐
│  Next.js dev server    │  proxy  │  Flask app             │
│  http://localhost:3000 │ ──────▶ │  http://127.0.0.1:5000 │
│  (browser sees this)   │         │  (JSON API at /api/v1) │
└────────────────────────┘         └────────────────────────┘
```

Same-origin from the browser's POV (Next proxies `/api/v1/*` to Flask),
so cookies + CSRF "just work" with no CORS plumbing.

---

## 1. Prerequisites

- **Python 3.10+** with `pip`. (Phase-1 dependency, unchanged.)
- **Node.js 22 LTS** and **npm 10+**. If `node --version` fails or
  your `npm install` errors with `MODULE_NOT_FOUND` for an internal
  module like `@npmcli/fs`, reinstall Node from
  https://nodejs.org/en/download — that resets a broken npm.

Verify:

```bash
python --version    # 3.10 or newer
node --version      # v22.x
npm --version       # 10.x
```

---

## 2. Start the Flask backend

From the project root:

```bash
# one-time
pip install -r requirements.txt

# every session
python app.py
```

You should see:

```
[INFO] Database file: .../attendance_system.xlsx
[INFO] QR codes: .../static/qrcodes
 * Running on http://127.0.0.1:5000
```

Smoke-test the new JSON layer:

```bash
curl http://127.0.0.1:5000/api/v1/csrf
curl http://127.0.0.1:5000/api/v1/tenant
curl http://127.0.0.1:5000/api/v1/dashboard
```

Each returns a small JSON document. If they 404, you're running
an older copy of `app.py` — pull the latest changes (Phase 12 added
`api_v1.py` + registered the blueprint).

---

## 3. Start the Next.js frontend

In a **second** terminal, from the project root:

```bash
cd apps/web
npm install     # first run only
npm run dev
```

Output:

```
   ▲ Next.js 15.5.18
   - Local:        http://localhost:3000
   - Network:      http://192.168.x.x:3000

 ✓ Ready in 2.4s
```

Open http://localhost:3000 in a browser. Root redirects to
`/dashboard`.

---

## 4. What you should see

- **Dashboard** — KPI tiles (Present / Absent / Late / At-risk),
  attendance heatmap, two lower panels. KPI values come from the
  live Flask `/api/v1/dashboard` endpoint; absence + parent panels
  are mocked (those endpoints land in v2.2).

- **Attendance** — Camera mock, manual `Scanner input` field
  (auto-focused). Type a StudentID, press **Enter** — the scan
  hits `POST /api/v1/attendance/scan` and:
  - Present → counter "Present" increments by 1.
  - Duplicate → toast (TBD; for now the right-rail card updates).
  - Unknown → red banner with the error message.

- **Year context** — Top sidebar shows the current active workbook
  + academic year, read live from the Flask Settings sheet.

If you see a warm-amber banner saying
**"Showing demo data — backend at /api/v1 not reachable."**
the Next side couldn't reach Flask. The page still renders with
mock data so the UI is never broken; fix the Flask side and refresh.

---

## 5. Configuration

Drop a `.env.local` next to `apps/web/package.json` to point at a
non-default Flask origin (e.g. Docker, Codespaces):

```bash
FLASK_ORIGIN=http://flask.local:5000
```

Other Flask env vars (unchanged from earlier phases):

```bash
ATTENDANCE_HOST=127.0.0.1
ATTENDANCE_PORT=5000
ATTENDANCE_DEBUG=1
ATTENDANCE_SECRET_KEY=<override-in-production>
```

---

## 6. Live JSON contract (what v2 ships today)

| Method | Path                          | Purpose                                |
|--------|-------------------------------|----------------------------------------|
| GET    | `/api/v1/csrf`                | SPA bootstrap; returns CSRF token      |
| GET    | `/api/v1/me`                  | Current user (stub until v2.2 auth)    |
| GET    | `/api/v1/tenant`              | School name + active academic year     |
| GET    | `/api/v1/dashboard`           | KPI counts (Present/Absent/Late/Risk)  |
| GET    | `/api/v1/students`            | All students (Age — not DOB)           |
| GET    | `/api/v1/students/:id`        | Single student                         |
| GET    | `/api/v1/attendance/today`    | Today's attendance rows                |
| POST   | `/api/v1/attendance/scan`     | Mark present (CSRF required)           |
| GET    | `/api/v1/years`               | Available academic-year files          |
| POST   | `/api/v1/years/switch`        | Switch active year (CSRF required)     |

Error shape on failure (uniform):

```json
{ "error": { "code": "csrf_failed", "message": "Security check failed." } }
```

POSTs need an `X-CSRF-Token` header (Next does this automatically
via `getCsrfToken()` in `apps/web/lib/api.ts`).

---

## 7. Building for production

Frontend:

```bash
cd apps/web
npm run build
npm run start          # serves the built app on :3000
```

Backend (development server is fine for trials, replace with gunicorn
or waitress for real production):

```bash
# Linux / macOS
gunicorn -w 2 -b 127.0.0.1:5000 app:app

# Windows
waitress-serve --listen=127.0.0.1:5000 app:app
```

Put both behind a reverse proxy (nginx / Caddy) for HTTPS. The Next
side `next.config.mjs` rewrite is dev-only; in production point the
reverse proxy at `/api/v1/*` → Flask directly.

---

## 8. Troubleshooting

**npm install fails with `MODULE_NOT_FOUND` for `@npmcli/fs`**
Your npm itself is broken. Reinstall Node.js from nodejs.org.

**`/api/v1/*` returns 404**
Flask is running an older `app.py`. The Phase 12 commit added the
`api_v1` blueprint. Pull the latest code and restart Flask.

**Scan returns 403 Security check failed**
The CSRF token is bound to the session cookie. If you've cleared
cookies, refresh the page; the Next side will fetch a fresh token
before the next POST.

**Dashboard shows the "demo data" banner**
Flask isn't reachable from where Next is running. Confirm
`curl http://127.0.0.1:5000/api/v1/csrf` works from the same
machine. If you changed the Flask port, set `FLASK_ORIGIN` in
`apps/web/.env.local`.

**Year switch doesn't update what the dashboard shows**
The dashboard is cached client-side until you refresh the page or
hit refetch. v2.4 wires TanStack Query so the cache invalidates on
year change.

---

## 9. What's next (v2.1+)

These are the next reasonable steps in the migration plan from
`ATTENDANCE_OS_DESIGN.md` §22:

- **v2.1** — Real camera scanner with `zxing-wasm`, replacing the
  manual input box.
- **v2.2** — NextAuth + role-based dashboards.
- **v2.3** — Absence-case model + drawer (new schema in the
  workbook, new endpoints).
- **v2.4** — TanStack Query everywhere; remove the bespoke
  `useFetch` in `apps/web/lib/hooks.ts`.
- **v2.5** — Parent PWA at `apps/web/app/(parent)/`.

Each maps to ~1–3 weeks of work and ships independently.
