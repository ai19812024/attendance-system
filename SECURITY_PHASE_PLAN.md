# Security Phase Plan — Execution Roadmap

This is the **actionable companion** to `SECURITY_AUDIT.md`. The audit catalogues findings; this plan turns them into shippable work, sequenced across four phases. Each phase has clear entry / exit criteria, owners, estimated effort, and the user-visible behaviour change.

> "Security as a phase" means: it ships as a discrete release, not sprinkled across every feature ticket. Phase entries pass through the same CI, code review, and pen-test process as any other release.

---

## 0. Phase summary

| Phase | Name | Calendar weeks | Owner | Ships |
|------|------|---------------:|-------|-------|
| 1 | **Foundations** | 2 | Backend lead | Headers, lockout, audit log, `FLASK_DEBUG=0`, `SECURE` cookies |
| 2 | **Account safety** | 4 | Backend + Frontend | Password complexity + breach check, TOTP MFA, server-side session revoke, encrypted `users.json` |
| 3 | **Tamper resistance** | 4 | Build / DevOps | Rust verifier, Nuitka build, signing pipeline, self-hash, packer, signed updates |
| 4 | **Compliance & continuous** | ongoing | Security PM | DPIA, sub-processor contracts, quarterly pen-test, transparency log, dependency-update SLA |

Total clock from greenfield to "ready for commercial launch": **~10 weeks**.

---

## 1. Phase 1 — Foundations (2 weeks)

Goal: every CRITICAL / HIGH item from `SECURITY_AUDIT.md` that can ship without changing the data model.

### 1.1 Tickets

| # | Audit ref | Title | Effort |
|---|----------|-------|-------:|
| 1.1 | H5 | Security headers middleware (CSP, HSTS, XFO, nosniff, Referrer-Policy) | 4 h |
| 1.2 | M1 | Default `FLASK_DEBUG=0`, refuse to bind 0.0.0.0 when debug=on | 2 h |
| 1.3 | M4 | `SESSION_COOKIE_SECURE=True` default; env opt-out for plain-localhost dev | 1 h |
| 1.4 | H2 | Login lockout — leaky-bucket per (IP, email); 5 fails → 30 s, doubling | 8 h |
| 1.5 | M5 | JSON-Lines audit log in `logs/audit-YYYY-MM-DD.log`, RotatingFileHandler | 6 h |
| 1.6 | H4 | Auth wrapper on `/static/student_photos/` and `/static/id_templates/` | 4 h |
| 1.7 | M6 | CSV-injection prefix in `imports.sample_*` exports | 2 h |
| 1.8 | M10 | Confirm branding upload rejects SVG (and add test) | 2 h |
| 1.9 | INFO | Pre-commit hook running `bandit -r .` and `ruff check` | 2 h |
| 1.10 | — | Phase-1 pen-test by external reviewer | 5 d |

### 1.2 Entry criteria

- All Phase-0 (Excel + ID-card + auth.set_password) features merged.
- 40-test idcard suite green.
- CI runs `pytest tests/` on every PR.

### 1.3 Exit criteria

- `curl -I http://127.0.0.1:5000/` returns `Strict-Transport-Security`, `Content-Security-Policy`, `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`.
- `pytest tests/test_login_lockout.py` exists and passes.
- Audit log lines visible in `logs/` after every login + every admin write.
- External pen-tester signs off with no Critical / High findings.

---

## 2. Phase 2 — Account safety (4 weeks)

Goal: take "secure-by-default" past the line that lets us defend a deployed install against the threat model in §3 of the audit.

### 2.1 Tickets

