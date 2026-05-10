# WhatsApp Setup Guide

This guide walks you through wiring the Smart Attendance System to
**Meta's official WhatsApp Cloud API** so the app can send birthday
template messages to each student's parent. It also explains how to
schedule the monthly auto-send on the 1st of each month.

---

## Important reality check before you start

The official Meta WhatsApp Cloud API **does not support sending
messages to WhatsApp groups**. There is no group recipient on the
`/messages` endpoint — every outbound message must be addressed to a
single user phone number in E.164 format. The Twilio reseller of the
same API has the same limitation.

The Smart Attendance System therefore implements "send to the group"
as a **1:1 fan-out**: it loops through each student whose DOB is in
the requested month and sends the approved birthday template message
to that student's parent phone.

If you genuinely need to post into a WhatsApp group chat, the only
existing path is an **unofficial automation library**
(`whatsapp-web.js`, `baileys`, `pywhatkit`, etc.) that drives
WhatsApp Web programmatically. **Those libraries violate WhatsApp's
Terms of Service. Your business number can be banned without warning,
and the libraries break every time WhatsApp ships an update.** This
project does not ship that path; you would have to add it yourself,
knowing the risk.

> Older versions of this guide referenced URLs like
> `graph.instagram.com` and a `WHATSAPP_GROUP_ID` variable shaped
> `120363...@g.us`. Those are incorrect — they are not part of the
> WhatsApp Cloud API. The correct host is **`graph.facebook.com`**
> and there is no group recipient. If you copied those values from an
> earlier setup, replace them.

---

## What you'll need

