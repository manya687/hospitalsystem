import unittest
from datetime import datetime, timedelta, timezone

import mongomock
from bson import ObjectId
from app import ADMIN_EMAIL, create_app, ensure_indexes, parse_appointment_datetime, patient_payload
from reset_admin_password import reset_admin_password
from werkzeug.security import check_password_hash, generate_password_hash


class ValidationTests(unittest.TestCase):
    def test_patient_payload_normalizes_and_validates_fields(self):
        patient = patient_payload(
            {
                "name": "  Riley Park ",
                "age": "31",
                "gender": "Prefer not to say",
                "phone": "+1 (555) 010-1234",
            }
        )
        self.assertEqual(patient["name"], "Riley Park")
        self.assertEqual(patient["age"], 31)

    def test_patient_payload_rejects_out_of_range_age(self):
        with self.assertRaisesRegex(ValueError, "Age must be"):
            patient_payload(
                {"name": "Riley Park", "age": "131", "gender": "Female", "phone": "555-0101"}
            )

    def test_appointment_datetime_normalizes_to_utc(self):
        parsed = parse_appointment_datetime("2026-12-16T10:30:00+05:30")
        self.assertEqual(parsed, datetime(2026, 12, 16, 5, 0, tzinfo=timezone.utc))

    def test_appointment_datetime_rejects_invalid_input(self):
        with self.assertRaisesRegex(ValueError, "valid appointment"):
            parse_appointment_datetime("not-a-date")


