// Cogni AI — sign-in page

const $ = (id) => document.getElementById(id);
const esc = (text) =>
  String(text ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

const picked = new Set();

function showError(message) {
  const box = $("auth-error");
  box.textContent = message;
  box.classList.toggle("hidden", !message);
}

function setMode(mode) {
  $("tab-login").classList.toggle("on", mode === "login");
  $("tab-signup").classList.toggle("on", mode === "signup");
  $("login-form").classList.toggle("hidden", mode !== "login");
  $("signup-form").classList.toggle("hidden", mode !== "signup");
  showError("");
}

$("tab-login").onclick = () => setMode("login");
$("tab-signup").onclick = () => setMode("signup");

async function post(url, body) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof data.detail === "string" ? data.detail : `Server error ${response.status}`;
    throw new Error(detail);
  }
  return data;
}

$("login-form").onsubmit = async (event) => {
  event.preventDefault();
  showError("");
  try {
    await post("/api/auth/login", {
      email: $("login-email").value.trim(),
      password: $("login-password").value,
    });
    location.replace("/");
  } catch (error) {
    showError(error.message);
  }
};

$("signup-form").onsubmit = async (event) => {
  event.preventDefault();
  showError("");
  try {
    await post("/api/auth/signup", {
      name: $("signup-name").value.trim(),
      email: $("signup-email").value.trim(),
      password: $("signup-password").value,
      interests: [...picked],
    });
    location.replace("/");
  } catch (error) {
    showError(error.message);
  }
};

$("interest-chips").onclick = (event) => {
  const chip = event.target.closest(".chip");
  if (!chip) return;
  const slug = chip.dataset.slug;
  if (picked.has(slug)) { picked.delete(slug); chip.classList.remove("on"); }
  else { picked.add(slug); chip.classList.add("on"); }
};

fetch("/api/meta")
  .then((response) => response.json())
  .then((meta) => {
    $("interest-chips").innerHTML = meta.categories
      .map((category) => `<span class="chip" data-slug="${esc(category.slug)}">${esc(category.name)}</span>`)
      .join("");
  })
  .catch(() => {});