- A Facebook account that can become a Meta Business admin.
- A phone number that is **not** already registered on regular
  WhatsApp (you'll register it as your business number). Meta also
  provides a free sandbox number you can use for development.
- Access to your server's environment / `.env` so you can set secrets.
- For the monthly auto-send: an OS scheduler (Linux `cron` or Windows
  Task Scheduler) on the same machine the Flask app runs on.

The Python dependency is `requests>=2.31` — already pinned in
`requirements.txt` for this project.

---

## Step 1 — Create a Meta Business Account

1. Open <https://business.facebook.com> and sign in with your Facebook
   account.
2. Click **Create account** and provide your business name, your
   name, and your business email.
3. Verify the email Meta sends.
4. Fill in business details (industry: **Education** for schools, your
   timezone, etc.).

## Step 2 — Create an app with the WhatsApp product

1. Open <https://developers.facebook.com/apps>.
2. Click **Create App** → choose type **Business**.
3. Give the app a name (e.g. `SchoolAttendanceBot`) and link it to
   your Business Account from Step 1.
4. On the app dashboard, in **Add products**, click **Set up** under
   **WhatsApp** and accept the WhatsApp terms.

## Step 3 — Get the Phone Number ID and an access token

1. In the left nav, open **WhatsApp → API setup**.
2. Pick a phone number to send from. The Meta-provided **test phone
   number** is fine for development; you can move to your own number
   later.
3. Copy the **Phone number ID** shown next to *From*. It is a long
   numeric string (no `@g.us` suffix). This is your
   `WHATSAPP_PHONE_NUMBER_ID`.
4. Copy the **Temporary access token** at the top. Note that this
   token expires in ~24 hours — useful for a first test only.

For ongoing use, generate a long-lived **System User token**:

1. **Business Settings → Users → System Users**.
2. Create a system user with **Admin** role.
3. **Add Assets** → assign your WhatsApp Business Account.
4. **Generate New Token** → select your app → grant scopes
   `whatsapp_business_messaging` and `whatsapp_business_management`
   → set expiry to **Never**. Copy the token. This is your
   `WHATSAPP_API_TOKEN`.

> **Security:** treat this token like a password. Anyone with it can
> send WhatsApp messages on your business's behalf and incur
> conversation charges.

## Step 4 — Create and approve a message template

Outbound business-initiated messages **must** use a template (HSM)
that Meta has reviewed and approved. The app expects a UTILITY
template named `birthday_wishes` by default; override with the
`WHATSAPP_TEMPLATE_BIRTHDAY` environment variable.

1. Open **WhatsApp Manager → Account Tools → Message Templates**.
2. Click **Create Template** → category **UTILITY** → language
   **English (US)** (or whichever language you'll set in
   `WHATSAPP_TEMPLATE_LANG`).
3. Name: `birthday_wishes`.
4. Body — use exactly two variables in this order:
   ```
   Happy birthday, {{1}}! Wishing you a wonderful year ahead. — {{2}}
   ```
   `{{1}}` is the student's name, `{{2}}` is the parent name. Provide
   sample values when prompted.
5. Submit. Meta usually approves UTILITY templates within minutes to
   a few hours. The status must be **Approved** before sends will
   succeed.

If you change the body to use a different number of variables, edit
`whatsapp.py:send_birthday_to_parent` so the parameter list matches.

## Step 5 — Whitelist test recipients (development only)

While the app is in **Development** mode (the default), Meta silently
drops messages to anyone you have not whitelisted.

1. Go to **WhatsApp → API setup**.
2. Under **To**, click **Add phone number**.
3. Add a couple of real WhatsApp numbers in international format
   (e.g. `+19175551234`). The owner has to confirm with a code Meta
   sends them.
4. Test end-to-end with those numbers first; only move to production
   once the flow works.

## Step 6 — Set environment variables

Set these on the machine that runs the Flask app. **Never commit them
to git.** The repo's `.gitignore` already excludes `.env`.

```bash
export WHATSAPP_API_TOKEN="<your long-lived token>"
export WHATSAPP_PHONE_NUMBER_ID="123456789012345"
export WHATSAPP_API_VERSION="v19.0"
export WHATSAPP_TEMPLATE_BIRTHDAY="birthday_wishes"
export WHATSAPP_TEMPLATE_LANG="en_US"
# Generate a strong shared secret used by the cron endpoint:
export WHATSAPP_CRON_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
```

**Linux / macOS** — add the lines to your shell rc (`~/.bashrc`,
`~/.zshrc`) or your systemd unit's `Environment=` directives, then
restart the Flask app.

**Windows** — open **System Properties → Environment Variables**,
add each variable to **User variables**, click OK, restart the
terminal, then `python app.py`.

**python-dotenv** — if you prefer a `.env` file in the project root,
`pip install python-dotenv` and add `from dotenv import load_dotenv;
load_dotenv()` at the top of `app.py`.

After setting the variables, restart the Flask app and open
**Reports → WhatsApp**. Click **Test Connection** — it should report
the verified business name and the display phone number, with **no
message sent** to anyone.

## Step 7 — Schedule the monthly auto-send (1st of every month)

The app exposes `GET/POST /cron/birthdays/send`. It is gated by
`WHATSAPP_CRON_SECRET`; the secret **must** be sent as the
`X-Cron-Token` HTTP header. Query-string passing is intentionally not
supported because URL query strings get recorded in access logs and
would leak the secret.

**Linux / macOS (cron):**

```cron
SECRET=replace_with_your_cron_secret
# 08:00 on the 1st of every month
0 8 1 * * curl -fsS -H "X-Cron-Token: $SECRET" \
  http://127.0.0.1:5000/cron/birthdays/send \
  >> /var/log/attendance-cron.log 2>&1
```

`cron` does not source your shell rc by default. Either set the
secret directly in the crontab as shown (`SECRET=...` on its own
line), or `export` it in `/etc/environment` and put
`BASH_ENV=/etc/environment` at the top of the crontab.

**Windows (Task Scheduler):**

```powershell
schtasks /Create /SC MONTHLY /D 1 /ST 08:00 /TN "AttendanceBirthdaySend" ^
  /TR "powershell -NoProfile -Command \"Invoke-RestMethod -Headers @{'X-Cron-Token'=$env:WHATSAPP_CRON_SECRET} http://127.0.0.1:5000/cron/birthdays/send\""
```

The endpoint returns JSON like:

```json
{"ok": true, "month": 5, "sent": 12, "failed": 0,
 "skipped_invalid_phone": 1, "rate_limited": false}
```

Failed sends are visible in **Reports → WhatsApp → Last send** the
next time you load the page (failures are stored in your session, not
in the workbook, so a fresh login starts with an empty log).

## Step 8 — Move to production (optional)

When you're confident in the flow:

1. In the Meta App dashboard, switch the app from **Development** to
   **Live**.
2. Submit business verification (your business documents).
3. Register your real business phone number under
   **WhatsApp → API setup**. You'll need to migrate it from regular
   WhatsApp first (uninstall the consumer WhatsApp app on that
   number, then complete the registration flow in API setup).
4. Update `WHATSAPP_PHONE_NUMBER_ID` to the new number's ID.

Once live, you can message any phone (no whitelist), but template
messages must still come from Approved templates and Meta will bill
you per conversation.

---

## Manual API smoke test (with `curl`)

After setting the env vars, you can verify connectivity by hand
without sending anything (no charge, no message delivered):

```bash
curl -sf -H "Authorization: Bearer $WHATSAPP_API_TOKEN" \
  "https://graph.facebook.com/$WHATSAPP_API_VERSION/$WHATSAPP_PHONE_NUMBER_ID"
```

A 200 response with `verified_name` / `display_phone_number` means
your token + phone-number-id are valid. The exact same call is what
the **Test Connection** button in the UI runs.

To send a real template message to a single whitelisted phone:

```bash
curl -sf -X POST \
  "https://graph.facebook.com/$WHATSAPP_API_VERSION/$WHATSAPP_PHONE_NUMBER_ID/messages" \
  -H "Authorization: Bearer $WHATSAPP_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "messaging_product": "whatsapp",
    "to": "19175551234",
    "type": "template",
    "template": {
      "name": "birthday_wishes",
      "language": {"code": "en_US"},
      "components": [{
        "type": "body",
        "parameters": [
          {"type": "text", "text": "Alice Example"},
          {"type": "text", "text": "Mary Example"}
        ]
      }]
    }
  }'
```

---

## Security checklist

- Never commit `WHATSAPP_API_TOKEN` or `WHATSAPP_CRON_SECRET` to
  source control. Verify your `.gitignore` covers `.env`.
- Run the app behind HTTPS in production (e.g. nginx + Let's Encrypt).
  The session cookie is `HttpOnly` and `SameSite=Lax`; under HTTPS
  you should also set `SESSION_COOKIE_SECURE=1`.
- Restrict `/cron/birthdays/send` with a firewall rule so only your
  scheduler host can reach it. The shared-secret check is one layer
  of defense; a network-layer restriction is the second.
- Rotate the API token periodically. Long-lived tokens can still be
  revoked from **Business Settings → Users → System Users**.
- Each parent must have given consent to receive WhatsApp messages.
  UTILITY templates are still subject to opt-out — log opt-outs and
  remove those phones from your data.
- The `whatsapp.py` module redacts anything resembling a long bearer
  token from error messages before surfacing them to the UI or logs
  (`_redact()`). Stay vigilant when adding new logging statements.

## How the app uses the API

- `whatsapp.test_connection()` — calls
  `GET https://graph.facebook.com/{v}/{phone_number_id}` to verify
  the token + phone ID. **No message sent.** Idempotent.
- `whatsapp.send_birthday_to_parent(phone, student, parent)` — sends
  one HSM template message via `POST /{phone_number_id}/messages`.
- `whatsapp.send_birthdays_to_parents_batch(students)` — fans out 1:1
  to every parent of every student whose DOB falls in the requested
  month. Capped at `MAX_RECIPIENTS_PER_BATCH=500` with a small
  inter-send delay to stay well under Meta's 80 msg/s rate ceiling.
- `/cron/birthdays/send` — the same as the batch button, but
  authenticated via `WHATSAPP_CRON_SECRET` so an OS scheduler can
  hit it without a logged-in browser session.

## Rate limits

| Limit                | Value             | Notes                                |
|----------------------|-------------------|--------------------------------------|
| Cloud API send rate  | ~80 msg/s         | Per business account                 |
| Concurrent requests  | 10                | Simultaneous Graph API calls         |
| Sandbox tier         | 1,000 conv/month  | Free tier varies; check Meta console |
| App safety cap       | 500 / batch       | `MAX_RECIPIENTS_PER_BATCH`           |
| App throttle         | 50 ms / send      | `INTER_SEND_DELAY_SEC`               |
| App retries          | 3 with backoff    | 1 s, 2 s, 4 s (`RETRY_BACKOFF`)      |
| HTTP timeout         | 15 s              | `REQUEST_TIMEOUT`                    |

## Troubleshooting

- **"WhatsApp not configured"** — `WHATSAPP_API_TOKEN`,
  `WHATSAPP_PHONE_NUMBER_ID`, or `WHATSAPP_TEMPLATE_BIRTHDAY` is
  empty, or you forgot to restart the Flask app after setting them.
- **"Recipient phone number not in allowed list"** — destination
  phone isn't whitelisted (Step 5) and your app is still in
  Development mode.
- **"Template name does not exist"** — the value in
  `WHATSAPP_TEMPLATE_BIRTHDAY` doesn't match an Approved template,
  the language code is wrong, or the template is still under review.
- **"Rate limited"** — Meta throttled you. The client retries with
  exponential backoff and gives up after 3 attempts; try again later.
- **Messages "send" but never arrive** — check delivery status in
  **WhatsApp Manager → Insights**. Tokens that lost the
  `whatsapp_business_messaging` scope quietly accept the call but
  never deliver; regenerate the token with the right scopes.
- **`HTTP 400 (#100) Param to is not a valid phone number`** — your
  parent phone number couldn't be normalized to E.164. Check that
  the `Phone` field in the Students sheet has a country code (e.g.
  `+1 555 0100`, not `555 0100`).

## Quick start checklist

- [ ] Meta Business Account created
- [ ] App with WhatsApp product set up
- [ ] Phone Number ID copied
- [ ] Long-lived System User token generated
- [ ] `birthday_wishes` template created and **Approved**
- [ ] Test recipients whitelisted (development mode only)
- [ ] All five `WHATSAPP_*` env vars set on the server
- [ ] Flask app restarted
- [ ] **Test Connection** button returns success
- [ ] Manual send to one whitelisted parent works
- [ ] Cron / Task Scheduler entry created and dry-run hit succeeds
- [ ] Logs verified — no token leakage in the recorded output
