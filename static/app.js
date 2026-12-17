const state = {
  page: "dashboard",
  patients: [],
  appointments: [],
  doctors: [],
  analytics: null,
  patientSearch: "",
  appointmentFilter: "",
  editRecord: null,
  toastTimer: null,
  role: document.body.dataset.role,
};

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
const modal = $("#record-dialog");
const form = $("#record-form");

function escapeHtml(value = "") {
  return String(value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[character]);
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.error || `Request failed (${response.status}).`);
  return body;
}

function showToast(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.add("show");
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => toast.classList.remove("show"), 2800);
}

function initials(name = "") {
  return name.trim().split(/\s+/).slice(0, 2).map((part) => part[0] || "").join("").toUpperCase();
}

function formatDate(value, options = {}) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat(undefined, options).format(date);
}

function formatDateTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return `${formatDate(value, { month: "short", day: "numeric", year: "numeric" })} · ${formatDate(value, { hour: "numeric", minute: "2-digit" })}`;
}

function statusPill(status) {
  const className = String(status || "").toLowerCase();
  return `<span class="status-pill status-${escapeHtml(className)}">${escapeHtml(status)}</span>`;
}

function personCell(name, detail = "") {
  return `<div class="person-cell"><span class="person-avatar">${escapeHtml(initials(name))}</span><span><strong>${escapeHtml(name)}</strong>${detail ? `<small>${escapeHtml(detail)}</small>` : ""}</span></div>`;
}

function showPage(page) {
  const allowedPages = state.role === "admin"
    ? ["dashboard", "patients", "appointments", "analytics", "doctors"]
    : state.role === "doctor" ? ["dashboard", "appointments", "analytics"] : ["dashboard", "appointments"];
  if (!allowedPages.includes(page)) return;
  state.page = page;
  $$(".nav-link").forEach((button) => button.classList.toggle("active", button.dataset.page === page));
  $$(".page-view").forEach((view) => view.classList.toggle("active", view.id === `page-${page}`));
  $("#breadcrumb-current").textContent = { dashboard: "Overview", patients: "Patients", appointments: "Appointments", analytics: "Analytics" }[page];
  if (page === "patients") loadPatients();
  if (page === "appointments") loadAppointments().catch((error) => showToast(error.message));
  if (page === "analytics") loadAnalytics();
  if (page === "doctors") loadDoctors().catch((error) => showToast(error.message));
}

async function loadPatients() {
  state.patients = await api(`/api/patients?q=${encodeURIComponent(state.patientSearch)}`);
  renderPatients();
  renderPatientOptions();
}

async function loadAppointments() {
  const query = state.appointmentFilter ? `?status=${encodeURIComponent(state.appointmentFilter)}` : "";
  state.appointments = await api(`/api/appointments${query}`);
  renderAppointments();
}

async function loadDoctors() {
  state.doctors = await api("/api/doctors");
  renderDoctorOptions();
  if (state.role === "admin") renderDoctors();
}

async function loadAnalytics() {
  state.analytics = await api("/api/analytics");
  renderAnalytics();
}

async function loadDashboard() {
  const [analytics, appointments, doctors] = await Promise.all([
    api("/api/analytics"),
    api("/api/appointments"),
    api("/api/doctors"),
  ]);
  state.analytics = analytics;
  state.appointments = appointments;
  state.doctors = doctors;
  renderDoctorOptions();
  renderDashboard();
  $("#db-status").textContent = "Connected";
  $(".status-pulse").style.background = "#38c78d";
}

function renderMonthlyChart(target, rows) {
  const max = Math.max(1, ...rows.map((row) => row.count));
  target.innerHTML = rows.map((row) => {
    const height = row.count ? Math.max(7, Math.round((row.count / max) * 100)) : 3;
    return `<div class="bar-column"><span class="bar-value">${row.count}</span><div class="bar-track"><div class="bar-fill" style="height:${height}%"></div></div><span class="bar-label">${escapeHtml(row.label)}</span></div>`;
  }).join("");
}

