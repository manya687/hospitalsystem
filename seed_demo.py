from datetime import datetime, timedelta, timezone
import os

from dotenv import load_dotenv
from pymongo import MongoClient

from app import ensure_indexes

load_dotenv()

client = MongoClient(
    os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017"),
    serverSelectionTimeoutMS=2500,
    tz_aware=True,
)
database = client[os.getenv("MONGO_DB", "hospitalscope")]
ensure_indexes(database)

email = input("Email address of the admin account: ").strip().lower()
account = database.users.find_one({"email": email, "role": "admin"})
if not account:
    raise SystemExit("Sign in as an admin and enter its email address.")
if database.patients.count_documents({}) or database.appointments.count_documents({}):
    raise SystemExit("Seed stopped: this database already has patient or appointment records.")
doctor = database.users.find_one({"role": "doctor"})
if not doctor:
    raise SystemExit("Create a doctor account in the admin dashboard before seeding demo data.")

now = datetime.now(timezone.utc)
patients = [
    {"name": "Avery Morgan", "age": 34, "gender": "Female", "phone": "555-0101"},
    {"name": "Jordan Lee", "age": 52, "gender": "Male", "phone": "555-0102"},
    {"name": "Sam Rivera", "age": 27, "gender": "Non-binary", "phone": "555-0103"},
    {"name": "Taylor Chen", "age": 9, "gender": "Prefer not to say", "phone": "555-0104"},
]
for patient in patients:
    patient["createdAt"] = now
patient_ids = database.patients.insert_many(patients).inserted_ids

appointments = [
    {
        "patientId": patient_ids[0],
        "patientAccountId": None,
        "doctorId": doctor["_id"],
        "date": now + timedelta(hours=2),
        "doctor": doctor["name"],
        "department": doctor["department"],
        "reason": "Routine follow-up",
        "status": "Scheduled",
    },
    {
        "patientId": patient_ids[1],
        "patientAccountId": None,
        "doctorId": doctor["_id"],
        "date": now - timedelta(days=1),
        "doctor": doctor["name"],
        "department": doctor["department"],
        "reason": "Annual check-up",
        "status": "Completed",
    },
    {
        "patientId": patient_ids[2],
        "patientAccountId": None,
        "doctorId": doctor["_id"],
        "date": now + timedelta(days=1),
        "doctor": doctor["name"],
        "department": doctor["department"],
        "reason": "Skin consultation",
        "status": "Scheduled",
    },
    {
        "patientId": patient_ids[3],
        "patientAccountId": None,
        "doctorId": doctor["_id"],
        "date": now - timedelta(days=2),
        "doctor": doctor["name"],
        "department": doctor["department"],
        "reason": "Routine check-up",
        "status": "Cancelled",
    },
]
for appointment in appointments:
    appointment["createdAt"] = now
database.appointments.insert_many(appointments)
print("Added four fictional patients and four demo appointments.")