| # | Audit ref | Title | Effort |
|---|----------|-------|-------:|
| 2.1 | H1 | Password complexity (≥ 12, no Top-1000, optional HIBP k-anonymity) | 8 h |
| 2.2 | H3 | TOTP MFA for admin role (enrol, recovery codes, login flow) | 3 d |
| 2.3 | I1 | Transparent rehash to argon2id on next login | 1 d |
| 2.4 | M2 | Encrypt `users.json` at rest (Fernet, machine + admin passphrase) | 2 d |
| 2.5 | L5 | Server-side session revocation (`session_revoked_at` per user) | 1 d |
| 2.6 | M3 | Rolling CSRF token (15 min or 100 requests) | 1 d |
| 2.7 | — | UI: MFA setup, recovery-code download, "Reset MFA" admin action | 2 d |
| 2.8 | — | `pytest tests/test_auth.py` covering 2.1–2.6 | 1 d |
| 2.9 | — | External pen-test of the auth surface | 1 wk |

### 2.2 UI deliverables

- **Settings → Security** page: "Set up MFA", "Generate recovery codes", "Revoke all sessions on other devices".
- **First-login modal** when `must_change_password` is set, with the new complexity rules surfaced inline as the user types.
- **Recovery-code download** as a printable PDF.
- **Login screen**: TOTP code prompt after password.

### 2.3 Exit criteria

- An admin without MFA is shown a non-dismissible banner: "Set up 2-step verification — your school's data depends on it."
- Brute-force lockout + MFA together survive 24 h of automated login attempts in a load test.
- Encrypted `users.json` is unreadable with `cat`; verified by test.
- Old pbkdf2 hashes silently upgrade to argon2id on next login.

---

## 3. Phase 3 — Tamper resistance (4 weeks)

Goal: ship the binary that someone might actually pay for, with the anti-RE layers from `REVERSE_ENGINEERING_DEFENSE.md`.

### 3.1 Tickets

| # | Audit ref | Title | Effort |
|---|----------|-------|-------:|
| 3.1 | RE-1 | Move license/fingerprint/key-derivation to Rust + pyo3 crate | 3 d |
| 3.2 | RE-2 | Switch CI from PyInstaller to Nuitka onefile builds | 1 d |
| 3.3 | RE-3 | Rust bootloader with anti-debug + self-hash check every 5 min | 2 d |
| 3.4 | RE-5 | `obfstr` strings + OLLVM CFG flatten on verifier | 1 d |
| 3.5 | RE-7 | VMProtect / Themida step in release workflow (paid SKUs only) | 1 d |
| 3.6 | LIC-1 | Inno Setup installer + EV signing | 2 d |
| 3.7 | LIC-2 | DMG + notarytool for macOS | 2 d |
| 3.8 | LIC-3 | AppImage + minisign for Linux | 1 d |
| 3.9 | LIC-4 | Signed `latest.json` + embedded public key + auto-update flow | 3 d |
| 3.10 | RE-8 | Honey-checks in at least 3 paid-feature code paths | 1 d |
| 3.11 | — | External pen-test of unprotected + protected build | 2 wk |

### 3.2 Exit criteria

- `strings dist/Setup.exe | grep -i license.your-domain.com` → empty.
- `pyinstxtractor dist/Setup.exe` → fails (no PyInstaller archive present).
- A test that flips a single byte in `attendance_core.pyd` causes the bootloader to refuse to start.
- Auto-update successfully replaces version A with version A+1 across all three platforms.
- Pen-tester confirms "no trivial bypass" (> 4 h attacker time).

---

## 4. Phase 4 — Compliance & continuous (ongoing)

Goal: make security a recurring program, not a sprint.

### 4.1 Deliverables

| # | Item | Cadence | Owner |
|---|------|---------|-------|
| 4.1 | DPIA (Data Protection Impact Assessment) | Once before launch + on schema changes | Privacy counsel + Eng lead |
| 4.2 | Sub-processor contracts (Supabase, S3, Sentry) | Per-sub-processor | Legal |
| 4.3 | Quarterly external pen-test | Every quarter | Security PM |
| 4.4 | Transparency log of subject-access requests received | Always-on | Security PM |
| 4.5 | Dependency update SLA: CVSS ≥ 7 patched in ≤ 72 h | Continuous | Eng on-call |
| 4.6 | Annual SOC 2 readiness review (if pursuing enterprise) | Annual | Security PM |
| 4.7 | Bug bounty program (private, then public) | Phase 4 month 6 onward | Security PM |
| 4.8 | Security training for support + sales | Annual | HR |
| 4.9 | Incident-response runbook + tabletop exercise | Quarterly | Security PM |
| 4.10 | Customer-facing security page on website | Once + maintain | Marketing + Security |

