import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from functools import wraps

from bson import ObjectId
from bson.errors import InvalidId
from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request, session
from pymongo import ASCENDING, DESCENDING, MongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError, ServerSelectionTimeoutError
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()

PATIENT_GENDERS = {"Female", "Male", "Non-binary", "Prefer not to say"}
APPOINTMENT_STATUSES = {"Scheduled", "Completed", "Cancelled"}
DEPARTMENTS = {
    "Cardiology",
    "Dermatology",
    "General medicine",
    "Neurology",
    "Orthopedics",
    "Pediatrics",
}
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ADMIN_EMAIL = "admin@gmail.com"


def json_error(message, status):
    return jsonify({"error": message}), status


def roles_required(*roles):
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not session.get("user_id"):
                return json_error("Please log in to continue.", 401)
            if roles and session.get("role") not in roles:
                return json_error("You do not have permission to do this.", 403)
            return view(*args, **kwargs)

        return wrapped

    return decorate


authenticated = roles_required()


def parse_object_id(value):
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        return None


def parse_appointment_datetime(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Appointment date and time are required.")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Enter a valid appointment date and time.") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def serialize_patient(document):
    return {
        "id": str(document["_id"]),
        "name": document["name"],
        "age": document["age"],
        "gender": document["gender"],
        "phone": document["phone"],
        "createdAt": document["createdAt"].isoformat(),
    }


def serialize_appointment(document):
    patient = document.get("patient")
    return {
        "id": str(document["_id"]),
        "patientId": str(document["patientId"]),
        "doctorId": str(document["doctorId"]) if document.get("doctorId") else "",
        "patientName": patient["name"] if patient else "Unknown patient",
        "date": document["date"].isoformat(),
        "doctor": document["doctor"],
        "specialization": document.get("specialization", ""),
        "department": document["department"],
        "reason": document["reason"],
        "status": document["status"],
        "createdAt": document["createdAt"].isoformat(),
    }


def patient_payload(payload):
    name = payload.get("name", "").strip() if isinstance(payload.get("name"), str) else ""
    phone = payload.get("phone", "").strip() if isinstance(payload.get("phone"), str) else ""
    gender = payload.get("gender", "")
    try:
        age = int(payload.get("age"))
    except (TypeError, ValueError):
        raise ValueError("Age must be a whole number between 0 and 130.")
    if not name or len(name) > 100:
        raise ValueError("Enter a patient name (up to 100 characters).")
    if not 0 <= age <= 130:
        raise ValueError("Age must be a whole number between 0 and 130.")
    if gender not in PATIENT_GENDERS:
        raise ValueError("Choose a valid gender option.")
    if not phone or len(phone) > 30 or not re.fullmatch(r"[0-9+().\-\s]+", phone):
        raise ValueError("Enter a valid phone number (up to 30 characters).")
    return {"name": name, "age": age, "gender": gender, "phone": phone}


def appointment_payload(payload, db, role, user_id):
    if role == "patient":
        patient_id = parse_object_id(session.get("patient_id"))
    else:
        patient_id = parse_object_id(payload.get("patientId"))
    patient = db.patients.find_one({"_id": patient_id}) if patient_id else None
    if not patient:
        raise ValueError("Choose an existing patient.")
    doctor_id = parse_object_id(payload.get("doctorId"))
    doctor_account = db.users.find_one({"_id": doctor_id, "role": "doctor"}) if doctor_id else None
    if not doctor_account:
        raise ValueError("Choose an available doctor.")
    if role == "patient" and patient.get("accountId") != user_id:
        raise ValueError("You can only book appointments for your own patient profile.")
    doctor = doctor_account["name"]
    reason = payload.get("reason", "").strip() if isinstance(payload.get("reason"), str) else ""
    department = doctor_account["department"]
    if len(reason) > 240:
        raise ValueError("Reason must be 240 characters or fewer.")
    return {
        "patientId": patient_id,
        "patientAccountId": patient.get("accountId"),
        "doctorId": doctor_id,
        "date": parse_appointment_datetime(payload.get("date")),
        "doctor": doctor,
        "specialization": doctor_account.get("specialization", doctor_account["department"]),
        "department": department,
        "reason": reason,
        "status": "Scheduled",
    }


