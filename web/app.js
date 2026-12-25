
const API = window.TWIGGY_API_BASE || "https://twiggy-genie-nld7.onrender.com";
let token = localStorage.getItem("twiggy_token") || "";
let lastConfirmation = "";
let highValuePending = false;
let busy = false;

const $ = id => document.getElementById(id);

// API REQUEST
async function request(path, opts = {}) {
  const headers = {
    "Content-Type": "application/json",
    "Authorization": "Bearer " + token,
    ...(opts.headers || {})
  };

  const r = await fetch(API + path, { ...opts, headers });
  let data = {};

  try {
    data = await r.json();
  } catch {}

  if (!r.ok) {
    throw Error(data.detail || "Request failed");
  }

  return data;
}

// CHAT MESSAGE
function msg(text, who = "bot") {
  const el = document.createElement("div");
  el.className = "bubble " + who;
  el.textContent = text;

  $("messages").append(el);
  $("messages").scrollTop = $("messages").scrollHeight;
}

// TYPING INDICATOR
function showTyping() {
  const el = document.createElement("div");
  el.id = "typing";
  el.className = "bubble bot";
  el.textContent = "✦ Genie is thinking...";

  $("messages").append(el);
  $("messages").scrollTop = $("messages").scrollHeight;
}

function removeTyping() {
  const el = $("typing");
  if (el) el.remove();
}

// TOOL ACTIVITY
function trace(calls) {
  if (!calls?.length) return;

  const el = document.createElement("div");
  el.className = "trace";
  el.textContent = "✦ Tool activity · " + calls.join(" → ");

  $("messages").append(el);
  $("messages").scrollTop = $("messages").scrollHeight;
}

// SAFE HTML
function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, c => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;"
  }[c]));
}

// INITIALIZATION
async function init() {
  if (!token) {
    const r = await fetch(API + "/api/eval/token", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        diet: "veg",
        allergens: [],
        city: "Hyderabad",
        budget: 500
      })
    });

    const d = await r.json();

    if (!r.ok || !d.token) {
      throw Error(d.detail || "Could not create a test profile");
    }

    token = d.token;
    localStorage.setItem("twiggy_token", token);
  }

  const profile = await request("/api/me");
  showProfile(profile);
  await refresh();
}

// CART REFRESH
async function refresh() {
  try {
    const c = await request("/api/cart");

    $("count").textContent = c.items.length + " items";
    $("total").textContent = "₹" + c.total;

    $("cartitems").innerHTML = c.items.length
      ? c.items.map(x => `
          <div class="cartrow">
            <span>${escapeHtml(x.name)} × ${x.quantity}</span>
            <b>₹${x.subtotal}</b>
          </div>
        `).join("")
      : "Your cart is empty.";

  } catch (e) {
    console.error("Cart refresh:", e);
  }
}

// PROFILE
function showProfile(profile) {
  $("profile").textContent =
    `${profile.city} · ${profile.diet} · Allergens: ${profile.allergens.join(", ") || "none"}`;

  $("diet").value = profile.diet;
  $("city").value = profile.city;
  $("allergens").value = profile.allergens.join(", ");
  $("budget").value = profile.budget;
  $("address").value = profile.address || "";
}

async function saveProfile() {
  const allergens = $("allergens").value
    .split(",")
    .map(x => x.trim())
    .filter(Boolean);

  await request("/api/profile", {
    method: "PATCH",
    body: JSON.stringify({
      diet: $("diet").value,
      city: $("city").value,
      allergens,
      budget: Number($("budget").value),
      address: $("address").value
    })
  });

  showProfile(await request("/api/me"));
  msg("Your food preferences are saved!");
  await refresh();
}

// SIGNUP
async function signup() {
  const body = {
    email: $("email").value,
    password: $("password").value,
    diet: $("diet").value,
    city: $("city").value,
    allergens: $("allergens").value.split(",").map(x => x.trim()).filter(Boolean),
    budget: Number($("budget").value),
    address: $("address").value
  };

  const r = await fetch(API + "/api/auth/signup", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body)
  });

  const data = await r.json();

  if (!r.ok) throw Error(data.detail || "Sign up failed");

  token = data.token;
  localStorage.setItem("twiggy_token", token);

  showProfile(await request("/api/me"));
  msg("Account created successfully. Welcome to Twiggy Genie!");
  await refresh();
}

