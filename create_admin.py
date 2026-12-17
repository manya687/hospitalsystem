import getpass
import os
from datetime import datetime, timezone

from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError, ServerSelectionTimeoutError
from werkzeug.security import generate_password_hash

from app import ADMIN_EMAIL, ensure_indexes


def main():
    load_dotenv()
    client = MongoClient(
        os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017"),
        serverSelectionTimeoutMS=2500,
        tz_aware=True,
    )
    database = client[os.getenv("MONGO_DB", "hospitalscope")]
    try:
        database.command("ping")
        ensure_indexes(database)
        if database.users.count_documents({"email": ADMIN_EMAIL, "role": "admin"}):
            raise SystemExit(f"The {ADMIN_EMAIL} admin account already exists.")

        name = input("Admin name [Hospital Admin]: ").strip() or "Hospital Admin"
        password = getpass.getpass("Admin password (8+ characters): ")
        confirmation = getpass.getpass("Confirm password: ")
        if not name or len(name) > 100:
            raise SystemExit("Enter a name of 1 to 100 characters.")
        if not 8 <= len(password) <= 128:
            raise SystemExit("Password must be between 8 and 128 characters.")
        if password != confirmation:
            raise SystemExit("Passwords do not match.")

        database.users.insert_one(
            {
                "name": name,
                "email": ADMIN_EMAIL,
                "passwordHash": generate_password_hash(password),
                "role": "admin",
                "createdAt": datetime.now(timezone.utc),
            }
        )
        print(
            f"Admin account created for {ADMIN_EMAIL}. Start HospitalScope with its launcher to sign in."
        )
    except ServerSelectionTimeoutError as exc:
        raise SystemExit(
            "MongoDB is unavailable. Start MongoDB and check MONGO_URI."
        ) from exc
    except DuplicateKeyError as exc:
        raise SystemExit("That email address already has an account.") from exc
    finally:
        client.close()


if __name__ == "__main__":
    main()
