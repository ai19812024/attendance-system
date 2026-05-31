# Attendance OS — Premium UI/UX + System Design Brief

A complete redesign and architecture specification for upgrading the
current Flask + Bootstrap attendance app into a modern, multi-tenant,
investor-demo-grade school operating system.

---

## 0. Where we are vs where this brief takes us

**Today (v1, Flask + Bootstrap):** monolithic Python app, Excel as
storage, server-rendered Jinja templates, Bootstrap 5 styling. Works
offline, modular Python, multi-year, structured data — but visually
it's a competent admin tool, not a product.

**Target (v2, this brief):** a premium SaaS shell where the same
Python backend powers a Next.js + shadcn/ui frontend with proper
design tokens, real-time updates, role-based dashboards, PWA support,
and a component library that can absorb a full school ERP over the
next 18 months. The Flask layer becomes an API surface; the Excel
file becomes one of several pluggable storage backends.

**Non-goals for v2.0:**
- Rewriting the Excel-backed Python services. Phase 1–11 work stays.
  v2 calls them over JSON.
- Building every promised module now. The brief specifies *how* to
  add them — Fee, Transport, Hostel, etc. — without locking them in.
- Replacing Flask with another framework. The current backend is
  fine; only its presentation surface changes.

---

## 1. Strategy + positioning

**Product positioning.** A school operating system, not a school
admin form. The verbs are *scan, mark, notify, decide, escalate*,
not *enter, save, export*. Every screen should answer **"what
should I do next"** before it explains the data.

**Audience priority order:**
1. **Teacher** — daily user, classroom-bound, often on a tablet at
   the door. Marking 30 students must take <10 seconds.
2. **Parent** — mobile-first, ad-hoc usage, must succeed in 1–2 taps.
3. **Admin / principal** — desktop, analytical, needs filters,
   exports, audit trail.
4. **District / multi-school operator** — desktop, comparative
   dashboards, identity-and-access-management plumbing.

**Three-second rule.** The first three seconds of every screen tell
the user (a) where they are, (b) what's their current scope (which
year, which class, which student), (c) the single primary action.
Cards lead with that primary action, not with metadata.

**Calm-tech principles.**
- Default to white space. Information density earns its way in.
- One accent colour per screen, never two competing emphases.
- Motion exists for state changes, not for entrance flourishes.
- Negative space is information — empty list ≠ broken list.

---

## 2. Information architecture

### 2.1 Sitemap (v2 routes)

```
/                            → role-aware landing
                              · teacher → /attendance/today
                              · admin   → /dashboard
                              · parent  → /parent

/dashboard                   Admin/analytics home
/attendance                  Today's roster (default tab)
  /attendance/scan           Full-screen scanner
  /attendance/history        Past days
/absences                    Case list (CRM-style)
  /absences/:id              Single absence ticket
/students                    Directory
  /students/:id              Detail
  /students/:id/edit         Edit drawer
/parents                     Parent directory (admin view)
/teachers                    Staff directory
/classes                     Class roster + schedule
/reports                     Report builder + saved views
/analytics                   Heatmaps, trends, AI insights
/notifications               Inbox
/id-cards                    Card designer + batch print
/settings                    Tabbed: General, Branding, Roles,
                             Integrations, API keys, Billing
/parent                      Parent home (mobile shell)
  /parent/leave              Submit leave request
  /parent/history            Attendance history
  /parent/qr                 Show child's QR
```

### 2.2 Navigation hierarchy

- **Primary sidebar (desktop / tablet):** vertical, collapsible,
  pinnable. 9 fixed items + "more" overflow. Always shows the
  active academic year as a small selector at the top.
- **Top bar:** breadcrumb on the left, omnibox in the middle
  (`Cmd+K` opens), notification + profile on the right.
- **Bottom tab bar (mobile parent):** 4 items max — Home, Leave,
  History, More.
- **Contextual right-rail:** opens on demand for details (student
  drawer, absence drawer). Never modal. Multiple can stack on
  desktop, single sheet on mobile.

### 2.3 Role-aware navigation

A `useRoleNavigation()` hook returns a filtered nav tree from a
declarative `nav.config.ts` keyed by role. Each item declares
`requires: ['student.read', 'attendance.write', ...]`. The same
config feeds the omnibox, the mobile bottom bar, and the kebab
overflow.