class ApiValidationTests(unittest.TestCase):
    def setUp(self):
        self.database = mongomock.MongoClient(tz_aware=True).hospitalscope
        ensure_indexes(self.database)
        self.app = create_app(database=self.database)
        self.client = self.app.test_client()
        self.password = "hospital-demo-pass"
        admin_id = self.database.users.insert_one(
            {
                "name": "Hospital Admin",
                "email": ADMIN_EMAIL,
                "passwordHash": generate_password_hash(self.password),
                "role": "admin",
                "createdAt": datetime.now(timezone.utc),
            }
        ).inserted_id
        self.admin_id = admin_id
        response = self.client.post(
            "/api/auth/login",
            json={"email": ADMIN_EMAIL, "password": self.password, "role": "admin"},
        )
        self.assertEqual(response.status_code, 200)

    def register(self, client, name, email, password):
        response = client.post(
            "/api/auth/signup",
            json={
                "name": name,
                "email": email,
                "password": password,
                "age": 31,
                "gender": "Prefer not to say",
                "phone": "555-0101",
            },
        )
        self.assertEqual(response.status_code, 201)
        return response.get_json()["user"]

    def create_patient(self):
        response = self.client.post(
            "/api/patients",
            json={
                "name": "Riley Park",
                "age": 31,
                "gender": "Prefer not to say",
                "phone": "555-0101",
            },
        )
        self.assertEqual(response.status_code, 201)
        return response.get_json()

    def create_doctor(self, email="doctor@example.com", name="Dr. Kim"):
        response = self.client.post(
            "/api/doctors",
            json={
                "name": name,
                "email": email,
                "password": self.password,
                "department": "Cardiology",
                "specialization": "Interventional cardiology",
            },
        )
        self.assertEqual(response.status_code, 201)
        return response.get_json()

    def create_appointment(self, patient_id, doctor_id=None):
        doctor_id = doctor_id or self.create_doctor()["id"]
        response = self.client.post(
            "/api/appointments",
            json={
                "patientId": patient_id,
                "doctorId": doctor_id,
                "date": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
                "reason": "Routine follow-up",
            },
        )
        self.assertEqual(response.status_code, 201)
        return response.get_json()

    def test_patient_api_rejects_non_object_json(self):
        response = self.client.post("/api/patients", json=["not", "an", "object"])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"], "Request body must be a JSON object.")

    def test_patient_api_rejects_invalid_fields_before_database_write(self):
        response = self.client.post(
            "/api/patients",
            json={"name": "A", "age": -1, "gender": "Female", "phone": "555-0101"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("Age must be", response.get_json()["error"])

    def test_homepage_renders(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"HospitalScope", response.data)
        anonymous = self.app.test_client().get("/")
        self.assertIn(b"Create account", anonymous.data)
        self.assertIn(b'data-demo-admin-email-only="false"', anonymous.data)

    def test_authentication_hashes_password_and_protects_api(self):
        anonymous = self.app.test_client()
        response = anonymous.get("/api/patients")
        self.assertEqual(response.status_code, 401)

        patient_client = self.app.test_client()
        self.register(patient_client, "Riley Park", "riley@example.com", self.password)
        stored_user = self.database.users.find_one({"email": "riley@example.com"})
        self.assertNotEqual(stored_user["passwordHash"], self.password)

        patient_client.post("/api/auth/logout")
        failed_login = patient_client.post(
            "/api/auth/login",
            json={
                "email": "riley@example.com",
                "password": "incorrect-password",
                "role": "patient",
            },
        )
        self.assertEqual(failed_login.status_code, 401)
        successful_login = patient_client.post(
            "/api/auth/login",
            json={
                "email": "RILEY@example.com",
                "password": self.password,
                "role": "patient",
            },
        )
        self.assertEqual(successful_login.status_code, 200)
        self.assertEqual(patient_client.get("/api/auth/session").get_json()["user"]["role"], "patient")

        wrong_role = patient_client.post(
            "/api/auth/login",
            json={
                "email": "riley@example.com",
                "password": self.password,
                "role": "admin",
            },
        )
        self.assertEqual(wrong_role.status_code, 401)

        patient_client.post("/api/auth/logout")
        self.assertEqual(patient_client.get("/api/appointments").status_code, 401)

    def test_demo_admin_login_provisions_account_without_password_on_loopback(self):
        self.database.users.delete_one({"_id": self.admin_id})
        self.app.config["DEMO_ADMIN_EMAIL_ONLY"] = True
        local_client = self.app.test_client()
        self.assertIn(
            b'data-demo-admin-email-only="true"',
            local_client.get("/").data,
        )

        response = local_client.post(
            "/api/auth/login",
            json={"email": ADMIN_EMAIL, "role": "admin"},
        )

        self.assertEqual(response.status_code, 200)
        admin = self.database.users.find_one({"email": ADMIN_EMAIL})
        self.assertEqual(admin["role"], "admin")
        self.assertTrue(admin["passwordHash"])
        self.assertEqual(
            local_client.get("/api/auth/session").get_json()["user"]["role"],
            "admin",
        )

    def test_admin_login_requires_password_outside_demo_mode(self):
        response = self.app.test_client().post(
            "/api/auth/login",
            json={"email": ADMIN_EMAIL, "password": "incorrect-password", "role": "admin"},
        )

        self.assertEqual(response.status_code, 401)

    def test_demo_admin_login_is_denied_from_non_loopback_address(self):
        self.app.config["DEMO_ADMIN_EMAIL_ONLY"] = True
        remote_client = self.app.test_client()

        response = remote_client.post(
            "/api/auth/login",
            json={"email": ADMIN_EMAIL, "role": "admin"},
            environ_overrides={"REMOTE_ADDR": "192.0.2.10"},
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            self.database.users.find_one({"email": ADMIN_EMAIL})["role"],
            "admin",
        )

    def test_demo_admin_login_does_not_elevate_an_existing_non_admin(self):
        self.database.users.delete_one({"_id": self.admin_id})
        self.database.users.insert_one(
            {
                "name": "Existing account",
                "email": ADMIN_EMAIL,
                "passwordHash": generate_password_hash(self.password),
                "role": "patient",
                "createdAt": datetime.now(timezone.utc),
            }
        )
        self.app.config["DEMO_ADMIN_EMAIL_ONLY"] = True

        response = self.app.test_client().post(
            "/api/auth/login",
            json={"email": ADMIN_EMAIL, "role": "admin"},
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.database.users.find_one({"email": ADMIN_EMAIL})["role"], "patient")

    def test_demo_admin_mode_leaves_patient_password_login_unchanged(self):
        self.app.config["DEMO_ADMIN_EMAIL_ONLY"] = True
        patient_client = self.app.test_client()
        self.register(patient_client, "Riley Park", "riley@example.com", self.password)
        patient_client.post("/api/auth/logout")

        response = patient_client.post(
            "/api/auth/login",
            json={
                "email": "riley@example.com",
                "password": "incorrect-password",
                "role": "patient",
            },
        )

        self.assertEqual(response.status_code, 401)

    def test_patient_data_is_isolated_between_accounts(self):
        doctor = self.create_doctor()
        first_client = self.app.test_client()
        first = self.register(first_client, "Riley Park", "riley@example.com", self.password)
        first_patient = self.database.patients.find_one({"accountId": ObjectId(first["id"])})
        booking = first_client.post(
            "/api/appointments",
            json={
                "patientId": str(first_patient["_id"]),
                "doctorId": doctor["id"],
                "date": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
            },
        )
        self.assertEqual(booking.status_code, 201)

        other_client = self.app.test_client()
        self.register(other_client, "Jordan Lee", "jordan@example.com", self.password)
        self.assertEqual(other_client.get("/api/appointments").get_json(), [])
        self.assertEqual(other_client.get("/api/analytics").get_json()["totalAppointments"], 0)
        self.assertEqual(first_client.get("/api/appointments").get_json()[0]["id"], booking.get_json()["id"])

    def test_signup_rejects_duplicate_email_and_short_password(self):
        self.register(self.app.test_client(), "Riley", "riley@example.com", self.password)
        duplicate = self.client.post(
            "/api/auth/signup",
            json={
                "name": "Riley",
                "email": "RILEY@example.com",
                "password": self.password,
                "age": 22,
                "gender": "Female",
                "phone": "555-0102",
            },
        )
        self.assertEqual(duplicate.status_code, 409)

        short_password = self.app.test_client().post(
            "/api/auth/signup",
            json={
                "name": "Jordan",
                "email": "jordan@example.com",
                "password": "short",
                "age": 22,
                "gender": "Female",
                "phone": "555-0102",
            },
        )
        self.assertEqual(short_password.status_code, 400)

    def test_reserved_admin_email_cannot_be_claimed_by_public_signup(self):
        response = self.app.test_client().post(
            "/api/doctors/signup",
            json={
                "name": "Fake Admin",
                "email": ADMIN_EMAIL,
                "password": self.password,
                "specialization": "Cardiology",
                "department": "Cardiology",
            },
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.database.users.count_documents({"email": ADMIN_EMAIL}), 1)

    def test_doctor_can_self_register_with_specialization_and_is_listed_for_booking(self):
        doctor_client = self.app.test_client()
        response = doctor_client.post(
            "/api/doctors/signup",
            json={
                "name": "Dr. Jones",
                "email": "jones@example.com",
                "password": self.password,
                "specialization": "Pediatric cardiology",
                "department": "Cardiology",
            },
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["user"]["role"], "doctor")
        self.assertEqual(
            doctor_client.get("/api/auth/session").get_json()["user"]["role"], "doctor"
        )
        doctors = self.client.get("/api/doctors").get_json()
        self.assertEqual(doctors[0]["specialization"], "Pediatric cardiology")

        patient_client = self.app.test_client()
        patient = self.register(patient_client, "Riley", "riley@example.com", self.password)
        patient_profile = self.database.patients.find_one({"accountId": ObjectId(patient["id"])})
        booking = patient_client.post(
            "/api/appointments",
            json={
                "doctorId": doctors[0]["id"],
                "date": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
            },
        )
        self.assertEqual(booking.status_code, 201)
        self.assertEqual(booking.get_json()["specialization"], "Pediatric cardiology")
        self.assertEqual(booking.get_json()["patientId"], str(patient_profile["_id"]))

    def test_appointment_links_patient_and_analytics_aggregate(self):
        patient = self.create_patient()
        appointment = self.create_appointment(patient["id"])

        listing = self.client.get("/api/appointments")
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.get_json()[0]["patientName"], "Riley Park")

        analytics = self.client.get("/api/analytics").get_json()
        self.assertEqual(analytics["totalPatients"], 1)
        self.assertEqual(analytics["totalAppointments"], 1)
        self.assertEqual(analytics["scheduled"], 1)
        self.assertEqual(sum(row["count"] for row in analytics["monthly"]), 1)
        self.assertEqual(appointment["patientId"], patient["id"])

    def test_patient_with_appointments_cannot_be_deleted(self):
        patient = self.create_patient()
        self.create_appointment(patient["id"])

        response = self.client.delete(f"/api/patients/{patient['id']}")

        self.assertEqual(response.status_code, 409)
        self.assertIsNotNone(self.database.patients.find_one())

    def test_appointment_status_can_be_updated(self):
        patient = self.create_patient()
        appointment = self.create_appointment(patient["id"])
        payload = {
            "patientId": patient["id"],
            "doctorId": appointment["doctorId"],
            "date": appointment["date"],
            "reason": appointment["reason"],
            "status": "Completed",
        }

        response = self.client.put(f"/api/appointments/{appointment['id']}", json=payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "Completed")

    def test_patient_booking_uses_authenticated_profile_not_submitted_patient_id(self):
        doctor = self.create_doctor()
        other_client = self.app.test_client()
        patient_user = self.register(
            other_client, "Jordan Lee", "jordan@example.com", self.password
        )
        profile = self.database.patients.find_one({"accountId": ObjectId(patient_user["id"])})
        another_patient = self.create_patient()
        response = other_client.post(
            "/api/appointments",
            json={
                "patientId": another_patient["id"],
                "doctorId": doctor["id"],
                "date": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
            },
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["patientId"], str(profile["_id"]))

    def test_public_signup_cannot_create_an_admin_account(self):
        patient_client = self.app.test_client()
        response = patient_client.post(
            "/api/auth/signup",
            json={
                "name": "Riley Park",
                "email": "riley@example.com",
                "password": self.password,
                "age": 31,
                "gender": "Female",
                "phone": "555-0101",
                "role": "admin",
            },
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["user"]["role"], "patient")
        self.assertEqual(self.database.users.count_documents({"role": "admin"}), 1)

    def test_patient_can_cancel_only_their_own_scheduled_appointment(self):
        doctor = self.create_doctor()
        patient_client = self.app.test_client()
        patient_user = self.register(
            patient_client, "Riley Park", "riley@example.com", self.password
        )
        patient = self.database.patients.find_one({"accountId": ObjectId(patient_user["id"])})
        booking = patient_client.post(
            "/api/appointments",
            json={
                "doctorId": doctor["id"],
                "date": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
            },
        )
        self.assertEqual(booking.status_code, 201)

        response = patient_client.put(
            f"/api/appointments/{booking.get_json()['id']}",
            json={"status": "Cancelled"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "Cancelled")
        self.assertEqual(str(patient["_id"]), response.get_json()["patientId"])

    def test_doctors_only_see_assigned_appointments_and_can_update_status(self):
        doctor = self.create_doctor()
        patient = self.create_patient()
        appointment = self.create_appointment(patient["id"], doctor["id"])
        doctor_client = self.app.test_client()
        login = doctor_client.post(
            "/api/auth/login",
            json={
                "email": doctor["email"],
                "password": self.password,
                "role": "doctor",
            },
        )
        self.assertEqual(login.status_code, 200)
        self.assertEqual(doctor_client.get("/api/patients").status_code, 403)
        self.assertEqual(doctor_client.get("/api/appointments").get_json()[0]["id"], appointment["id"])
        self.assertEqual(
            doctor_client.put(
                f"/api/appointments/{appointment['id']}",
                json={"status": "Completed"},
            ).status_code,
            200,
        )
        self.assertEqual(
            doctor_client.put(
                f"/api/appointments/{appointment['id']}",
                json={"status": "Cancelled"},
            ).status_code,
            404,
        )

    def test_doctors_cannot_view_or_change_another_doctors_appointments(self):
        patient = self.create_patient()
        doctor_one = self.create_doctor("one@example.com", "Dr. One")
        doctor_two = self.create_doctor("two@example.com", "Dr. Two")
        appointment = self.create_appointment(patient["id"], doctor_one["id"])
        other_doctor = self.app.test_client()
        other_doctor.post(
            "/api/auth/login",
            json={
                "email": doctor_two["email"],
                "password": self.password,
                "role": "doctor",
            },
        )
        self.assertEqual(other_doctor.get("/api/appointments").get_json(), [])
        self.assertEqual(
            other_doctor.put(
                f"/api/appointments/{appointment['id']}",
                json={"status": "Completed"},
            ).status_code,
            404,
        )

    def test_admin_can_create_doctors_but_patients_cannot(self):
        response = self.client.post(
            "/api/doctors",
            json={
                "name": "Dr. Smith",
                "email": "smith@example.com",
                "password": self.password,
                "specialization": "Pediatric neurology",
                "department": "Neurology",
            },
        )
        self.assertEqual(response.status_code, 201)
        patient_client = self.app.test_client()
        self.register(patient_client, "Riley", "riley@example.com", self.password)
        self.assertEqual(
            patient_client.post("/api/doctors", json=response.get_json()).status_code, 403
        )

    def test_admin_password_reset_updates_only_the_admin_hash(self):
        reset_admin_password(self.database, "new-admin-password")
        admin = self.database.users.find_one({"_id": self.admin_id})
        self.assertTrue(check_password_hash(admin["passwordHash"], "new-admin-password"))
        self.assertNotEqual(admin["passwordHash"], "new-admin-password")
        self.assertIsNotNone(admin["passwordUpdatedAt"])

    def test_admin_password_reset_rejects_short_password(self):
        with self.assertRaisesRegex(ValueError, "8 and 128"):
            reset_admin_password(self.database, "short")

    def test_admin_password_reset_requires_existing_admin(self):
        database = mongomock.MongoClient().empty
        with self.assertRaisesRegex(ValueError, "No admin@gmail.com admin account"):
            reset_admin_password(database, "new-admin-password")


if __name__ == "__main__":
    unittest.main()
