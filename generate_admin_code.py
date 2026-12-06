"""
generate_admin_code.py — Run once to get an access code for the admin user.

Usage:
    python generate_admin_code.py

Prints a one-time access code for the admin account.
The code is valid for 365 days and is NOT stored anywhere.
"""
import asyncio
import sys
import os

# Add project root to path
sys.path.insert(0, os.path.dirname(__file__))

from app.routers.auth import issue_access_code
from app.config import get_settings
import aiosqlite

settings = get_settings()


async def main():
    db_path = settings.database_url.replace("sqlite+aiosqlite:///", "").lstrip("./")
    db_path = db_path if os.path.isabs(db_path) else os.path.join(os.path.dirname(__file__), db_path)

    async with aiosqlite.connect(db_path) as db:
        async with db.execute(
            "SELECT id, username, email, role FROM users WHERE role = 'admin' LIMIT 1"
        ) as cur:
            admin = await cur.fetchone()

    if not admin:
        print("ERROR: No admin user found. Run the server first to bootstrap admin.")
        return

    user_id, username, email, role = admin
    code = issue_access_code(user_id=user_id, tier="paid", days=365)

    print()
    print("=" * 70)
    print(f"  Admin Access Code for: {username} ({email})")
    print("=" * 70)
    print()
    print(code)
    print()
    print("=" * 70)
    print("  IMPORTANT: Copy this code now. It is not stored anywhere.")
    print("  Paste it into the 'Enter Access Code' screen in the browser.")
    print("=" * 70)
    print()


if __name__ == "__main__":
    asyncio.run(main())
