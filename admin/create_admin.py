import argparse
import getpass

from sqlalchemy import func
from database import SessionLocal
from admin.models import AdminUser
from admin.security import password_hash, _settings


def main():
    parser = argparse.ArgumentParser(description="Create a Prooflynk Super Admin account")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()

    _settings()  # fail early if the dedicated admin JWT secret is missing/weak
    password = getpass.getpass("Admin password (minimum 12 characters): ")
    confirm = getpass.getpass("Confirm password: ")
    if len(password) < 12:
        raise SystemExit("Password must be at least 12 characters.")
    if password != confirm:
        raise SystemExit("Passwords do not match.")

    db = SessionLocal()
    try:
        exists = db.query(AdminUser).filter(func.lower(AdminUser.email) == args.email.lower()).first()
        if exists:
            raise SystemExit("An admin with this email already exists; no changes made.")
        admin = AdminUser(name=args.name.strip(), email=args.email.lower().strip(),
                          password_hash=password_hash.hash(password), is_active=True)
        db.add(admin)
        db.commit()
        print(f"Admin account created: {admin.email}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