---

## 3. Design system + tokens

### 3.1 Colour tokens (CSS variables; light first, dark mirrored)

```css
:root {
  /* Brand */
  --c-brand-50:  #EEF3FF;
  --c-brand-100: #DCE6FF;
  --c-brand-300: #8EA8FF;
  --c-brand-500: #2E5BFF;   /* primary action */
  --c-brand-700: #1F3FB0;
  --c-brand-900: #0E1F66;

  /* Neutrals (warm gray, NOT pure gray) */
  --c-bg:        #FAFAF7;   /* warm white app background */
  --c-surface:   #FFFFFF;   /* cards */
  --c-surface-2: #F4F4F0;   /* hover, subtle panels */
  --c-border:    #E6E6E0;
  --c-border-strong: #C7C7C0;
  --c-text-1:    #16181D;   /* charcoal, primary text */
  --c-text-2:    #4A4F58;
  --c-text-3:    #7A7F8A;   /* hint, muted */
  --c-text-on-brand: #FFFFFF;

  /* Semantic */
  --c-success-50:  #E8F6EE;
  --c-success-500: #1F8C50;
  --c-success-700: #136639;
  --c-warning-50:  #FFF7E2;
  --c-warning-500: #C58A12;
  --c-warning-700: #8E6004;
  --c-error-50:    #FCEBEB;
  --c-error-500:   #B23C3C;
  --c-error-700:   #80222A;
  --c-info-50:     #EBF1FA;
  --c-info-500:    #2A6FB8;

  /* Focus ring — always brand, 2 px solid, never just outline:none */
  --c-focus: #2E5BFF;
}

[data-theme="dark"] {
  --c-bg:        #0B0D11;
  --c-surface:   #14181F;
  --c-surface-2: #1B2129;
  --c-border:    #262C36;
  --c-border-strong: #353D49;
  --c-text-1:    #E7EAEF;
  --c-text-2:    #B0B5BF;
  --c-text-3:    #7A8090;
  --c-brand-500: #527CFF;
  --c-brand-700: #6E91FF;
}
```

**State derivations:**
- Hover background = `color-mix(in oklab, var(--c-text-1) 4%, transparent)`
- Active background = `color-mix(in oklab, var(--c-text-1) 8%, transparent)`
- Disabled foreground = `color-mix(in oklab, var(--c-text-1) 38%, var(--c-bg))`
- Focus = box-shadow `0 0 0 2px var(--c-bg), 0 0 0 4px var(--c-focus)`
  (double-ring trick so focus is visible on busy backgrounds).

**No gradients in production UI.** One exception: hero banners in
marketing or empty states (very soft, ≤8 % luminance difference).

### 3.2 Typography

Stack: `"Inter Variable", -apple-system, "SF Pro Text", "Segoe UI",
sans-serif` for UI. Headings use the same family with `font-feature-
settings: "ss01", "cv11"` for the tighter Inter cuts (Linear-style).
Numerics use `tabular-nums` everywhere a value can change in place.

| Token        | Size / line-height | Weight | Use                             |
|--------------|--------------------|--------|---------------------------------|
| `display-xl` | 40 / 48 px         | 600    | Marketing only                  |
| `display`    | 32 / 40 px         | 600    | Hero in empty states            |
| `h1`         | 24 / 32 px         | 600    | Page titles                     |
| `h2`         | 18 / 26 px         | 600    | Card titles, drawer headers     |
| `h3`         | 15 / 22 px         | 600    | Section dividers                |
| `body`       | 14 / 22 px         | 400    | Default text                    |
| `body-strong`| 14 / 22 px         | 500    | Emphasis in body                |
| `meta`       | 13 / 20 px         | 400    | Captions, hints                 |
| `mono`       | 13 / 20 px         | 500    | StudentID, IDs, codes (JetBrains Mono Variable) |

Line lengths capped at ~70ch for prose, 36ch for cards.

### 3.3 Spacing, radius, elevation, motion