function renderDepartmentList(target, rows) {
  const max = Math.max(1, ...rows.map((row) => row.count));
  if (!rows.length) {
    target.innerHTML = '<div class="table-empty">No appointment data yet.</div>';
    return;
  }
  target.innerHTML = rows.map((row) => `
    <div class="department-row">
      <div class="department-head"><span>${escapeHtml(row.name)}</span><strong>${row.count}</strong></div>
      <div class="progress-track"><div class="progress-fill" style="width:${Math.max(3, Math.round(row.count / max * 100))}%"></div></div>
    </div>`).join("");
}

function renderDashboard() {
  const data = state.analytics;
  $("#stat-patients").textContent = data.totalPatients;
  $("#stat-today").textContent = data.today;
  $("#stat-upcoming").textContent = data.upcoming;
  $("#stat-completion").textContent = data.completionRate;
  $("#status-total").textContent = data.totalAppointments;
  $("#chart-total").textContent = data.monthly.reduce((total, row) => total + row.count, 0);
  $("#analytics-date").textContent = formatDate(new Date(), { month: "long", day: "numeric", year: "numeric" });
  renderMonthlyChart($("#monthly-chart"), data.monthly);

  const total = Math.max(data.totalAppointments, 1);
  const scheduledDegrees = data.scheduled / total * 360;
  const completedDegrees = data.completed / total * 360;
  $("#status-donut").style.background = data.totalAppointments
    ? `conic-gradient(#796fe8 0deg ${scheduledDegrees}deg, #36b789 ${scheduledDegrees}deg ${scheduledDegrees + completedDegrees}deg, #f0b354 ${scheduledDegrees + completedDegrees}deg 360deg)`
    : "#edf0f5";
  $("#status-legend").innerHTML = [
    ["Scheduled", data.scheduled, "legend-scheduled"],
    ["Completed", data.completed, "legend-completed"],
    ["Cancelled", data.cancelled, "legend-cancelled"],
  ].map(([label, count, color]) => `<div class="legend-row"><span class="legend-swatch ${color}"></span>${label}<strong>${count}</strong></div>`).join("");

  const recent = [...state.appointments].sort((a, b) => new Date(b.date) - new Date(a.date)).slice(0, 5);
  $("#recent-appointments").innerHTML = recent.length ? recent.map((appointment) => `
    <tr>
      <td>${personCell(appointment.patientName, appointment.department)}</td>
      <td>${escapeHtml(appointment.doctor)}</td>
      <td>${escapeHtml(formatDateTime(appointment.date))}</td>
      <td>${statusPill(appointment.status)}</td>
    </tr>`).join("") : '<tr><td colspan="4" class="table-empty">No appointments yet. Create one to see it here.</td></tr>';
  renderDepartmentList($("#department-list"), data.departments.slice(0, 5));
}

function renderAnalytics() {
  const data = state.analytics;
  $("#analytics-total").textContent = data.totalAppointments;
  $("#analytics-completed").textContent = data.completed;
  $("#analytics-scheduled").textContent = data.scheduled;
  $("#analytics-cancelled").textContent = data.cancelled;
  const periodTotal = data.monthly.reduce((total, row) => total + row.count, 0);
  $("#analytics-chart-total").textContent = periodTotal;
  renderMonthlyChart($("#analytics-monthly-chart"), data.monthly);
  renderDepartmentList($("#analytics-department-list"), data.departments);
}

function renderPatients() {
  const patients = state.patients;
  $("#patient-count").textContent = `${patients.length} patient${patients.length === 1 ? "" : "s"}${state.patientSearch ? " found" : " in your database"}`;
  $("#patients-table").innerHTML = patients.map((patient) => `
    <tr>
      <td>${personCell(patient.name, `ID · ${patient.id.slice(-6).toUpperCase()}`)}</td>
      <td>${patient.age}</td>
      <td>${escapeHtml(patient.gender)}</td>
      <td>${escapeHtml(patient.phone)}</td>
      <td>${escapeHtml(formatDate(patient.createdAt, { month: "short", day: "numeric", year: "numeric" }))}</td>
      <td><div class="row-actions"><button class="row-action" data-action="edit-patient" data-id="${patient.id}">Edit</button><button class="row-action danger" data-action="delete-patient" data-id="${patient.id}">Delete</button></div></td>
    </tr>`).join("");
  $("#patients-empty").classList.toggle("hidden", patients.length > 0);
}

