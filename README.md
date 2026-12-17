# HospitalScope

A learning/demo website for exploring patient records, appointments, and basic hospital operations using MongoDB.

## Stack

- Frontend: HTML, CSS, and vanilla JavaScript
- Backend: Python and Flask
- Database: MongoDB, using `users`, `patients`, and `appointments` collections
- Authentication: patient signup/login, privately bootstrapped admin, admin-created doctor accounts, password hashing, and signed session cookies

## Run locally

Requirements: Python 3.10+ and MongoDB running locally (or a MongoDB connection URI). Keep the
Python server running while using the website in Chrome.

1. Create and activate a virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install dependencies and configure MongoDB:

   ```powershell
   pip install -r requirements.txt
   Copy-Item .env.example .env
   ```

   Set `SECRET_KEY` in `.env` to a random value. Generate one with
   `python -c "import secrets; print(secrets.token_hex(32))"`. Edit `MONGO_URI` if MongoDB
   is not available at `mongodb://127.0.0.1:27017`.

3. Easiest on Windows: double-click `start_hospitalscope.bat`. It sets up Python dependencies,
   checks the MongoDB connection, starts the website, and opens it in Chrome. In this local
   demo launcher, select Admin and use `admin@gmail.com`; no password is required. The admin
   account is created automatically on its first local sign-in. This email-only demo mode is
   restricted to loopback requests and must not be enabled for a network-accessible deployment.
   Keep the launcher window open while you use the app.

   Or create the first admin account and start the website manually:

   ```powershell
   python create_admin.py
   python app.py
   ```

   Manual setup uses the normal password-protected admin account. `python create_admin.py`
   asks for the admin name and password and stores only a password hash. The fixed admin email
   is `admin@gmail.com`; there is no public admin signup. The email-only demo mode is disabled
   unless `DEMO_ADMIN_EMAIL_ONLY=1` is explicitly set. Select your role.
   Patients sign up with their profile
   details. Doctors can create their own accounts and enter their specialization and department;
   they become available for booking immediately. Patients see each doctor's specialization
   when booking. Doctors only see assigned visits and can update a scheduled visit's status.
   Admins can view and manage hospital-wide records and create doctor accounts from the Doctors
   page. Leave the server terminal open while using the app; records are saved in MongoDB.

If you forget the admin password, run this from the project folder while MongoDB is running.
It prompts privately for a new password and updates only the existing `admin@gmail.com` admin:

```powershell
.\.venv\Scripts\python.exe reset_admin_password.py
```

4. Optionally add fictional starter records to an empty database. Create a doctor account first,
   then run this in another terminal and enter the admin email:

   ```powershell
   python seed_demo.py
   ```

   Refresh the website to see the sample records.

Run the API and validation tests with:

