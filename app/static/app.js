/* EasyDrive Web Application — Auth, Discovery, Bookings, Host Dashboard & Admin Control */

const DEMO_PASSWORDS = {
  "admin@easydrive.ch": "admin123",
  "lukas.meier@example.ch": "owner123",
  "elena.rossi@example.ch": "owner123",
  "anna.keller@example.ch": "renter123",
  "marc.weber@example.ch": "renter123",
};

const state = {
  user: null,
  activeView: "explore",
  activeAdminTab: "users",
  renterStatusFilter: "",
  vehicles: [],
  searchDates: {
    start_date: "",
    end_date: "",
  },
  selectedVehicle: null,
  selectedVehicleRanges: [],
};

// ---------------------------------------------------------------------------
// Helpers & Formatting
// ---------------------------------------------------------------------------

function escapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatCHF(amount) {
  const num = Number(amount || 0);
  return `CHF ${num.toFixed(2)}`;
}

function getInitials(name) {
  if (!name) return "?";
  const parts = name.trim().split(/\s+/);
  return parts
    .slice(0, 2)
    .map((p) => p[0].toUpperCase())
    .join("");
}

function calcDaysBetween(startStr, endStr) {
  if (!startStr || !endStr) return 0;
  const start = new Date(`${startStr}T00:00:00Z`);
  const end = new Date(`${endStr}T00:00:00Z`);
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) return 0;
  return Math.round((end - start) / (1000 * 60 * 60 * 24));
}

function rangesOverlap(aStart, aEnd, bStart, bEnd) {
  return aStart < bEnd && bStart < aEnd;
}

function showToast(message, type = "info") {
  const container = document.getElementById("toast-container");
  const toast = document.createElement("div");
  toast.className = `toast toast-${type}`;
  toast.textContent = message;
  container.appendChild(toast);
  setTimeout(() => {
    toast.remove();
  }, 4200);
}

function extractErrorMessage(data, fallback = "Something went wrong.") {
  if (!data) return fallback;
  if (typeof data.detail === "string") return data.detail;
  if (data.detail && typeof data.detail === "object") {
    if (data.detail.message) return data.detail.message;
    if (Array.isArray(data.detail) && data.detail.length > 0) {
      return data.detail.map((err) => err.msg || JSON.stringify(err)).join(" ");
    }
  }
  return fallback;
}

async function apiFetch(url, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.body && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(url, {
    credentials: "same-origin",
    ...options,
    headers,
  });

  let data = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    data = await response.json();
  }

  if (!response.ok) {
    const error = new Error(extractErrorMessage(data, `Request failed (${response.status})`));
    error.status = response.status;
    error.code = data?.detail?.error || null;
    error.payload = data;
    throw error;
  }

  return data;
}

function vehicleIllustration(category, fuelType) {
  const cat = (category || "compact").toLowerCase();
  const palettes = {
    compact: { bg: "linear-gradient(135deg, #dbeafe 0%, #bfdbfe 100%)", body: "#1d4ed8", accent: "#60a5fa" },
    electric: { bg: "linear-gradient(135deg, #dbeafe 0%, #93c5fd 100%)", body: "#0d47a1", accent: "#38bdf8" },
    sedan: { bg: "linear-gradient(135deg, #e0e7ff 0%, #c7d2fe 100%)", body: "#0f172a", accent: "#6366f1" },
    wagon: { bg: "linear-gradient(135deg, #dcfce7 0%, #bbf7d0 100%)", body: "#065f46", accent: "#34d399" },
    combi: { bg: "linear-gradient(135deg, #dcfce7 0%, #bbf7d0 100%)", body: "#065f46", accent: "#34d399" },
    suv: { bg: "linear-gradient(135deg, #fef3c7 0%, #fde68a 100%)", body: "#92400e", accent: "#f59e0b" },
    van: { bg: "linear-gradient(135deg, #f1f5f9 0%, #cbd5e1 100%)", body: "#334155", accent: "#0ea5e9" },
    convertible: { bg: "linear-gradient(135deg, #fce7f3 0%, #fbcfe8 100%)", body: "#9f1239", accent: "#fb7185" },
    sports: { bg: "linear-gradient(135deg, #fee2e2 0%, #fecaca 100%)", body: "#b91c1c", accent: "#f87171" },
    luxury: { bg: "linear-gradient(135deg, #fce7f3 0%, #fbcfe8 100%)", body: "#881337", accent: "#f43f5e" },
  };
  const palette = palettes[cat] || palettes.sedan;
  const isVan = cat === "van";
  const isSuv = cat === "suv" || cat === "wagon" || cat === "combi";

  const bodyPath = isVan
    ? "M36 96 L42 48 C44 38 52 34 64 34 L214 34 C228 34 240 46 246 66 L256 84 C260 92 256 102 246 102 L44 102 C38 102 35 99 36 96 Z"
    : isSuv
    ? "M34 94 L46 64 L78 38 C86 33 96 32 108 32 L182 32 C198 32 212 42 224 58 L254 68 C262 72 264 92 254 100 L42 100 C34 100 32 97 34 94 Z"
    : "M34 94 L50 68 L88 42 C98 36 110 34 126 34 L178 34 C194 34 210 46 226 64 L256 72 C264 76 264 94 254 100 L42 100 C34 100 32 97 34 94 Z";

  const winPath = isVan
    ? "M56 64 L62 42 L206 42 L228 64 Z"
    : "M84 62 L102 42 L176 42 L206 62 Z";

  return {
    bg: palette.bg,
    svg: `
      <svg viewBox="0 0 296 130" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
        <ellipse cx="148" cy="112" rx="112" ry="10" fill="rgba(15,23,42,0.16)"/>
        <path d="${bodyPath}" fill="${palette.body}"/>
        <path d="${winPath}" fill="#e2e8f0" opacity="0.9"/>
        <rect x="242" y="75" width="16" height="8" rx="3" fill="#fef08a"/>
        <rect x="38" y="75" width="12" height="8" rx="3" fill="#fb7185"/>
        <circle cx="86" cy="100" r="20" fill="#0f172a" stroke="#f8fafc" stroke-width="4"/>
        <circle cx="86" cy="100" r="8" fill="#94a3b8"/>
        <circle cx="212" cy="100" r="20" fill="#0f172a" stroke="#f8fafc" stroke-width="4"/>
        <circle cx="212" cy="100" r="8" fill="#94a3b8"/>
        ${
          fuelType === "electric"
            ? `<path d="M150 74 L142 86 H149 L146 96 L157 82 H150 L153 74 Z" fill="${palette.accent}"/>`
            : ""
        }
      </svg>
    `,
  };
}

// ---------------------------------------------------------------------------
// Auth & Session Management
// ---------------------------------------------------------------------------

async function loadCurrentUser() {
  try {
    state.user = await apiFetch("/api/v1/auth/me");
  } catch (_err) {
    state.user = null;
  }
  updateAuthUI();
}