function renderAppointments() {
  const appointments = state.appointments;
  $("#appointment-count").textContent = `${appointments.length} appointment${appointments.length === 1 ? "" : "s"}${state.appointmentFilter ? ` · ${state.appointmentFilter.toLowerCase()}` : ""}`;
  $("#appointments-table").innerHTML = appointments.map((appointment) => `
    <tr>
      <td>${personCell(appointment.patientName, `ID · ${appointment.patientId.slice(-6).toUpperCase()}`)}</td>
      <td><strong>${escapeHtml(appointment.doctor)}</strong><small class="table-secondary">${escapeHtml(appointment.specialization || appointment.department)} · ${escapeHtml(appointment.department)}</small></td>
      <td>${escapeHtml(formatDateTime(appointment.date))}</td>
      <td>${escapeHtml(appointment.reason || "—")}</td>
      <td>${statusPill(appointment.status)}</td>
      <td><div class="row-actions">${
        state.role === "admin"
          ? `<button class="row-action" data-action="edit-appointment" data-id="${appointment.id}">Edit</button><button class="row-action danger" data-action="delete-appointment" data-id="${appointment.id}">Delete</button>`
          : appointment.status === "Scheduled"
            ? `<button class="row-action" data-action="update-status" data-status="${state.role === "doctor" ? "Completed" : "Cancelled"}" data-id="${appointment.id}">${state.role === "doctor" ? "Mark done" : "Cancel"}</button>${state.role === "doctor" ? `<button class="row-action danger" data-action="update-status" data-status="Cancelled" data-id="${appointment.id}">Cancel</button>` : ""}`
            : ""
      }</div></td>
    </tr>`).join("");
  $("#appointments-empty").classList.toggle("hidden", appointments.length > 0);
}

function renderPatientOptions(selectedId = "") {
  const select = $("#appointment-patient");
  const selected = selectedId || select.value;
  select.innerHTML = '<option value="">Select a patient…</option>' + state.patients.map((patient) =>
    `<option value="${patient.id}" ${patient.id === selected ? "selected" : ""}>${escapeHtml(patient.name)}</option>`
  ).join("");
}

function renderDoctorOptions(selectedId = "") {
  const select = $("#appointment-doctor");
  if (!select) return;
  const selected = selectedId || select.value;
  select.innerHTML = '<option value="">Select a doctor…</option>' + state.doctors.map((doctor) =>
    `<option value="${doctor.id}" ${doctor.id === selected ? "selected" : ""}>${escapeHtml(doctor.name)} · ${escapeHtml(doctor.specialization || doctor.department)} · ${escapeHtml(doctor.department)}</option>`
  ).join("");
}

function renderDoctors() {
  $("#doctor-count").textContent = `${state.doctors.length} doctor account${state.doctors.length === 1 ? "" : "s"}`;
  $("#doctors-table").innerHTML = state.doctors.map((doctor) => `
    <tr><td><strong>${escapeHtml(doctor.name)}</strong></td><td>${escapeHtml(doctor.email)}</td><td>${escapeHtml(doctor.specialization || doctor.department)}</td><td>${escapeHtml(doctor.department)}</td></tr>
  `).join("");
  $("#doctors-empty").classList.toggle("hidden", state.doctors.length > 0);
}

