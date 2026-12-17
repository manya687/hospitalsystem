const authTabs = Array.from(document.querySelectorAll(".auth-tab"));
const roleOptions = Array.from(document.querySelectorAll(".role-option"));
const authForms = Array.from(document.querySelectorAll("[data-auth-form]"));
const errorMessage = document.querySelector("#form-error");
let selectedRole = "patient";
const demoAdminEmailOnly = document.body.dataset.demoAdminEmailOnly === "true";

function selectMode(mode) {
  if (mode === "signup" && selectedRole === "admin") return;
  authTabs.forEach((tab) => {
    const active = tab.dataset.mode === mode;
    tab.classList.toggle("active", active);
    tab.setAttribute("aria-selected", String(active));
  });
  const activeForm = mode === "login"
    ? "login"
    : selectedRole === "doctor" ? "doctor-signup" : "signup";
  authForms.forEach((form) => form.classList.toggle("hidden", form.dataset.authForm !== activeForm));
  errorMessage.classList.add("hidden");
}

function selectRole(role) {
  selectedRole = role;
  roleOptions.forEach((button) => {
    const active = button.dataset.role === role;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  if (document.querySelector("#selected-role-label")) {
    document.querySelector("#selected-role-label").textContent = `${role[0].toUpperCase()}${role.slice(1)} login`;
  }
  document.querySelector("#auth-tabs").classList.toggle("hidden", role === "admin");
  const emailInput = document.querySelector("#login-email");
  const passwordLabel = document.querySelector("#login-password-label");
  const passwordInput = document.querySelector("#login-password");
  if (role === "admin") {
    emailInput.value = "admin@gmail.com";
    emailInput.readOnly = true;
    passwordLabel.classList.toggle("hidden", demoAdminEmailOnly);
    passwordInput.required = !demoAdminEmailOnly;
    passwordInput.disabled = demoAdminEmailOnly;
    if (demoAdminEmailOnly) {
      document.querySelector("#selected-role-label").textContent = "Admin demo login · this computer only";
    }
  } else {
    if (emailInput.value === "admin@gmail.com") emailInput.value = "";
    emailInput.readOnly = false;
    passwordLabel.classList.remove("hidden");
    passwordInput.required = true;
    passwordInput.disabled = false;
  }
  if (role === "admin") selectMode("login");
  else if (document.querySelector("#signup-tab").getAttribute("aria-selected") === "true") {
    selectMode("signup");
  }
  errorMessage.classList.add("hidden");
}

authTabs.forEach((tab) => tab.addEventListener("click", () => selectMode(tab.dataset.mode)));
roleOptions.forEach((button) => button.addEventListener("click", () => selectRole(button.dataset.role)));

authForms.forEach((form) => {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    errorMessage.classList.add("hidden");
    const formType = form.dataset.authForm;
    const mode = formType === "login" ? "login" : "signup";
    const endpoint = formType === "doctor-signup" ? "/api/doctors/signup" : `/api/auth/${mode}`;
    const data = Object.fromEntries(new FormData(form).entries());
    if (mode === "login") data.role = selectedRole;
    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    button.textContent = mode === "signup" ? "Creating account…" : "Signing in…";

    try {
      const response = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || `Request failed (${response.status}).`);
      window.location.replace("/");
    } catch (error) {
      errorMessage.textContent = error.message || "Unable to connect. Check that the app and MongoDB are running.";
      errorMessage.classList.remove("hidden");
    } finally {
      button.disabled = false;
      button.textContent = formType === "doctor-signup" ? "Create doctor account" : mode === "signup" ? "Create account" : "Log in";
    }
  });
});
