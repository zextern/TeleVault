# PIXEL_VAULT.exe (TeleVault)

Retro Win95-inspired gallery that streams public Telegram channel images directly from Telegram (via `t.me/s/` direct CDN URLs or RAM-only Telethon thumbnail/media streaming) and automatically classifies them into customizable categories.

## Features

- **Zero Local Media Downloads:** Displays photos directly from Telegram CDN URLs or streams resized `480px` thumbnails via Telethon in RAM.
- **Dynamic Categories & Auto-Sorting:** Categorizes posts by `#hashtags`, captions, channel metadata, and admin-editable category keywords (`Admin -> Categories`), with built-in promo/ad filtering (`is_spam_or_ad`).
- **Channel Management:** Add public `@channel` usernames or `t.me/` links, assign categories or leave on **Auto-Sort by Content**, and remove or purge channels from **Manage Albums**.
- **Infinite Scroll & Retro UI:** Polaroid flip cards, double-click fullscreen preview, live search, collections/bookmarks, and SSE sync updates.
- **Security Hardened:** Private upload access checks (`ChannelType.private`), strict CORS & security headers (`CSP`, `nosniff`, `DENY`, `no-referrer`), chunked upload validation, rate-limited access code redemption, and secret-free `.gitignore` rules.

## Local Setup

1. Create a virtual environment and install dependencies:
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. Configure environment variables:
   ```bash
   copy .env.example .env
   ```
   Fill in `SECRET_KEY`, `ADMIN_PASSWORD`, and (optionally for private/no-preview channels or uploads) `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `TELEGRAM_PHONE`.
3. *(Optional, for Telethon MTProto fallback/uploads)* Authorize your Telegram session once:
   ```bash
   python connect_telegram.py
   ```
4. Start the server:
   ```bash
   python main.py
   ```
   Open `http://127.0.0.1:4173/`.
5. Generate an Admin access code for **Manage Albums / Admin Panel**:
   ```bash
   python generate_admin_code.py
   ```
