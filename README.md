# PIXEL_VAULT.exe (TeleVault)

Retro Win95-inspired gallery that displays public Telegram channel photos on demand and automatically classifies them into customizable categories.

## Features

- **Photo storage.** The gallery indexes Telegram references and metadata. It fetches photo bytes into memory when viewed and sends `Cache-Control: private, no-store` to browsers. Viewers can still capture or manually save what they see.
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
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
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

## Using the gallery

- Open **All Photos** to browse without an account. Choose a category to see a mix of channels, or select a channel to see only that source. Refresh for another mix, or use **Trending** and **Popular**.
- Click a card once to flip it and use **Open message** to visit the Telegram post. Double-click to view the photo fullscreen. Press **Esc** to return. The **NSFW** category shows blurred previews until you open a photo.
- Search by caption, title or tag. Open a search result to see its details. Signed-in members can bookmark a result and find it again under **Bookmarks**.
- Sign in with an access code from the operator. The session stays in the current page's memory. After reloading the page, enter the code again.
- When the operator has connected Telegram storage, members can upload from **My Uploads**. Paid members can select the private destination. Admins use **Manage Albums** to add or sync public sources.

## Deployment

Use a generated signing key in the host's secret settings, set a strong bootstrap admin password and leave `DEBUG=false`. Keep the signing key stable across restarts. Serve the app through HTTPS and set `CORS_ORIGINS` to the deployed origin. Keep the SQLite database on a persistent volume outside the static document root. Use one application worker with SQLite so the scheduler runs once.

The default file limit is 50 MiB, with 1 MiB of additional space for multipart fields and headers. Configure the proxy request limit accordingly and set a request timeout. Each worker accepts up to four simultaneous uploads. Outbound webhook delivery and new webhook registrations are disabled, including delivery for previously registered URLs.

Public browsing can use Telegram's public channel previews. To enable member uploads, configure `TELEGRAM_PUBLIC_CHANNEL_ID` and an authorized Telethon session. Private uploads also require `TELEGRAM_PRIVATE_CHANNEL_ID` pointing to a separate private channel. Keep the session file and credentials in protected storage.