function updateAuthUI() {
  const loggedOutEl = document.getElementById("auth-logged-out");
  const loggedInEl = document.getElementById("auth-logged-in");
  const adminNavBtn = document.getElementById("nav-admin");
  const demoSelect = document.getElementById("demo-account-select");

  if (state.user) {
    loggedOutEl.classList.add("hidden");
    loggedInEl.classList.remove("hidden");

    document.getElementById("user-avatar").textContent = getInitials(state.user.name);
    document.getElementById("user-name").textContent = state.user.name;

    const rolePill = document.getElementById("user-role-pill");
    rolePill.textContent = state.user.role.toUpperCase();
    rolePill.className = `role-pill role-${state.user.role}`;

    if (state.user.role === "admin") {
      adminNavBtn.classList.remove("hidden");
    } else {
      adminNavBtn.classList.add("hidden");
      if (state.activeView === "admin") {
        switchView("explore");
      }
    }

    if (DEMO_PASSWORDS[state.user.email]) {
      demoSelect.value = state.user.email;
    } else {
      demoSelect.value = "";
    }
    refreshRenterBadge();
  } else {
    loggedOutEl.classList.remove("hidden");
    loggedInEl.classList.add("hidden");
    adminNavBtn.classList.add("hidden");
    demoSelect.value = "guest";
    document.getElementById("nav-bookings-badge").classList.add("hidden");
    if (state.activeView === "admin") {
      switchView("explore");
    }
  }
}

async function refreshRenterBadge() {
  const badge = document.getElementById("nav-bookings-badge");
  if (!state.user) {
    badge.classList.add("hidden");
    return;
  }
  try {
    const bookings = await apiFetch(`/api/v1/bookings?renter_id=${state.user.user_id}`);
    const activeCount = bookings.filter((b) => b.status === "PENDING" || b.status === "CONFIRMED").length;
    if (activeCount > 0) {
      badge.textContent = String(activeCount);
      badge.classList.remove("hidden");
    } else {
      badge.classList.add("hidden");
    }
  } catch (_err) {
    badge.classList.add("hidden");
  }
}

async function loginWithCredentials(email, password) {
  const result = await apiFetch("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  state.user = result.user;
  updateAuthUI();
  showToast(`Signed in as ${state.user.name} (${state.user.role})`, "success");
  await refreshCurrentView();
}

async function logoutUser() {
  try {
    await apiFetch("/api/v1/auth/logout", { method: "POST" });
  } catch (_err) {
    // Ignore errors when clearing session
  }
  state.user = null;
  updateAuthUI();
  showToast("You have been logged out.", "info");
  await refreshCurrentView();
}

function openAuthDialog(defaultTab = "login") {
  const dialog = document.getElementById("auth-dialog");
  setAuthTab(defaultTab);
  hideAlert("auth-feedback");
  dialog.showModal();
}

function setAuthTab(tabName) {
  document.querySelectorAll(".auth-tab").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.authTab === tabName);
  });
  document.getElementById("login-form").classList.toggle("hidden", tabName !== "login");
  document.getElementById("register-form").classList.toggle("hidden", tabName !== "register");
  document.getElementById("auth-dialog-title").textContent =
    tabName === "login" ? "Log in to EasyDrive" : "Create Your EasyDrive Account";
  hideAlert("auth-feedback");
}

function showAlert(id, message, type = "error") {
  const el = document.getElementById(id);
  el.textContent = message;
  el.className = `alert alert-${type}`;
  el.classList.remove("hidden");
}

function hideAlert(id) {
  const el = document.getElementById(id);
  el.classList.add("hidden");
  el.textContent = "";
}

// ---------------------------------------------------------------------------
// View Navigation
// ---------------------------------------------------------------------------

async function switchView(viewName) {
  state.activeView = viewName;
  document.querySelectorAll(".view").forEach((sec) => {
    sec.classList.toggle("active", sec.id === `view-${viewName}`);
  });
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });
  await refreshCurrentView();
}

async function refreshCurrentView() {
  if (state.activeView === "explore") {
    await fetchAndRenderVehicles();
  } else if (state.activeView === "bookings") {
    await loadRenterBookingsView();
  } else if (state.activeView === "host") {
    await loadHostDashboardView();
  } else if (state.activeView === "admin") {
    await loadAdminDashboardView();
  }
}

// ---------------------------------------------------------------------------
// Explore & Vehicle Discovery
// ---------------------------------------------------------------------------

function buildVehicleQueryParams() {
  const params = new URLSearchParams();
  const location = document.getElementById("filter-location").value.trim();
  const category = document.getElementById("filter-category").value;
  const fuel = document.getElementById("filter-fuel").value;
  const transmission = document.getElementById("filter-transmission").value;
  const seats = document.getElementById("filter-seats").value;
  const maxRate = document.getElementById("filter-max-rate").value;
  const q = document.getElementById("filter-q").value.trim();
  const { start_date, end_date } = state.searchDates;

  if (location) params.set("location", location);
  if (category) params.set("category", category);
  if (fuel) params.set("fuel_type", fuel);
  if (transmission) params.set("transmission", transmission);
  if (seats) params.set("min_seats", seats);
  if (maxRate) params.set("max_daily_rate", maxRate);
  if (q) params.set("q", q);
  if (start_date && end_date) {
    params.set("start_date", start_date);
    params.set("end_date", end_date);
  }
  return params;
}