def ensure_indexes(db):
    db.users.create_index([("email", ASCENDING)], unique=True)
    db.patients.create_index([("accountId", ASCENDING)], unique=True, sparse=True)
    db.patients.create_index([("name", ASCENDING)])
    db.patients.create_index([("createdAt", DESCENDING)])
    db.appointments.create_index(
        [("patientAccountId", ASCENDING), ("date", DESCENDING)]
    )
    db.appointments.create_index(
        [("doctorId", ASCENDING), ("date", ASCENDING), ("status", ASCENDING)]
    )
    db.appointments.create_index([("date", ASCENDING), ("status", ASCENDING)])
    db.appointments.create_index([("department", ASCENDING)])


def create_app(database=None):
    app = Flask(__name__)
    app.config["JSON_SORT_KEYS"] = False
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY") or secrets.token_hex(32)
    app.config["DEMO_ADMIN_EMAIL_ONLY"] = os.getenv("DEMO_ADMIN_EMAIL_ONLY") == "1"
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = os.getenv("COOKIE_SECURE") == "1"
    app.permanent_session_lifetime = timedelta(days=7)

    client = None
    if database is None:
        client = MongoClient(
            os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017"),
            serverSelectionTimeoutMS=2500,
            tz_aware=True,
        )
        database = client[os.getenv("MONGO_DB", "hospitalscope")]
    app.extensions["mongo_client"] = client
    app.extensions["database"] = database

    def mongo_errors(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            try:
                return view(*args, **kwargs)
            except ServerSelectionTimeoutError:
                return json_error(
                    "MongoDB is unavailable. Start MongoDB and check MONGO_URI.", 503
                )
            except PyMongoError:
                app.logger.exception("MongoDB request failed")
                return json_error("The database request failed. Please try again.", 500)

        return wrapped

    @app.get("/")
    def index():
        if not session.get("user_id"):
            return render_template(
                "auth.html",
                demo_admin_email_only=app.config["DEMO_ADMIN_EMAIL_ONLY"],
            )
        return render_template(
            "index.html",
            current_role=session.get("role"),
            current_name=session.get("user_name", "Account"),
        )

    @app.get("/api/auth/session")
    def auth_session():
        if not session.get("user_id"):
            return jsonify({"authenticated": False})
        return jsonify(
            {
                "authenticated": True,
                "user": {
                    "id": session["user_id"],
                    "name": session["user_name"],
                    "email": session["user_email"],
                    "role": session["role"],
                },
            }
        )

    @app.post("/api/auth/signup")
    @mongo_errors
    def signup():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return json_error("Request body must be a JSON object.", 400)
        name = payload.get("name", "").strip() if isinstance(payload.get("name"), str) else ""
        email = payload.get("email", "").strip().lower() if isinstance(payload.get("email"), str) else ""
        password = payload.get("password")
        if not name or len(name) > 100:
            return json_error("Enter your name (up to 100 characters).", 400)
        if len(email) > 254 or not EMAIL_PATTERN.fullmatch(email):
            return json_error("Enter a valid email address.", 400)
        if email == ADMIN_EMAIL:
            return json_error("This email is reserved for the administrator.", 409)
        if not isinstance(password, str) or not 8 <= len(password) <= 128:
            return json_error("Password must be between 8 and 128 characters.", 400)
        try:
            profile = patient_payload(payload)
        except ValueError as exc:
            return json_error(str(exc), 400)
        user = {
            "name": name,
            "email": email,
            "passwordHash": generate_password_hash(password),
            "role": "patient",
            "createdAt": datetime.now(timezone.utc),
        }
        try:
            result = database.users.insert_one(user)
        except DuplicateKeyError:
            return json_error("An account with that email already exists.", 409)
        profile.update(
            {
                "accountId": result.inserted_id,
                "createdAt": datetime.now(timezone.utc),
            }
        )
        patient_result = database.patients.insert_one(profile)
        session.clear()
        session.permanent = True
        session["user_id"] = str(result.inserted_id)
        session["user_name"] = name
        session["user_email"] = email
        session["role"] = "patient"
        session["patient_id"] = str(patient_result.inserted_id)
        return jsonify(
            {
                "authenticated": True,
                "user": {
                    "id": str(result.inserted_id),
                    "name": name,
                    "email": email,
                    "role": "patient",
                },
            }
        ), 201

    @app.post("/api/auth/login")
    @mongo_errors
    def login():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return json_error("Request body must be a JSON object.", 400)
        email = payload.get("email", "").strip().lower() if isinstance(payload.get("email"), str) else ""
        password = payload.get("password")
        requested_role = payload.get("role")
        if requested_role not in {"admin", "patient", "doctor"}:
            return json_error("Select an account type before signing in.", 400)
        if requested_role == "admin" and email != ADMIN_EMAIL:
            return json_error("The admin account must use admin@gmail.com.", 401)
        demo_admin_email_only = (
            app.config["DEMO_ADMIN_EMAIL_ONLY"]
            and requested_role == "admin"
            and request.remote_addr in {"127.0.0.1", "::1"}
        )
        if (
            requested_role == "admin"
            and app.config["DEMO_ADMIN_EMAIL_ONLY"]
            and not demo_admin_email_only
        ):
            return json_error("Demo admin sign-in is available only on this computer.", 403)
        user = database.users.find_one({"email": email}) if email else None
        if demo_admin_email_only:
            demo_user = {
                "name": "Hospital Admin",
                "email": ADMIN_EMAIL,
                "passwordHash": generate_password_hash(secrets.token_urlsafe(48)),
                "role": "admin",
                "createdAt": datetime.now(timezone.utc),
            }
            user = database.users.find_one_and_update(
                {"email": ADMIN_EMAIL},
                {"$setOnInsert": demo_user},
                upsert=True,
                return_document=ReturnDocument.AFTER,
            )
        password_matches = (
            demo_admin_email_only
            or (
                user is not None
                and isinstance(password, str)
                and check_password_hash(user["passwordHash"], password)
            )
        )
        if not user or not password_matches or user.get("role", "patient") != requested_role:
            return json_error("Email or password is incorrect.", 401)
        session.clear()
        session.permanent = True
        session["user_id"] = str(user["_id"])
        session["user_name"] = user["name"]
        session["user_email"] = user["email"]
        session["role"] = user.get("role", "patient")
        if session["role"] == "patient":
            patient = database.patients.find_one({"accountId": user["_id"]})
            if not patient:
                app.logger.error("Patient account %s has no linked patient profile", user["_id"])
                session.clear()
                return json_error("Patient profile is missing. Contact the administrator.", 500)
            session["patient_id"] = str(patient["_id"])
        return jsonify(
            {
                "authenticated": True,
                "user": {
                    "id": str(user["_id"]),
                    "name": user["name"],
                    "email": user["email"],
                    "role": session["role"],
                },
            }
        )

    @app.post("/api/auth/logout")
    def logout():
        session.clear()
        return jsonify({"authenticated": False})

    @app.get("/api/health")
    @mongo_errors
    def health():
        database.command("ping")
        return jsonify({"status": "ok", "database": "connected"})

    @app.get("/api/patients")
    @mongo_errors
    @roles_required("admin")
    def list_patients():
        query = request.args.get("q", "").strip()
        criteria = {}
        if query:
            criteria["name"] = {"$regex": re.escape(query), "$options": "i"}
        documents = database.patients.find(criteria).sort(
            [("createdAt", DESCENDING), ("_id", DESCENDING)]
        ).limit(200)
        return jsonify([serialize_patient(item) for item in documents])

    @app.post("/api/patients")
    @mongo_errors
    @roles_required("admin")
    def create_patient():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return json_error("Request body must be a JSON object.", 400)
        try:
            document = patient_payload(payload)
        except ValueError as exc:
            return json_error(str(exc), 400)
        document["createdAt"] = datetime.now(timezone.utc)
        result = database.patients.insert_one(document)
        document["_id"] = result.inserted_id
        return jsonify(serialize_patient(document)), 201

    @app.put("/api/patients/<patient_id>")
    @mongo_errors
    @roles_required("admin")
    def update_patient(patient_id):
        object_id = parse_object_id(patient_id)
        if not object_id:
            return json_error("Patient not found.", 404)
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return json_error("Request body must be a JSON object.", 400)
        try:
            document = patient_payload(payload)
        except ValueError as exc:
            return json_error(str(exc), 400)
        result = database.patients.find_one_and_update(
            {"_id": object_id},
            {"$set": document},
            return_document=ReturnDocument.AFTER,
        )
        if not result:
            return json_error("Patient not found.", 404)
        return jsonify(serialize_patient(result))

    @app.delete("/api/patients/<patient_id>")
    @mongo_errors
    @roles_required("admin")
    def delete_patient(patient_id):
        object_id = parse_object_id(patient_id)
        if not object_id:
            return json_error("Patient not found.", 404)
        if database.appointments.find_one({"patientId": object_id}):
            return json_error(
                "This patient has appointments. Remove those appointments first.", 409
            )
        result = database.patients.delete_one({"_id": object_id})
        if not result.deleted_count:
            return json_error("Patient not found.", 404)
        return jsonify({"deleted": True})

    @app.get("/api/doctors")
    @mongo_errors
    @authenticated
    def list_doctors():
        return jsonify(
            [
                {
                    "id": str(doctor["_id"]),
                    "name": doctor["name"],
                    "specialization": doctor.get("specialization", doctor.get("department", "")),
                    "department": doctor["department"],
                    **({"email": doctor["email"]} if session["role"] == "admin" else {}),
                }
                for doctor in database.users.find(
                    {"role": "doctor"},
                    {"name": 1, "email": 1, "department": 1, "specialization": 1},
                ).sort("name", ASCENDING)
            ]
        )

    @app.post("/api/doctors")
    @mongo_errors
    @roles_required("admin")
    def create_doctor():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return json_error("Request body must be a JSON object.", 400)
        name = payload.get("name", "").strip() if isinstance(payload.get("name"), str) else ""
        email = payload.get("email", "").strip().lower() if isinstance(payload.get("email"), str) else ""
        department = payload.get("department")
        specialization = payload.get("specialization", "").strip() if isinstance(payload.get("specialization"), str) else ""
        password = payload.get("password")
        if not name or len(name) > 100:
            return json_error("Enter a doctor name (up to 100 characters).", 400)
        if len(email) > 254 or not EMAIL_PATTERN.fullmatch(email):
            return json_error("Enter a valid email address.", 400)
        if email == ADMIN_EMAIL:
            return json_error("This email is reserved for the administrator.", 409)
        if department not in DEPARTMENTS:
            return json_error("Choose a valid department.", 400)
        if not specialization or len(specialization) > 100:
            return json_error("Enter a specialization (up to 100 characters).", 400)
        if not isinstance(password, str) or not 8 <= len(password) <= 128:
            return json_error("Password must be between 8 and 128 characters.", 400)
        doctor = {
            "name": name,
            "email": email,
            "department": department,
            "specialization": specialization,
            "passwordHash": generate_password_hash(password),
            "role": "doctor",
            "createdAt": datetime.now(timezone.utc),
        }
        try:
            result = database.users.insert_one(doctor)
        except DuplicateKeyError:
            return json_error("An account with that email already exists.", 409)
        return jsonify(
            {
                "id": str(result.inserted_id),
                "name": name,
                "email": email,
                "department": department,
                "specialization": specialization,
            }
        ), 201

    @app.post("/api/doctors/signup")
    @mongo_errors
    def doctor_signup():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return json_error("Request body must be a JSON object.", 400)
        name = payload.get("name", "").strip() if isinstance(payload.get("name"), str) else ""
        email = payload.get("email", "").strip().lower() if isinstance(payload.get("email"), str) else ""
        password = payload.get("password")
        specialization = payload.get("specialization", "").strip() if isinstance(payload.get("specialization"), str) else ""
        department = payload.get("department")
        if not name or len(name) > 100:
            return json_error("Enter a doctor name (up to 100 characters).", 400)
        if len(email) > 254 or not EMAIL_PATTERN.fullmatch(email):
            return json_error("Enter a valid email address.", 400)
        if email == ADMIN_EMAIL:
            return json_error("This email is reserved for the administrator.", 409)
        if not isinstance(password, str) or not 8 <= len(password) <= 128:
            return json_error("Password must be between 8 and 128 characters.", 400)
        if not specialization or len(specialization) > 100:
            return json_error("Enter a specialization (up to 100 characters).", 400)
        if department not in DEPARTMENTS:
            return json_error("Choose a valid department.", 400)
        doctor = {
            "name": name,
            "email": email,
            "specialization": specialization,
            "department": department,
            "passwordHash": generate_password_hash(password),
            "role": "doctor",
            "createdAt": datetime.now(timezone.utc),
        }
        try:
            result = database.users.insert_one(doctor)
        except DuplicateKeyError:
            return json_error("An account with that email already exists.", 409)
        session.clear()
        session.permanent = True
        session["user_id"] = str(result.inserted_id)
        session["user_name"] = name
        session["user_email"] = email
        session["role"] = "doctor"
        return jsonify(
            {
                "authenticated": True,
                "user": {
                    "id": str(result.inserted_id),
                    "name": name,
                    "email": email,
                    "role": "doctor",
                    "specialization": specialization,
                },
            }
        ), 201

    @app.get("/api/appointments")
    @mongo_errors
    @authenticated
    def list_appointments():
        role = session["role"]
        user_id = parse_object_id(session["user_id"])
        if role == "admin":
            criteria = {}
        elif role == "doctor":
            criteria = {"doctorId": user_id}
        else:
            criteria = {"patientAccountId": user_id}
        status = request.args.get("status", "").strip()
        if status in APPOINTMENT_STATUSES:
            criteria["status"] = status
        documents = database.appointments.aggregate(
            [
                {"$match": criteria},
                {"$sort": {"date": -1, "_id": -1}},
                {"$limit": 300},
                {
                    "$lookup": {
                        "from": "patients",
                        "localField": "patientId",
                        "foreignField": "_id",
                        "as": "patient",
                    }
                },
                {"$unwind": {"path": "$patient", "preserveNullAndEmptyArrays": True}},
            ]
        )
        return jsonify([serialize_appointment(item) for item in documents])

    @app.post("/api/appointments")
    @mongo_errors
    @authenticated
    def create_appointment():
        if session["role"] not in {"admin", "patient"}:
            return json_error("Doctors cannot book appointments.", 403)
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return json_error("Request body must be a JSON object.", 400)
        try:
            user_id = parse_object_id(session["user_id"])
            document = appointment_payload(payload, database, session["role"], user_id)
        except ValueError as exc:
            return json_error(str(exc), 400)
        document["createdBy"] = user_id
        document["createdAt"] = datetime.now(timezone.utc)
        result = database.appointments.insert_one(document)
        document["_id"] = result.inserted_id
        patient = database.patients.find_one({"_id": document["patientId"]})
        document["patient"] = patient
        return jsonify(serialize_appointment(document)), 201

    @app.put("/api/appointments/<appointment_id>")
    @mongo_errors
    @authenticated
    def update_appointment(appointment_id):
        object_id = parse_object_id(appointment_id)
        if not object_id:
            return json_error("Appointment not found.", 404)
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return json_error("Request body must be a JSON object.", 400)
        role = session["role"]
        user_id = parse_object_id(session["user_id"])
        if role == "doctor":
            status = payload.get("status")
            if status not in {"Completed", "Cancelled"}:
                return json_error("Doctors may mark visits completed or cancelled.", 400)
            result = database.appointments.find_one_and_update(
                {"_id": object_id, "doctorId": user_id, "status": "Scheduled"},
                {"$set": {"status": status}},
                return_document=ReturnDocument.AFTER,
            )
            if not result:
                return json_error("Appointment not found or no longer scheduled.", 404)
        elif role == "patient":
            if payload.get("status") != "Cancelled":
                return json_error("Patients may only cancel their scheduled appointments.", 403)
            result = database.appointments.find_one_and_update(
                {
                    "_id": object_id,
                    "patientAccountId": user_id,
                    "status": "Scheduled",
                },
                {"$set": {"status": "Cancelled"}},
                return_document=ReturnDocument.AFTER,
            )
            if not result:
                return json_error("Appointment not found or no longer scheduled.", 404)
        elif role == "admin":
            try:
                document = appointment_payload(payload, database, role, user_id)
            except ValueError as exc:
                return json_error(str(exc), 400)
            document["status"] = payload.get("status", "Scheduled")
            if document["status"] not in APPOINTMENT_STATUSES:
                return json_error("Choose a valid appointment status.", 400)
            result = database.appointments.find_one_and_update(
                {"_id": object_id},
                {"$set": document},
                return_document=ReturnDocument.AFTER,
            )
            if not result:
                return json_error("Appointment not found.", 404)
        else:
            return json_error("You do not have permission to update appointments.", 403)
        result["patient"] = database.patients.find_one({"_id": result["patientId"]})
        return jsonify(serialize_appointment(result))

    @app.delete("/api/appointments/<appointment_id>")
    @mongo_errors
    @roles_required("admin")
    def delete_appointment(appointment_id):
        object_id = parse_object_id(appointment_id)
        if not object_id:
            return json_error("Appointment not found.", 404)
        result = database.appointments.delete_one({"_id": object_id})
        if not result.deleted_count:
            return json_error("Appointment not found.", 404)
        return jsonify({"deleted": True})

    @app.get("/api/analytics")
    @mongo_errors
    @authenticated
    def analytics():
        role = session["role"]
        user_id = parse_object_id(session["user_id"])
        if role == "admin":
            appointment_criteria = {}
            total_patients = database.patients.count_documents({})
        elif role == "doctor":
            appointment_criteria = {"doctorId": user_id}
            total_patients = len(database.appointments.distinct("patientId", appointment_criteria))
        else:
            appointment_criteria = {"patientAccountId": user_id}
            total_patients = 1
        now = datetime.now(timezone.utc)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        next_day = today_start + timedelta(days=1)
        month_start = today_start.replace(day=1)
        six_month_start = month_start
        for _ in range(5):
            six_month_start = (six_month_start - timedelta(days=1)).replace(day=1)

        status_counts = {
            item["_id"]: item["count"]
            for item in database.appointments.aggregate(
                [
                    {"$match": appointment_criteria},
                    {"$group": {"_id": "$status", "count": {"$sum": 1}}},
                ]
            )
        }
        monthly = list(
            database.appointments.aggregate(
                [
                    {
                        "$match": {
                            **appointment_criteria,
                            "date": {"$gte": six_month_start},
                        }
                    },
                    {
                        "$group": {
                            "_id": {
                                "year": {"$year": "$date"},
                                "month": {"$month": "$date"},
                            },
                            "count": {"$sum": 1},
                        }
                    },
                    {"$sort": {"_id.year": 1, "_id.month": 1}},
                ]
            )
        )
        monthly_lookup = {
            (item["_id"]["year"], item["_id"]["month"]): item["count"]
            for item in monthly
        }
        month_labels = []
        cursor = six_month_start
        for _ in range(6):
            month_labels.append(
                {
                    "label": cursor.strftime("%b"),
                    "count": monthly_lookup.get((cursor.year, cursor.month), 0),
                }
            )
            cursor = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)

        departments = list(
            database.appointments.aggregate(
                [
                    {"$match": appointment_criteria},
                    {"$group": {"_id": "$department", "count": {"$sum": 1}}},
                    {"$sort": {"count": -1, "_id": 1}},
                ]
            )
        )
        total_appointments = sum(status_counts.values())
        completed = status_counts.get("Completed", 0)
        return jsonify(
            {
                "totalPatients": total_patients,
                "totalAppointments": total_appointments,
                "scheduled": status_counts.get("Scheduled", 0),
                "completed": completed,
                "cancelled": status_counts.get("Cancelled", 0),
                "today": database.appointments.count_documents(
                    {
                        **appointment_criteria,
                        "date": {"$gte": today_start, "$lt": next_day},
                    }
                ),
                "upcoming": database.appointments.count_documents(
                    {
                        **appointment_criteria,
                        "date": {"$gte": now},
                        "status": "Scheduled",
                    }
                ),
                "completionRate": round(completed / total_appointments * 100)
                if total_appointments
                else 0,
                "monthly": month_labels,
                "departments": [
                    {"name": item["_id"] or "Unassigned", "count": item["count"]}
                    for item in departments
                ],
            }
        )

    return app


app = create_app()


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    try:
        ensure_indexes(app.extensions["database"])
    except ServerSelectionTimeoutError as exc:
        raise SystemExit(
            "MongoDB is unavailable. Start MongoDB and check MONGO_URI before running the app."
        ) from exc
    app.run(host="127.0.0.1", port=port, debug=os.getenv("FLASK_DEBUG") == "1")