// LOGIN
async function login() {
  const r = await fetch(API + "/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      email: $("email").value,
      password: $("password").value
    })
  });

  const data = await r.json();

  if (!r.ok) throw Error(data.detail || "Login failed");

  token = data.token;
  localStorage.setItem("twiggy_token", token);

  lastConfirmation = "";
  highValuePending = false;

  showProfile(await request("/api/me"));
  msg("Welcome back! You're successfully signed in.");
  await refresh();
}

// AI CHAT HANDLER
async function handle(text) {
  const q = text.trim().toLowerCase();

  try {
    // HIGH VALUE CONFIRMATION
    if (
      highValuePending &&
      /^(yes|confirm|continue|okay|ok)$/i.test(q)
    ) {
      const p = await request("/api/orders/preview", {
        method: "POST",
        body: JSON.stringify({ high_value_ack: true })
      });

      highValuePending = false;

      if (p.requires_extra_confirmation) {
        msg(p.message);
        return;
      }

      lastConfirmation = p.confirmation_id;

      msg(
        `Extra confirmation accepted. Final preview: ₹${p.cart.total}. Reply YES to place your order.`
      );

      $("checkout").textContent =
        `Final preview: ₹${p.cart.total} · waiting for your final YES.`;

      return;
    }

    // FINAL ORDER CONFIRMATION
    if (
      lastConfirmation &&
      /^(yes|confirm|place order|go ahead|do it)$/i.test(q)
    ) {
      const o = await request("/api/orders", {
        method: "POST",
        body: JSON.stringify({
          confirmation_id: lastConfirmation
        })
      });

      lastConfirmation = "";

      $("checkout").textContent =
        "Order placed · " + o.order_id + " · " + o.status;

      msg("🎉 Your order is placed! Order ID: " + o.order_id);

      await refresh();
      return;
    }

    if (/^(yes|confirm|place order|go ahead|do it)$/i.test(q)) {
      msg("Please click Preview your order first before confirming.");
      return;
    }

    // CONNECT TO EXISTING AI AGENT
    showTyping();

    try {
      const result = await request("/api/agent/chat", {
        method: "POST",
        body: JSON.stringify({ message: text })
      });

      removeTyping();

      trace(result.tool_calls);
      msg(result.reply);

      await refresh();

    } catch (e) {
      removeTyping();
      throw e;
    }

  } catch (e) {
    removeTyping();
    msg("Sorry! " + e.message);
  }
}

// SEND MESSAGE
async function sendMessage() {
  if (busy) return;

  const t = $("prompt").value.trim();

  if (!t) return;

  busy = true;
  $("send").disabled = true;

  $("prompt").value = "";
  msg(t, "user");

  try {
    await handle(t);
  } finally {
    busy = false;
    $("send").disabled = false;
    $("prompt").focus();
  }
}

$("send").onclick = sendMessage;

$("prompt").addEventListener("keydown", e => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
});

// SUGGESTION BUTTONS
document.querySelectorAll(".suggestion").forEach(button => {
  button.addEventListener("click", () => {
    $("prompt").value = button.dataset.prompt;
    sendMessage();
  });
});

// ORDER PREVIEW
$("preview").onclick = async () => {
  try {
    $("preview").disabled = true;

    const p = await request("/api/orders/preview", {
      method: "POST",
      body: JSON.stringify({ high_value_ack: false })
    });

    if (p.requires_extra_confirmation) {
      highValuePending = true;
      lastConfirmation = "";

      $("checkout").textContent = p.message;
      msg(p.message + " Reply YES if you want to continue.");

      return;
    }

    lastConfirmation = p.confirmation_id;

    $("checkout").textContent =
      `Preview total: ₹${p.cart.total}. Waiting for your YES.`;

    msg(
      `Your order preview is ready! Total: ₹${p.cart.total}. Please check the items and reply YES to place your order.`
    );

  } catch (e) {
    $("checkout").textContent = e.message;
  } finally {
    $("preview").disabled = false;
  }
};

// PROFILE AND ACCOUNT BUTTONS
$("saveprofile").onclick = () =>
  saveProfile().catch(e => msg(e.message));

$("signup").onclick = () =>
  signup().catch(e => msg(e.message));

$("login").onclick = () =>
  login().catch(e => msg(e.message));

// START APPLICATION
init().catch(e => {
  msg("Could not connect to Twiggy API. Start the server and refresh: " + e.message);
});
