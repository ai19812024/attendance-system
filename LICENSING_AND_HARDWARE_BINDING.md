# Licensing & Hardware Binding — Anti-Piracy Plan

Goal: every paid copy of the Smart Attendance System runs on **one specific PC / laptop**. A `license.json` and its accompanying signature are produced by the Licensor at sale time, bound to that machine, and verified by the application on every cold start and once per day in-process.

This document is written from the perspective of an IP-security engineer with a strong preference for **defence in depth** over any single magic line. No single anti-piracy measure is unbreakable; **layering 6 cheap controls in series moves the cost of cracking past the price of the license** for any rational adversary.

---

## 1. Threat model

| Adversary | Capability | Mitigation |
|-----------|------------|------------|
| **T1 — Casual user** | Copy `license.json` to a sibling machine | Hardware binding (§3) |
| **T2 — IT-literate operator** | VM-clone the whole disk to a new PC | Multi-factor fingerprint + cloud heartbeat (§5) |
| **T3 — Pirate distributor** | Patch the verification function | Signature checks at multiple call sites + obfuscated key (§6.4) |
| **T4 — Reverse engineer** | Disassemble the EXE | Compiled-Rust core verifier + control-flow flattening (§6.5) |
| **T5 — Time-traveller** | Wind back the system clock to extend a trial | Monotonic on-disk timestamp + cloud heartbeat (§4) |
| **T6 — License-server attacker** | Spoof the licensing API | Ed25519 signatures, certificate pinning, no client-side trust of API responses (§6.3) |

We accept that T4 can eventually circumvent any client-side check. The plan **raises the cost to ≥ price of license + reputation cost of distributing cracked software**; that is the realistic ceiling for any unmanaged-environment product.

---

## 2. The license file

```json
{
  "license_id":     "AT-2026-00042",
  "issued_to":      "Greenfield Public School, Bengaluru",
  "issued_to_id":   "<UUID — vendor-side tenant id>",
  "seats":          1,
  "tier":           "pro",
  "valid_from":     "2026-09-01",
  "valid_to":       "2027-08-31",
  "machine_bind":   "fp:sha256-...",
  "issued_at":      "2026-08-30T12:00:00Z",
  "issuer_kid":     "vendor-2026-rotating-key-id",
  "signature":      "ed25519:<base64 64-byte sig over canonical JSON>"
}
```

- The **canonical form** (RFC 8785 JCS) of every field except `signature` is signed.
- The signing key is **Ed25519**; the corresponding public key is **embedded in the binary** (not fetched). Key rotation uses `issuer_kid` to look up which embedded key to verify with.
- The license is **non-encrypted** — its contents are not secret. The signature is what matters.

---

## 3. Hardware fingerprint

The fingerprint is the SHA-256 of a **stable composite**:

| Component | Source | Why |
|-----------|--------|-----|
| Motherboard UUID | `wmic csproduct get uuid` / `ioreg -rd1 -c IOPlatformExpertDevice` / `dmidecode -s system-uuid` | Survives OS reinstall |
| CPU model + microcode | `cpuinfo` / `sysctl machdep.cpu.brand_string` | Survives motherboard battery reset |
| Primary disk serial | `wmic diskdrive get serialnumber` / `diskutil info /` / `lsblk -ndo serial /dev/sda` | Survives Windows re-image |
| MAC address of the first physical NIC (sorted) | `Get-NetAdapter -Physical` / `ifconfig -a` | Survives an OS-level NIC rename |
| OS install ID | `MachineGuid` (Windows registry) / `IOPlatformSerialNumber` / `/etc/machine-id` | Catches VM cloning |

We do **NOT** use:
- IP address (changes daily on DHCP)
- Hostname (operator-renamable)
- Currently logged-in user (multi-user systems)

The fingerprint is computed by a small Rust helper (`fingerprint.exe`) bundled with the app. Rust is harder to patch out than Python, and the Rust binary is signed.

### 3.1 Tolerance for hardware change

Operators do legitimately swap parts. The verifier accepts the license if **≥ 3 of 5 fingerprint components match** the bound fingerprint. A drift below 3 triggers a 14-day grace period during which the app prompts the operator to "Re-bind to this hardware" — re-binding requires re-contacting the licensor (online or by email) and is tracked per-license (max N re-binds per term, default 2).

---