```
Spacing scale: 0, 2, 4, 8, 12, 16, 20, 24, 32, 40, 48, 64 px
Radius:        0, 4, 8, 12, 16, 24, full
Elevation:
  e0  none
  e1  0 1px 2px rgba(20,24,40,0.04)
  e2  0 4px 12px rgba(20,24,40,0.06)
  e3  0 12px 32px rgba(20,24,40,0.10)
  e4  0 24px 64px rgba(20,24,40,0.14)
Motion:
  fast    120 ms cubic-bezier(0.2, 0, 0, 1)
  base    180 ms cubic-bezier(0.2, 0, 0, 1)
  slow    260 ms cubic-bezier(0.2, 0, 0, 1)
  spring  cubic-bezier(0.34, 1.56, 0.64, 1)  (drawer open)
```

Hover and focus animations: `fast`. Modal + drawer: `base`. Page
transitions: `slow`. Reserved-motion media query disables anything
non-essential; only opacity stays.

---

## 4. Component inventory (shadcn/ui mapped)

Foundational primitives stay shadcn defaults; **everything** below
is wrapped in `<components/ui/...>` so design tokens flow through
one place.

| Family       | Primitive (shadcn)           | Custom variants                                 |
|--------------|------------------------------|-------------------------------------------------|
| Button       | Button                       | `primary`, `secondary`, `tertiary`, `danger`, `ghost`, sizes `sm/md/lg/icon` |
| Input        | Input, Textarea              | with `prefix`/`suffix` slots, error state       |
| Select       | Select, Combobox             | Combobox is the workhorse (Cmd+K shortcut)     |
| Switch       | Switch                       | with helper text inline                         |
| DatePicker   | Popover + Calendar           | range picker for reports                        |
| Card         | Card                         | `compact`, `interactive`, `bordered` variants   |
| Table        | TanStack Table + headless    | virtualized, column-pinning, server-side sort  |
| Drawer       | Sheet                        | side: right (detail), bottom (mobile)           |
| Modal        | Dialog                       | reserved for confirmations only                 |
| Toast        | Sonner                       | top-right desktop, top-center mobile            |
| Toolbar      | Custom                       | sticky page chrome with filters                 |
| Tabs         | Tabs                         | underline style, never pills                    |
| Badge        | Badge                        | semantic colour variants                        |
| Avatar       | Avatar                       | with status dot, fallback initials              |
| Tooltip      | Tooltip                      | 600 ms open delay                               |
| Command      | Command                      | `Cmd+K` palette                                 |
| Menu         | DropdownMenu                 | right-rail kebabs                               |
| EmptyState   | Custom                       | illustration + 1 CTA + secondary link           |
| Skeleton     | Skeleton                     | matches the final layout exactly                |
| Breadcrumb   | Custom                       | omits when one level                            |
| StatCard     | Custom                       | value, label, delta, sparkline                  |
| Heatmap      | Custom (D3 underneath)       | attendance density grid                         |
| Scanner      | Custom (zxing-wasm)          | camera + manual input fallback                  |
| CardDesigner | Custom (DnD-kit)             | drag-and-drop ID card builder                   |

All components consume tokens via Tailwind config. Zero hard-coded
hex values in component code.

---

## 5. App shell + global patterns

### 5.1 Layout grid

```
┌─────────────────────────────────────────────────────────────┐
│ Top bar  Breadcrumb           ⌘K          🔔  Profile▾     │
├──────┬──────────────────────────────────────────────────────┤
│ Side │ Page header                                          │
│ bar  │   Title         Tabs / filters    Primary CTA        │
│      │ ─────────────────────────────────────────────────────│
│      │                                                      │
│      │ Main content                                         │
│      │                                                      │
│      │                                                      │
└──────┴──────────────────────────────────────────────────────┘
```

- Sidebar 240 px expanded, 64 px collapsed (icons only).
- Content max-width 1280 px on wide screens (Apple-style — even on
  ultrawide, never let lines stretch).
- 24 px horizontal gutter between sidebar and content.

### 5.2 Year + tenant context (sticky)

Top-left of the sidebar:

```
┌──────────────────────────┐
│ Maple Hill Academy   ▾   │  ← tenant switcher (multi-school)
│ AY 2025-2026         ▾   │  ← academic year switcher
└──────────────────────────┘
```

These are the same primitives — a Combobox each — and they're
deliberately ALWAYS visible. The current Flask app already supports
year switching; v2 surfaces it as ambient context everyone sees.

### 5.3 Command palette (`⌘K`)

