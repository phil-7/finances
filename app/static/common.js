// Call the JSON API. Returns the parsed body, or throws an Error with the server's message.
async function api(path, { method = "GET", body } = {}) {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  if (response.status === 204) return null;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    throw new Error(typeof detail === "string" ? detail : "Something went wrong.");
  }
  return data;
}

// Create an element. Text is set with textContent, so saved data can never run as HTML.
function el(tag, { text, className, onClick } = {}, children = []) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  if (onClick) node.addEventListener("click", onClick);
  if (tag === "button") node.type = "button";
  node.append(...children);
  return node;
}

function showMessage(text, type = "success") {
  const message = document.getElementById("message");
  message.textContent = text;
  message.className = `message ${type}`;
}

// Run an action and show any error to the user.
async function attempt(action) {
  try {
    await action();
  } catch (err) {
    showMessage(err.message, "error");
  }
}

const moneyFormat = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

function money(amount) {
  return moneyFormat.format(amount);
}

// Read a typed amount. Accepts "$1,234.50" and "5%".
function readNumber(input) {
  const text = input.value.replace(/[$,%\s]/g, "");
  if (!text || !Number.isFinite(Number(text))) {
    input.focus();
    throw new Error("Please enter a valid number.");
  }
  return Number(text);
}

function formatMonth(month, options = { month: "short", year: "numeric" }) {
  const [year, number] = month.split("-").map(Number);
  return new Date(year, number - 1, 1).toLocaleDateString("en-US", options);
}