## 4. Clock-roll defence

A two-pronged approach defeats `date` rollback:

1. **Monotonic on-disk timestamp**: on every successful boot the app writes `last_seen_at` (ISO timestamp) into a hidden file. If the current clock reads earlier than `last_seen_at - 24h`, refuse to start. Operators with legitimate clock skew get a clear error and a re-bind path.
2. **Cloud heartbeat** (optional, online tier only): once a day the app pings `https://license.your-domain.com/heartbeat` with `license_id + fingerprint + signed_nonce`. The server returns a signed timestamp. Three missed heartbeats = read-only mode.

Offline installations get an extended grace (30 days) before the rollback check escalates.

---

## 5. License-server protocol

```
client                              license server
  │                                       │
  │  POST /activate                       │
  │  { license_key, fingerprint }         │
  │  ──────────────────────────────────►  │
  │                                       │
  │     { license.json (signed) }         │
  │  ◄──────────────────────────────────  │
  │  store on disk                        │
  │                                       │
  │  POST /heartbeat (daily)              │
  │  { license_id, fingerprint, nonce }   │
  │  ──────────────────────────────────►  │
  │                                       │
  │     { ok, signed_ts, signed_nonce }   │
  │  ◄──────────────────────────────────  │
  │                                       │
  │  POST /rebind                         │
  │  { license_id, fingerprint, reason }  │
  │  ──────────────────────────────────►  │
  │                                       │
  │     { license.json (new sig) }        │
  │  ◄──────────────────────────────────  │
```

Transport: **HTTPS with public-key pinning** to the licensing CA. The Rust verifier ships with the leaf public key fingerprint hard-coded.

Replay protection: every server response includes a server-signed nonce echoed from the request.

---

## 6. Defence in depth — the layers

### 6.1 Signature verification (must pass)

Every boot:
1. Read `license.json` + `license.sig`.
2. Verify Ed25519 signature against the embedded public key matching `issuer_kid`.
3. If the kid is unknown → fail.
4. Verify `now() ∈ [valid_from, valid_to + grace]`.
5. Verify `fingerprint = machine_bind` with ≥ 3 components matching.

Any failure → app boots in **read-only mode** for the grace period, then exits.

### 6.2 Verifier in Rust, not Python

Verifying with Python is easy to monkey-patch (`auth.verify_license = lambda: True`). Verifying in a compiled Rust helper called from Python via a small FFI surface forces an attacker to patch the **binary**, which we sign and re-verify on update.

### 6.3 Multiple call sites

The verifier is called from at least **three** independent code paths:
- Cold boot (`app.py:create_app`).
- Once per day in a background thread.
- Before every state-changing API call in `api_v1.py:_csrf_ok` (cheap — caches result for 5 min).

An attacker has to patch all three to ship a working crack.

### 6.4 Tamper-evident binary

- PyInstaller `--onefile` with `--add-binary fingerprint.exe`.
- After build, compute SHA-256 of the produced `.exe`; embed it in the update manifest.
- On boot the app re-verifies its own SHA against a value compiled in via `cargo build --features build-hash=$(sha256 binary)` — circular, so we tamper-protect the build at signing time.

### 6.5 Control-flow obfuscation (Rust core)

For the Rust verifier compile with `cargo +nightly build --release -Z mir-opt-level=3` and apply `obfstr!()` macros to literal strings (the public key, the API URL). This raises the bar for static analysis without slowing the user-facing code path.

### 6.6 Honeypot license keys

Vendor publishes a set of obviously-leaked-looking license keys on monitored channels. These keys all have `tier=honeypot`. Any activation attempt is logged and the attacker's fingerprint added to a deny-list. Useful for catching crack-sharing forums.

---

## 7. Per-PC licensing UX

### 7.1 Sale + activation

1. Operator buys N seats on the vendor's web store.
2. Vendor portal generates N **license keys** of the form `AT-XXXX-XXXX-XXXX`.
3. Operator enters one key in the **first-run wizard** of the installed Software.
4. Software collects fingerprint, calls `/activate`, receives signed `license.json`, stores it.
5. Subsequent boots verify offline.

### 7.2 Multi-seat (N > 1)

The license key can be used on N **different** machines, each with its own activation. The licensing server maintains the (key → fingerprint × N) mapping and refuses the (N+1)th distinct fingerprint.

