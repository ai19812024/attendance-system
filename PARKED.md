# Parked / Deferred Items

This file is the single source of truth for **work that is designed but
intentionally not being built right now**. Each item below has a
**trigger event** — when the trigger fires, unpark the item and start
the linked design doc.

The rule is simple:

> **Do not start a parked item without a documented trigger event.**
> If you find yourself wanting to "just get a head start", first add a
> dated note here saying why — that note is the contract with future-you.

Park status reviewed at every quarterly planning meeting.

---

## P-1 — MS Access database adapter

| Field | Value |
|-------|-------|
| **Status** | PARKED |
| **Parked on** | 2026-05-28 |
| **Design** | `DATABASE_VARIANTS.md` §3 |
| **Effort estimate** | ~5 engineering days |
| **Trigger to unpark** | A paying customer (or a serious lead in active sales) explicitly requests LAN multi-machine without going cloud. **One request is not enough — wait for two.** |
| **Why parked** | Schools that want LAN multi-machine almost always also want a cloud option within 12 months. Skipping straight from Excel → Postgres/Supabase lets us serve both populations with one adapter instead of two. |
| **Pre-work that does pay off** | Extracting the `StorageAdapter` Protocol (the lift-and-shift refactor in `DATABASE_VARIANTS.md` §2) — that is **not** parked; it is the next planned cleanup once `tests/test_storage_protocol.py` is written. |
| **Risk if we ignore the trigger** | Low. Excel + SQLite cover every solo-machine deployment indefinitely. |

---

## P-2 — Supabase / Postgres cloud adapter (SaaS variant)

| Field | Value |
|-------|-------|
| **Status** | PARKED |
| **Parked on** | 2026-05-28 |
| **Design** | `DATABASE_VARIANTS.md` §5 |
| **Effort estimate** | ~3 calendar weeks (adapter + auth swap + migration tooling + RLS policies) |
| **Trigger to unpark** | **All three** of: (a) ≥ 3 paying customers asking for multi-campus / SaaS, (b) Phases 1-3 of `SECURITY_PHASE_PLAN.md` shipped (cloud raises the security surface considerably and we cannot ship cloud without those phases), (c) DPIA filed for the cloud variant. |
| **Why parked** | SaaS doubles the compliance surface (cross-border data, sub-processors, breach reporting under GDPR Art. 33), and we are not yet ready for that without the security work in `SECURITY_PHASE_PLAN.md` Phase 4. Doing it before the foundation is built is a classic shipped-too-early regret. |
| **Pre-work that does pay off** | The `tenant_id` column + Row-Level Security policy design is sketched in `DATABASE_VARIANTS.md` §5.1. Keep it as the reference when the trigger fires; do not implement it speculatively. |
| **Risk if we ignore the trigger** | Medium. Without a cloud variant we are capped at small + medium single-school deployments. That is a fine niche to dominate first. |

---

## P-3 — SQLite-WAL local adapter (the next *non*-parked DB item)

| Field | Value |
|-------|-------|
| **Status** | **NEXT** (not parked — listed here for visibility) |
| **Design** | `DATABASE_VARIANTS.md` §4 |
| **Effort estimate** | ~7 engineering days |
| **Why this is not parked** | SQLite gives us real SQL, indexes, atomic transactions, and dozens-of-writes-per-second on a single machine for **zero** additional infrastructure cost. It is the right default for new installs and the natural Excel-importer target. |
| **When** | After Phases 1 + 2 of `SECURITY_PHASE_PLAN.md` ship, before the installer packaging effort hardens. |

---

## How to *unpark* an item

1. Add a dated note to this file under the item: **why** the trigger fired, **who** asked for it, **link** to the source request (sales ticket, customer email, regulator notice).
2. Confirm the prerequisites listed in the item are met.
3. Move the item to your active backlog with a fresh effort estimate.
4. Keep the entry here with status `UNPARKED — see backlog ticket #NNN` for at least one quarter so reviewers can find the rationale.

## How to add a new parked item

Use the same five-row table format above. Be explicit about the trigger
— **vague triggers ("when we have time") are how parked work secretly
becomes ignored work**.

---

## Historical decisions (audit trail)

- **2026-05-28** — DATABASE_VARIANTS.md ships with four variants designed. MS Access (P-1) and Supabase (P-2) parked behind explicit customer-demand triggers. SQLite (P-3) confirmed as the next non-parked DB work.