async function fetchAndRenderVehicles() {
  const grid = document.getElementById("vehicles-grid");
  const summary = document.getElementById("results-summary");
  const datesBadge = document.getElementById("active-dates-badge");

  const { start_date, end_date } = state.searchDates;
  const days = calcDaysBetween(start_date, end_date);

  if (start_date && end_date && days > 0) {
    datesBadge.textContent = `${start_date} → ${end_date} (${days} ${days === 1 ? "day" : "days"})`;
    datesBadge.classList.remove("hidden");
  } else {
    datesBadge.classList.add("hidden");
  }

  try {
    const params = buildVehicleQueryParams();
    const qs = params.toString();
    const vehicles = await apiFetch(`/api/v1/vehicles${qs ? `?${qs}` : ""}`);
    state.vehicles = vehicles;

    summary.textContent =
      vehicles.length === 1
        ? "1 available vehicle matches your criteria"
        : `${vehicles.length} available vehicles match your criteria`;

    if (vehicles.length === 0) {
      grid.innerHTML = `
        <div class="empty-state" style="grid-column: 1 / -1;">
          <h3>No vehicles match your filters</h3>
          <p>Try clearing some filters or selecting different travel dates.</p>
          <button type="button" class="btn btn-outline" id="btn-inline-reset">Clear All Filters</button>
        </div>
      `;
      const inlineBtn = document.getElementById("btn-inline-reset");
      if (inlineBtn) inlineBtn.addEventListener("click", resetExploreFilters);
      return;
    }

    grid.innerHTML = vehicles
      .map((v) => {
        const art = vehicleIllustration(v.category, v.fuel_type);
        const totalLine =
          days > 0
            ? `<span class="price-trip-total">${formatCHF(v.daily_rate_chf * days)} total (${days} ${days === 1 ? "day" : "days"})</span>`
            : "";
        const isOwnCar = state.user && state.user.user_id === v.owner_id;
        const ratingVal = Number(v.rating || 5.0).toFixed(1);
        const mediaHtml = v.image_url
          ? `<img src="${escapeHtml(v.image_url)}" alt="${escapeHtml(v.make)} ${escapeHtml(v.model)}" loading="lazy" onerror="this.remove(); this.parentElement.classList.remove('has-photo');" />`
          : art.svg;
        return `
          <article class="vehicle-card">
            <div class="vehicle-thumb ${v.image_url ? "has-photo" : ""}" style="background: ${art.bg};">
              <span class="thumb-badge">${v.rating >= 4.9 ? "Guest favorite" : escapeHtml(v.category)}</span>
              <span class="thumb-plate">${escapeHtml(v.license_plate)}</span>
              ${mediaHtml}
            </div>
            <div class="vehicle-card-body">
              <div class="vehicle-title-row">
                <h3>${escapeHtml(v.make)} ${escapeHtml(v.model)}</h3>
                <span class="vehicle-rating">★ ${ratingVal}</span>
              </div>
              <p class="vehicle-meta-line">
                ${escapeHtml(v.location)} · ${v.year} · Host: ${escapeHtml(v.owner_name || `User #${v.owner_id}`)}
                ${isOwnCar ? " <strong>(Your listing)</strong>" : ""}
              </p>
              <div class="spec-pills">
                <span class="spec-pill">${escapeHtml(v.category)}</span>
                <span class="spec-pill">${escapeHtml(v.fuel_type)}</span>
                <span class="spec-pill">${escapeHtml(v.transmission)}</span>
                <span class="spec-pill">${v.seats} seats</span>
              </div>
              <div class="vehicle-card-footer">
                <div class="price-block">
                  <span class="price-daily">${formatCHF(v.daily_rate_chf)} <span>/ day</span></span>
                  ${totalLine}
                </div>
                <button class="btn btn-primary btn-sm" data-open-booking="${v.vehicle_id}">
                  View &amp; Book
                </button>
              </div>
            </div>
          </article>
        `;
      })
      .join("");

    grid.querySelectorAll("[data-open-booking]").forEach((btn) => {
      btn.addEventListener("click", () => openBookingDialog(Number(btn.dataset.openBooking)));
    });
  } catch (err) {
    showToast(err.message, "error");
  }
}

function resetExploreFilters() {
  document.getElementById("hero-location").value = "";
  document.getElementById("hero-start-date").value = "";
  document.getElementById("hero-end-date").value = "";
  document.getElementById("hero-category").value = "";
  document.getElementById("filter-q").value = "";
  document.getElementById("filter-location").value = "";
  document.getElementById("filter-category").value = "";
  document.getElementById("filter-fuel").value = "";
  document.getElementById("filter-transmission").value = "";
  document.getElementById("filter-seats").value = "";
  document.getElementById("filter-max-rate").value = "";
  state.searchDates = { start_date: "", end_date: "" };
  fetchAndRenderVehicles();
}

// ---------------------------------------------------------------------------
// Vehicle Detail & Booking <dialog>
// ---------------------------------------------------------------------------

async function openBookingDialog(vehicleId) {
  const dialog = document.getElementById("booking-dialog");
  hideAlert("bd-feedback");
  hideAlert("bd-overlap-warning");

  try {
    const [vehicle, bookedRanges] = await Promise.all([
      apiFetch(`/api/v1/vehicles/${vehicleId}`),
      apiFetch(`/api/v1/vehicles/${vehicleId}/availability`),
    ]);

    state.selectedVehicle = vehicle;
    state.selectedVehicleRanges = bookedRanges;

    document.getElementById("bd-vehicle-id").value = vehicle.vehicle_id;
    document.getElementById("bd-title").textContent = `${vehicle.make} ${vehicle.model} (${vehicle.year})`;
    document.getElementById("bd-subtitle").textContent =
      `${vehicle.location} · Plate ${vehicle.license_plate} · Hosted by ${vehicle.owner_name || `User #${vehicle.owner_id}`}`;

    const art = vehicleIllustration(vehicle.category, vehicle.fuel_type);
    const banner = document.getElementById("bd-illustration");
    banner.style.background = art.bg;
    banner.innerHTML = vehicle.image_url
      ? `<img src="${escapeHtml(vehicle.image_url)}" alt="${escapeHtml(vehicle.make)} ${escapeHtml(vehicle.model)}" onerror="this.remove();" />`
      : art.svg;

    document.getElementById("bd-description").textContent =
      vehicle.description || "Well-maintained peer-to-peer vehicle ready for Swiss road trips.";

    document.getElementById("bd-specs").innerHTML = `
      <div class="spec-cell"><span>Daily Rate</span><strong>${formatCHF(vehicle.daily_rate_chf)}</strong></div>
      <div class="spec-cell"><span>Category</span><strong style="text-transform:capitalize;">${escapeHtml(vehicle.category)}</strong></div>
      <div class="spec-cell"><span>Transmission</span><strong style="text-transform:capitalize;">${escapeHtml(vehicle.transmission)}</strong></div>
      <div class="spec-cell"><span>Fuel Type</span><strong style="text-transform:capitalize;">${escapeHtml(vehicle.fuel_type)}</strong></div>
      <div class="spec-cell"><span>Seats</span><strong>${vehicle.seats} passengers</strong></div>
      <div class="spec-cell"><span>Location</span><strong>${escapeHtml(vehicle.location)}</strong></div>
    `;

    const rangesEl = document.getElementById("bd-booked-ranges");
    if (bookedRanges.length === 0) {
      rangesEl.innerHTML = `<span class="booked-range-open">No active reservations — all dates currently open.</span>`;
    } else {
      rangesEl.innerHTML = bookedRanges
        .map(
          (r) =>
            `<span class="booked-range-chip">${escapeHtml(r.start_date)} → ${escapeHtml(r.end_date)} (${escapeHtml(r.status)})</span>`
        )
        .join("");
    }

    // Pre-fill dates from search bar or sensible defaults
    const startInput = document.getElementById("bd-start-date");
    const endInput = document.getElementById("bd-end-date");
    startInput.value = state.searchDates.start_date || "2026-12-10";
    endInput.value = state.searchDates.end_date || "2026-12-12";
    document.getElementById("bd-notes").value = "";

    updateBookingLiveCalculation();
    dialog.showModal();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function updateBookingLiveCalculation() {
  const vehicle = state.selectedVehicle;
  if (!vehicle) return;

  const startStr = document.getElementById("bd-start-date").value;
  const endStr = document.getElementById("bd-end-date").value;
  const formulaEl = document.getElementById("bd-price-formula");
  const subtotalEl = document.getElementById("bd-price-subtotal");
  const totalEl = document.getElementById("bd-price-total");
  const submitBtn = document.getElementById("bd-submit-btn");

  hideAlert("bd-overlap-warning");

  if (!state.user) {
    submitBtn.textContent = "Log in to Request Booking";
  } else {
    submitBtn.textContent = "Submit Booking Request";
  }

  const days = calcDaysBetween(startStr, endStr);
  if (days <= 0) {
    formulaEl.textContent = "Return date must be after pick-up date (min. 1 day)";
    subtotalEl.textContent = "—";
    totalEl.textContent = "CHF 0.00";
    return;
  }

  const total = days * Number(vehicle.daily_rate_chf);
  formulaEl.textContent = `${formatCHF(vehicle.daily_rate_chf)} × ${days} ${days === 1 ? "day" : "days"}`;
  subtotalEl.textContent = formatCHF(total);
  totalEl.textContent = formatCHF(total);

  // Client-side helpful warnings (backend still enforces strictly!)
  if (state.user && state.user.user_id === vehicle.owner_id) {
    showAlert(
      "bd-overlap-warning",
      "Notice (Rule 4): You own this vehicle. Submitting will be rejected with 400 Self-Booking Not Allowed.",
      "warning"
    );
    return;
  }

  const conflict = state.selectedVehicleRanges.find((r) =>
    rangesOverlap(startStr, endStr, r.start_date, r.end_date)
  );
  if (conflict) {
    showAlert(
      "bd-overlap-warning",
      `Date conflict detected with existing booking (${conflict.start_date} to ${conflict.end_date}). Choosing these dates will return 409 Conflict.`,
      "warning"
    );
  }
}

async function handleBookingSubmit(event) {
  event.preventDefault();
  hideAlert("bd-feedback");

  if (!state.user) {
    document.getElementById("booking-dialog").close();
    openAuthDialog("login");
    showToast("Please log in to submit a booking request.", "info");
    return;
  }

  const payload = {
    vehicle_id: Number(document.getElementById("bd-vehicle-id").value),
    start_date: document.getElementById("bd-start-date").value,
    end_date: document.getElementById("bd-end-date").value,
    notes: document.getElementById("bd-notes").value.trim() || null,
  };

  try {
    const booking = await apiFetch("/api/v1/bookings", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    showAlert(
      "bd-feedback",
      `201 Created — Booking #${booking.booking_id} requested! Duration: ${booking.rental_days} days · Server-verified total: ${formatCHF(booking.total_price_chf)} (Status: ${booking.status}).`,
      "success"
    );
    showToast(`Booking #${booking.booking_id} created (${formatCHF(booking.total_price_chf)})`, "success");

    // Refresh availability ranges inside the modal and main grid
    state.selectedVehicleRanges = await apiFetch(`/api/v1/vehicles/${payload.vehicle_id}/availability`);
    const rangesEl = document.getElementById("bd-booked-ranges");
    rangesEl.innerHTML = state.selectedVehicleRanges
      .map(
        (r) =>
          `<span class="booked-range-chip">${escapeHtml(r.start_date)} → ${escapeHtml(r.end_date)} (${escapeHtml(r.status)})</span>`
      )
      .join("");
    await Promise.all([fetchAndRenderVehicles(), refreshRenterBadge()]);
  } catch (err) {
    const statusPrefix = err.status ? `${err.status} ` : "";
    showAlert("bd-feedback", `${statusPrefix}${err.code || "Error"}: ${err.message}`, "error");
  }
}

// ---------------------------------------------------------------------------
// My Bookings View (Renter)
// ---------------------------------------------------------------------------

async function loadRenterBookingsView() {
  const guard = document.getElementById("bookings-auth-guard");
  const content = document.getElementById("bookings-content");

  if (!state.user) {
    guard.classList.remove("hidden");
    content.classList.add("hidden");
    return;
  }

  guard.classList.add("hidden");
  content.classList.remove("hidden");

  try {
    const bookings = await apiFetch(`/api/v1/bookings?renter_id=${state.user.user_id}`);
    renderRenterKPIs(bookings);

    const filtered = state.renterStatusFilter
      ? bookings.filter((b) => b.status === state.renterStatusFilter)
      : bookings;

    const listEl = document.getElementById("renter-bookings-list");
    if (filtered.length === 0) {
      listEl.innerHTML = `
        <div class="empty-state" style="grid-column: 1 / -1;">
          <h3>No bookings found</h3>
          <p>${state.renterStatusFilter ? `You have no ${state.renterStatusFilter} bookings.` : "Browse available cars in Switzerland and request your first trip."}</p>
        </div>
      `;
      return;
    }

    listEl.innerHTML = filtered
      .map((b) => {
        const canCancel = b.status === "PENDING" || b.status === "CONFIRMED";
        return `
          <article class="booking-card">
            <div class="booking-card-top">
              <div>
                <h3>${escapeHtml(b.vehicle_name || `Vehicle #${b.vehicle_id}`)}</h3>
                <span class="muted-note">Booking #${b.booking_id} · ${escapeHtml(b.vehicle_location || "Switzerland")}</span>
              </div>
              <span class="status-badge status-${escapeHtml(b.status)}">${escapeHtml(b.status)}</span>
            </div>
            <div class="booking-meta-grid">
              <div><strong>Pick-up:</strong><br/>${escapeHtml(b.start_date)}</div>
              <div><strong>Return:</strong><br/>${escapeHtml(b.end_date)}</div>
              <div><strong>Duration:</strong><br/>${b.rental_days} ${b.rental_days === 1 ? "day" : "days"}</div>
              <div><strong>Total Price:</strong><br/><strong>${formatCHF(b.total_price_chf)}</strong></div>
            </div>
            ${b.notes ? `<p class="booking-notes">"${escapeHtml(b.notes)}"</p>` : ""}
            <div class="booking-card-footer">
              <span class="muted-note">Host: ${escapeHtml(b.owner_name || `User #${b.owner_id}`)}</span>
              ${
                canCancel
                  ? `<button class="btn btn-danger-outline btn-sm" data-cancel-booking="${b.booking_id}">Cancel Booking</button>`
                  : `<span class="muted-note">Finalized</span>`
              }
            </div>
          </article>
        `;
      })
      .join("");

    listEl.querySelectorAll("[data-cancel-booking]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const bookingId = Number(btn.dataset.cancelBooking);
        if (!window.confirm(`Cancel booking #${bookingId}? This action cannot be undone.`)) return;
        try {
          await apiFetch(`/api/v1/bookings/${bookingId}`, {
            method: "PATCH",
            body: JSON.stringify({ status: "CANCELLED" }),
          });
          showToast(`Booking #${bookingId} cancelled.`, "success");
          await Promise.all([loadRenterBookingsView(), refreshRenterBadge()]);
        } catch (err) {
          showToast(err.message, "error");
        }
      });
    });
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderRenterKPIs(bookings) {
  const pending = bookings.filter((b) => b.status === "PENDING").length;
  const confirmed = bookings.filter((b) => b.status === "CONFIRMED").length;
  const totalSpent = bookings
    .filter((b) => b.status !== "CANCELLED")
    .reduce((sum, b) => sum + Number(b.total_price_chf || 0), 0);

  document.getElementById("renter-kpis").innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Total Trips</div>
      <div class="kpi-value">${bookings.length}</div>
      <div class="kpi-sub">All reservations</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Pending Approval</div>
      <div class="kpi-value">${pending}</div>
      <div class="kpi-sub">Awaiting host review</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Confirmed Trips</div>
      <div class="kpi-value">${confirmed}</div>
      <div class="kpi-sub">Ready for pick-up</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Active Trip Volume</div>
      <div class="kpi-value">${formatCHF(totalSpent)}</div>
      <div class="kpi-sub">Excluding cancelled</div>
    </div>
  `;
}

// ---------------------------------------------------------------------------
// Host Dashboard View (Owner / Admin)
// ---------------------------------------------------------------------------

async function loadHostDashboardView() {
  const guard = document.getElementById("host-auth-guard");
  const content = document.getElementById("host-content");
  const addBtn = document.getElementById("btn-add-vehicle");
  const loginBtn = document.getElementById("btn-host-login");
  const upgradeBtn = document.getElementById("btn-become-host-upgrade");
  const guardMsg = document.getElementById("host-guard-message");

  if (!state.user) {
    guard.classList.remove("hidden");
    content.classList.add("hidden");
    addBtn.classList.add("hidden");
    loginBtn.classList.remove("hidden");
    upgradeBtn.classList.add("hidden");
    guardMsg.textContent = "Sign in with an Owner account or register as a Host to list your vehicles.";
    return;
  }

  if (state.user.role === "renter") {
    guard.classList.remove("hidden");
    content.classList.add("hidden");
    addBtn.classList.add("hidden");
    loginBtn.classList.add("hidden");
    upgradeBtn.classList.remove("hidden");
    guardMsg.textContent = `Signed in as ${state.user.name} (Renter). Upgrade your account to Host to list vehicles while keeping your renter access.`;
    return;
  }

  guard.classList.add("hidden");
  content.classList.remove("hidden");
  addBtn.classList.remove("hidden");

  try {
    const [fleet, incoming] = await Promise.all([
      apiFetch(`/api/v1/vehicles?owner_id=${state.user.user_id}&include_inactive=true`),
      apiFetch(`/api/v1/bookings?owner_id=${state.user.user_id}`),
    ]);

    renderHostKPIs(fleet, incoming);
    renderHostFleetTable(fleet);
    renderHostBookingsTable(incoming);
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderHostKPIs(fleet, bookings) {
  const activeCars = fleet.filter((v) => v.is_active).length;
  const pendingReq = bookings.filter((b) => b.status === "PENDING").length;
  const confirmedTrips = bookings.filter((b) => b.status === "CONFIRMED" || b.status === "COMPLETED").length;
  const earnings = bookings
    .filter((b) => b.status === "CONFIRMED" || b.status === "COMPLETED")
    .reduce((sum, b) => sum + Number(b.total_price_chf || 0), 0);

  document.getElementById("host-kpis").innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Listed Vehicles</div>
      <div class="kpi-value">${fleet.length}</div>
      <div class="kpi-sub">${activeCars} active · ${fleet.length - activeCars} inactive</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Pending Requests</div>
      <div class="kpi-value">${pendingReq}</div>
      <div class="kpi-sub">Needs your approval</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Approved &amp; Done</div>
      <div class="kpi-value">${confirmedTrips}</div>
      <div class="kpi-sub">Confirmed or completed</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Host Revenue</div>
      <div class="kpi-value">${formatCHF(earnings)}</div>
      <div class="kpi-sub">Confirmed &amp; completed CHF</div>
    </div>
  `;
}

function renderHostFleetTable(fleet) {
  const tbody = document.getElementById("host-fleet-tbody");
  if (fleet.length === 0) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center; padding:24px; color:#64748b;">You have not listed any vehicles yet. Click "+ List New Vehicle" to publish your first car.</td></tr>`;
    return;
  }

  tbody.innerHTML = fleet
    .map(
      (v) => `
      <tr>
        <td><strong>#${v.vehicle_id}</strong></td>
        <td>
          <strong>${escapeHtml(v.make)} ${escapeHtml(v.model)}</strong><br/>
          <span class="muted-note">${v.year} · ${escapeHtml(v.category)}</span>
        </td>
        <td>${escapeHtml(v.location)}<br/><span class="muted-note">${escapeHtml(v.license_plate)}</span></td>
        <td style="text-transform:capitalize;">${escapeHtml(v.fuel_type)} · ${escapeHtml(v.transmission)} · ${v.seats} seats</td>
        <td><strong>${formatCHF(v.daily_rate_chf)}</strong></td>
        <td>
          <span class="status-badge ${v.is_active ? "status-ACTIVE" : "status-INACTIVE"}">
            ${v.is_active ? "ACTIVE" : "INACTIVE"}
          </span>
        </td>
        <td>
          <div class="table-actions">
            <button class="btn btn-outline btn-sm" data-edit-vehicle="${v.vehicle_id}">Edit</button>
            <button class="btn btn-outline btn-sm" data-toggle-vehicle="${v.vehicle_id}" data-next-active="${!v.is_active}">
              ${v.is_active ? "Deactivate" : "Activate"}
            </button>
            <button class="btn btn-danger-outline btn-sm" data-delete-vehicle="${v.vehicle_id}">Delete</button>
          </div>
        </td>
      </tr>
    `
    )
    .join("");

  tbody.querySelectorAll("[data-edit-vehicle]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = fleet.find((item) => item.vehicle_id === Number(btn.dataset.editVehicle));
      if (target) openVehicleDialog(target);
    });
  });

  tbody.querySelectorAll("[data-toggle-vehicle]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = Number(btn.dataset.toggleVehicle);
      const nextActive = btn.dataset.nextActive === "true";
      try {
        await apiFetch(`/api/v1/vehicles/${id}`, {
          method: "PUT",
          body: JSON.stringify({ is_active: nextActive }),
        });
        showToast(`Vehicle #${id} ${nextActive ? "activated" : "deactivated"}.`, "success");
        await loadHostDashboardView();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  tbody.querySelectorAll("[data-delete-vehicle]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = Number(btn.dataset.deleteVehicle);
      if (!window.confirm(`Permanently delete vehicle #${id}?`)) return;
      try {
        await apiFetch(`/api/v1/vehicles/${id}`, { method: "DELETE" });
        showToast(`Vehicle #${id} deleted.`, "success");
        await loadHostDashboardView();
      } catch (err) {
        showToast(`${err.status || ""} ${err.message}`, "error");
      }
    });
  });
}