### 7.3 Hardware swap

Operator clicks "Re-bind" in Settings → enters reason → contacts vendor. Vendor approves in the portal (free for accidental swaps, charged after the N-th in a year). Software re-fingerprints, re-activates.

### 7.4 Offline-install variant

For schools without internet, vendor emails a pre-signed `license.json` containing the fingerprint captured by an installation script the operator runs and emails back. Same verification logic; the heartbeat is simply skipped.

---

## 8. Build & operational plan

### Phase 1 — Foundation (1 week)
- Implement Rust `fingerprint` binary; ship in installer.
- Implement Ed25519 sign / verify in Rust; key generation + rotation runbook.
- Generate vendor signing key (offline ceremony, stored in hardware token).
- Embed public key bundle (keyed by `issuer_kid`) in the Python+Rust binary.

### Phase 2 — License lifecycle (1 week)
- Vendor portal: generate keys, list active activations per customer, re-bind workflow.
- `/activate`, `/heartbeat`, `/rebind` endpoints (Flask or any small service).
- Database: `license_keys`, `activations`, `heartbeats`, `audit_log` tables.

### Phase 3 — Client integration (1 week)
- Hook verification into `app.py:create_app` cold path.
- Background heartbeat thread.
- Cached verification before every CSRF check.
- Read-only-mode banner + grace-period countdown in the UI.

### Phase 4 — Hardening (1 week)
- Control-flow obfuscation on the Rust verifier.
- Self-hash check in the bootloader.
- Honeypot keys + denylist sync.
- Penetration test by an external party.

### Phase 5 — Launch (ongoing)
- Monitor `/activate` failure rate; investigate spikes.
- Quarterly key rotation (old keys remain valid for 6 months after rotation for grandfathered licenses).
- Annual security review.

---

## 9. Trial / freemium

The same machinery supports a free tier:

- **Time-limited trial** — `tier=trial`, `valid_to=valid_from+30d`, no `/heartbeat` requirement. After expiry, app boots in read-only mode and shows a "Buy" CTA.
- **Feature-limited free** — `tier=free`, no expiry, but the cached verifier exposes a `feature_flags` array that hides paid features (e.g. cloud backup, MFA, multi-year management) at the UI layer **and** the API layer.

Feature flags are part of the signed payload, so they cannot be flipped on by editing `license.json`.

---

## 10. Honest limits

- **Determined adversaries with disassembler skills will eventually crack this.** Plan for it: monitor for cracked builds in the wild, fast-iterate signing-key rotation, and consider a "phone home for feature unlock" model for high-value modules (cloud backup, MFA, real-time dashboards). Those modules can be **download-on-demand** from an authenticated endpoint instead of shipping in the base binary.
- **Hardware fingerprints drift naturally** (disk swap, NIC change). The 3-of-5 tolerance is the right trade-off; tighter is hostile to legitimate users.
- **A great EULA + reasonable price > heroic anti-piracy**. Most piracy of niche school software is by operators who couldn't pay; turning them into low-tier paying customers via a generous free tier beats blocking them.

---

## 11. Risk register

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| Embedded public key compromised | Low | Critical | Rotate signing key, ship new binary, revoke old `issuer_kid` |
| License-server outage | Medium | Medium | 7-day offline grace; status page; multi-region deploy |
| Customer hardware death | High | Medium | Self-service re-bind in portal (N per year free) |
| Crack widely shared | Low | High | Crack detector compares running binary SHA against signed manifest; reports anonymously; deny-list rolled out via heartbeat |
| Legal action over fingerprint privacy | Low | Medium | Document fingerprint composition in EULA + Privacy Policy; allow operator to view their fingerprint hash on demand |

---

## 12. Definition of done

- [ ] Rust `fingerprint` + `verifier` binaries built and signed for Win/macOS/Linux.
- [ ] Vendor signing key generated offline + stored in hardware token.
- [ ] License portal live with HTTPS, key pinning, deny-list, audit log.
- [ ] First-run activation wizard works offline (manual email) and online.
- [ ] Grace-period UX implemented (banner + read-only mode + countdown).
- [ ] EULA + Privacy Policy reflect fingerprint composition.
- [ ] External pen-test report on file showing no Critical findings.
- [ ] Runbook for emergency key rotation (≤ 4 hours from compromise to new binary shipped).
