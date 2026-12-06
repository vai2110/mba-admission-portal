(() => {
  const loginPanel = document.getElementById("login-panel");
  const workspace = document.getElementById("workspace");
  const form = document.getElementById("login-form");
  const password = document.getElementById("admin-password");
  const error = document.getElementById("login-error");
  const loginButton = document.getElementById("login-button");
  const logoutButton = document.getElementById("logout-button");
  const endpoint = "/api/seo-agent/session";

  async function request(action, value) {
    const response = await fetch(endpoint, {
      method: action === "status" ? "GET" : "POST",
      credentials: "same-origin",
      headers: action === "status" ? {} : { "Content-Type": "application/json" },
      body: action === "status" ? undefined : JSON.stringify(
        action === "login" ? { action, password: value } : { action }
      )
    });
    let data = {};
    try { data = await response.json(); } catch (_) {}
    if (!response.ok) throw new Error(data.error || "Request failed. Please try again.");
    return data;
  }

  function show(authenticated) {
    loginPanel.hidden = authenticated;
    workspace.hidden = !authenticated;
    if (!authenticated) password.focus();
  }

  async function initialise() {
    try {
      const state = await request("status");
      show(state.authenticated === true);
    } catch (_) {
      show(false);
      error.textContent = "Admin access is temporarily unavailable. Please try again later.";
    }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    error.textContent = "";
    loginButton.disabled = true;
    loginButton.textContent = "Verifying…";
    try {
      const result = await request("login", password.value);
      if (!result.authenticated) throw new Error("Sign-in could not be verified.");
      password.value = "";
      show(true);
    } catch (err) {
      error.textContent = err.message;
      password.select();
    } finally {
      loginButton.disabled = false;
      loginButton.textContent = "Sign in securely";
    }
  });

  logoutButton.addEventListener("click", async () => {
    logoutButton.disabled = true;
    try {
      await request("logout");
      show(false);
    } catch (_) {
      window.location.reload();
    } finally {
      logoutButton.disabled = false;
    }
  });

  initialise();
})();