- Fuzzy-search across: students, classes, routes, recent actions.
- Inline actions: "Mark Alice Present today", "Open absence #1042".
- Keyboard-first. Same palette opens from the omnibox click.

---

## 6. Dashboard

**Composition:** four KPI stat cards across the top, a wide
attendance heatmap below, two side-by-side panels (recent absences,
parent activity) at the bottom.

```
┌─────────────────────────────────────────────────────────────┐
│ Good morning, Ms. Patel.   ·  AY 2025-2026                  │
├──────────┬──────────┬──────────┬───────────────────────────┤
│ Present  │ Absent   │ Late     │ At risk (AI)              │
│ 412      │  18      │   5      │   3  ▲                    │
│ ↑ 96.0%  │ ↓ -4     │ —        │ "Likely to be absent"     │
└──────────┴──────────┴──────────┴───────────────────────────┘
┌─────────────────────────────────────────────────────────────┐
│ Attendance heatmap — last 30 days                           │
│ █ █ █ ▌ █ █ █  █ █ █ █ █ █ █  █ █ ▌ █ █ █ █  ...           │
└─────────────────────────────────────────────────────────────┘
┌──────────────────────────────┬──────────────────────────────┐
│ Recent absence cases         │ Parent activity              │
│  • Asha Kumar – pending      │  • 12 leave requests today   │
│  • John Smith – approved     │  • 4 responses sent          │
│  ▸ View all                  │  ▸ Open inbox                │
└──────────────────────────────┴──────────────────────────────┘
```

- Each KPI card uses tabular-nums for value, an inline sparkline for
  trend, and a single comparator (vs yesterday / vs last week).
- Heatmap is selectable: click a day, the lower panels filter to it.
- The "At risk" card is the only one with a coloured halo (warning
  amber, very subtle 8% alpha glow) — AI insights earn a single
  visual cue across the whole product. Don't sprinkle it elsewhere.

---

## 7. Attendance screen — the 10-second flow

This is the bet of the product. The scanner replaces a roster as
the primary input. Roster is the *background*; scanner is the foreground.

### 7.1 Tablet layout (default)

```
┌─ AY 2025-2026 · Class 10-A · 32 students ─────────────── × ┐
│                                                            │
│                  ┌──────────────────┐                      │
│                  │                  │                      │
│                  │   [ Camera ]     │   Last scanned:      │
│                  │                  │   ┌─────────┐        │
│                  │                  │   │ photo   │        │
│                  │                  │   │ Alice K │        │
│                  │ ScannerID input  │   │ ID S001 │        │
│                  └──────────────────┘   │ Present │        │
│                                         │ 08:14:23│        │
│                                         └─────────┘        │
│                                                            │
│ ───────────────────────────────────────────────────────── │
│  ● Present 22   ● Absent 0   ● Late 0   ● Unmarked 10     │
│ ───────────────────────────────────────────────────────── │
│  [ Mark all unmarked Absent ]   [ Bulk actions ▾ ]         │
└────────────────────────────────────────────────────────────┘
```

