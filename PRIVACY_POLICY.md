# Privacy Policy — Smart Attendance System

**Effective date:** TBD on first commercial release
**Vendor:** [Vendor legal entity name, address, jurisdiction]
**Software:** Smart Attendance System ("the Software")

> ⚠️ This document is a **drafting template prepared by the engineering team for review by qualified legal counsel** before publication. Replace bracketed placeholders, confirm jurisdictional requirements, and have it reviewed against applicable laws (GDPR, UK GDPR, India DPDP Act 2023, FERPA, COPPA, PIPEDA, CCPA, etc.) for every market in which the Software is sold.

---

## 1. Who we are

The Software is licensed by [Vendor]. The Software is installed and operated by the school or institution that purchases the license (the "Operator"). The Operator is the **data controller** under GDPR and the **data fiduciary** under the India DPDP Act 2023. [Vendor] acts as a **data processor** only when providing direct support; otherwise [Vendor] does not access Operator data.

Contact for privacy queries: **privacy@[your-domain]** · postal: [registered address].

---

## 2. What the Software collects

The Software stores and processes the following categories of personal data, locally on the Operator's hardware unless they have opted into the cloud variant:

| Category | Fields | Purpose | Legal basis |
|---------|--------|---------|-------------|
| **Student** | Student ID, Name, Class, Date of Birth (optional), Address (optional), Photo (optional), QR code (encodes Student ID only) | Roll management, attendance tracking, ID-card printing | Legitimate interest of the educational institution |
| **Parent / Guardian** | Name, Phone, Email (optional), Address (optional) | Emergency contact, leave-of-absence requests, notifications | Legitimate interest + parental consent |
| **Attendance** | Student ID, Date, Time, Status (Present / Absent / Late / Excused) | Compliance, reporting, parent communications | Legal obligation (compulsory-attendance laws) + legitimate interest |
| **Absence cases** | Student ID, Date range, Reason code, Free-text note, Decision history | Approval workflow, audit | Legitimate interest |
| **Operator / Staff accounts** | Email, Name, Role, Salted password hash (pbkdf2_sha256), Optional TOTP secret, Login timestamps | Authentication, access control | Contract performance |
| **Logs** | Authenticated route accesses, write actions, IP, user agent, timestamps | Security audit, incident response | Legitimate interest |
| **Telemetry (opt-in only)** | App version, OS string, anonymised crash dump | Bug fixing | Consent |

The Software does **not** collect: biometric identifiers, location data beyond the school's static address, payment data, health records, behavioural advertising data.

---

## 3. Where data is stored

| Variant | Storage |
|---------|---------|
| **Excel (default)** | A per-academic-year `.xlsx` workbook on the Operator's local hard drive plus a `users.json` file. Both files are encrypted at rest using a key derived from the machine fingerprint plus an admin passphrase set at install. |
| **MS Access** | A per-academic-year `.accdb` on the Operator's local hard drive or a SMB share specified by the Operator. |
| **Local SQLite** | A single `.db` file in the Operator's data directory. |
| **Supabase / Postgres (cloud)** | A row-level-secured Postgres database hosted in the region the Operator selects at purchase (EU-west, India-south, US-east, etc.). |

No data is transmitted to [Vendor] **except**: (a) opt-in telemetry, (b) the Operator's own backup uploads to the Operator-configured destination, (c) license-check pings (license ID + machine fingerprint hash only).

---

## 4. Retention

| Data | Default retention | Configurable |
|------|-------------------|--------------|
| Student / Parent records | Until the Operator removes them, or 2 academic years after a student leaves the institution | Yes |
| Attendance rows | 7 academic years | Yes |
| Audit log | 90 days | Yes |
| Crash reports | 30 days | Yes |
| Telemetry counts | 365 days | No |

The Operator is responsible for honouring shorter retention periods imposed by local law.

---

## 5. Rights of data subjects

Students, parents and staff have the following rights, exercisable through the Operator (controller). The Software provides operator-facing tools to fulfil each:

| Right | UI affordance |
|-------|---------------|
| Access | Reports → Attendance → filter by Student ID → CSV export |
| Rectification | Admin → Students → edit |
| Erasure | Admin → Students → delete (scrubs PII; attendance rows are anonymised, not deleted, to preserve aggregate compliance) |
| Restriction | Mark student as inactive |
| Data portability | CSV / XLSX export |
| Objection | Withdraw the student from the roster |
| Lodge a complaint | With the supervisory authority of the Operator's jurisdiction |

[Vendor] will assist the Operator in fulfilling subject-access requests on a reasonable-effort basis under the support contract.

---

## 6. Security measures

- **In transit**: TLS 1.2+ for any networked variant. Localhost-only by default.
- **At rest**: AES-256 (Fernet) for `users.json` and for the workbook in the Excel variant.
- **Authentication**: salted pbkdf2_sha256 (≥ 200 000 iterations) or argon2id once available; optional TOTP MFA for admin role.
- **Audit**: Every administrative write is logged with `user_id`, IP, UA, timestamp, route.
- **Backups**: One-click local backup + optional Operator-managed cloud destination.
- **Update integrity**: All Software updates are code-signed and verified against an embedded public key before installation.
- **Decompression / bomb protection** for every image upload.
- **CSRF protection** on every state-changing API call.
- **Role-based access** with admin, teacher, parent, student roles.

Full technical security documentation: `SECURITY_AUDIT.md`.

---

## 7. Sub-processors

If the Operator opts into the cloud variant, the following sub-processors may process Operator data:

| Sub-processor | Purpose | Region | DPA |
|---------------|---------|--------|-----|
| Supabase Inc. (or operator-selected Postgres host) | Database hosting | Operator-selected region | https://supabase.com/legal/dpa |
| AWS (S3 / R2 / Backblaze) | Backup storage if the Operator chooses it | Operator-selected region | https://aws.amazon.com/agreement/ |
| Sentry GmbH (self-hosted by Vendor for crash reports) | Crash telemetry (opt-in) | EU | DPA on file |

No sub-processor is used for the local-only variants (Excel / Access / SQLite).

---

## 8. International transfers

Data does not leave the Operator's hardware in local variants. In the cloud variant, the Operator selects the storage region at purchase; data does not cross that boundary except for backups, which the Operator configures themselves. Standard Contractual Clauses (SCCs) are available on request for non-adequate destinations.

---

## 9. Cookies (Software UI)

The web UI sets exactly two browser cookies, both `HttpOnly` and `SameSite=Lax`:

| Cookie | Purpose | Expiry |
|--------|---------|--------|
| `session` | Authenticated session token | Browser session |
| `csrf_token` | CSRF protection token | Browser session |

No analytics, advertising, or third-party cookies are set. No consent banner is required because both cookies are strictly necessary.

---

## 10. Children's data

The Software is designed for use by educational institutions and inevitably processes data of children. The Operator (the school) is responsible for collecting parental consent under local law (COPPA in the US, GDPR Art. 8 in the EU, India DPDP Act §9). [Vendor] does not directly collect data from children.

---

## 11. Changes to this policy

We will update this policy when laws change or new features add new data categories. Material changes are surfaced in-app at the next launch and require explicit re-acceptance by the Operator's admin.

---

## 12. Contact

privacy@[your-domain] · [postal address] · [phone]
