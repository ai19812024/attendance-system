warning: in the working copy of 'WHATSAPP_SETUP.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'app.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'templates/reports.html', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'whatsapp.py', LF will be replaced by CRLF the next time Git touches it
[1mdiff --git a/WHATSAPP_SETUP.md b/WHATSAPP_SETUP.md[m
[1mindex 8c22415..4303dd4 100644[m
[1m--- a/WHATSAPP_SETUP.md[m
[1m+++ b/WHATSAPP_SETUP.md[m
[36m@@ -1,613 +1,353 @@[m
[31m-# WhatsApp Integration Setup Guide[m
[32m+[m[32m# WhatsApp Setup Guide[m
 [m
[31m-Complete step-by-step instructions for integrating Meta WhatsApp Cloud API with the Smart Attendance System.[m
[32m+[m[32mThis guide walks you through wiring the Smart Attendance System to[m
[32m+[m[32m**Meta's official WhatsApp Cloud API** so the app can send birthday[m
[32m+[m[32mtemplate messages to each student's parent. It also explains how to[m
[32m+[m[32mschedule the monthly auto-send on the 1st of each month.[m
 [m
 ---[m
 [m
[31m-## Table of Contents[m
[31m-1. [Overview](#overview)[m
[31m-2. [Prerequisites](#prerequisites)[m
[31m-3. [Account Setup](#account-setup)[m
[31m-4. [API Configuration](#api-configuration)[m
[31m-5. [Environment Variables](#environment-variables)[m
[31m-6. [Testing](#testing)[m
[31m-7. [Troubleshooting](#troubleshooting)[m
[31m-8. [Security Best Practices](#security-best-practices)[m
[31m-9. [Rate Limits & Quotas](#rate-limits--quotas)[m
[32m+[m[32m## Important reality check before you start[m
[32m+[m
[32m+[m[32mThe official Meta WhatsApp Cloud API **does not support sending[m
[32m+[m[32mmessages to WhatsApp groups**. There is no group recipient on the[m
[32m+[m[32m`/messages` endpoint — every outbound message must be addressed to a[m
[32m+[m[32msingle user phone number in E.164 format. The Twilio reseller of the[m
[32m+[m[32msame API has the same limitation.[m
[32m+[m
[32m+[m[32mThe Smart Attendance System therefore implements "send to the group"[m
[32m+[m[32mas a **1:1 fan-out**: it loops through each student whose DOB is in[m
[32m+[m[32mthe requested month and sends the approved birthday template message[m
[32m+[m[32mto that student's parent phone.[m
[32m+[m
[32m+[m[32mIf you genuinely need to post into a WhatsApp group chat, the only[m
[32m+[m[32mexisting path is an **unofficial automation library**[m
[32m+[m[32m(`whatsapp-web.js`, `baileys`, `pywhatkit`, etc.) that drives[m
[32m+[m[32mWhatsApp Web programmatically. **Those libraries violate WhatsApp's[m
[32m+[m[32mTerms of Service. Your business number can be banned without warning,[m
[32m+[m[32mand the libraries break every time WhatsApp ships an update.** This[m
[32m+[m[32mproject does not ship that path; you would have to add it yourself,[m
[32m+[m[32mknowing the risk.[m
[32m+[m
[32m+[m[32m> Older versions of this guide referenced URLs like[m
[32m+[m[32m> `graph.instagram.com` and a `WHATSAPP_GROUP_ID` variable shaped[m
[32m+[m[32m> `120363...@g.us`. Those are incorrect — they are not part of the[m
[32m+[m[32m> WhatsApp Cloud API. The correct host is **`graph.facebook.com`**[m
[32m+[m[32m> and there is no group recipient. If you copied those values from an[m
[32m+[m[32m> earlier setup, replace them.[m
 [m
 ---[m
 [m
[31m-## Overview[m
[32m+[m[32m## What you'll need[m
 [m
[31m-The Smart Attendance System can automatically send birthday wishes to students via WhatsApp. The integration uses Meta's **Cloud API** (not Twilio, not deprecated Web API).[m
[32m+[m[32m- A Facebook account that can become a Meta Business admin.[m
[32m+[m[32m- A phone number that is **not** already registered on regular[m
[32m+[m[32m  WhatsApp (you'll register it as your business number). Meta also[m
[32m+[m[32m  provides a free sandbox number you can use for development.[m
[32m+[m[32m- Access to your server's environment / `.env` so you can set secrets.[m
[32m+[m[32m- For the monthly auto-send: an OS scheduler (Linux `cron` or Windows[m
[32m+[m[32m  Task Scheduler) on the same machine the Flask app runs on.[m
 [m
[31m-**Key features:**[m
[31m-- Send text birthday messages to a WhatsApp group[m
[31m-- Batch process all students with birthdays in a month[m
[31m-- Exponential backoff retry logic for resilience[m
[31m-- Zero-trust security (tokens never logged, input validation)[m
[31m-- Memory-safe (no leaks, proper cleanup)[m
[31m-- Rate limit awareness (respects Meta quotas)[m
[32m+[m[32mThe Python dependency is `requests>=2.31` — already pinned in[m
[32m+[m[32m`requirements.txt` for this project.[m
 [m
 ---[m
 [m
[31m-## Prerequisites[m
[31m-[m
[31m-### Technical[m
[31m-- Python 3.9+ (already in the attendance system)[m
[31m-- `requests` library (already installed)[m
[31m-- Internet connection to reach Meta Graph API[m
[31m-[m
[31m-### Business[m
[31m-- WhatsApp Business Account (free)[m
[31m-- Meta Business Manager account[m
[31m-- WhatsApp business phone number or a way to receive SMS verification[m
[31m-- A WhatsApp group to receive messages[m
[31m-- Email address registered with Meta[m
[31m-[m
[31m-### Access[m
[31m-- Admin access to create API credentials[m
[31m-- Ability to set environment variables on the server[m
[31m-[m
[31m----[m
[31m-[m
[31m-## Account Setup[m
[31m-[m
[31m-### Step 1: Create Meta Business Manager Account[m
[31m-[m
[31m-1. Open https://business.facebook.com in your browser[m
[31m-2. Click **"Create Account"** (or log in if you have one)[m
[31m-3. Enter your business name (or school name)[m
[31m-4. Enter your email address[m
[31m-5. Click **"Create Account"**[m
[31m-6. Check your email and **verify your email address**[m
[31m-7. Complete the business information form with:[m
[31m-   - Your school/organization details[m
[31m-   - Timezone[m
[31m-   - Industry (select **"Education"** or relevant)[m
[31m-[m
[31m----[m
[31m-[m
[31m-### Step 2: Create WhatsApp Business App[m
[31m-[m
[31m-1. In Meta Business Manager, go to **Apps** (left sidebar)[m
[31m-2. Click **Create App**[m
[31m-3. Select **Business** as the app type (not Consumer)[m
[31m-4. Enter:[m
[31m-   - **App Name**: `SchoolAttendanceBot` (or similar)[m
[31m-   - **App Contact Email**: Your email[m
[31m-   - **App Purpose**: Select **"Other"**[m
[31m-5. Click **Create App**[m
[31m-6. In the **Add Products** section, search for **WhatsApp**[m
[31m-7. Click **Set Up** next to WhatsApp[m
[31m-8. Select **Cloud API** (recommended; more flexible than Hosted API)[m
[31m-[m
[31m----[m
[31m-[m
[31m-### Step 3: Obtain API Credentials[m
[31m-[m
[31m-1. In your WhatsApp app, navigate to **Getting Started**[m
[31m-2. Under **Select or create a phone number**, you have two options:[m
[31m-[m
[31m-   **Option A: Use Sandbox (for testing)**[m
[31m-   - The system pre-provides a sandbox phone number[m
[31m-   - This number can only receive messages from whitelisted test numbers[m
[31m-   - Good for testing before production[m
[31m-   - No business verification required[m
[31m-[m
[31m-   **Option B: Use Your Own Number (production)**[m
[31m-   - Click **Add phone number**[m
[31m-   - Select a phone number to use (can be your school's main number)[m
[31m-   - Complete SMS verification[m
[31m-   - Full access to all WhatsApp numbers[m
[31m-[m
[31m-3. Once a phone number is selected, you'll see:[m
[31m-   - **Temporary Access Token** (valid for 24 hours)[m
[31m-   - **Phone Number ID** (e.g., `123456789`)[m
[31m-   - **Business Account ID**[m
[31m-[m
[31m-4. **Important:** The temporary token expires in 24 hours. Generate a **permanent token**:[m
[31m-   - Click the **hamburger menu** (top right)[m
[31m-   - Go to **Users → System Users**[m
[31m-   - Create a **New System User**[m
[31m-   - Assign it the role: **Admin**[m
[31m-   - Click **Generate Token**[m
[31m-   - Select permissions: `whatsapp_business_messaging`, `whatsapp_business_management`[m
[31m-   - Set expiration to **Never**[m
[31m-   - Copy the token (save it securely!)[m
[31m-[m
[31m----[m
[31m-[m
[31m-## API Configuration[m
[31m-[m
[31m-### Step 4: Create WhatsApp Group & Get Group ID[m
[31m-[m
[31m-1. On your personal WhatsApp (on your phone):[m
[31m-   - Create a new group (e.g., "Birthday Announcements")[m
[31m-   - Add the WhatsApp business phone number you specified (the one you verified)[m
[31m-   - Add any members who should receive birthday messages[m
[31m-[m
[31m-2. **Get the Group Chat ID:**[m
[31m-   - Currently, Meta doesn't provide a UI to list group IDs[m
[31m-   - Use the Meta Graph API to fetch group IDs:[m
[31m-   [m
[31m-   ```bash[m
[31m-   curl -X GET "https://graph.instagram.com/v19.0/{PHONE_NUMBER_ID}/message_templates?access_token={YOUR_TOKEN}"[m
[32m+[m[32m## Step 1 — Create a Meta Business Account[m
[32m+[m
[32m+[m[32m1. Open <https://business.facebook.com> and sign in with your Facebook[m
[32m+[m[32m   account.[m
[32m+[m[32m2. Click **Create account** and provide your business name, your[m
[32m+[m[32m   name, and your business email.[m
[32m+[m[32m3. Verify the email Meta sends.[m
[32m+[m[32m4. Fill in business details (industry: **Education** for schools, your[m
[32m+[m[32m   timezone, etc.).[m
[32m+[m
[32m+[m[32m## Step 2 — Create an app with the WhatsApp product[m
[32m+[m
[32m+[m[32m1. Open <https://developers.facebook.com/apps>.[m
[32m+[m[32m2. Click **Create App** → choose type **Business**.[m
[32m+[m[32m3. Give the app a name (e.g. `SchoolAttendanceBot`) and link it to[m
[32m+[m[32m   your Business Account from Step 1.[m
[32m+[m[32m4. On the app dashboard, in **Add products**, click **Set up** under[m
[32m+[m[32m   **WhatsApp** and accept the WhatsApp terms.[m
[32m+[m
[32m+[m[32m## Step 3 — Get the Phone Number ID and an access token[m
[32m+[m
[32m+[m[32m1. In the left nav, open **WhatsApp → API setup**.[m
[32m+[m[32m2. Pick a phone number to send from. The Meta-provided **test phone[m
[32m+[m[32m   number** is fine for development; you can move to your own number[m
[32m+[m[32m   later.[m
[32m+[m[32m3. Copy the **Phone number ID** shown next to *From*. It is a long[m
[32m+[m[32m   numeric string (no `@g.us` suffix). This is your[m
[32m+[m[32m   `WHATSAPP_PHONE_NUMBER_ID`.[m
[32m+[m[32m4. Copy the **Temporary access token** at the top. Note that this[m
[32m+[m[32m   token expires in ~24 hours — useful for a first test only.[m
[32m+[m
[32m+[m[32mFor ongoing use, generate a long-lived **System User token**:[m
[32m+[m
[32m+[m[32m1. **Business Settings → Users → System Users**.[m
[32m+[m[32m2. Create a system user with **Admin** role.[m
[32m+[m[32m3. **Add Assets** → assign your WhatsApp Business Account.[m
[32m+[m[32m4. **Generate New Token** → select your app → grant scopes[m
[32m+[m[32m   `whatsapp_business_messaging` and `whatsapp_business_management`[m
[32m+[m[32m   → set expiry to **Never**. Copy the token. This is your[m
[32m+[m[32m   `WHATSAPP_API_TOKEN`.[m
[32m+[m
[32m+[m[32m> **Security:** treat this token like a password. Anyone with it can[m
[32m+[m[32m> send WhatsApp messages on your business's behalf and incur[m
[32m+[m[32m> conversation charges.[m
[32m+[m
[32m+[m[32m## Step 4 — Create and approve a message template[m
[32m+[m
[32m+[m[32mOutbound business-initiated messages **must** use a template (HSM)[m
[32m+[m[32mthat Meta has reviewed and approved. The app expects a UTILITY[m
[32m+[m[32mtemplate named `birthday_wishes` by default; override with the[m
[32m+[m[32m`WHATSAPP_TEMPLATE_BIRTHDAY` environment variable.[m
[32m+[m
[32m+[m[32m1. Open **WhatsApp Manager → Account Tools → Message Templates**.[m
[32m+[m[32m2. Click **Create Template** → category **UTILITY** → language[m
[32m+[m[32m   **English (US)** (or whichever language you'll set in[m
[32m+[m[32m   `WHATSAPP_TEMPLATE_LANG`).[m
[32m+[m[32m3. Name: `birthday_wishes`.[m
[32m+[m[32m4. Body — use exactly two variables in this order:[m
    ```[m
[31m-[m
[31m-   - Alternatively, send a test message first (see **Testing** section) and check logs[m
[31m-[m
[31m-3. Save the **group chat ID** (usually formatted like `120363...@g.us`)[m
[31m-[m
[31m----[m
[31m-[m
[31m-### Step 5: Add Test Numbers (Sandbox Mode Only)[m
[31m-[m
[31m-If using the **sandbox number**, you must whitelist test phone numbers:[m
[31m-[m
[31m-1. Go to **WhatsApp → Getting Started**[m
[31m-2. Under **Manage test numbers**, click **Add number**[m
[31m-3. Enter phone numbers in international format (e.g., `+1234567890`)[m
[31m-4. These numbers will receive messages sent via the API[m
[31m-[m
[31m-**Note:** In production mode (with your own number), no whitelist is needed.[m
[31m-[m
[31m----[m
[31m-[m
[31m-## Environment Variables[m
[31m-[m
[31m-### Setting Environment Variables[m
[31m-[m
[31m-Set the following variables in your system environment, `.env` file, or server config:[m
[31m-[m
[31m-```bash[m
[31m-# Required[m
[31m-WHATSAPP_API_TOKEN=your_permanent_access_token_here[m
[31m-WHATSAPP_PHONE_NUMBER_ID=123456789[m
[31m-WHATSAPP_GROUP_ID=120363...@g.us[m
[31m-[m
[31m-# Optional (defaults shown)[m
[31m-WHATSAPP_API_VERSION=v19.0[m
[31m-WHATSAPP_MESSAGE_TEMPLATE_BIRTHDAY=birthday_wish[m
[31m-WHATSAPP_MESSAGE_TEMPLATE_MONTHLY=monthly_birthday_cards[m
[31m-```[m
[31m-[m
[31m-### How to Set Variables[m
[31m-[m
[31m-**Option 1: Linux/macOS (temporary, for current session)**[m
[31m-```bash[m
[31m-export WHATSAPP_API_TOKEN="your_token"[m
[31m-export WHATSAPP_PHONE_NUMBER_ID="123456789"[m
[31m-export WHATSAPP_GROUP_ID="120363...@g.us"[m
[31m-python app.py[m
[31m-```[m
[31m-[m
[31m-**Option 2: Linux/macOS (permanent, add to ~/.bashrc or ~/.zshrc)**[m
[31m-```bash[m
[31m-# Add these lines to the end of ~/.bashrc or ~/.zshrc[m
[31m-export WHATSAPP_API_TOKEN="your_token"[m
[31m-export WHATSAPP_PHONE_NUMBER_ID="123456789"[m
[31m-export WHATSAPP_GROUP_ID="120363...@g.us"[m
[31m-```[m
[31m-Then reload:[m
[31m-```bash[m
[31m-source ~/.bashrc  # or source ~/.zshrc[m
[31m-```[m
[31m-[m
[31m-**Option 3: Windows (Command Prompt, temporary)**[m
[31m-```cmd[m
[31m-set WHATSAPP_API_TOKEN=your_token[m
[31m-set WHATSAPP_PHONE_NUMBER_ID=123456789[m
[31m-set WHATSAPP_GROUP_ID=120363...@g.us[m
[31m-python app.py[m
[31m-```[m
[31m-[m
[31m-**Option 4: Windows (permanent, via System Properties)**[m
[31m-- Press `Win + X` and select **System**[m
[31m-- Click **Advanced system settings**[m
[31m-- Click **Environment Variables**[m
[31m-- Under **User variables**, click **New**[m
[31m-- Add each variable (VAR_NAME, VALUE)[m
[31m-- Click OK and restart the terminal[m
[31m-[m
[31m-**Option 5: Python .env file (recommended for development)**[m
[31m-```bash[m
[31m-# In the same directory as app.py, create a .env file:[m
[31m-WHATSAPP_API_TOKEN=your_token[m
[31m-WHATSAPP_PHONE_NUMBER_ID=123456789[m
[31m-WHATSAPP_GROUP_ID=120363...@g.us[m
[31m-```[m
[31m-[m
[31m-Then install `python-dotenv`:[m
[31m-```bash[m
[31m-pip install python-dotenv[m
[31m-```[m
[31m-[m
[31m-And load it in `app.py` or a startup script:[m
[31m-```python[m
[31m-from dotenv import load_dotenv[m
[31m-load_dotenv()[m
[31m-```[m
[31m-[m
[31m----[m
[31m-[m
[31m-## Testing[m
[31m-[m
[31m-### Test 1: Verify Environment Variables Are Set[m
[31m-[m
[31m-```python[m
[31m-import os[m
[31m-print(os.environ.get("WHATSAPP_API_TOKEN"))  # Should print your token (masked)[m
[31m-print(os.environ.get("WHATSAPP_PHONE_NUMBER_ID"))  # Should print phone ID[m
[31m-print(os.environ.get("WHATSAPP_GROUP_ID"))  # Should print group ID[m
[31m-```[m
[31m-[m
[31m-### Test 2: Test Connection via Web UI[m
[31m-[m
[31m-1. Start the attendance system:[m
[31m-   ```bash[m
[31m-   python app.py[m
[32m+[m[32m   Happy birthday, {{1}}! Wishing you a wonderful year ahead. — {{2}}[m
    ```[m
[32m+[m[32m   `{{1}}` is the student's name, `{{2}}` is the parent name. Provide[m
[32m+[m[32m   sample values when prompted.[m
[32m+[m[32m5. Submit. Meta usually approves UTILITY templates within minutes to[m
[32m+[m[32m   a few hours. The status must be **Approved** before sends will[m
[32m+[m[32m   succeed.[m
 [m
[31m-2. Open your browser to `http://localhost:5000`[m
[32m+[m[32mIf you change the body to use a different number of variables, edit[m
[32m+[m[32m`whatsapp.py:send_birthday_to_parent` so the parameter list matches.[m
 [m
[31m-3. Navigate to **Reports → WhatsApp**[m
[32m+[m[32m## Step 5 — Whitelist test recipients (development only)[m
 [m
[31m-4. Click the **"Test Connection"** button[m
[32m+[m[32mWhile the app is in **Development** mode (the default), Meta silently[m
[32m+[m[32mdrops messages to anyone you have not whitelisted.[m
 [m
[31m-5. You should see a success message with a message ID, or an error explaining what's missing[m
[32m+[m[32m1. Go to **WhatsApp → API setup**.[m
[32m+[m[32m2. Under **To**, click **Add phone number**.[m
[32m+[m[32m3. Add a couple of real WhatsApp numbers in international format[m
[32m+[m[32m   (e.g. `+19175551234`). The owner has to confirm with a code Meta[m
[32m+[m[32m   sends them.[m
[32m+[m[32m4. Test end-to-end with those numbers first; only move to production[m
[32m+[m[32m   once the flow works.[m
 [m
[31m-### Test 3: Send a Test Message (Command Line)[m
[32m+[m[32m## Step 6 — Set environment variables[m
 [m
[31m-```python[m
[31m-import whatsapp[m
[31m-[m
[31m-# Test text message[m
[31m-try:[m
[31m-    result = whatsapp.send_text_message("Hello from Smart Attendance System!")[m
[31m-    print("Success:", result)[m
[31m-except Exception as e:[m
[31m-    print("Error:", e)[m
[31m-```[m
[31m-[m
[31m-### Test 4: Send Birthday Message to One Student[m
[31m-[m
[31m-```python[m
[31m-import whatsapp[m
[31m-[m
[31m-student = {[m
[31m-    "Name": "Alice Smith",[m
[31m-    "Class": "10A",[m
[31m-    "StudentID": "S001"[m
[31m-}[m
[31m-[m
[31m-try:[m
[31m-    result = whatsapp.send_birthday_message(student["Name"], student["Class"])[m
[31m-    print("Birthday message sent:", result)[m
[31m-except Exception as e:[m
[31m-    print("Error:", e)[m
[31m-```[m
[31m-[m
[31m-### Test 5: Batch Send (Safe)[m
[31m-[m
[31m-In the web UI:[m
[31m-1. Go to **Reports → Birthdays**[m
[31m-2. Select a month with a few students[m
[31m-3. Go back to **Reports → WhatsApp**[m
[31m-4. Click **Send This Month** (confirm the prompt)[m
[31m-5. Check the group chat for messages[m
[31m-[m
[31m----[m
[32m+[m[32mSet these on the machine that runs the Flask app. **Never commit them[m
[32m+[m[32mto git.** The repo's `.gitignore` already excludes `.env`.[m
 [m
[31m-## Troubleshooting[m
[31m-[m
[31m-### Error: "WhatsApp not configured"[m
[31m-[m
[31m-**Cause:** One or more environment variables are missing.[m
[31m-[m
[31m-**Fix:**[m
 ```bash[m
[31m-# Verify all three are set[m
[31m-echo $WHATSAPP_API_TOKEN[m
[31m-echo $WHATSAPP_PHONE_NUMBER_ID[m
[31m-echo $WHATSAPP_GROUP_ID[m
[32m+[m[32mexport WHATSAPP_API_TOKEN="<your long-lived token>"[m
[32m+[m[32mexport WHATSAPP_PHONE_NUMBER_ID="123456789012345"[m
[32m+[m[32mexport WHATSAPP_API_VERSION="v19.0"[m
[32m+[m[32mexport WHATSAPP_TEMPLATE_BIRTHDAY="birthday_wishes"[m
[32m+[m[32mexport WHATSAPP_TEMPLATE_LANG="en_US"[m
[32m+[m[32m# Generate a strong shared secret used by the cron endpoint:[m
[32m+[m[32mexport WHATSAPP_CRON_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"[m
 ```[m
 [m
[31m-If any are empty, set them and restart the app.[m
[31m-[m
[31m----[m
[31m-[m
[31m-### Error: "API error: Invalid access token"[m
[31m-[m
[31m-**Causes:**[m
[31m-1. Token has expired (temporary tokens expire in 24 hours)[m
[31m-2. Token was never valid[m
[31m-3. Token was generated but not copied correctly[m
[31m-[m
[31m-**Fix:**[m
[31m-- Generate a new **permanent** access token (see "Obtain API Credentials" → Step 3)[m
[31m-- Ensure you copy the full token without spaces[m
[31m-- Test with the token immediately[m
[31m-[m
[31m----[m
[31m-[m
[31m-### Error: "API error: No group with ID..."[m
[31m-[m
[31m-**Causes:**[m
[31m-1. Group ID is incorrect[m
[31m-2. Group ID is not in the correct format (`123@g.us`)[m
[31m-3. The business phone number is not a member of the group[m
[31m-[m
[31m-**Fix:**[m
[31m-1. Delete the group and create a new one[m
[31m-2. Make sure to add the business phone number to the group[m
[31m-3. Get the correct group ID (send a test message and check logs)[m
[31m-4. Update the environment variable[m
[31m-[m
[31m----[m
[31m-[m
[31m-### Error: "Rate limited" (429)[m
[31m-[m
[31m-**Cause:** Sending too many messages too quickly.[m
[31m-[m
[31m-**Fix:**[m
[31m-- Wait a few minutes before retrying[m
[31m-- In `whatsapp.py`, increase the `max_delay` parameter in `send_birthdays_batch()`[m
[31m-- Batch sends already have exponential backoff built in[m
[32m+[m[32m**Linux / macOS** — add the lines to your shell rc (`~/.bashrc`,[m
[32m+[m[32m`~/.zshrc`) or your systemd unit's `Environment=` directives, then[m
[32m+[m[32mrestart the Flask app.[m
 [m
[31m----[m
[31m-[m
[31m-### Error: "Network error" / "Request timeout"[m
[31m-[m
[31m-**Causes:**[m
[31m-1. Internet connection issue[m
[31m-2. Meta API server is down[m
[31m-3. Firewall blocking outgoing HTTPS traffic[m
[31m-[m
[31m-**Fix:**[m
[31m-- Check internet connection: `ping google.com`[m
[31m-- Try again in a few minutes[m
[31m-- If on a corporate network, check firewall rules for `graph.instagram.com`[m
[31m-- Check server logs for more details[m
[31m-[m
[31m----[m
[31m-[m
[31m-### Messages not arriving in the group[m
[31m-[m
[31m-**Causes (Sandbox):**[m
[31m-1. Recipient phone number is not whitelisted[m
[31m-2. Group members are not authorized[m
[31m-3. Message was sent to the wrong group ID[m
[32m+[m[32m**Windows** — open **System Properties → Environment Variables**,[m
[32m+[m[32madd each variable to **User variables**, click OK, restart the[m
[32m+[m[32mterminal, then `python app.py`.[m
 [m
[31m-**Causes (Production):**[m
[31m-1. Business account not fully set up[m
[31m-2. Recipient has blocked your business account[m
[31m-3. Group ID is for a different group[m
[32m+[m[32m**python-dotenv** — if you prefer a `.env` file in the project root,[m
[32m+[m[32m`pip install python-dotenv` and add `from dotenv import load_dotenv;[m
[32m+[m[32mload_dotenv()` at the top of `app.py`.[m
 [m
[31m-**Fix:**[m
[31m-- Check that you're using the correct group ID[m
[31m-- In sandbox, verify recipient number is in the whitelist[m
[31m-- Check app logs for the message ID and trace it in Meta Business Manager[m
[31m-- Verify the group still contains your business phone number[m
[31m-[m
[31m----[m
[32m+[m[32mAfter setting the variables, restart the Flask app and open[m
[32m+[m[32m**Reports → WhatsApp**. Click **Test Connection** — it should report[m
[32m+[m[32mthe verified business name and the display phone number, with **no[m
[32m+[m[32mmessage sent** to anyone.[m
 [m
[31m-## Security Best Practices[m
[32m+[m[32m## Step 7 — Schedule the monthly auto-send (1st of every month)[m
 [m
[31m-### 1. Protect Your Access Token[m
[32m+[m[32mThe app exposes `GET/POST /cron/birthdays/send`. It is gated by[m
[32m+[m[32m`WHATSAPP_CRON_SECRET`; the secret **must** be sent as the[m
[32m+[m[32m`X-Cron-Token` HTTP header. Query-string passing is intentionally not[m
[32m+[m[32msupported because URL query strings get recorded in access logs and[m
[32m+[m[32mwould leak the secret.[m
 [m
[31m-**DO:**[m
[31m-- Store in environment variables (never hardcode)[m
[31m-- Use `.env` file (add `.env` to `.gitignore`)[m
[31m-- Rotate tokens every 6 months[m
[31m-- Use system user tokens (permanent), not app tokens (temporary)[m
[32m+[m[32m**Linux / macOS (cron):**[m
 [m
[31m-**DON'T:**[m
[31m-- Commit tokens to git or any version control[m
[31m-- Share tokens in Slack, email, or support tickets[m
[31m-- Log tokens (the code str