function openRecordModal(type, record = null) {
  state.editRecord = record ? { type, record } : null;
  form.reset();
  $("#form-error").classList.add("hidden");
  const patientFields = $("#patient-fields");
  const appointmentFields = $("#appointment-fields");
  patientFields.classList.toggle("hidden", type !== "patient");
  appointmentFields.classList.toggle("hidden", type !== "appointment");
  patientFields.querySelectorAll("input, select").forEach((field) => {
    field.disabled = type !== "patient";
  });
  appointmentFields.querySelectorAll("input, select").forEach((field) => {
    field.disabled = type !== "appointment";
  });
  const editing = Boolean(record);
  $("#modal-eyebrow").textContent = editing ? "EDIT RECORD" : "NEW RECORD";
  $("#modal-title").textContent = `${editing ? "Edit" : "Add"} ${type}`;
  $("#save-button").textContent = editing ? "Save changes" : `Save ${type}`;

  if (type === "patient" && record) {
    for (const field of ["name", "age", "gender", "phone"]) form.elements[field].value = record[field];
  } else if (type === "appointment") {
    if (state.role === "admin") renderPatientOptions(record?.patientId || "");
    renderDoctorOptions(record?.doctorId || "");
    if (record) {
      if (form.elements.patientId) form.elements.patientId.value = record.patientId;
      form.elements.date.value = new Date(record.date).toLocaleString("sv-SE", { timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone }).replace(" ", "T").slice(0, 16);
      form.elements.doctorId.value = record.doctorId;
      form.elements.department.value = record.department;
      form.elements.status.value = record.status;
      form.elements.reason.value = record.reason || "";
    } else {
      const local = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16);
      form.elements.date.value = local;
    }
    if (form.elements.patientId) form.elements.patientId.disabled = state.role !== "admin" || state.patients.length === 0;
    form.elements.status.disabled = state.role !== "admin";
  }
  modal.showModal();
}

function closeModal() {
  if (modal.open) modal.close();
}

async function submitRecord(event) {
  event.preventDefault();
  const isPatient = !$("#patient-fields").classList.contains("hidden");
  const type = isPatient ? "patient" : "appointment";
  const data = Object.fromEntries(new FormData(form).entries());
  if (type === "patient") data.age = Number(data.age);
  if (type === "appointment") {
    data.date = new Date(data.date).toISOString();
    const doctor = state.doctors.find((item) => item.id === data.doctorId);
    if (doctor) data.department = doctor.department;
    if (state.role !== "admin") delete data.patientId;
    else data.status = data.status || "Scheduled";
  }

  const current = state.editRecord;
  const path = type === "patient" ? "/api/patients" : "/api/appointments";
  const url = current ? `${path}/${current.record.id}` : path;
  const method = current ? "PUT" : "POST";
  const saveButton = $("#save-button");
  saveButton.disabled = true;
  saveButton.textContent = "Saving…";
  try {
    await api(url, { method, body: JSON.stringify(data) });
    closeModal();
    showToast(`${type[0].toUpperCase()}${type.slice(1)} ${current ? "updated" : "added"}.`);
    if (type === "patient") {
      await loadPatients();
      if (state.page === "dashboard") await loadDashboard();
    } else {
      await Promise.all([loadAppointments(), loadAnalytics()]);
      if (state.page === "dashboard") await loadDashboard();
    }
  } catch (error) {
    const errorBox = $("#form-error");
    errorBox.textContent = error.message;
    errorBox.classList.remove("hidden");
  } finally {
    saveButton.disabled = false;
    saveButton.textContent = current ? "Save changes" : `Save ${type}`;
  }
}

async function deleteRecord(type, id) {
  const message = type === "patient"
    ? "Delete this patient? Patients with appointments cannot be deleted."
    : "Delete this appointment?";
  if (!window.confirm(message)) return;
  try {
    await api(`/api/${type === "patient" ? "patients" : "appointments"}/${id}`, { method: "DELETE" });
    showToast(`${type[0].toUpperCase()}${type.slice(1)} deleted.`);
    if (type === "patient") await loadPatients();
    else await loadAppointments();
    await Promise.all([loadAnalytics(), state.page === "dashboard" ? loadDashboard() : Promise.resolve()]);
  } catch (error) {
    showToast(error.message);
  }
}