### 4.2 KPIs

- Mean time to patch a CVSS ≥ 7: target ≤ 72 h.
- Number of subject-access requests fulfilled per quarter (transparency log).
- Days since last `pip-audit` / `npm audit` finding above MEDIUM: target ≥ 30.
- Pen-test findings per release: target trending down.
- Login failure rate per 1 000 attempts: target steady (sudden spikes = brute-force).

---

## 5. Cross-cutting standards

These apply during every phase.

### 5.1 Threat-modelling each PR

Every PR that touches authn / authz / file I/O / external input gets an inline checklist comment:

```
- [ ] Inputs validated against an explicit allow-list?
- [ ] Errors returned without leaking internals?
- [ ] CSRF token verified for state-changing requests?
- [ ] Role decorator on the endpoint?
- [ ] Audit-log line emitted?
- [ ] Test for the failure path?
```

### 5.2 Secret management

- Production secrets (signing keys, S3 creds, Themida key) **only** in GitHub Encrypted Secrets or HashiCorp Vault.
- Never in `app.env`, `users.json`, or the source tree.
- Rotation runbook covers: license signing key, Themida key, S3 access keys, support GitHub tokens.

### 5.3 Logging hygiene

- Audit log entries are **append-only**, one JSON object per line, fields: `ts`, `actor_id`, `actor_role`, `ip`, `ua`, `route`, `action`, `target_id`, `outcome`.
- No PII in plain text — emails hashed (HMAC-SHA-256) before logging.
- Logs rotate daily; `gzip` after 7 days; delete after 90 days unless the operator extends.

### 5.4 Crypto choices

| Need | Algorithm | Library |
|------|-----------|---------|
| Password hashing | argon2id (m=64 MiB, t=3, p=4); transitional pbkdf2_sha256 200k | `argon2-cffi` |
| Symmetric AEAD | XChaCha20-Poly1305 | `cryptography` |
| At-rest file encryption | Fernet (AES-128-CBC + HMAC-SHA-256) | `cryptography` |
| Signing | Ed25519 | `pynacl` / `ring` (Rust) |
| Key derivation | HKDF-SHA-256 | `cryptography` |
| Random | `secrets.token_bytes` / `OsRng` (Rust) | stdlib |

Never invent crypto; never use MD5, SHA-1, AES-ECB, plain HMAC for password verification.

---

## 6. Risk register

| Risk | Probability | Impact | Owner | Mitigation |
|------|------------|--------|-------|------------|
| Embedded signing key leaked | Low | Critical | Eng lead | Rotate key, ship new binary, revoke old `kid`; runbook < 4 h |
| Pen-test surfaces a Critical | Medium | High | Security PM | Block release until fixed; hotfix track |
| Themida licence non-renewal | Low | Medium | Ops | Re-negotiate 60 d before expiry; alternative VMP licence in standby |
| Supabase outage | Medium | Medium | DevOps | Read-replicas in two regions; offline-grace mode in client |
| GDPR enforcement action | Low | High | Privacy counsel | DPIA + sub-processor agreements + audit log retention |

---

## 7. Definition of "ready to sell"

When **all** of the following are true:

- [ ] Phase 1, 2, 3 exits passed.
- [ ] EULA, Privacy Policy, Terms of Service published and accepted in first-run wizard.
- [ ] License-key activation gates the binary.
- [ ] Auto-update channel proven end-to-end across all three OSes.
- [ ] Pen-test report on file with no Critical / High open items.
- [ ] DPIA filed.
- [ ] Sub-processor contracts in place.
- [ ] Incident-response runbook exercised (tabletop).
- [ ] At least 3 pilot schools running for ≥ 30 days without a Sev-1.
- [ ] Customer-facing status page live.

Anything less is a beta. Sell beta to friendlies only, with a clearly-marked Beta EULA.
