"""
Create the initial admin user.

Usage:
    ADMIN_PASSWORD='choose-a-strong-one' python scripts/create_admin.py

If ADMIN_PASSWORD is not set, a random password is generated and printed once.
ADMIN_USERNAME and ADMIN_EMAIL are optional.
"""
import os
import secrets

from app.services.auth_service import User


def create_default_user():
    """Create the admin user if it doesn't exist."""
    username = os.environ.get("ADMIN_USERNAME", "admin")
    email = os.environ.get("ADMIN_EMAIL", "admin@stocksense.local")
    password = os.environ.get("ADMIN_PASSWORD")
    generated = password is None
    if generated:
        password = secrets.token_urlsafe(16)

    if User.get_by_username(username):
        print(f"User '{username}' already exists.")
        return

    user = User.create_admin_user(username, password, email)
    if user:
        print("Admin user created.")
        print(f"  Username: {username}")
        if generated:
            print(f"  Password: {password}   (generated; shown once, store it now)")
        print(f"  Email: {email}")
    else:
        print("Failed to create admin user.")


if __name__ == "__main__":
    create_default_user()