document.addEventListener("click", async (event) => {
  const pageButton = event.target.closest("[data-page]");
  if (pageButton) {
    showPage(pageButton.dataset.page);
    return;
  }
  const actionButton = event.target.closest("[data-action]");
  if (!actionButton) return;
  const { action, id } = actionButton.dataset;
  if (action === "logout") {
    try {
      await api("/api/auth/logout", { method: "POST" });
      window.location.replace("/");
    } catch (error) {
      showToast(error.message);
    }
    return;
  }
  if (action === "new-patient") openRecordModal("patient");
  if (action === "new-appointment") {
    try {
      await Promise.all([
        loadDoctors(),
        ...(state.role === "admin" ? [loadPatients()] : []),
      ]);
      if (!state.doctors.length) {
        showToast("No doctors are available yet. Contact the hospital administrator.");
        return;
      }
      openRecordModal("appointment");
    } catch (error) {
      showToast(error.message);
    }
  }
  if (action === "edit-patient") {
    const record = state.patients.find((patient) => patient.id === id);
    if (record) openRecordModal("patient", record);
  }
  if (action === "edit-appointment") {
    const record = state.appointments.find((appointment) => appointment.id === id);
    if (record) {
      await Promise.all([loadPatients(), loadDoctors()]);
      openRecordModal("appointment", record);
    }
  }
  if (action === "update-status") {
    try {
      await api(`/api/appointments/${id}`, {
        method: "PUT",
        body: JSON.stringify({ status: actionButton.dataset.status }),
      });
      showToast(actionButton.dataset.status === "Completed" ? "Appointment marked completed." : "Appointment cancelled.");
      await Promise.all([loadAppointments(), loadAnalytics()]);
      if (state.page === "dashboard") await loadDashboard();
    } catch (error) {
      showToast(error.message);
    }
  }
  if (action === "delete-patient") deleteRecord("patient", id);
  if (action === "delete-appointment") deleteRecord("appointment", id);
  if (action === "close-modal") closeModal();
});

form.addEventListener("submit", submitRecord);
modal.addEventListener("click", (event) => {
  if (event.target === modal) closeModal();
});
$("#patient-search").addEventListener("input", (event) => {
  state.patientSearch = event.target.value.trim();
  clearTimeout(state.searchTimer);
  state.searchTimer = setTimeout(() => loadPatients().catch((error) => showToast(error.message)), 220);
});
$("#appointment-filter").addEventListener("change", (event) => {
  state.appointmentFilter = event.target.value;
  loadAppointments().catch((error) => showToast(error.message));
});
$("#appointment-doctor").addEventListener("change", (event) => {
  const doctor = state.doctors.find((item) => item.id === event.target.value);
  $("#appointment-department").value = doctor ? doctor.department : "";
});
$("#doctor-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const doctorForm = event.currentTarget;
  const errorBox = $("#doctor-error");
  errorBox.classList.add("hidden");
  const button = doctorForm.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    await api("/api/doctors", {
      method: "POST",
      body: JSON.stringify(Object.fromEntries(new FormData(doctorForm).entries())),
    });
    doctorForm.reset();
    showToast("Doctor account created.");
    await loadDoctors();
  } catch (error) {
    errorBox.textContent = error.message;
    errorBox.classList.remove("hidden");
  } finally {
    button.disabled = false;
  }
});
document.addEventListener("keydown", (event) => {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    showPage("patients");
    $("#patient-search").focus();
  }
});

$("#today-label").textContent = formatDate(new Date(), { weekday: "short", month: "short", day: "numeric" });
$("#analytics-date").textContent = formatDate(new Date(), { month: "long", day: "numeric", year: "numeric" });
$$(".admin-only").forEach((element) => {
  if (state.role !== "admin") element.classList.add("hidden");
});
if (state.role !== "admin") {
  document.querySelector('[data-page="patients"]')?.classList.add("hidden");
  document.querySelector('[data-page="analytics"]')?.classList.toggle("hidden", state.role !== "doctor");
}
if (state.role === "doctor") {
  $$('[data-action="new-appointment"]').forEach((button) => button.classList.add("hidden"));
  $("#dashboard-subtitle").textContent = "Your assigned appointments and daily activity.";
}
if (state.role === "patient") {
  $("#dashboard-subtitle").textContent = "Book appointments and keep track of your visits.";
}
$("#appointment-patient").disabled = state.role !== "admin";
$("#appointment-status").disabled = state.role !== "admin";
loadDashboard().catch((error) => {
  $("#db-status").textContent = "Connection unavailable";
  $(".status-pulse").style.background = "#ef7777";
  showToast(error.message);
  $("#recent-appointments").innerHTML = `<tr><td colspan="4" class="table-empty">${escapeHtml(error.message)}</td></tr>`;
});
