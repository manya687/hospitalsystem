import getpass
import os
from datetime import datetime, timezone

from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import ServerSelectionTimeoutError
from werkzeug.security import generate_password_hash

from app import ADMIN_EMAIL


def reset_admin_password(database, password):
    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        raise ValueError("Password must be between 8 and 128 characters.")

    admin = database.users.find_one(
        {"email": ADMIN_EMAIL, "role": "admin"}, {"_id": 1}
    )
    if not admin:
        raise ValueError(
            f"No {ADMIN_EMAIL} admin account exists in the selected database."
        )

    result = database.users.update_one(
        {"_id": admin["_id"], "email": ADMIN_EMAIL, "role": "admin"},
        {
            "$set": {
                "passwordHash": generate_password_hash(password),
                "passwordUpdatedAt": datetime.now(timezone.utc),
            }
        },
    )
    if result.matched_count != 1:
        raise RuntimeError("The admin account changed before its password was updated.")


def main():
    load_dotenv()
    client = MongoClient(
        os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017"),
        serverSelectionTimeoutMS=2500,
        tz_aware=True,
    )
    try:
        database = client[os.getenv("MONGO_DB", "hospitalscope")]
        database.command("ping")
        password = getpass.getpass("Enter new admin password (8-128 characters): ")
        confirmation = getpass.getpass("Confirm new admin password: ")
        if password != confirmation:
            raise SystemExit("Passwords do not match.")
        try:
            reset_admin_password(database, password)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        print(
            f"Password reset for {ADMIN_EMAIL}. Sign in with the new password."
        )
    except ServerSelectionTimeoutError as exc:
        raise SystemExit(
            "MongoDB is unavailable. Start MongoDB and check MONGO_URI."
        ) from exc
    finally:
        client.close()


if __name__ == "__main__":
    main()