- Camera input via `zxing-wasm`. Falls back to keyboard auto-focus
  if no camera permission (the current Flask app's pattern).
- Last-scanned card animates from the camera area into the side
  slot. 180 ms spring. Plays a soft chime (`<32 KB OGG`). Photo
  scales from 80 → 120 → 100 px (subtle bounce).
- Status pills at the bottom are live counters; clicking one filters
  the underlying roster drawer (slides up on swipe-up gesture).
- All four status changes are 1-keystroke once a student is focused:
  `P`, `A`, `L`, `E`. Undo with `⌘Z` (5-second window).

### 7.2 Failure + edge states

- **Scan unknown ID:** shake animation, deep-red flash, 400 ms,
  then auto-reset.
- **Duplicate scan:** amber flash + "Already marked at 08:14" toast,
  the student card already animates out — don't re-add it.
- **No connectivity:** small chip top-right `● Offline`, scans are
  queued locally (IndexedDB), syncs when back; chip flips to
  `↻ Syncing 4`.
- **Wrong year selected** (admin scenario): banner
  `You're scanning into AY 2024-2025. Switch?` with a 1-click
  switch.

### 7.3 Mobile (teacher's phone)

Single column. Scanner on top, then a compact list below
filtered to "Unmarked" by default. Tap a row → swipe right for
Present, swipe left for Absent. Long-press for menu (Late /
Excused / Note). Bottom-anchored CTA: "Submit class attendance".

---

## 8. Absence management (CRM-style)

Absences are first-class records, not derived rows of the
attendance log. Each one is a case with state.

### 8.1 Case schema

```
Absence
  id              UUID
  student_id      FK
  year_id         FK
  start_date      Date
  end_date        Date (nullable; open-ended → escalation)
  status          enum: requested, approved, denied, expired
  reason_code     enum: illness, family, sport, religious, other
  reason_text     text
  documents       []          (parent uploads)
  decided_by      user
  decided_at      timestamp
  follow_ups      []          (school-side actions)
  timeline        []          (immutable activity feed)
```

### 8.2 List view

Two columns + filter rail:

```
┌─ Absences ─── Filter: status: open ─────── [ + New case ] ┐
│ #1042  Asha Kumar    10-A   Illness    Pending   2 days   │
│ #1041  John Smith    10-B   Family     Approved 1 day     │
│ #1040  Liam Park     10-A   Other      Pending  5 hrs ●   │
└────────────────────────────────────────────────────────────┘
```

Tags pinned by colour: pending = amber dot, approved = green dot,
denied = neutral, escalated = red. Click row → right-rail drawer
opens to the case.

### 8.3 Case drawer

Three vertical sections inside the drawer:

1. **Header.** Student avatar + name + class + the case number
   (`#1042`). Status badge. Date range.
2. **Body.** Reason text, attached documents (PDF/JPG), parent's
   explanation as a chat bubble.
3. **Timeline.** Activity feed: submitted → school requested
   doctor's note → parent attached doctor's note → principal
   approved. Each entry author-attributed, ISO timestamp.

Footer: `Approve` / `Deny` / `Request more info`. Each pushes a
new timeline event and (when configured) a notification to the
parent.

### 8.4 Escalation rules

Configurable in Settings → Absences:

- *Open-ended absences over N days* → escalate to principal.
- *Parent hasn't responded in N hours* → reminder push.
- *Student has M absences this term* → flag in dashboard "At risk".

Rules render as small chip-pipelines in the settings page, similar
to Linear's automation rules.

---

## 9. Parent portal (mobile-first)

The parent experience must be **stupidly simple**. Three tabs +
profile. The home screen is one card.

### 9.1 Home

```
┌──────────────────────────────┐
│ Hi, Mary                     │
├──────────────────────────────┤
│   ┌────────┐                 │
│   │ photo  │  Asha Kumar     │
│   │  Asha  │  Class 10-A     │
│   └────────┘                 │
│                              │
│   ● Present today  08:14     │
│                              │
│  [ Request leave →   ]       │
│  [ Show child's QR  →]       │
└──────────────────────────────┘
```

- Single primary CTA per screen. Never two.
- Status pill uses semantic green; if absent, semantic red with
  a "Why?" link that opens the absence case so the parent can
  add an explanation.

### 9.2 Leave request flow (1–2 taps)

1. Tap "Request leave" → opens a sheet with three preset reason
   chips (Illness / Family / Other) and a single date range picker.
2. Tap reason → if Illness, optional photo of doctor's note
   (camera button). Tap Send.
3. Toast: "Submitted. The school will review shortly."

No form labels, no field-by-field validation. The sheet is the
form.

### 9.3 PWA + push

Installable PWA. Web push for: leave decisions, school
announcements, attendance anomalies ("Asha was marked Late today"
— optional opt-in). No marketing pushes. Ever.

---

## 10. ID card designer

Replaces the current static JSON layout with a visual designer.

### 10.1 Editor canvas

```
┌──── Front ──────────────┐  ┌──── Properties ─────────┐
│                         │  │ Element: Text           │
│   ┌──────────────────┐  │  │ Value: {name}           │
│   │ ┌─────┐          │  │  │ Font: Inter / 24 px     │
│   │ │photo│ Asha K   │  │  │ Color: Charcoal         │
│   │ └─────┘ Class 10A│  │  │ Align: Left             │
│   │         ID S001  │  │  │ Position: 200, 180      │
│   └──────────────────┘  │  └─────────────────────────┘
│                         │  ┌──── Elements ───────────┐
│                         │  │ + Text                  │
└─ Back ──────────────────┘  │ + Photo placeholder     │
                             │ + QR code               │
                             │ + Barcode (Code-128)    │
                             │ + Image / Logo          │
                             │ + Magnetic strip (mock) │
                             │ + RFID badge (mock)     │
                             └─────────────────────────┘
```

- DnD-kit for drag/drop. Snap-to-grid every 8 px.
- Live preview swaps `{name}`, `{class}`, `{student_id}`,
  `{school_name}`, `{school_address}`, `{phone}` with the
  currently selected student or a chosen sample.
- Save = writes JSON to `static/id_templates/config.json` (same
  shape the current `idcard.py` already understands — **no backend
  change needed**).

### 10.2 Batch generation

- Filter students (class, enrollment, tag) → "Generate PDF batch".
- Output: A4 sheet with 10 cards per page (5×2) for cutting; or
  a multi-page PDF for badge printers (one card per page, CR80).
- Progress bar streams from the server (Server-Sent Events).

### 10.3 Future-ready badge features

Each element type is *just a row* in `config.json` — adding
RFID/NFC/magstripe later is one Python render function + one
"Add element" entry. The current `_RENDERERS` dispatch in `idcard.py`
is already set up for this.

---

## 11. Reports + analytics

Two distinct surfaces, one model.

**Reports** is a *builder*. Pick a date range, dimensions, filters →
preview a table → save as a view → schedule it.

**Analytics** is *curated* dashboards: heatmap, trend lines,
top/bottom classes, term comparisons. Built on top of the same
query layer, just pre-configured.

### 11.1 Saved views

Like Airtable views. A user creates a filter set ("Pending leaves
for 10-A this month"), names it, pins it to the sidebar. Shareable
URL with the filter state in query params.

### 11.2 Export centre

Single page that lists all exports the user has triggered, with
status (queued / processing / ready). Email + push notifies on
completion. Files retained for 30 days. Each filename carries the
academic year prefix (current Flask app already does this).

---

## 12. Notifications + activity

A dedicated `/notifications` route shows:

- **Inbox** — items requiring action (leave decisions, escalations).
- **Activity** — read-only feed of everything that happened.
- **Settings** — per-channel toggles (email, push, SMS), per-event.

Toast notifications (Sonner) for in-app transient events only.
Persistent notifications go through this inbox so nothing is lost.

---

## 13. Settings + admin

Tabbed page:

```
General · Branding · Roles & permissions · Integrations · API keys
       · Academic years · Audit log · Billing
```

- **Branding** controls the white-label tokens (`--c-brand-*`,
  logo, school name). Applied at runtime via the design-token CSS
  variable layer; no rebuild needed.
- **Roles & permissions** is a matrix: roles × capabilities.
- **Integrations**: WhatsApp Cloud API (already implemented), SMS
  providers, Google SSO, Microsoft SSO, Zoom for class links.
- **Audit log** is read-only with infinite scroll; every state
  mutation is recorded server-side.
- **Academic years**: lives where it does today, only prettier.

---

## 14. Tech stack + project layout

### 14.1 Frontend (new)

```
apps/web/
  app/
    (auth)/
    (parent)/
    (admin)/
    api/                    ← Next.js route handlers proxying Flask
  components/
    ui/                     ← shadcn primitives, themed
    feature/
      attendance/
      absences/
      students/
      idcard/
  lib/
    api.ts                  ← typed REST client
    auth.ts                 ← NextAuth glue
    realtime.ts             ← SSE / WebSocket
    offline.ts              ← IndexedDB queue
    role.ts
  styles/
    tokens.css              ← all design tokens
    globals.css
  tailwind.config.ts
  package.json
```

- Next.js 14 (app router), React 18, TypeScript strict, Tailwind
  CSS, shadcn/ui, Radix primitives, TanStack Table + Query, Sonner,
  zxing-wasm, DnD-kit, Recharts (or Visx for analytics).
- ESLint + Prettier + tsc in CI. No Storybook required for v2 —
  Ladle is lighter if you want one.

### 14.2 Backend (existing, kept)

Current Flask app gains:

```
/api/v1/students            CRUD
/api/v1/attendance/scan     existing endpoint, JSON-only
/api/v1/attendance          query rows
/api/v1/absences            new
/api/v1/reports             new
/api/v1/years               existing year switching
/api/v1/idcard/config       GET/PUT (replaces config.json editing)
/api/v1/idcard/render       front.png / back.png / pdf
/api/v1/notifications
/api/v1/audit
```

API contract:
- JSON only, `application/json`.
- ISO 8601 timestamps with timezone.
- Errors uniform shape: `{ error: { code, message, details? } }`.
- Pagination cursor-based (`?cursor=...&limit=...`).
- Auth: bearer token (JWT, RS256), refresh tokens rotated, 7-day
  TTL on access.

The Excel-storage layer (current `database.py`) stays. **Excel
becomes one of several adapters** — see §16.

---

## 15. State management + data flow

- **TanStack Query** for everything server-state. No Redux.
- **Zustand** for genuinely local UI state (sidebar collapsed,
  filter rail open, scanner camera permission).
- **URL is the truth** for filterable lists. Saved views = URL +
  name. Every report shareable as a link.
- **Optimistic updates** for attendance marking (P/A/L/E). The
  scanner UI never blocks on the server response — it animates,
  reconciles in the background, rolls back with a toast on failure.
- **Mutations** carry an idempotency key (`uuid v7`) so an offline
  queue can retry without duplicate writes.

---

## 16. Multi-tenant + storage abstraction

The current single-school Excel-backed system is the v1 path. To
scale to multi-school, the storage adapter pattern in Python:

```python
class StorageBackend(Protocol):
    def students_list(self, year_id: str) -> Iterator[dict]: ...
    def students_upsert(self, year_id: str, rows: list[dict]) -> None: ...
    def attendance_append(self, year_id: str, row: dict) -> None: ...
    # etc.

class ExcelStorage(StorageBackend):   # current code, wrapped
class PostgresStorage(StorageBackend): # multi-tenant target
class SQLiteStorage(StorageBackend):   # offline-first single-school
```

`database.py` already centralises path resolution and locking, so
this refactor is straightforward — the public functions in
`students.py`, `attendance.py`, `reports.py` already speak in dicts
and never assume openpyxl-specific types. Swap the backend, keep the
API.

Multi-tenant:

- One schema per tenant, OR one shared schema with a
  `tenant_id` column on every row + row-level security.
- Recommended: shared schema, RLS, with per-tenant encryption keys
  for documents (PII at rest).
- Tenant identity flows through every request via a JWT claim and
  is enforced at the storage adapter boundary, not the route.

---

## 17. Real-time + offline

### 17.1 Real-time

Server-Sent Events for unidirectional updates (new scans, new
absence cases, dashboard counters). WebSockets reserved for the
scanner stream and live class roster. Both subscribe per tenant +
year.

### 17.2 Offline-first

- Scanner page works offline (PWA, service worker).
- Scans queue in IndexedDB with idempotency keys.
- On reconnect, drain queue → POST in order → emit toasts for each
  success/failure.
- Conflict resolution: server is authoritative. If the server says
  "already marked" because someone else scanned the same kid first,
  the local entry is reconciled silently.

---

## 18. Mobile + tablet optimisation

- All touch targets ≥ 44×44 px.
- Drag handles 24 px tall (TanStack Table column reorder).
- Right rail collapses to a bottom sheet on `<lg` breakpoints.
- Tab bar replaces sidebar on `<md`.
- Scanner is full-screen on `<sm`.
- Long lists virtualised with `react-virtuoso` so a 5,000-student
  school remains 60 FPS.

Breakpoints:

```
xs   0–599
sm   600–839
md   840–1023
lg   1024–1279
xl   1280–1599
2xl  1600+
```

---

## 19. Accessibility checklist (WCAG 2.2 AA)

- Every interactive element has a visible focus ring (double-ring
  technique above).
- Text contrast ≥ 4.5:1; large text ≥ 3:1.
- All form fields have associated `<label>` (not placeholder-only).
- All icon-only buttons have `aria-label`.
- Drawer + modal trap focus, restore on close.
- `prefers-reduced-motion` honoured everywhere.
- Keyboard shortcuts publicly listed under `?` overlay.
- Screen-reader live regions for scan results
  (`role="status"`).
- Colour is never the sole signal: every status pill carries a
  glyph or short label too.

---

## 20. Animation principles

- **Motion ≤ 260 ms.** Anything longer feels like a delay.
- **One animation per state change.** Don't compose unrelated
  motions on the same trigger.
- **Use opacity + transform.** Avoid animating `top/left/width`.
- **Spring for personality, ease for utility.** Drawer = spring,
  toast = ease, page transition = ease.
- **No looping animations** outside loaders. A pulsing dot is fine;
  a pulsing CTA is not.

---

## 21. Intelligence layer (light, honest)

- **Predictive absence flag.** Roll a 30-day window of attendance
  per student, train a tiny logistic-regression model server-side
  ("at-risk = absent ≥ 4 of 30, or 2 consecutive Mondays absent,
  or marked Late ≥ 5 times"). Show as a single badge — never
  punish the kid in the UI.
- **Smart suggestions** in the omnibox: "Mark 10-A absent batch?"
  on Friday afternoons (the teacher's habit).
- **Anomaly detection** for the admin: "Class 10-B attendance
  dropped 12% this week." One sentence + sparkline. Click to drill.

AI features should *always* be clearly labelled, dismissable, and
explainable in one sentence. Never automate a decision the school
hasn't explicitly opted into.

---

## 22. Migration path from current Flask app

You don't need to rewrite anything. Path:

1. **Phase v2.0 – API layer.** Wrap the existing Python functions
   (`students.list_students`, `attendance.mark_attendance`, etc.)
   behind `/api/v1/...` JSON endpoints in the same Flask app.
   Keep the existing Jinja UI working in parallel. (~1 week.)
2. **Phase v2.1 – Next.js skeleton.** Spin up `apps/web` with the
   sidebar shell, dashboard, attendance scanner, and student
   directory. Point at the Flask API. Run both UIs side-by-side
   behind a feature flag per user. (~3 weeks.)
3. **Phase v2.2 – Absence cases.** Add the absence-case schema to
   Excel as a fourth sheet (or skip to SQLite at this point).
   Build the CRM-style drawer. (~2 weeks.)
4. **Phase v2.3 – Parent PWA.** New mobile shell. Reuses the same
   API. (~3 weeks.)
5. **Phase v2.4 – Storage adapter.** Refactor `database.py` to the
   `StorageBackend` protocol; add the Postgres adapter behind a
   feature flag. Begin multi-school onboarding. (~2 weeks.)
6. **Phase v2.5+** – Roles & permissions, audit log, analytics,
   card designer, integrations.

Total to investor-demo-ready v2: ~10–12 weeks for a small team.

---

## 23. Globally scalable platform notes

- **i18n** at every text node. Use ICU MessageFormat (numbers,
  dates, plurals). Default English; ship Spanish + Hindi early —
  large schoolable populations.
- **RTL** support via Tailwind's `rtl:` variants. Mirror the
  sidebar, not the data.
- **Timezone** every timestamp is UTC in storage, rendered in
  the school's tz on the client.
- **Multi-currency** when Fee management lands. Use `Intl.NumberFormat`.
- **Compliance posture.** Document FERPA (US), DPDP (India), GDPR
  (EU) data-handling stances. Audit log + soft-delete + export-on-
  request are the ground floor.
- **Per-tenant rate limits** at the API gateway. One school's
  scanner spam never starves another.

---

## 24. What to build first (concrete punch list)

If we ship v2 from this brief, the order I'd actually go in:

1. Design tokens + Tailwind config (the `tokens.css` above).
2. App shell: sidebar, top bar, tenant + year switcher.
3. Attendance scanner page — the one feature that justifies the
   rewrite.
4. Dashboard stat cards + heatmap (fed by existing `/reports` data).
5. Student directory + drawer + edit form.
6. Absence-case model + drawer (new).
7. Parent PWA shell with leave-request flow.
8. ID-card designer (drag-and-drop on top of existing `idcard.py`
   config JSON).
9. Notifications inbox.
10. Storage adapter + Postgres backend.

Steps 1–4 alone are enough for an investor demo. The rest is depth.

---

## 25. Closing principle

The shortest sentence that fits this whole brief:

> **The product should feel like nothing is happening, until
> exactly the right thing happens, very quickly.**

Every design decision in this doc serves that.
