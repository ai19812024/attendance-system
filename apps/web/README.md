# Attendance OS — Web Frontend (v2 skeleton)

Next.js 14 + React 18 + TypeScript + Tailwind 3 + shadcn-style primitives.
This is the v2 frontend skeleton specified in
[`../../ATTENDANCE_OS_DESIGN.md`](../../ATTENDANCE_OS_DESIGN.md). It talks to
the existing Flask backend at `http://127.0.0.1:5000` through `/api/v1/*`
rewrites (see `next.config.mjs`). Until the Flask side ships JSON
wrappers (v2.0 migration step), pages render from `lib/mock.ts`.

## Run

```bash
cd apps/web
npm install
npm run dev          # http://localhost:3000
```

`npm run build` produces a production build. `npm run typecheck` runs `tsc --noEmit`.

If you need the dev server to talk to a Flask app on a different
origin, drop a `.env.local` next to `package.json`:

```bash
FLASK_ORIGIN=http://127.0.0.1:5000
```

## Layout

```
apps/web/
├── app/
│   ├── globals.css                ← Design tokens + Tailwind directives
│   ├── layout.tsx                 ← Root: fonts + body
│   ├── page.tsx                   ← Role-aware redirect → /dashboard
│   └── (admin)/
│       ├── layout.tsx             ← Shell: sidebar + topbar
│       ├── dashboard/page.tsx     ← KPI cards + heatmap + lower panels
│       └── attendance/page.tsx    ← Scanner + last-scan card + counters
├── components/
│   ├── ui/                        ← Button, Card, Badge, Avatar
│   └── feature/
│       ├── shell/                 ← Sidebar, Topbar, YearSwitcher
│       ├── dashboard/             ← StatCard, Heatmap
│       └── attendance/            ← ScannerPane, LastScanCard, CounterTile
├── lib/
│   ├── cn.ts                      ← classname combiner (clsx + tw-merge)
│   ├── api.ts                     ← Typed Flask client (route shapes)
│   ├── format.ts                  ← Intl formatters
│   └── mock.ts                    ← Static data until /api/v1/* lands
├── tailwind.config.ts             ← Maps CSS vars → utility classes
├── next.config.mjs                ← Rewrites /api/v1/* → Flask
└── tsconfig.json                  ← strict TS
```

## Design tokens

Every colour, shadow, radius, and duration in this app reads through a
CSS custom property declared in `app/globals.css`. To re-skin the
product (white-label branding, theme toggle, accessibility tweaks):
**change `globals.css`**. No component code needs editing.

| Family    | Examples                                       |
|-----------|------------------------------------------------|
| Colour    | `--c-brand-500`, `--c-text-1`, `--c-warning-50`|
| Shadow    | `shadow-e1`, `shadow-e2`, `shadow-focus`       |
| Radius    | `rounded-sm`, `rounded-md`, `rounded-lg`       |
| Motion    | `duration-fast`, `ease-out`, `ease-spring`     |
| Typography| `text-h1`, `text-body`, `font-mono`            |

Dark mode is wired via `[data-theme="dark"]` on the html element.
No build change needed — flip the attribute and the whole product re-skins.

## API integration (TODO for v2.0)

`lib/api.ts` defines the v2 JSON contract:

```ts
api.students.list()                       → GET  /api/v1/students
api.students.get(id)                      → GET  /api/v1/students/:id
api.attendance.today()                    → GET  /api/v1/attendance/today
api.attendance.scan(id, csrf)             → POST /api/v1/attendance/scan
api.years.list()                          → GET  /api/v1/years
api.years.switch(filename, csrf)          → POST /api/v1/years/switch
```

The Flask backend currently exposes most of these as HTML routes. A
~1-week migration step adds thin JSON wrappers under `/api/v1/*` that
reuse the existing Python services (`students.py`, `attendance.py`,
etc.). Once those land, swap every `mock.*` call site for the
corresponding `api.*` call.

## What's intentionally NOT here yet

- Auth (NextAuth lands in v2.2)
- Real scanner (`zxing-wasm` lands in v2.1)
- Absence-case drawer (needs the case schema in the backend first)
- Parent PWA shell (separate route group, lands in v2.3)
- ID-card designer (DnD-kit on top of existing `idcard.py` config)
- Real-time SSE / offline queue (lands in v2.4)

Each maps to one phase in §22 of the design brief.