function renderHostBookingsTable(bookings) {
  const tbody = document.getElementById("host-bookings-tbody");
  if (bookings.length === 0) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center; padding:24px; color:#64748b;">No booking requests for your vehicles yet.</td></tr>`;
    return;
  }

  tbody.innerHTML = bookings
    .map((b) => {
      const actions = [];
      if (b.status === "PENDING") {
        actions.push(
          `<button class="btn btn-success btn-sm" data-host-status="CONFIRMED" data-booking-id="${b.booking_id}">Approve</button>`
        );
        actions.push(
          `<button class="btn btn-danger-outline btn-sm" data-host-status="CANCELLED" data-booking-id="${b.booking_id}">Decline</button>`
        );
      } else if (b.status === "CONFIRMED") {
        actions.push(
          `<button class="btn btn-primary btn-sm" data-host-status="COMPLETED" data-booking-id="${b.booking_id}">Complete</button>`
        );
        actions.push(
          `<button class="btn btn-danger-outline btn-sm" data-host-status="CANCELLED" data-booking-id="${b.booking_id}">Cancel</button>`
        );
      }

      return `
        <tr>
          <td><strong>#${b.booking_id}</strong></td>
          <td>${escapeHtml(b.vehicle_name || `Vehicle #${b.vehicle_id}`)}</td>
          <td>${escapeHtml(b.renter_name || `User #${b.renter_id}`)}</td>
          <td>${escapeHtml(b.start_date)} → ${escapeHtml(b.end_date)}<br/><span class="muted-note">${b.rental_days} days</span></td>
          <td><strong>${formatCHF(b.total_price_chf)}</strong></td>
          <td><span class="status-badge status-${escapeHtml(b.status)}">${escapeHtml(b.status)}</span></td>
          <td><div class="table-actions">${actions.join("") || '<span class="muted-note">—</span>'}</div></td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll("[data-host-status]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const bookingId = Number(btn.dataset.bookingId);
      const nextStatus = btn.dataset.hostStatus;
      try {
        await apiFetch(`/api/v1/bookings/${bookingId}`, {
          method: "PATCH",
          body: JSON.stringify({ status: nextStatus }),
        });
        showToast(`Booking #${bookingId} marked as ${nextStatus}.`, "success");
        await loadHostDashboardView();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}

function openVehicleDialog(vehicle = null) {
  const dialog = document.getElementById("vehicle-dialog");
  hideAlert("vd-feedback");

  if (vehicle) {
    document.getElementById("vd-title").textContent = `Edit Vehicle #${vehicle.vehicle_id}`;
    document.getElementById("vd-vehicle-id").value = vehicle.vehicle_id;
    document.getElementById("vd-make").value = vehicle.make;
    document.getElementById("vd-model").value = vehicle.model;
    document.getElementById("vd-year").value = vehicle.year;
    document.getElementById("vd-plate").value = vehicle.license_plate;
    document.getElementById("vd-location").value = vehicle.location;
    document.getElementById("vd-category").value = vehicle.category || "sedan";
    document.getElementById("vd-transmission").value = vehicle.transmission;
    document.getElementById("vd-fuel").value = vehicle.fuel_type;
    document.getElementById("vd-seats").value = vehicle.seats;
    document.getElementById("vd-rate").value = vehicle.daily_rate_chf;
    document.getElementById("vd-description").value = vehicle.description || "";
    document.getElementById("vd-active").checked = Boolean(vehicle.is_active);
    document.getElementById("vd-submit-btn").textContent = "Update Vehicle";
  } else {
    document.getElementById("vd-title").textContent = "List a New Vehicle";
    document.getElementById("vehicle-form").reset();
    document.getElementById("vd-vehicle-id").value = "";
    document.getElementById("vd-year").value = 2024;
    document.getElementById("vd-seats").value = 5;
    document.getElementById("vd-active").checked = true;
    document.getElementById("vd-submit-btn").textContent = "Publish Listing";
  }
  dialog.showModal();
}

async function handleVehicleFormSubmit(event) {
  event.preventDefault();
  hideAlert("vd-feedback");

  const vehicleId = document.getElementById("vd-vehicle-id").value;
  const payload = {
    make: document.getElementById("vd-make").value.trim(),
    model: document.getElementById("vd-model").value.trim(),
    year: Number(document.getElementById("vd-year").value),
    license_plate: document.getElementById("vd-plate").value.trim(),
    location: document.getElementById("vd-location").value.trim(),
    category: document.getElementById("vd-category").value,
    transmission: document.getElementById("vd-transmission").value,
    fuel_type: document.getElementById("vd-fuel").value,
    seats: Number(document.getElementById("vd-seats").value),
    daily_rate_chf: Number(document.getElementById("vd-rate").value),
    description: document.getElementById("vd-description").value.trim() || null,
    is_active: document.getElementById("vd-active").checked,
  };

  try {
    if (vehicleId) {
      await apiFetch(`/api/v1/vehicles/${vehicleId}`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      showToast(`Vehicle #${vehicleId} updated.`, "success");
    } else {
      const created = await apiFetch("/api/v1/vehicles", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      showToast(`Vehicle #${created.vehicle_id} published!`, "success");
    }
    document.getElementById("vehicle-dialog").close();
    await loadHostDashboardView();
  } catch (err) {
    showAlert("vd-feedback", `${err.status || ""} ${err.message}`, "error");
  }
}

// ---------------------------------------------------------------------------
// Admin Dashboard View (role == "admin")
// ---------------------------------------------------------------------------

async function loadAdminDashboardView() {
  const forbiddenEl = document.getElementById("admin-forbidden");
  const contentEl = document.getElementById("admin-content");

  if (!state.user || state.user.role !== "admin") {
    forbiddenEl.classList.remove("hidden");
    contentEl.classList.add("hidden");
    return;
  }

  forbiddenEl.classList.add("hidden");
  contentEl.classList.remove("hidden");

  try {
    const statusFilter = document.getElementById("admin-booking-status-filter").value;
    const bookingUrl = statusFilter
      ? `/api/v1/admin/bookings?status=${encodeURIComponent(statusFilter)}`
      : "/api/v1/admin/bookings";

    const [stats, users, vehicles, bookings] = await Promise.all([
      apiFetch("/api/v1/admin/stats"),
      apiFetch("/api/v1/admin/users"),
      apiFetch("/api/v1/admin/vehicles"),
      apiFetch(bookingUrl),
    ]);

    renderAdminKPIs(stats);
    renderAdminUsersTable(users);
    renderAdminVehiclesTable(vehicles);
    renderAdminBookingsTable(bookings);
  } catch (err) {
    if (err.status === 401 || err.status === 403) {
      forbiddenEl.classList.remove("hidden");
      contentEl.classList.add("hidden");
    }
    showToast(err.message, "error");
  }
}

function renderAdminKPIs(stats) {
  const byRole = stats.users_by_role || {};
  const byStatus = stats.bookings_by_status || {};
  document.getElementById("admin-kpis").innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Platform Users</div>
      <div class="kpi-value">${stats.total_users}</div>
      <div class="kpi-sub">${stats.active_users} active · ${byRole.renter || 0} renters, ${byRole.owner || 0} owners, ${byRole.admin || 0} admins</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Vehicles</div>
      <div class="kpi-value">${stats.total_vehicles}</div>
      <div class="kpi-sub">${stats.active_vehicles} active · ${stats.inactive_vehicles} inactive</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Bookings</div>
      <div class="kpi-value">${stats.total_bookings}</div>
      <div class="kpi-sub">${byStatus.PENDING || 0} pending · ${byStatus.CONFIRMED || 0} confirmed · ${byStatus.COMPLETED || 0} done</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Total CHF Volume</div>
      <div class="kpi-value">${formatCHF(stats.total_volume_chf)}</div>
      <div class="kpi-sub">Confirmed revenue: ${formatCHF(stats.confirmed_revenue_chf)}</div>
    </div>
  `;
}

function renderAdminUsersTable(users) {
  const tbody = document.getElementById("admin-users-tbody");
  tbody.innerHTML = users
    .map((u) => {
      const isSelf = state.user && state.user.user_id === u.user_id;
      return `
        <tr>
          <td><strong>#${u.user_id}</strong></td>
          <td>
            <strong>${escapeHtml(u.name)}</strong> ${isSelf ? '<span class="muted-note">(You)</span>' : ""}<br/>
            <span class="muted-note">${escapeHtml(u.email)}</span>
          </td>
          <td>
            <select class="inline-role-select" data-admin-user-role="${u.user_id}" ${isSelf ? "disabled" : ""}>
              <option value="renter" ${u.role === "renter" ? "selected" : ""}>renter</option>
              <option value="owner" ${u.role === "owner" ? "selected" : ""}>owner</option>
              <option value="admin" ${u.role === "admin" ? "selected" : ""}>admin</option>
            </select>
          </td>
          <td>${u.vehicles_count} cars · ${u.bookings_count} bookings</td>
          <td>
            <span class="status-badge ${u.is_active ? "status-ACTIVE" : "status-INACTIVE"}">
              ${u.is_active ? "ACTIVE" : "DISABLED"}
            </span>
          </td>
          <td>
            <button
              class="btn ${u.is_active ? "btn-danger-outline" : "btn-success"} btn-sm"
              data-admin-user-toggle="${u.user_id}"
              data-next-active="${!u.is_active}"
              ${isSelf ? "disabled" : ""}
            >
              ${u.is_active ? "Deactivate" : "Activate"}
            </button>
          </td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll("[data-admin-user-role]").forEach((sel) => {
    sel.addEventListener("change", async () => {
      const userId = Number(sel.dataset.adminUserRole);
      try {
        await apiFetch(`/api/v1/admin/users/${userId}`, {
          method: "PATCH",
          body: JSON.stringify({ role: sel.value }),
        });
        showToast(`User #${userId} role updated to ${sel.value}.`, "success");
        await loadAdminDashboardView();
      } catch (err) {
        showToast(err.message, "error");
        await loadAdminDashboardView();
      }
    });
  });

  tbody.querySelectorAll("[data-admin-user-toggle]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const userId = Number(btn.dataset.adminUserToggle);
      const nextActive = btn.dataset.nextActive === "true";
      try {
        await apiFetch(`/api/v1/admin/users/${userId}`, {
          method: "PATCH",
          body: JSON.stringify({ is_active: nextActive }),
        });
        showToast(`User #${userId} ${nextActive ? "activated" : "deactivated"}.`, "success");
        await loadAdminDashboardView();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}

function renderAdminVehiclesTable(vehicles) {
  const tbody = document.getElementById("admin-vehicles-tbody");
  tbody.innerHTML = vehicles
    .map(
      (v) => `
      <tr>
        <td><strong>#${v.vehicle_id}</strong></td>
        <td><strong>${escapeHtml(v.make)} ${escapeHtml(v.model)}</strong><br/><span class="muted-note">${v.year} · ${escapeHtml(v.license_plate)}</span></td>
        <td>${escapeHtml(v.owner_name || `User #${v.owner_id}`)}</td>
        <td>${escapeHtml(v.location)}</td>
        <td><strong>${formatCHF(v.daily_rate_chf)}</strong></td>
        <td>${v.active_bookings_count ?? 0}</td>
        <td>
          <span class="status-badge ${v.is_active ? "status-ACTIVE" : "status-INACTIVE"}">
            ${v.is_active ? "ACTIVE" : "INACTIVE"}
          </span>
        </td>
        <td>
          <div class="table-actions">
            <button class="btn btn-outline btn-sm" data-admin-veh-toggle="${v.vehicle_id}" data-next-active="${!v.is_active}">
              ${v.is_active ? "Deactivate" : "Activate"}
            </button>
            <button class="btn btn-danger-outline btn-sm" data-admin-veh-delete="${v.vehicle_id}">Delete</button>
          </div>
        </td>
      </tr>
    `
    )
    .join("");

  tbody.querySelectorAll("[data-admin-veh-toggle]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = Number(btn.dataset.adminVehToggle);
      const nextActive = btn.dataset.nextActive === "true";
      try {
        await apiFetch(`/api/v1/admin/vehicles/${id}`, {
          method: "PATCH",
          body: JSON.stringify({ is_active: nextActive }),
        });
        showToast(`Vehicle #${id} ${nextActive ? "activated" : "deactivated"}.`, "success");
        await loadAdminDashboardView();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  tbody.querySelectorAll("[data-admin-veh-delete]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = Number(btn.dataset.adminVehDelete);
      if (!window.confirm(`Delete vehicle #${id} from the platform?`)) return;
      try {
        await apiFetch(`/api/v1/admin/vehicles/${id}`, { method: "DELETE" });
        showToast(`Vehicle #${id} deleted.`, "success");
        await loadAdminDashboardView();
      } catch (err) {
        showToast(`${err.status || ""} ${err.message}`, "error");
      }
    });
  });
}

function renderAdminBookingsTable(bookings) {
  const tbody = document.getElementById("admin-bookings-tbody");
  if (bookings.length === 0) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align:center; padding:24px; color:#64748b;">No bookings match this filter.</td></tr>`;
    return;
  }

  tbody.innerHTML = bookings
    .map((b) => {
      const actions = [];
      if (b.status === "PENDING") {
        actions.push(`<button class="btn btn-success btn-sm" data-admin-bk="${b.booking_id}" data-status="CONFIRMED">Confirm</button>`);
        actions.push(`<button class="btn btn-danger-outline btn-sm" data-admin-bk="${b.booking_id}" data-status="CANCELLED">Cancel</button>`);
      } else if (b.status === "CONFIRMED") {
        actions.push(`<button class="btn btn-primary btn-sm" data-admin-bk="${b.booking_id}" data-status="COMPLETED">Complete</button>`);
        actions.push(`<button class="btn btn-danger-outline btn-sm" data-admin-bk="${b.booking_id}" data-status="CANCELLED">Cancel</button>`);
      }
      return `
        <tr>
          <td><strong>#${b.booking_id}</strong></td>
          <td>${escapeHtml(b.vehicle_name || `Vehicle #${b.vehicle_id}`)}</td>
          <td>${escapeHtml(b.renter_name || `User #${b.renter_id}`)}</td>
          <td>${escapeHtml(b.owner_name || `User #${b.owner_id}`)}</td>
          <td>${escapeHtml(b.start_date)} → ${escapeHtml(b.end_date)} (${b.rental_days}d)</td>
          <td><strong>${formatCHF(b.total_price_chf)}</strong></td>
          <td><span class="status-badge status-${escapeHtml(b.status)}">${escapeHtml(b.status)}</span></td>
          <td><div class="table-actions">${actions.join("") || '<span class="muted-note">—</span>'}</div></td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll("[data-admin-bk]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const bookingId = Number(btn.dataset.adminBk);
      const nextStatus = btn.dataset.status;
      try {
        await apiFetch(`/api/v1/admin/bookings/${bookingId}`, {
          method: "PATCH",
          body: JSON.stringify({ status: nextStatus }),
        });
        showToast(`Booking #${bookingId} updated to ${nextStatus}.`, "success");
        await loadAdminDashboardView();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}

function setAdminSubtab(tabName) {
  state.activeAdminTab = tabName;
  document.querySelectorAll("[data-admin-tab]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.adminTab === tabName);
  });
  ["users", "vehicles", "bookings"].forEach((name) => {
    const panel = document.getElementById(`admin-panel-${name}`);
    panel.classList.toggle("hidden", name !== tabName);
  });
}

// ---------------------------------------------------------------------------
// Event Wiring & Initialization
// ---------------------------------------------------------------------------

function bindEvents() {
  // Navigation
  document.getElementById("brand-home").addEventListener("click", (e) => {
    e.preventDefault();
    switchView("explore");
  });

  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  // Quick demo switcher
  document.getElementById("demo-account-select").addEventListener("change", async (e) => {
    const val = e.target.value;
    if (!val) return;
    if (val === "guest") {
      await logoutUser();
      return;
    }
    const password = DEMO_PASSWORDS[val];
    if (password) {
      try {
        await loginWithCredentials(val, password);
      } catch (err) {
        showToast(err.message, "error");
      }
    }
  });

  // Auth buttons & dialog
  document.getElementById("btn-open-login").addEventListener("click", () => openAuthDialog("login"));
  document.getElementById("btn-open-register").addEventListener("click", () => openAuthDialog("register"));
  document.getElementById("btn-logout").addEventListener("click", logoutUser);
  document.getElementById("btn-bookings-login").addEventListener("click", () => openAuthDialog("login"));
  document.getElementById("btn-bookings-explore").addEventListener("click", () => switchView("explore"));
  document.getElementById("btn-host-login").addEventListener("click", () => openAuthDialog("register"));
  document.getElementById("btn-admin-login-prompt").addEventListener("click", () => openAuthDialog("login"));

  document.getElementById("btn-become-host-upgrade").addEventListener("click", async () => {
    try {
      const updated = await apiFetch("/api/v1/auth/become-host", { method: "POST" });
      state.user = updated;
      updateAuthUI();
      showToast("Your account has been upgraded to Owner / Host!", "success");
      await loadHostDashboardView();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.querySelectorAll(".auth-tab").forEach((btn) => {
    btn.addEventListener("click", () => setAuthTab(btn.dataset.authTab));
  });

  document.querySelectorAll("[data-demo-email]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const email = btn.dataset.demoEmail;
      const password = DEMO_PASSWORDS[email];
      try {
        await loginWithCredentials(email, password);
        document.getElementById("auth-dialog").close();
      } catch (err) {
        showAlert("auth-feedback", err.message, "error");
      }
    });
  });

  document.getElementById("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    hideAlert("auth-feedback");
    const email = document.getElementById("login-email").value.trim();
    const password = document.getElementById("login-password").value;
    try {
      await loginWithCredentials(email, password);
      document.getElementById("auth-dialog").close();
      e.target.reset();
    } catch (err) {
      showAlert("auth-feedback", err.message, "error");
    }
  });

  document.getElementById("register-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    hideAlert("auth-feedback");
    const payload = {
      name: document.getElementById("reg-name").value.trim(),
      email: document.getElementById("reg-email").value.trim(),
      password: document.getElementById("reg-password").value,
      role: document.getElementById("reg-role").value,
    };
    try {
      const res = await apiFetch("/api/v1/auth/register", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      state.user = res.user;
      updateAuthUI();
      document.getElementById("auth-dialog").close();
      e.target.reset();
      showToast(`Welcome, ${state.user.name}! Your account is ready.`, "success");
      await refreshCurrentView();
    } catch (err) {
      showAlert("auth-feedback", err.message, "error");
    }
  });

  // Close dialog buttons
  document.querySelectorAll("[data-close-dialog]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const dlg = document.getElementById(btn.dataset.closeDialog);
      if (dlg) dlg.close();
    });
  });

  // Hero search form
  document.getElementById("hero-search-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const loc = document.getElementById("hero-location").value.trim();
    const start = document.getElementById("hero-start-date").value;
    const end = document.getElementById("hero-end-date").value;
    const cat = document.getElementById("hero-category").value;

    if (start && end && end <= start) {
      showToast("Return date must be after pick-up date.", "error");
      return;
    }

    state.searchDates = { start_date: start, end_date: end };

    // Sync filter bar dropdowns
    const citySelect = document.getElementById("filter-location");
    const matchingOption = Array.from(citySelect.options).find(
      (opt) => opt.value.toLowerCase() === loc.toLowerCase()
    );
    if (matchingOption) {
      citySelect.value = matchingOption.value;
      document.getElementById("filter-q").value = "";
    } else if (loc) {
      citySelect.value = "";
      document.getElementById("filter-q").value = loc;
    } else {
      citySelect.value = "";
    }
    document.getElementById("filter-category").value = cat;

    await fetchAndRenderVehicles();
    document.getElementById("vehicle-results-section").scrollIntoView({ behavior: "smooth" });
  });

  // Filter bar live listeners
  const filterIds = [
    "filter-location",
    "filter-category",
    "filter-fuel",
    "filter-transmission",
    "filter-seats",
    "filter-max-rate",
  ];
  filterIds.forEach((id) => {
    document.getElementById(id).addEventListener("change", fetchAndRenderVehicles);
  });

  let searchDebounce = null;
  document.getElementById("filter-q").addEventListener("input", () => {
    clearTimeout(searchDebounce);
    searchDebounce = setTimeout(fetchAndRenderVehicles, 220);
  });
  document.getElementById("btn-reset-filters").addEventListener("click", resetExploreFilters);

  // Booking dialog form
  document.getElementById("bd-start-date").addEventListener("change", updateBookingLiveCalculation);
  document.getElementById("bd-end-date").addEventListener("change", updateBookingLiveCalculation);
  document.getElementById("booking-form").addEventListener("submit", handleBookingSubmit);

  // Renter status filters
  document.querySelectorAll("#renter-status-filters .filter-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      state.renterStatusFilter = pill.dataset.status;
      document.querySelectorAll("#renter-status-filters .filter-pill").forEach((p) => {
        p.classList.toggle("active", p === pill);
      });
      loadRenterBookingsView();
    });
  });

  // Host vehicle dialog
  document.getElementById("btn-add-vehicle").addEventListener("click", () => openVehicleDialog(null));
  document.getElementById("vehicle-form").addEventListener("submit", handleVehicleFormSubmit);

  // Admin sub-tabs and actions
  document.querySelectorAll("[data-admin-tab]").forEach((btn) => {
    btn.addEventListener("click", () => setAdminSubtab(btn.dataset.adminTab));
  });
  document.getElementById("admin-booking-status-filter").addEventListener("change", loadAdminDashboardView);
  document.getElementById("btn-admin-refresh").addEventListener("click", loadAdminDashboardView);
  document.getElementById("btn-admin-reset").addEventListener("click", async () => {
    if (!window.confirm("Reset the SQLite database back to initial demo seed data? Active sessions will be cleared.")) {
      return;
    }
    try {
      await apiFetch("/api/v1/reset", { method: "POST" });
      showToast("Database reset! Signing back in as Admin...", "info");
      await loginWithCredentials("admin@easydrive.ch", DEMO_PASSWORDS["admin@easydrive.ch"]);
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

async function init() {
  bindEvents();
  await loadCurrentUser();
  await fetchAndRenderVehicles();
}

document.addEventListener("DOMContentLoaded", init);
