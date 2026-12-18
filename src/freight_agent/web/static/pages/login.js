"use strict";

const loginForm = document.getElementById("login-form");
const password = document.getElementById("login-password");
const passwordToggle = document.getElementById("password-toggle");
const loginError = document.getElementById("login-error");

passwordToggle.addEventListener("change", () => {
  password.type = passwordToggle.checked ? "text" : "password";
});

const credentialFields = [document.getElementById("login-username"), password];
const showCredentialError = invalid => {
  for (const field of credentialFields) {
    field.classList.toggle("input-error", invalid);
    field.setAttribute("aria-invalid", String(invalid));
  }
};
const spinner = document.getElementById("login-spinner");

loginForm.addEventListener("submit", async event => {
  event.preventDefault();
  const button = loginForm.querySelector('button[type="submit"]');
  if (button.disabled) return;
  button.disabled = true;
  spinner.hidden = false;
  loginError.hidden = true;
  showCredentialError(false);
  const fields = new FormData(loginForm);
  try {
    const response = await fetch("/api/login", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({username: fields.get("username"), password: fields.get("password")}),
    });
    if (!response.ok) {
      showCredentialError(response.status === 401);
      const result = await response.json().catch(() => ({}));
      throw new Error(result.error || "Sign-in failed. Please try again.");
    }
    const section = location.hash.startsWith("#/") ? location.hash : "";
    location.replace("/app" + section);
  } catch (error) {
    loginError.textContent = error instanceof TypeError ? "Could not reach the workspace. Please try again." : error.message;
    loginError.hidden = false;
  } finally {
    spinner.hidden = true;
    button.disabled = false;
  }
});
