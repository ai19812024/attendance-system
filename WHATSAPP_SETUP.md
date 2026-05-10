# WhatsApp Integration Setup Guide

Complete step-by-step instructions for integrating Meta WhatsApp Cloud API with the Smart Attendance System.

---

## Table of Contents
1. [Overview](#overview)
2. [Prerequisites](#prerequisites)
3. [Account Setup](#account-setup)
4. [API Configuration](#api-configuration)
5. [Environment Variables](#environment-variables)
6. [Testing](#testing)
7. [Troubleshooting](#troubleshooting)
8. [Security Best Practices](#security-best-practices)
9. [Rate Limits & Quotas](#rate-limits--quotas)

---

## Overview

The Smart Attendance System can automatically send birthday wishes to students via WhatsApp. The integration uses Meta's **Cloud API** (not Twilio, not deprecated Web API).

**Key features:**
- Send text birthday messages to a WhatsApp group
- Batch process all students with birthdays in a month
- Exponential backoff retry logic for resilience
- Zero-trust security (tokens never logged, input validation)
- Memory-safe (no leaks, proper cleanup)
- Rate limit awareness (respects Meta quotas)

---

## Prerequisites

### Technical
- Python 3.9+ (already in the attendance system)
- `requests` library (already installed)
- Internet connection to reach Meta Graph API

### Business
- WhatsApp Business Account (free)
- Meta Business Manager account
- WhatsApp business phone number or a way to receive SMS verification
- A WhatsApp group to receive messages
- Email address registered with Meta

### Access
- Admin access to create API credentials
- Ability to set environment variables on the server

---

## Account Setup

### Step 1: Create Meta Business Manager Account

1. Open https://business.facebook.com in your browser
2. Click **"Create Account"** (or log in if you have one)
3. Enter your business name (or school name)
4. Enter your email address
5. Click **"Create Account"**
6. Check your email and **verify your email address**
7. Complete the business information form with:
   - Your school/organization details
   - Timezone
   - Industry (select **"Education"** or relevant)

---

### Step 2: Create WhatsApp Business App

1. In Meta Business Manager, go to **Apps** (left sidebar)
2. Click **Create App**
3. Select **Business** as the app type (not Consumer)
4. Enter:
   - **App Name**: `SchoolAttendanceBot` (or similar)
   - **App Contact Email**: Your email
   - **App Purpose**: Select **"Other"**
5. Click **Create App**
6. In the **Add Products** section, search for **WhatsApp**
7. Click **Set Up** next to WhatsApp
8. Select **Cloud API** (recommended; more flexible than Hosted API)

---

### Step 3: Obtain API Credentials

1. In your WhatsApp app, navigate to **Getting Started**
2. Under **Select or create a phone number**, you have two options:

   **Option A: Use Sandbox (for testing)**
   - The system pre-provides a sandbox phone number
   - This number can only receive messages from whitelisted test numbers
   - Good for testing before production
   - No business verification required

   **Option B: Use Your Own Number (production)**
   - Click **Add phone number**
   - Select a phone number to use (can be your school's main number)
   - Complete SMS verification
   - Full access to all WhatsApp numbers

3. Once a phone number is selected, you'll see:
   - **Temporary Access Token** (valid for 24 hours)
   - **Phone Number ID** (e.g., `123456789`)
   - **Business Account ID**

4. **Important:** The temporary token expires in 24 hours. Generate a **permanent token**:
   - Click the **hamburger menu** (top right)
   - Go to **Users → System Users**
   - Create a **New System User**
   - Assign it the role: **Admin**
   - Click **Generate Token**
   - Select permissions: `whatsapp_business_messaging`, `whatsapp_business_management`
   - Set expiration to **Never**
   - Copy the token (save it securely!)

---

## API Configuration

### Step 4: Create WhatsApp Group & Get Group ID

1. On your personal WhatsApp (on your phone):
   - Create a new group (e.g., "Birthday Announcements")
   - Add the WhatsApp business phone number you specified (the one you verified)
   - Add any members who should receive birthday messages

2. **Get the Group Chat ID:**
   - Currently, Meta doesn't provide a UI to list group IDs
   - Use the Meta Graph API to fetch group IDs:
   
   ```bash
   curl -X GET "https://graph.instagram.com/v19.0/{PHONE_NUMBER_ID}/message_templates?access_token={YOUR_TOKEN}"
   ```

   - Alternatively, send a test message first (see **Testing** section) and check logs

3. Save the **group chat ID** (usually formatted like `120363...@g.us`)

---

### Step 5: Add Test Numbers (Sandbox Mode Only)

If using the **sandbox number**, you must whitelist test phone numbers:

1. Go to **WhatsApp → Getting Started**
2. Under **Manage test numbers**, click **Add number**
3. Enter phone numbers in international format (e.g., `+1234567890`)
4. These numbers will receive messages sent via the API

**Note:** In production mode (with your own number), no whitelist is needed.

---

## Environment Variables

### Setting Environment Variables

Set the following variables in your system environment, `.env` file, or server config:

```bash
# Required
WHATSAPP_API_TOKEN=your_permanent_access_token_here
WHATSAPP_PHONE_NUMBER_ID=123456789
WHATSAPP_GROUP_ID=120363...@g.us

# Optional (defaults shown)
WHATSAPP_API_VERSION=v19.0
WHATSAPP_MESSAGE_TEMPLATE_BIRTHDAY=birthday_wish
WHATSAPP_MESSAGE_TEMPLATE_MONTHLY=monthly_birthday_cards
```

### How to Set Variables

**Option 1: Linux/macOS (temporary, for current session)**
```bash
export WHATSAPP_API_TOKEN="your_token"
export WHATSAPP_PHONE_NUMBER_ID="123456789"
export WHATSAPP_GROUP_ID="120363...@g.us"
python app.py
```

**Option 2: Linux/macOS (permanent, add to ~/.bashrc or ~/.zshrc)**
```bash
# Add these lines to the end of ~/.bashrc or ~/.zshrc
export WHATSAPP_API_TOKEN="your_token"
export WHATSAPP_PHONE_NUMBER_ID="123456789"
export WHATSAPP_GROUP_ID="120363...@g.us"
```
Then reload:
```bash
source ~/.bashrc  # or source ~/.zshrc
```

**Option 3: Windows (Command Prompt, temporary)**
```cmd
set WHATSAPP_API_TOKEN=your_token
set WHATSAPP_PHONE_NUMBER_ID=123456789
set WHATSAPP_GROUP_ID=120363...@g.us
python app.py
```

**Option 4: Windows (permanent, via System Properties)**
- Press `Win + X` and select **System**
- Click **Advanced system settings**
- Click **Environment Variables**
- Under **User variables**, click **New**
- Add each variable (VAR_NAME, VALUE)
- Click OK and restart the terminal

**Option 5: Python .env file (recommended for development)**
```bash
# In the same directory as app.py, create a .env file:
WHATSAPP_API_TOKEN=your_token
WHATSAPP_PHONE_NUMBER_ID=123456789
WHATSAPP_GROUP_ID=120363...@g.us
```

Then install `python-dotenv`:
```bash
pip install python-dotenv
```

And load it in `app.py` or a startup script:
```python
from dotenv import load_dotenv
load_dotenv()
```

---

## Testing

### Test 1: Verify Environment Variables Are Set

```python
import os
print(os.environ.get("WHATSAPP_API_TOKEN"))  # Should print your token (masked)
print(os.environ.get("WHATSAPP_PHONE_NUMBER_ID"))  # Should print phone ID
print(os.environ.get("WHATSAPP_GROUP_ID"))  # Should print group ID
```

### Test 2: Test Connection via Web UI

1. Start the attendance system:
   ```bash
   python app.py
   ```

2. Open your browser to `http://localhost:5000`

3. Navigate to **Reports → WhatsApp**

4. Click the **"Test Connection"** button

5. You should see a success message with a message ID, or an error explaining what's missing

### Test 3: Send a Test Message (Command Line)

```python
import whatsapp

# Test text message
try:
    result = whatsapp.send_text_message("Hello from Smart Attendance System!")
    print("Success:", result)
except Exception as e:
    print("Error:", e)
```

### Test 4: Send Birthday Message to One Student

```python
import whatsapp

student = {
    "Name": "Alice Smith",
    "Class": "10A",
    "StudentID": "S001"
}

try:
    result = whatsapp.send_birthday_message(student["Name"], student["Class"])
    print("Birthday message sent:", result)
except Exception as e:
    print("Error:", e)
```

### Test 5: Batch Send (Safe)

In the web UI:
1. Go to **Reports → Birthdays**
2. Select a month with a few students
3. Go back to **Reports → WhatsApp**
4. Click **Send This Month** (confirm the prompt)
5. Check the group chat for messages

---

## Troubleshooting

### Error: "WhatsApp not configured"

**Cause:** One or more environment variables are missing.

**Fix:**
```bash
# Verify all three are set
echo $WHATSAPP_API_TOKEN
echo $WHATSAPP_PHONE_NUMBER_ID
echo $WHATSAPP_GROUP_ID
```

If any are empty, set them and restart the app.

---

### Error: "API error: Invalid access token"

**Causes:**
1. Token has expired (temporary tokens expire in 24 hours)
2. Token was never valid
3. Token was generated but not copied correctly

**Fix:**
- Generate a new **permanent** access token (see "Obtain API Credentials" → Step 3)
- Ensure you copy the full token without spaces
- Test with the token immediately

---

### Error: "API error: No group with ID..."

**Causes:**
1. Group ID is incorrect
2. Group ID is not in the correct format (`123@g.us`)
3. The business phone number is not a member of the group

**Fix:**
1. Delete the group and create a new one
2. Make sure to add the business phone number to the group
3. Get the correct group ID (send a test message and check logs)
4. Update the environment variable

---

### Error: "Rate limited" (429)

**Cause:** Sending too many messages too quickly.

**Fix:**
- Wait a few minutes before retrying
- In `whatsapp.py`, increase the `max_delay` parameter in `send_birthdays_batch()`
- Batch sends already have exponential backoff built in

---

### Error: "Network error" / "Request timeout"

**Causes:**
1. Internet connection issue
2. Meta API server is down
3. Firewall blocking outgoing HTTPS traffic

**Fix:**
- Check internet connection: `ping google.com`
- Try again in a few minutes
- If on a corporate network, check firewall rules for `graph.instagram.com`
- Check server logs for more details

---

### Messages not arriving in the group

**Causes (Sandbox):**
1. Recipient phone number is not whitelisted
2. Group members are not authorized
3. Message was sent to the wrong group ID

**Causes (Production):**
1. Business account not fully set up
2. Recipient has blocked your business account
3. Group ID is for a different group

**Fix:**
- Check that you're using the correct group ID
- In sandbox, verify recipient number is in the whitelist
- Check app logs for the message ID and trace it in Meta Business Manager
- Verify the group still contains your business phone number

---

## Security Best Practices

### 1. Protect Your Access Token

**DO:**
- Store in environment variables (never hardcode)
- Use `.env` file (add `.env` to `.gitignore`)
- Rotate tokens every 6 months
- Use system user tokens (permanent), not app tokens (temporary)

**DON'T:**
- Commit tokens to git or any version control
- Share tokens in Slack, email, or support tickets
- Log tokens (the code strips them from logs)
- Use the same token on multiple servers without rotation

### 2. HTTPS in Production

```python
# In app.py (production)
app.run(host="0.0.0.0", port=443, ssl_context="adhoc")
# Or use a reverse proxy (nginx, Apache) with SSL
```

### 3. Rate Limiting

Meta enforces:
- **80 messages/second** per business account
- **10 concurrent API calls**
- **Sandbox accounts:** 100 messages/day

The system has built-in exponential backoff, but respect these limits.

### 4. Access Control

Restrict the `/admin/whatsapp/*` routes to authenticated admins:

```python
# Add to app.py
@app.before_request
def require_admin():
    if request.path.startswith("/admin/") and not is_admin_user():
        return "Unauthorized", 401
```

### 5. Audit Logs

Log all WhatsApp sends:

```python
# In whatsapp.py (already done)
logger.info(f"Birthday message sent to {name}")
```

Check logs regularly for unauthorized access.

---

## Rate Limits & Quotas

### Meta Cloud API Limits

| Metric | Limit | Notes |
|--------|-------|-------|
| Messages/second | 80 | Per business account |
| Concurrent requests | 10 | Simultaneous API calls |
| Message size | 4096 chars | Text messages |
| Sandbox messages/day | 100 | Test mode only |
| Token lifetime | Permanent | For system users |

### Smart Attendance System Limits

| Metric | Value | Notes |
|--------|-------|-------|
| Retry attempts | 3 | With exponential backoff |
| Request timeout | 15 sec | Per API call |
| Cards per batch | 1000 | ZIP bundle size limit |
| Message delay | 2 sec | Between batch sends |

---

## Advanced: Custom Message Templates

Meta allows you to create pre-approved message templates for higher deliverability:

### Create a Template

1. In Meta Business Manager, go to **WhatsApp → Message Templates**
2. Click **Create Template**
3. Enter:
   - **Template name:** `birthday_wish` (or your name)
   - **Category:** `MARKETING` or `TRANSACTIONAL`
   - **Language:** `English (US)`
4. Add a sample message:
   ```
   Hello {{1}},
   
   Happy Birthday! Wishing you a wonderful year ahead.
   
   — from {{2}}
   ```
5. Click **Save and Submit**
6. Meta will review (usually 5-10 minutes) and approve

### Use the Template

In `whatsapp.py`, templates are already configured. Just set:
```bash
WHATSAPP_MESSAGE_TEMPLATE_BIRTHDAY=birthday_wish
```

---

## Advanced: Scheduled Monthly Sends

To automatically send birthday messages on the 1st of every month:

### Create a Scheduled Task

Use the `schedule` skill or a cron job:

```python
# In a new file: schedule_birthdays.py
from datetime import date
import whatsapp
import students

# Run on the 1st of each month at 8:00 AM
# (configure via crontab or `schedule` skill)

month = date.today().month
rows = students.students_with_birthday_in_month(month)
summary = whatsapp.send_birthdays_batch(rows, send_images=False)
print(f"Sent {summary['sent']} birthday messages")
```

### Linux Cron

```bash
# Open crontab
crontab -e

# Add this line (sends at 8:00 AM on the 1st of each month)
0 8 1 * * cd /path/to/attendance-system && python schedule_birthdays.py
```

### Windows Task Scheduler

1. Open **Task Scheduler**
2. Create **New Task**
3. Set trigger: **Monthly** on day 1 at 08:00
4. Set action: **Start a program**
5. Program: `python`
6. Arguments: `schedule_birthdays.py`
7. Start in: `/path/to/attendance-system`

---

## Support & Debugging

### Check Logs

```bash
# View Flask logs
# (already configured in app.py with logging module)

# Or add debug logging to whatsapp.py
import logging
logging.basicConfig(level=logging.DEBUG)
```

### Contact Meta Support

- **Meta Business Help Center:** https://business.facebook.com/help/
- **WhatsApp Business API Docs:** https://developers.facebook.com/docs/whatsapp/
- **Rate Limit Issues:** https://developers.facebook.com/docs/graph-api/error-handling/

### Test the API Directly

```bash
curl -X POST \
  "https://graph.instagram.com/v19.0/{PHONE_NUMBER_ID}/messages" \
  -H "Authorization: Bearer {ACCESS_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{
    "messaging_product": "whatsapp",
    "to": "{GROUP_ID}",
    "type": "text",
    "text": {"body": "Test message"}
  }'
```

---

## Summary

**Quick Start (assuming sandbox):**

1. Create Meta Business Manager account
2. Add WhatsApp Business App
3. Get API credentials
4. Create WhatsApp group, add business number
5. Whitelist test numbers
6. Set environment variables
7. Test via web UI
8. Send batch birthday messages

**Production (with your own number):**

1. Follow steps 1-4 above
2. Use your verified business phone number
3. Set permanent API token
4. Deploy to HTTPS server
5. Enable access control
6. Monitor logs

---

**Questions?** Check the in-app WhatsApp tab for links to Meta docs and setup instructions.