```powershell
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

## Deploy to Render with MongoDB Atlas

The included `render.yaml` configures a Render web service. This project has no credentials in
the source archive; create your own Atlas and Render accounts and enter secrets only in their
private configuration forms.

1. In MongoDB Atlas, create a cluster and a database user with a strong password. In
   **Network Access**, allow the Render service to connect. Render's outbound addresses can
   vary; for a class demo only, Atlas may require `0.0.0.0/0`. Use a unique database password
   and fictional data only. Do not use this broad allowlist for a production clinical system.
2. Copy the Atlas application's connection string. Replace its database username/password
   placeholders, and use the `hospitalscope` database name. Keep the URI private.
3. Extract `HospitalScope-project.zip` and upload the project files to a GitHub repository.
   Do not upload `.env` or any file containing credentials. The ZIP only includes `.env.example`.
4. In Render, choose **New → Blueprint**, connect that GitHub repository, and deploy the
   `render.yaml` blueprint. When prompted, enter the Atlas URI in `MONGO_URI`. Render generates
   `SECRET_KEY`; the blueprint sets secure cookies and disables the local email-only admin demo.
5. Create the production administrator against Atlas. In the project folder on your computer,
   create a local `.env` (never upload it) with the same Atlas `MONGO_URI` and
   `MONGO_DB=hospitalscope`, then run:

   ```powershell
   python -m pip install -r requirements.txt
   python create_admin.py
   ```

   Choose a strong admin password privately. The admin email is `admin@gmail.com`. Remove the
   temporary local `.env` when finished, or keep it securely outside the repository.
6. Open the Render service URL and sign in as Admin. Create doctor accounts from the dashboard,
   or have doctors register using the Doctor option. Test patient registration and booking with
   fictional records.

Render deploys from GitHub, so you need to connect your own repository and complete the service
setup in your Render/Atlas accounts. Never share Atlas passwords, connection strings, or admin
passwords in chat or commit them to source control.

## Deploy to Vercel with MongoDB Atlas

Vercel supports Flask as a Python WSGI function. The repository must contain the project files
at its root, including `app.py`, `requirements.txt`, `static/`, and `templates/`. Do not upload
the ZIP itself or a real `.env` file.

1. Upload the extracted project files to your private GitHub repository. In GitHub, select
   **Add file → Upload files**, upload the project contents while preserving the `static/`,
   `templates/`, and `tests/` folders, then commit the upload to `main`. Confirm that `app.py`
   and `requirements.txt` appear at the repository root.
2. In MongoDB Atlas, create a cluster and database user with a strong unique password. Copy the
   Atlas connection string for the `hospitalscope` database. Atlas must allow connections from
   Vercel. Prefer a supported fixed-egress option when available; `0.0.0.0/0` allows connections
   from any IP and should only be used for a classroom demo with a strong database password and
   fictional data, never for a production clinical system.
3. Sign in to Vercel, choose **Add New → Project**, connect GitHub if prompted, and import the
   private repository. Set the **Root Directory** to the repository root. Vercel should detect
   Flask from `requirements.txt` and the `app` object in `app.py`; no separate build or output
   directory is required.
4. Before deploying, add these environment variables in the Vercel project settings. Set them
   for **Production** (and **Preview** if you will use preview deployments):

   | Name | Value |
   | --- | --- |
   | `MONGO_URI` | Your Atlas connection string; keep it private |
   | `MONGO_DB` | `hospitalscope` |
   | `SECRET_KEY` | A new, long random secret; do not reuse a public value |
   | `COOKIE_SECURE` | `1` |
   | `DEMO_ADMIN_EMAIL_ONLY` | `0` |
   | `FLASK_DEBUG` | `0` |

   Vercel's first deployment is a production deployment, so configure these before selecting
   **Deploy**. Do not copy secrets into GitHub files or share them in chat.
5. After deployment succeeds, create the production admin in Atlas. On your computer, create a
   local `.env` in the project folder (it is excluded from Git) with the same `MONGO_URI` and
   `MONGO_DB=hospitalscope`, then run:

   ```powershell
   python -m pip install -r requirements.txt
   python create_admin.py
   ```

   Set the admin password privately when prompted. The admin email is `admin@gmail.com`. Then
   open the Vercel URL and sign in as Admin.
6. Test doctor registration and patient booking with fictional records. If the deployment fails,
   check the Vercel deployment build logs and function runtime logs. MongoDB timeouts commonly
   indicate an incorrect Atlas URI or network access list.

Vercel automatically deploys future changes pushed to the connected Git repository. The local
Windows launcher is only for local development; it is not used by Vercel.

## MongoDB design

`users` stores a normalized email address, display name, password hash, role (`admin`,
`doctor`, or `patient`), and creation date. Doctor accounts also store their specialization
and department. The administrator signs in with the reserved email `admin@gmail.com`.
Passwords are never stored as plain text. Patient profiles link to their login through
`accountId`; appointments link to a patient profile, the patient's account, and the assigned
doctor's user account using BSON `ObjectId` references.

`patients` stores a small patient profile: `name`, `age`, `gender`, `phone`, and `createdAt`.
`appointments` stores `patientId` as a BSON `ObjectId` reference, plus `date`, `doctor`,
`department`, `reason`, `status`, and `createdAt`. Appointment documents are kept separate
so one patient can have many appointments and analytics do not duplicate profile fields. The
appointments API uses `$lookup` to display patient names.

Indexes include unique email and patient-account indexes, plus appointment indexes for patient,
doctor/date/status, date/status, and department. Server-side role checks restrict data: patients
see and book only their own appointments, doctors see only appointments assigned to them, and
admins manage hospital-wide records. Analytics use MongoDB aggregation to group appointments by
status, month, and department.

API endpoints:

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/auth/signup` | Create an account and sign in |
| POST | `/api/auth/login` | Sign in |
| POST | `/api/auth/logout` | Sign out |
| GET | `/api/auth/session` | Check current session |
| GET | `/api/health` | Check API and MongoDB connectivity |
| POST | `/api/doctors/signup` | Create a doctor account with specialization |
| GET, POST | `/api/doctors` | List available doctors or (admin only) create doctor accounts |
| GET, POST | `/api/patients` | (Admin only) list/search or create patient records |
| PUT, DELETE | `/api/patients/:id` | (Admin only) update or remove a patient |
| GET, POST | `/api/appointments` | List appointments by role or book one |
| PUT, DELETE | `/api/appointments/:id` | Admin edits; doctors update status; patients cancel their own |
| GET | `/api/analytics` | Return role-scoped dashboard metrics and grouped data |

## Important

This project is an educational prototype, not a production clinical system. It has basic
role-based access but no encryption-at-rest configuration, audit trail, or regulatory
compliance controls. Use only fictional data; do not enter real patient or health information.
