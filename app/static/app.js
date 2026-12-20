/* EasyDrive Web Application — Unified Accounts, Profile & License, Mock Checkout, 1-on-1 Chat, Manual Handover & Admin */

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
  checkoutLicenseImageData: null,
  profileLicenseImageData: null,
  profileLicenseImageDirty: false,
  lastCreatedBooking: null,
  activeChatBooking: null,
  activeHandover: null,
  activeHandoverPhase: "CHECK_IN",
  pendingHandoverPhotos: [],
  bookingStep: 1,
  exploreMap: null,
  exploreMarkers: new Map(),
  searchOriginMarker: null,
  nearLocation: null,
  detailMap: null,
  detailMarker: null,
  pickerMap: null,
  pickerMarker: null,
  modalPhotos: [],
  modalPhotoIndex: 0,
  calendarMonth: new Date(new Date().getFullYear(), new Date().getMonth(), 1),
  calendarPickingEnd: false,
  vehicleFormPhotos: [],
  selectedVehicleReviews: [],
  activeAuthTab: "login",
  activeReviewBooking: null,
  activeBlockVehicle: null,
  editingVehicle: null,
};

// ---------------------------------------------------------------------------
// Helpers, i18n Wrappers & Formatting
// ---------------------------------------------------------------------------

function tr(key, params) {
  return window.I18N ? window.I18N.t(key, params) : key;
}

function trVal(prefix, value) {
  return window.I18N ? window.I18N.translateValue(prefix, value) : String(value || "");
}

function currentLocale() {
  return window.I18N ? window.I18N.getLocale() : "en-CH";
}

function dayUnit(days) {
  return tr(days === 1 ? "explore.daySingular" : "explore.dayPlural");
}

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

function formatTimestamp(isoStr) {
  if (!isoStr) return "";
  const dt = new Date(isoStr);
  if (Number.isNaN(dt.getTime())) return isoStr;
  return dt.toLocaleString(currentLocale(), {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function getInitials(name) {
  if (!name) return "?";
  const parts = name.trim().split(/\s+/);
  return parts
    .slice(0, 2)
    .map((p) => p[0].toUpperCase())
    .join("");
}

function getTodayIso() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function addDaysIso(isoStr, daysToAdd) {
  const parts = String(isoStr || "").split("-").map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) return getTodayIso();
  const dt = new Date(parts[0], parts[1] - 1, parts[2] + daysToAdd);
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
}

function applyMinDateConstraints() {
  const today = getTodayIso();
  const tomorrow = addDaysIso(today, 1);

  const pairs = [
    ["hero-start-date", "hero-end-date"],
    ["bd-start-date", "bd-end-date"],
    ["blk-start-date", "blk-end-date"],
  ];

  pairs.forEach(([startId, endId]) => {
    const startEl = document.getElementById(startId);
    const endEl = document.getElementById(endId);
    if (startEl) startEl.min = today;
    if (endEl) {
      const baseStart = startEl && startEl.value && startEl.value >= today ? startEl.value : today;
      endEl.min = addDaysIso(baseStart, 1) || tomorrow;
    }
  });
}

function validatePaymentFields(cardNumber, expiry, cvc) {
  const cleanNumber = String(cardNumber || "").trim();
  const cleanExpiry = String(expiry || "").trim();
  const cleanCvc = String(cvc || "").trim();

  if (!/^[\d\s-]+$/.test(cleanNumber)) {
    return { valid: false, fieldId: "bd-cc-number", message: tr("booking.ccNumberDigitsOnly") };
  }
  const digits = cleanNumber.replace(/\D/g, "");
  if (digits.length < 13 || digits.length > 19) {
    return { valid: false, fieldId: "bd-cc-number", message: tr("booking.ccNumberLength") };
  }

  const expMatch = /^(0[1-9]|1[0-2])\/(\d{2})$/.exec(cleanExpiry);
  if (!expMatch) {
    return { valid: false, fieldId: "bd-cc-expiry", message: tr("booking.ccExpiryFormat") };
  }
  const expMonth = Number(expMatch[1]);
  const expYear = 2000 + Number(expMatch[2]);
  const now = new Date();
  if (expYear < now.getFullYear() || (expYear === now.getFullYear() && expMonth < now.getMonth() + 1)) {
    return { valid: false, fieldId: "bd-cc-expiry", message: tr("booking.ccExpiryExpired") };
  }

  if (!/^\d{3,4}$/.test(cleanCvc)) {
    return { valid: false, fieldId: "bd-cc-cvc", message: tr("booking.ccCvcInvalid") };
  }

  return { valid: true };
}

function bindPaymentInputFormatters() {
  const allowNavKey = (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return true;
    return [
      "Backspace",
      "Delete",
      "Tab",
      "Escape",
      "Enter",
      "ArrowLeft",
      "ArrowRight",
      "ArrowUp",
      "ArrowDown",
      "Home",
      "End",
    ].includes(e.key);
  };

  const ccNumber = document.getElementById("bd-cc-number");
  if (ccNumber) {
    ccNumber.addEventListener("keydown", (e) => {
      if (allowNavKey(e)) return;
      if (!/^\d$/.test(e.key)) {
        e.preventDefault();
      }
    });
    ccNumber.addEventListener("input", () => {
      const digits = ccNumber.value.replace(/\D/g, "").slice(0, 19);
      ccNumber.value = digits.replace(/(\d{4})(?=\d)/g, "$1 ");
      ccNumber.setCustomValidity("");
    });
  }

  const ccExpiry = document.getElementById("bd-cc-expiry");
  if (ccExpiry) {
    ccExpiry.addEventListener("keydown", (e) => {
      if (allowNavKey(e)) return;
      if (e.key === "/" && ccExpiry.value.length === 2 && !ccExpiry.value.includes("/")) return;
      if (!/^\d$/.test(e.key)) {
        e.preventDefault();
      }
    });
    ccExpiry.addEventListener("input", (e) => {
      let digits = ccExpiry.value.replace(/\D/g, "").slice(0, 4);
      if (digits.length === 1 && Number(digits[0]) > 1) {
        digits = `0${digits}`;
      }
      if (digits.length > 2) {
        ccExpiry.value = `${digits.slice(0, 2)}/${digits.slice(2, 4)}`;
      } else if (digits.length === 2 && e.inputType !== "deleteContentBackward") {
        ccExpiry.value = `${digits}/`;
      } else {
        ccExpiry.value = digits;
      }
      ccExpiry.setCustomValidity("");
    });
  }

  const ccCvc = document.getElementById("bd-cc-cvc");
  if (ccCvc) {
    ccCvc.addEventListener("keydown", (e) => {
      if (allowNavKey(e)) return;
      if (!/^\d$/.test(e.key)) {
        e.preventDefault();
      }
    });
    ccCvc.addEventListener("input", () => {
      ccCvc.value = ccCvc.value.replace(/\D/g, "").slice(0, 4);
      ccCvc.setCustomValidity("");
    });
  }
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
  }, 4500);
}

function extractErrorMessage(data, fallback) {
  const defaultMsg = fallback || tr("err.generic");
  if (!data) return defaultMsg;
  if (typeof data.detail === "string") return data.detail;
  if (data.detail && typeof data.detail === "object") {
    if (data.detail.message) return data.detail.message;
    if (Array.isArray(data.detail) && data.detail.length > 0) {
      return data.detail.map((err) => err.msg || JSON.stringify(err)).join(" ");
    }
  }
  return defaultMsg;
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
    const error = new Error(extractErrorMessage(data, tr("err.requestFailed", { status: response.status })));
    error.status = response.status;
    error.code = data?.detail?.error || null;
    error.payload = data;
    throw error;
  }

  return data;
}

/**
 * Read a browser File into a compact JPEG data URL (max 960px wide) so SQLite remains fast.
 */
function readImageFileAsDataUrl(file, maxWidth = 960) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error(tr("err.imageRead")));
    reader.onload = () => {
      const rawUrl = reader.result;
      const img = new Image();
      img.onerror = () => resolve(rawUrl);
      img.onload = () => {
        try {
          const scale = img.width > maxWidth ? maxWidth / img.width : 1;
          const canvas = document.createElement("canvas");
          canvas.width = Math.max(1, Math.round(img.width * scale));
          canvas.height = Math.max(1, Math.round(img.height * scale));
          const ctx = canvas.getContext("2d");
          ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
          resolve(canvas.toDataURL("image/jpeg", 0.78));
        } catch (_err) {
          resolve(rawUrl);
        }
      };
      img.src = rawUrl;
    };
    reader.readAsDataURL(file);
  });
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
    const popSignedIn = document.getElementById("popover-signed-in-links");
    if (popSignedIn) popSignedIn.classList.remove("hidden");

    document.getElementById("user-avatar").textContent = getInitials(state.user.name);
    document.getElementById("user-name").textContent = state.user.name;

    const rolePill = document.getElementById("user-role-pill");
    const isAdmin = state.user.role === "admin";
    rolePill.textContent = isAdmin ? tr("nav.roleAdmin") : tr("nav.roleMember");
    rolePill.className = `role-pill role-${state.user.role}`;

    if (isAdmin) {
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
    loadNotifications();
  } else {
    loggedOutEl.classList.remove("hidden");
    loggedInEl.classList.add("hidden");
    const popSignedIn = document.getElementById("popover-signed-in-links");
    if (popSignedIn) popSignedIn.classList.add("hidden");
    adminNavBtn.classList.add("hidden");
    demoSelect.value = "guest";
    document.getElementById("nav-bookings-badge").classList.add("hidden");
    const notifBadge = document.getElementById("notif-badge");
    if (notifBadge) notifBadge.classList.add("hidden");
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
  showToast(tr("auth.signedInToast", { name: state.user.name }), "success");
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
  showToast(tr("auth.loggedOutToast"), "info");
  await refreshCurrentView();
}

function openAuthDialog(defaultTab = "login") {
  const dialog = document.getElementById("auth-dialog");
  setAuthTab(defaultTab);
  hideAlert("auth-feedback");
  dialog.showModal();
}

function setAuthTab(tabName) {
  state.activeAuthTab = tabName;
  document.querySelectorAll(".auth-tab").forEach((btn) => {
    if (btn.dataset.authTab) {
      btn.classList.toggle("active", btn.dataset.authTab === tabName);
    }
  });
  document.getElementById("login-form").classList.toggle("hidden", tabName !== "login");
  document.getElementById("register-form").classList.toggle("hidden", tabName !== "register");
  document.getElementById("auth-dialog-title").textContent =
    tabName === "login" ? tr("auth.loginTitle") : tr("auth.registerTitle");
  hideAlert("auth-feedback");
}

function showAlert(id, message, type = "error") {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = message;
  el.className = `alert alert-${type}`;
  el.classList.remove("hidden");
}

function hideAlert(id) {
  const el = document.getElementById(id);
  if (!el) return;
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
  } else if (state.activeView === "profile") {
    loadProfileView();
  } else if (state.activeView === "admin") {
    await loadAdminDashboardView();
  }
}

// ---------------------------------------------------------------------------
// Profile & Optional Driver's License Settings View
// ---------------------------------------------------------------------------

function loadProfileView() {
  const guard = document.getElementById("profile-auth-guard");
  const content = document.getElementById("profile-content");
  hideAlert("profile-feedback");

  if (!state.user) {
    guard.classList.remove("hidden");
    content.classList.add("hidden");
    return;
  }

  guard.classList.add("hidden");
  content.classList.remove("hidden");

  const u = state.user;
  document.getElementById("profile-avatar-lg").textContent = getInitials(u.name);
  document.getElementById("profile-display-name").textContent = u.name;
  document.getElementById("profile-display-email").textContent = u.email;
  document.getElementById("profile-role-badge").textContent =
    u.role === "admin" ? tr("profile.roleAdmin") : tr("profile.roleUnified");

  document.getElementById("profile-name-input").value = u.name || "";
  document.getElementById("profile-dl-number").value = u.drivers_license_number || "";
  document.getElementById("profile-dl-file").value = "";

  state.profileLicenseImageData = u.drivers_license_image || null;
  state.profileLicenseImageDirty = false;
  renderProfileLicensePreview();
}

function renderProfileLicensePreview() {
  const badge = document.getElementById("profile-dl-status-badge");
  const previewWrap = document.getElementById("profile-dl-preview-wrap");
  const previewImg = document.getElementById("profile-dl-preview-img");
  const hasLicense = Boolean(
    (state.user && state.user.has_drivers_license) ||
      document.getElementById("profile-dl-number").value.trim() ||
      state.profileLicenseImageData
  );

  if (hasLicense) {
    badge.textContent = tr("profile.dlSaved");
    badge.className = "status-badge status-ACTIVE";
  } else {
    badge.textContent = tr("profile.dlNotAdded");
    badge.className = "status-badge status-PENDING";
  }

  if (state.profileLicenseImageData) {
    previewImg.src = state.profileLicenseImageData;
    previewWrap.classList.remove("hidden");
  } else {
    previewImg.removeAttribute("src");
    previewWrap.classList.add("hidden");
  }
}

async function handleProfileSubmit(event) {
  event.preventDefault();
  hideAlert("profile-feedback");
  if (!state.user) return;

  const payload = {
    name: document.getElementById("profile-name-input").value.trim(),
    drivers_license_number: document.getElementById("profile-dl-number").value.trim() || null,
  };
  if (state.profileLicenseImageDirty) {
    payload.drivers_license_image = state.profileLicenseImageData || null;
  }

  try {
    const updated = await apiFetch("/api/v1/auth/me", {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
    state.user = updated;
    updateAuthUI();
    loadProfileView();
    showAlert("profile-feedback", tr("profile.savedAlert"), "success");
    showToast(tr("profile.updatedToast"), "success");
  } catch (err) {
    showAlert("profile-feedback", err.message, "error");
  }
}

async function handleClearProfileLicense() {
  if (!state.user) return;
  try {
    const updated = await apiFetch("/api/v1/auth/me", {
      method: "PATCH",
      body: JSON.stringify({
        drivers_license_number: null,
        drivers_license_image: null,
      }),
    });
    state.user = updated;
    updateAuthUI();
    loadProfileView();
    showAlert("profile-feedback", tr("profile.clearedAlert"), "warning");
  } catch (err) {
    showAlert("profile-feedback", err.message, "error");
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

  if (location && !state.nearLocation) params.set("location", location);
  if (category) params.set("category", category);
  if (fuel) params.set("fuel_type", fuel);
  if (transmission) params.set("transmission", transmission);
  if (seats) params.set("min_seats", seats);
  if (maxRate) params.set("max_daily_rate", maxRate);
  if (q && !state.nearLocation) params.set("q", q);
  if (start_date && end_date) {
    params.set("start_date", start_date);
    params.set("end_date", end_date);
  }
  if (state.nearLocation) {
    params.set("near_lat", String(state.nearLocation.lat));
    params.set("near_lng", String(state.nearLocation.lng));
  }
  return params;
}

const SWISS_PLACE_FALLBACKS = {
  binningen: { lat: 47.5378, lng: 7.5731, label: "Binningen" },
  riehen: { lat: 47.5854, lng: 7.6499, label: "Riehen" },
  allschwil: { lat: 47.5508, lng: 7.5359, label: "Allschwil" },
  muttenz: { lat: 47.5228, lng: 7.6458, label: "Muttenz" },
  pratteln: { lat: 47.5194, lng: 7.6939, label: "Pratteln" },
  liestal: { lat: 47.4846, lng: 7.7345, label: "Liestal" },
  oberwil: { lat: 47.5141, lng: 7.5542, label: "Oberwil" },
  therwil: { lat: 47.4981, lng: 7.5544, label: "Therwil" },
  reinach: { lat: 47.4939, lng: 7.5916, label: "Reinach" },
  birsfelden: { lat: 47.5535, lng: 7.6248, label: "Birsfelden" },
  aarau: { lat: 47.3925, lng: 8.0442, label: "Aarau" },
  olten: { lat: 47.3500, lng: 7.9033, label: "Olten" },
  winterthur: { lat: 47.4988, lng: 8.7237, label: "Winterthur" },
  zug: { lat: 47.1662, lng: 8.5155, label: "Zug" },
  baden: { lat: 47.4733, lng: 8.3059, label: "Baden" },
  uster: { lat: 47.3471, lng: 8.7209, label: "Uster" },
  bern: { lat: 46.9480, lng: 7.4474, label: "Bern" },
  luzern: { lat: 47.0502, lng: 8.3093, label: "Luzern" },
  lucerne: { lat: 47.0502, lng: 8.3093, label: "Lucerne" },
  "st. gallen": { lat: 47.4245, lng: 9.3767, label: "St. Gallen" },
  geneva: { lat: 46.2044, lng: 6.1432, label: "Geneva" },
  genf: { lat: 46.2044, lng: 6.1432, label: "Genf" },
  lausanne: { lat: 46.5197, lng: 6.6323, label: "Lausanne" },
  lugano: { lat: 46.0037, lng: 8.9511, label: "Lugano" },
  basel: { lat: 47.5596, lng: 7.5886, label: "Basel" },
  zurich: { lat: 47.3769, lng: 8.5417, label: "Zurich" },
  "zürich": { lat: 47.3769, lng: 8.5417, label: "Zürich" },
};

async function resolvePlaceToCoords(rawQuery) {
  const cleaned = String(rawQuery || "").trim();
  if (!cleaned) return null;
  const key = cleaned.toLowerCase();
  if (SWISS_PLACE_FALLBACKS[key]) {
    return { ...SWISS_PLACE_FALLBACKS[key] };
  }
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 3500);
    const resp = await fetch(
      `https://nominatim.openstreetmap.org/search?format=json&limit=1&countrycodes=ch&q=${encodeURIComponent(cleaned)}`,
      { headers: { Accept: "application/json" }, signal: controller.signal }
    );
    clearTimeout(timer);
    if (resp.ok) {
      const results = await resp.json();
      if (Array.isArray(results) && results.length > 0) {
        const hit = results[0];
        const shortLabel = (hit.display_name || cleaned).split(",")[0].trim() || cleaned;
        return { lat: Number(hit.lat), lng: Number(hit.lon), label: shortLabel };
      }
    }
  } catch (_err) {
    // Network / rate-limit fallback handled gracefully
  }
  return null;
}

// ---------------------------------------------------------------------------
// Interactive Leaflet Maps (Airbnb-Style Explore Map + Car Pickup Map)
// ---------------------------------------------------------------------------

function initExploreMapIfNeeded() {
  if (state.exploreMap || typeof L === "undefined") return;
  const mapEl = document.getElementById("explore-map");
  if (!mapEl) return;

  state.exploreMap = L.map(mapEl, {
    zoomControl: true,
    scrollWheelZoom: false,
  }).setView([46.8182, 8.2275], 8);

  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "&copy; OpenStreetMap contributors",
    maxZoom: 19,
  }).addTo(state.exploreMap);
}

function renderExploreMap(vehicles, days) {
  initExploreMapIfNeeded();
  if (!state.exploreMap || typeof L === "undefined") return;

  // Clear existing pins
  state.exploreMarkers.forEach((marker) => state.exploreMap.removeLayer(marker));
  state.exploreMarkers.clear();
  if (state.searchOriginMarker) {
    state.exploreMap.removeLayer(state.searchOriginMarker);
    state.searchOriginMarker = null;
  }

  const bounds = [];
  if (state.nearLocation) {
    const originIcon = L.divIcon({
      className: "search-origin-wrapper",
      html: `<div class="search-origin-pin" title="${escapeHtml(state.nearLocation.label)}"></div>`,
      iconSize: [18, 18],
      iconAnchor: [9, 9],
    });
    state.searchOriginMarker = L.marker([state.nearLocation.lat, state.nearLocation.lng], { icon: originIcon })
      .addTo(state.exploreMap)
      .bindPopup(`<strong>📍 ${escapeHtml(state.nearLocation.label)}</strong>`);
    bounds.push([state.nearLocation.lat, state.nearLocation.lng]);
  }
  vehicles.forEach((v) => {
    const lat = Number(v.latitude);
    const lng = Number(v.longitude);
    if (Number.isNaN(lat) || Number.isNaN(lng)) return;

    const priceLabel =
      days > 0 ? `CHF ${Math.round(Number(v.daily_rate_chf) * days)}` : `CHF ${Math.round(Number(v.daily_rate_chf))}`;

    const icon = L.divIcon({
      className: "price-pin-wrapper",
      html: `<div class="price-pin" data-pin-id="${v.vehicle_id}">${priceLabel}</div>`,
      iconSize: [74, 32],
      iconAnchor: [37, 16],
    });

    const marker = L.marker([lat, lng], { icon }).addTo(state.exploreMap);
    const popupHtml = `
      <div class="map-popup-card">
        ${v.image_url ? `<img class="map-popup-img" src="${escapeHtml(v.image_url)}" alt="${escapeHtml(v.make)} ${escapeHtml(v.model)}" />` : ""}
        <div class="map-popup-body">
          <p class="map-popup-title">${escapeHtml(v.make)} ${escapeHtml(v.model)}</p>
          <p class="map-popup-addr">📍 ${escapeHtml(v.pickup_address || v.location)}</p>
          <div class="map-popup-footer">
            <strong>${formatCHF(v.daily_rate_chf)}${escapeHtml(tr("explore.perDayShort"))}</strong>
            <button type="button" class="btn btn-primary btn-sm" data-popup-book="${v.vehicle_id}">${escapeHtml(tr("explore.reserve"))}</button>
          </div>
        </div>
      </div>
    `;
    marker.bindPopup(popupHtml, { maxWidth: 250, closeButton: true });
    marker.on("popupopen", (e) => {
      const btn = e.popup.getElement()?.querySelector("[data-popup-book]");
      if (btn) {
        btn.addEventListener("click", () => {
          state.exploreMap.closePopup();
          openBookingDialog(Number(btn.dataset.popupBook));
        });
      }
    });

    state.exploreMarkers.set(v.vehicle_id, marker);
    bounds.push([lat, lng]);
  });

  if (bounds.length === 1) {
    state.exploreMap.setView(bounds[0], 14, { animate: true });
  } else if (bounds.length > 1) {
    state.exploreMap.fitBounds(bounds, { padding: [44, 44], maxZoom: 13 });
  }

  setTimeout(() => {
    if (state.exploreMap) state.exploreMap.invalidateSize();
  }, 120);
}

function highlightMapPin(vehicleId, isHighlighted) {
  const marker = state.exploreMarkers.get(vehicleId);
  if (!marker) return;
  const el = marker.getElement()?.querySelector(".price-pin");
  if (el) el.classList.toggle("active", isHighlighted);
  if (isHighlighted && marker.setZIndexOffset) {
    marker.setZIndexOffset(500);
  } else if (marker.setZIndexOffset) {
    marker.setZIndexOffset(0);
  }
}

function renderVehicleDetailMap(vehicle) {
  if (typeof L === "undefined") return;
  const mapEl = document.getElementById("vehicle-detail-map");
  if (!mapEl) return;

  const lat = Number(vehicle.latitude || 47.5596);
  const lng = Number(vehicle.longitude || 7.5886);

  if (!state.detailMap) {
    state.detailMap = L.map(mapEl, {
      zoomControl: true,
      scrollWheelZoom: false,
    }).setView([lat, lng], 14);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19,
    }).addTo(state.detailMap);
  } else {
    state.detailMap.setView([lat, lng], 14);
  }

  if (state.detailMarker) {
    state.detailMap.removeLayer(state.detailMarker);
  }

  const pinIcon = L.divIcon({
    className: "price-pin-wrapper",
    html: `<div class="price-pin active">🚗 ${escapeHtml(vehicle.make)}</div>`,
    iconSize: [96, 32],
    iconAnchor: [48, 16],
  });

  state.detailMarker = L.marker([lat, lng], { icon: pinIcon })
    .addTo(state.detailMap)
    .bindPopup(`<strong>${escapeHtml(vehicle.make)} ${escapeHtml(vehicle.model)}</strong><br/>${escapeHtml(vehicle.pickup_address || vehicle.location)}`);

  setTimeout(() => {
    if (state.detailMap) {
      state.detailMap.invalidateSize();
      state.detailMap.setView([lat, lng], 14);
    }
  }, 150);
}

function updateActiveFiltersIndicator() {
  const ids = ["filter-q", "filter-location", "filter-category", "filter-fuel", "filter-transmission", "filter-seats", "filter-max-rate"];
  const count = ids.reduce((acc, id) => acc + (document.getElementById(id)?.value.trim() ? 1 : 0), 0);
  const badge = document.getElementById("active-filters-count");
  if (badge) {
    badge.textContent = String(count);
    badge.classList.toggle("hidden", count === 0);
  }

  const selectedLoc = (document.getElementById("filter-location")?.value || "").toLowerCase();
  document.querySelectorAll("[data-city-chip]").forEach((chip) => {
    chip.classList.toggle("active", chip.dataset.cityChip.toLowerCase() === selectedLoc);
  });
}

async function fetchAndRenderVehicles() {
  const grid = document.getElementById("vehicles-grid");
  const summary = document.getElementById("results-summary");
  const datesBadge = document.getElementById("active-dates-badge");
  updateActiveFiltersIndicator();

  const { start_date, end_date } = state.searchDates;
  const days = calcDaysBetween(start_date, end_date);

  if (start_date && end_date && days > 0) {
    datesBadge.textContent = `${start_date} → ${end_date} (${days} ${dayUnit(days)})`;
    datesBadge.classList.remove("hidden");
  } else {
    datesBadge.classList.add("hidden");
  }

  try {
    const params = buildVehicleQueryParams();
    const qs = params.toString();
    let vehicles = await apiFetch(`/api/v1/vehicles${qs ? `?${qs}` : ""}`);

    // If a free-text search (e.g., "Binningen") had no exact text match, geocode it & show nearest cars
    const rawFilterQ = (document.getElementById("filter-q")?.value || "").trim();
    if (vehicles.length === 0 && rawFilterQ && !state.nearLocation) {
      const coords = await resolvePlaceToCoords(rawFilterQ);
      if (coords) {
        state.nearLocation = coords;
        const nearParams = buildVehicleQueryParams();
        nearParams.delete("q");
        nearParams.delete("location");
        vehicles = await apiFetch(`/api/v1/vehicles?${nearParams.toString()}`);
      }
    }
    state.vehicles = vehicles;

    summary.textContent =
      vehicles.length === 1 ? tr("explore.oneCar") : tr("explore.nCars", { count: vehicles.length });

    const nearBanner = document.getElementById("near-search-banner");
    const nearText = document.getElementById("near-search-text");
    if (nearBanner && nearText) {
      if (state.nearLocation) {
        nearText.textContent = tr("explore.nearBanner", { place: state.nearLocation.label });
        nearBanner.classList.remove("hidden");
      } else {
        nearBanner.classList.add("hidden");
      }
    }

    renderExploreMap(vehicles, days);

    if (vehicles.length === 0) {
      grid.innerHTML = `
        <div class="empty-state" style="grid-column: 1 / -1;">
          <h3>${escapeHtml(tr("explore.noCarsTitle"))}</h3>
          <p>${escapeHtml(tr("explore.noCarsDesc"))}</p>
          <button type="button" class="btn btn-outline btn-sm" id="btn-inline-reset">${escapeHtml(tr("explore.resetFilters"))}</button>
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
            ? `<span class="price-trip-total">${escapeHtml(tr("explore.totalPrice", { price: formatCHF(v.daily_rate_chf * days) }))}</span>`
            : `<span class="card-cta-hint">${escapeHtml(tr("explore.reserveArrow"))}</span>`;
        const isOwnCar = state.user && state.user.user_id === v.owner_id;
        const ratingVal = Number(v.rating || 5.0).toFixed(1);
        const mediaHtml = v.image_url
          ? `<img src="${escapeHtml(v.image_url)}" alt="${escapeHtml(v.make)} ${escapeHtml(v.model)}" loading="lazy" onerror="this.remove();" />`
          : art.svg;
        const catLabel = trVal("cat", v.category);
        const transLabel = trVal("trans", v.transmission);
        const cardAria = tr("explore.cardAria", {
          make: v.make,
          model: v.model,
          location: v.location,
          price: formatCHF(v.daily_rate_chf),
        });
        return `
          <article class="vehicle-card" tabindex="0" role="button" data-open-booking="${v.vehicle_id}" aria-label="${escapeHtml(cardAria)}">
            <div class="vehicle-thumb" style="background: ${art.bg};">
              <span class="thumb-badge">${v.rating >= 4.9 ? escapeHtml(tr("explore.guestFavorite")) : escapeHtml(catLabel)}</span>
              ${mediaHtml}
            </div>
            <div class="vehicle-card-body">
              <div class="vehicle-title-row">
                <h3>${escapeHtml(v.make)} ${escapeHtml(v.model)}</h3>
                <span class="vehicle-rating">★ ${ratingVal}</span>
              </div>
              <p class="vehicle-meta-line">
                📍 ${escapeHtml(v.pickup_address || v.location)}${v.distance_km !== null && v.distance_km !== undefined ? `<span class="distance-badge">${escapeHtml(tr("explore.distanceAway", { km: v.distance_km }))}</span>` : ""}${isOwnCar ? ` · <strong>${escapeHtml(tr("explore.yourCar"))}</strong>` : ""}
              </p>
              <div class="vehicle-specs-inline">
                <span>${escapeHtml(catLabel)}</span> · <span>${escapeHtml(transLabel)}</span> · <span>${escapeHtml(tr("explore.seatsCount", { count: v.seats }))}</span>
              </div>
              <div class="vehicle-card-footer">
                <span class="price-daily">${formatCHF(v.daily_rate_chf)} <span>${escapeHtml(tr("explore.perDay"))}</span></span>
                ${totalLine}
              </div>
            </div>
          </article>
        `;
      })
      .join("");

    grid.querySelectorAll("[data-open-booking]").forEach((card) => {
      const vid = Number(card.dataset.openBooking);
      card.addEventListener("click", () => openBookingDialog(vid));
      card.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          openBookingDialog(vid);
        }
      });
      card.addEventListener("mouseenter", () => highlightMapPin(vid, true));
      card.addEventListener("mouseleave", () => highlightMapPin(vid, false));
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
  state.nearLocation = null;
  fetchAndRenderVehicles();
}

// ---------------------------------------------------------------------------
// Vehicle Detail & Mock Checkout <dialog>
// ---------------------------------------------------------------------------

function configureCheckoutLicenseSection() {
  const statusBadge = document.getElementById("bd-license-status-badge");
  const savedBox = document.getElementById("bd-license-saved-box");
  const savedText = document.getElementById("bd-license-saved-text");
  const savedThumb = document.getElementById("bd-license-saved-thumb");
  const requiredFields = document.getElementById("bd-license-required-fields");
  const dlNumberInput = document.getElementById("bd-dl-number");
  const dlFileInput = document.getElementById("bd-dl-file");

  state.checkoutLicenseImageData = null;
  dlNumberInput.value = "";
  dlFileInput.value = "";

  if (state.user && state.user.has_drivers_license) {
    statusBadge.textContent = tr("booking.dlFromProfileBadge");
    statusBadge.className = "status-badge status-ACTIVE";
    savedBox.classList.remove("hidden");
    requiredFields.classList.add("hidden");
    dlNumberInput.required = false;

    const parts = [];
    if (state.user.drivers_license_number) parts.push(state.user.drivers_license_number);
    if (state.user.drivers_license_image) parts.push(tr("host.photoUploaded"));
    savedText.textContent = parts.join(" · ") || tr("booking.dlOnFile");

    if (state.user.drivers_license_image) {
      savedThumb.src = state.user.drivers_license_image;
      savedThumb.classList.remove("hidden");
    } else {
      savedThumb.classList.add("hidden");
    }
  } else {
    statusBadge.textContent = tr("booking.dlRequiredBadge");
    statusBadge.className = "status-badge status-PENDING";
    savedBox.classList.add("hidden");
    requiredFields.classList.remove("hidden");
    dlNumberInput.required = Boolean(state.user);
  }
}

function setBookingStep(step) {
  state.bookingStep = step;
  const step1Pane = document.getElementById("bd-step-1");
  const step2Pane = document.getElementById("bd-step-2");
  const ind1 = document.getElementById("step-indicator-1");
  const ind2 = document.getElementById("step-indicator-2");

  if (step1Pane) step1Pane.classList.toggle("hidden", step !== 1);
  if (step2Pane) step2Pane.classList.toggle("hidden", step !== 2);

  if (ind1 && ind2) {
    ind1.classList.toggle("active", step === 1);
    ind1.classList.toggle("done", step === 2);
    ind2.classList.toggle("active", step === 2);
  }

  if (step === 2) {
    const startStr = document.getElementById("bd-start-date").value;
    const endStr = document.getElementById("bd-end-date").value;
    const days = calcDaysBetween(startStr, endStr);
    const total = state.selectedVehicle && days > 0 ? days * Number(state.selectedVehicle.daily_rate_chf) : 0;
    const datesEl = document.getElementById("bd-step2-dates");
    const totalEl = document.getElementById("bd-step2-total");
    if (datesEl) datesEl.textContent = `${startStr} → ${endStr} (${days} ${dayUnit(days)})`;
    if (totalEl) totalEl.textContent = formatCHF(total);
  }
}

function renderBookingModalVehicleDetails() {
  const vehicle = state.selectedVehicle;
  if (!vehicle) return;
  const reviews = state.selectedVehicleReviews || [];
  const bookedRanges = state.selectedVehicleRanges || [];

  document.getElementById("bd-title").textContent = `${vehicle.make} ${vehicle.model} (${vehicle.year})`;
  document.getElementById("bd-subtitle").textContent = tr("booking.subtitle", {
    location: vehicle.location,
    plate: vehicle.license_plate,
    host: vehicle.owner_name || `User #${vehicle.owner_id}`,
  });

  const pickupEl = document.getElementById("bd-pickup-address");
  if (pickupEl) pickupEl.textContent = vehicle.pickup_address || vehicle.location;

  renderModalPhotoCarousel(vehicle);
  renderVehicleReviews(reviews, vehicle.rating);

  document.getElementById("bd-description").textContent =
    vehicle.description || tr("booking.defaultDesc");

  document.getElementById("bd-specs").innerHTML = `
    <div class="spec-cell"><span>${escapeHtml(tr("booking.specDailyRate"))}</span><strong>${formatCHF(vehicle.daily_rate_chf)}</strong></div>
    <div class="spec-cell"><span>${escapeHtml(tr("booking.specCategory"))}</span><strong>${escapeHtml(trVal("cat", vehicle.category))}</strong></div>
    <div class="spec-cell"><span>${escapeHtml(tr("booking.specTransmission"))}</span><strong>${escapeHtml(trVal("trans", vehicle.transmission))}</strong></div>
    <div class="spec-cell"><span>${escapeHtml(tr("booking.specFuel"))}</span><strong>${escapeHtml(trVal("fuel", vehicle.fuel_type))}</strong></div>
    <div class="spec-cell"><span>${escapeHtml(tr("booking.specSeats"))}</span><strong>${escapeHtml(tr("explore.seatsCount", { count: vehicle.seats }))}</strong></div>
    <div class="spec-cell"><span>${escapeHtml(tr("booking.specRating"))}</span><strong>★ ${Number(vehicle.rating || 5).toFixed(1)} (${reviews.length})</strong></div>
  `;

  const availBox = document.getElementById("bd-availability-box");
  const rangesEl = document.getElementById("bd-booked-ranges");
  if (bookedRanges.length === 0) {
    if (availBox) availBox.classList.add("hidden");
  } else {
    if (availBox) availBox.classList.remove("hidden");
    rangesEl.innerHTML = bookedRanges
      .map(
        (r) =>
          `<span class="booked-range-chip">${escapeHtml(r.start_date)} → ${escapeHtml(r.end_date)} (${escapeHtml(r.status === "BLOCKED" ? (r.reason || trVal("status", "BLOCKED")) : trVal("status", r.status))})</span>`
      )
      .join("");
  }
}

function renderBookingSuccessSummary(booking) {
  if (!booking) return;
  document.getElementById("bd-success-summary").innerHTML = `
    <div><strong>${escapeHtml(tr("booking.successBookingId"))}</strong> #${booking.booking_id} (${escapeHtml(trVal("status", booking.status))})</div>
    <div><strong>${escapeHtml(tr("booking.successVehicle"))}</strong> ${escapeHtml(booking.vehicle_name || `Vehicle #${booking.vehicle_id}`)}</div>
    <div><strong>${escapeHtml(tr("booking.successDates"))}</strong> ${escapeHtml(booking.start_date)} → ${escapeHtml(booking.end_date)} (${booking.rental_days} ${escapeHtml(dayUnit(booking.rental_days))})</div>
    <div><strong>${escapeHtml(tr("booking.successTotalSaved"))}</strong> ${formatCHF(booking.total_price_chf)} · <span class="status-badge status-ACTIVE">${escapeHtml(trVal("payment", booking.payment_status))}</span></div>
    <div><strong>${escapeHtml(tr("booking.successLicense"))}</strong> ${escapeHtml(booking.drivers_license_number || tr("booking.successPhotoAttached"))}</div>
    <div><strong>${escapeHtml(tr("booking.successNextStep"))}</strong> ${escapeHtml(tr("booking.successNextStepText", { host: booking.owner_name || tr("booking.theHost") }))}</div>
  `;
}

async function openBookingDialog(vehicleId) {
  const dialog = document.getElementById("booking-dialog");
  hideAlert("bd-feedback");
  hideAlert("bd-overlap-warning");

  // Reset between checkout form and success screen, always start at Step 1
  document.getElementById("bd-checkout-form-wrap").classList.remove("hidden");
  document.getElementById("bd-payment-success").classList.add("hidden");
  state.lastCreatedBooking = null;
  state.calendarPickingEnd = false;
  setBookingStep(1);

  try {
    const [vehicle, bookedRanges, reviews] = await Promise.all([
      apiFetch(`/api/v1/vehicles/${vehicleId}`),
      apiFetch(`/api/v1/vehicles/${vehicleId}/availability`),
      apiFetch(`/api/v1/vehicles/${vehicleId}/reviews`),
    ]);

    state.selectedVehicle = vehicle;
    state.selectedVehicleRanges = bookedRanges;
    state.selectedVehicleReviews = reviews;

    document.getElementById("bd-vehicle-id").value = vehicle.vehicle_id;

    // Multi-Photo Carousel
    const gallery = Array.isArray(vehicle.photos) && vehicle.photos.length > 0
      ? vehicle.photos
      : vehicle.image_url
      ? [vehicle.image_url]
      : [];
    state.modalPhotos = gallery;
    state.modalPhotoIndex = 0;

    renderBookingModalVehicleDetails();

    // Pre-fill valid future dates and clear mock payment inputs
    const today = getTodayIso();
    const startInput = document.getElementById("bd-start-date");
    const endInput = document.getElementById("bd-end-date");
    const defaultStart =
      state.searchDates.start_date && state.searchDates.start_date >= today
        ? state.searchDates.start_date
        : addDaysIso(today, 1);
    const defaultEnd =
      state.searchDates.end_date && state.searchDates.end_date > defaultStart
        ? state.searchDates.end_date
        : addDaysIso(defaultStart, 2);

    startInput.min = today;
    startInput.value = defaultStart;
    endInput.min = addDaysIso(defaultStart, 1);
    endInput.value = defaultEnd;
    const startDateObj = new Date(`${startInput.value}T00:00:00`);
    if (!Number.isNaN(startDateObj.getTime())) {
      state.calendarMonth = new Date(startDateObj.getFullYear(), startDateObj.getMonth(), 1);
    }
    document.getElementById("bd-notes").value = "";

    document.getElementById("bd-cc-name").value = state.user ? state.user.name : "";
    document.getElementById("bd-cc-number").value = "";
    document.getElementById("bd-cc-expiry").value = "";
    document.getElementById("bd-cc-cvc").value = "";

    configureCheckoutLicenseSection();
    updateBookingLiveCalculation();
    renderAvailabilityCalendar();
    dialog.showModal();
    renderVehicleDetailMap(vehicle);
  } catch (err) {
    showToast(err.message, "error");
  }
}

function updateBookingLiveCalculation() {
  const vehicle = state.selectedVehicle;
  if (!vehicle) return;

  const today = getTodayIso();
  const startInput = document.getElementById("bd-start-date");
  const endInput = document.getElementById("bd-end-date");
  const startStr = startInput.value;
  const endStr = endInput.value;
  const formulaEl = document.getElementById("bd-price-formula");
  const subtotalEl = document.getElementById("bd-price-subtotal");
  const totalEl = document.getElementById("bd-price-total");
  const submitBtn = document.getElementById("bd-submit-btn");
  const nextBtn = document.getElementById("bd-next-step-btn");

  startInput.min = today;
  endInput.min = addDaysIso(startStr && startStr >= today ? startStr : today, 1);

  hideAlert("bd-overlap-warning");

  const isPastStart = Boolean(startStr && startStr < today);
  const days = !isPastStart ? calcDaysBetween(startStr, endStr) : 0;
  const total = days > 0 ? days * Number(vehicle.daily_rate_chf) : 0;

  if (!state.user) {
    submitBtn.textContent = tr("booking.loginCheckout");
    if (nextBtn) nextBtn.textContent = tr("booking.loginToContinue");
  } else if (days > 0) {
    submitBtn.textContent = tr("booking.payAndReserve", { total: formatCHF(total) });
    if (nextBtn) nextBtn.textContent = tr("booking.continueWithTotal", { total: formatCHF(total) });
  } else {
    submitBtn.textContent = tr("booking.confirmPay");
    if (nextBtn) nextBtn.textContent = tr("booking.continueCheckout");
  }

  if (isPastStart) {
    formulaEl.textContent = tr("booking.pastDateFormula");
    subtotalEl.textContent = "—";
    totalEl.textContent = "CHF 0.00";
    showAlert("bd-overlap-warning", tr("booking.pastDateError", { today }), "error");
    if (nextBtn) nextBtn.disabled = true;
    return;
  }

  if (days <= 0) {
    formulaEl.textContent = tr("booking.invalidDateRange");
    subtotalEl.textContent = "—";
    totalEl.textContent = "CHF 0.00";
    if (nextBtn) nextBtn.disabled = false;
    return;
  }

  if (nextBtn) nextBtn.disabled = false;

  formulaEl.textContent = `${formatCHF(vehicle.daily_rate_chf)} × ${days} ${dayUnit(days)}`;
  subtotalEl.textContent = formatCHF(total);
  totalEl.textContent = formatCHF(total);

  if (state.user && state.user.user_id === vehicle.owner_id) {
    showAlert("bd-overlap-warning", tr("booking.selfBookingWarn"), "warning");
    return;
  }

  const conflict = state.selectedVehicleRanges.find((r) =>
    rangesOverlap(startStr, endStr, r.start_date, r.end_date)
  );
  if (conflict) {
    showAlert(
      "bd-overlap-warning",
      tr("booking.conflictWarn", { start: conflict.start_date, end: conflict.end_date }),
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
    showToast(tr("booking.loginRequiredToast"), "info");
    return;
  }

  const needsLicense = !state.user.has_drivers_license;
  const dlNumber = document.getElementById("bd-dl-number").value.trim();
  const dlSaveProfile = document.getElementById("bd-dl-save-profile").checked;

  if (needsLicense && !dlNumber && !state.checkoutLicenseImageData) {
    showAlert("bd-feedback", tr("booking.dlMissingError"), "error");
    return;
  }

  const today = getTodayIso();
  const startDate = document.getElementById("bd-start-date").value;
  const endDate = document.getElementById("bd-end-date").value;
  if (!startDate || startDate < today) {
    showAlert("bd-feedback", tr("booking.pastDateError", { today }), "error");
    setBookingStep(1);
    return;
  }
  if (calcDaysBetween(startDate, endDate) <= 0) {
    showAlert("bd-feedback", tr("booking.invalidDateRange"), "error");
    setBookingStep(1);
    return;
  }

  const cardName = document.getElementById("bd-cc-name").value.trim();
  const cardNumber = document.getElementById("bd-cc-number").value.trim();
  const cardExpiry = document.getElementById("bd-cc-expiry").value.trim();
  const cardCvc = document.getElementById("bd-cc-cvc").value.trim();

  if (!cardName) {
    showAlert("bd-feedback", tr("booking.ccNameRequired"), "error");
    document.getElementById("bd-cc-name").focus();
    return;
  }

  const paymentCheck = validatePaymentFields(cardNumber, cardExpiry, cardCvc);
  if (!paymentCheck.valid) {
    showAlert("bd-feedback", paymentCheck.message, "error");
    const badEl = document.getElementById(paymentCheck.fieldId);
    if (badEl) badEl.focus();
    return;
  }

  const payload = {
    vehicle_id: Number(document.getElementById("bd-vehicle-id").value),
    start_date: startDate,
    end_date: endDate,
    notes: document.getElementById("bd-notes").value.trim() || null,
    drivers_license_number: needsLicense ? dlNumber || null : null,
    drivers_license_image: needsLicense ? state.checkoutLicenseImageData || null : null,
    save_license_to_profile: needsLicense ? dlSaveProfile : false,
    payment_cardholder: cardName,
    payment_card_number: cardNumber,
    payment_expiry: cardExpiry,
    payment_cvc: cardCvc,
  };

  try {
    const booking = await apiFetch("/api/v1/bookings", {
      method: "POST",
      body: JSON.stringify(payload),
    });

    state.lastCreatedBooking = booking;

    // Refresh user profile if license was saved to profile during checkout
    if (payload.save_license_to_profile) {
      await loadCurrentUser();
    }

    // Show the dedicated payment success screen
    document.getElementById("bd-checkout-form-wrap").classList.add("hidden");
    const successEl = document.getElementById("bd-payment-success");
    successEl.classList.remove("hidden");

    renderBookingSuccessSummary(booking);
    showToast(tr("booking.successToast"), "success");

    // Refresh availability ranges inside the modal and main catalog
    state.selectedVehicleRanges = await apiFetch(`/api/v1/vehicles/${payload.vehicle_id}/availability`);
    renderBookingModalVehicleDetails();
    await Promise.all([fetchAndRenderVehicles(), refreshRenterBadge()]);
  } catch (err) {
    const statusPrefix = err.status ? `${err.status} ` : "";
    showAlert("bd-feedback", `${statusPrefix}${err.code || "Error"}: ${err.message}`, "error");
  }
}

// ---------------------------------------------------------------------------
// My Bookings View (Trips as Renter)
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

    const filtered = state.renterStatusFilter
      ? bookings.filter((b) => b.status === state.renterStatusFilter)
      : bookings;

    const listEl = document.getElementById("renter-bookings-list");
    if (filtered.length === 0) {
      listEl.innerHTML = `
        <div class="empty-state" style="grid-column: 1 / -1;">
          <h3>${escapeHtml(tr("trips.noBookingsTitle"))}</h3>
          <p>${escapeHtml(state.renterStatusFilter ? tr("trips.noBookingsStatus", { status: trVal("status", state.renterStatusFilter) }) : tr("trips.noBookingsDefault"))}</p>
        </div>
      `;
      return;
    }

    listEl.innerHTML = filtered
      .map((b) => {
        const canCancel =
          (b.status === "PENDING" || b.status === "CONFIRMED") && !b.handover_checkin_confirmed;
        const canHandover = b.status !== "CANCELLED";
        const canReview = b.status === "COMPLETED" && !b.has_review;
        const unreadPill =
          b.unread_messages_count > 0
            ? ` <span class="unread-chat-pill">${b.unread_messages_count}</span>`
            : "";
        const refundNote =
          b.status === "CANCELLED" && b.cancellation_policy_applied
            ? `<div class="muted-note" style="color:var(--brand-dark);">${escapeHtml(tr("trips.refundLabel"))} <strong>${formatCHF(b.refund_amount_chf)}</strong> — ${escapeHtml(b.cancellation_policy_applied)}</div>`
            : "";
        const handoverLabel =
          b.handover_checkin_confirmed && b.handover_checkout_confirmed
            ? tr("trips.handoverDone")
            : b.handover_checkin_confirmed
            ? tr("trips.handoverIn")
            : tr("trips.handoverProtocol");
        const custodyBadge =
          b.status === "CONFIRMED" && b.handover_checkout_confirmed
            ? `<span class="custody-pill custody-pill-done">${escapeHtml(tr("trips.returnedBadge"))}</span>`
            : b.status === "CONFIRMED" && b.handover_checkout_renter_confirmed && !b.handover_checkout_confirmed
            ? `<span class="custody-pill custody-pill-waiting">${escapeHtml(tr("trips.returnWaitingHostBadge"))}</span>`
            : b.status === "CONFIRMED" && b.handover_checkin_confirmed
            ? `<span class="custody-pill custody-pill-active">${escapeHtml(tr("trips.withYouBadge"))}</span>`
            : b.status === "CONFIRMED" && b.handover_checkin_renter_confirmed
            ? `<span class="custody-pill custody-pill-waiting">${escapeHtml(tr("trips.pickupWaitingHostBadge"))}</span>`
            : "";
        let handoverActionHtml = "";
        if (b.status === "CONFIRMED" && !b.handover_checkin_renter_confirmed && !b.handover_checkin_confirmed) {
          handoverActionHtml = `<button class="btn btn-primary btn-sm" data-open-handover="${b.booking_id}" data-handover-phase="CHECK_IN">${escapeHtml(tr("trips.confirmPickupBtn"))}</button>`;
        } else if (
          b.status === "CONFIRMED" &&
          b.handover_checkin_confirmed &&
          !b.handover_checkout_renter_confirmed &&
          !b.handover_checkout_confirmed
        ) {
          handoverActionHtml = `<button class="btn btn-primary btn-sm" data-open-handover="${b.booking_id}" data-handover-phase="CHECK_OUT">${escapeHtml(tr("trips.returnVehicleBtn"))}</button>`;
        } else if (canHandover) {
          const defaultPhase = b.handover_checkin_confirmed ? "CHECK_OUT" : "CHECK_IN";
          handoverActionHtml = `<button class="btn btn-outline btn-sm" data-open-handover="${b.booking_id}" data-handover-phase="${defaultPhase}">${escapeHtml(handoverLabel)}</button>`;
        }
        return `
          <article class="booking-card">
            <div class="booking-card-top">
              <div>
                <h3>${escapeHtml(b.vehicle_name || `Vehicle #${b.vehicle_id}`)}</h3>
                <span class="muted-note">${escapeHtml(tr("trips.bookingNumber", { id: b.booking_id }))} · ${escapeHtml(b.vehicle_location || "Switzerland")}</span>
              </div>
              <div style="display:flex; flex-direction:column; align-items:flex-end; gap:0.35rem;">
                <span class="status-badge status-${escapeHtml(b.status)}">${escapeHtml(trVal("status", b.status))}</span>
                ${custodyBadge}
              </div>
            </div>
            <div class="booking-meta-grid">
              <div><strong>${escapeHtml(tr("trips.pickupLabel"))}</strong><br/>${escapeHtml(b.start_date)}</div>
              <div><strong>${escapeHtml(tr("trips.returnLabel"))}</strong><br/>${escapeHtml(b.end_date)}</div>
              <div><strong>${escapeHtml(tr("trips.durationLabel"))}</strong><br/>${b.rental_days} ${escapeHtml(dayUnit(b.rental_days))}</div>
              <div>
                <strong>${escapeHtml(tr("trips.totalPriceLabel"))}</strong><br/>
                <strong>${formatCHF(b.total_price_chf)}</strong>
                <span class="muted-note">(${escapeHtml(trVal("payment", b.payment_status || "PAID"))})</span>
              </div>
            </div>
            ${b.notes ? `<p class="booking-notes">"${escapeHtml(b.notes)}"</p>` : ""}
            ${refundNote}
            <div class="muted-note">
              ${escapeHtml(tr("trips.hostLabel"))} <strong>${escapeHtml(b.owner_name || `User #${b.owner_id}`)}</strong>
              ${b.drivers_license_number ? ` · ${escapeHtml(tr("trips.licenseLabel"))} ${escapeHtml(b.drivers_license_number)}` : ""}
            </div>
            <div class="booking-card-footer">
              <div class="booking-card-actions">
                <button class="btn btn-outline btn-sm" data-open-chat="${b.booking_id}">
                  ${escapeHtml(tr("trips.chat"))}${b.messages_count ? ` (${b.messages_count})` : ""}${unreadPill}
                </button>
                ${handoverActionHtml}
                ${
                  canReview
                    ? `<button class="btn btn-primary btn-sm" data-open-review="${b.booking_id}">${escapeHtml(tr("trips.leaveReview"))}</button>`
                    : b.has_review
                    ? `<span class="status-badge status-ACTIVE">${escapeHtml(tr("trips.reviewed"))}</span>`
                    : ""
                }
              </div>
              ${
                canCancel
                  ? `<button class="btn btn-danger-outline btn-sm" data-cancel-booking="${b.booking_id}">${escapeHtml(tr("trips.cancel"))}</button>`
                  : b.status === "CONFIRMED" && b.handover_checkin_confirmed && !b.handover_checkout_confirmed
                  ? `<span class="muted-note">${escapeHtml(tr("trips.inProgress"))}</span>`
                  : `<span class="muted-note">${escapeHtml(tr("trips.finalized"))}</span>`
              }
            </div>
          </article>
        `;
      })
      .join("");

    listEl.querySelectorAll("[data-open-chat]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = bookings.find((b) => b.booking_id === Number(btn.dataset.openChat));
        if (target) openChatDialog(target);
      });
    });

    listEl.querySelectorAll("[data-open-handover]").forEach((btn) => {
      btn.addEventListener("click", () =>
        openHandoverDialog(Number(btn.dataset.openHandover), btn.dataset.handoverPhase || null)
      );
    });

    listEl.querySelectorAll("[data-open-review]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = bookings.find((b) => b.booking_id === Number(btn.dataset.openReview));
        if (target) openReviewDialog(target);
      });
    });

    listEl.querySelectorAll("[data-cancel-booking]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const bookingId = Number(btn.dataset.cancelBooking);
        const msg = tr("trips.cancelConfirm", { id: bookingId });
        if (!window.confirm(msg)) return;
        try {
          const updated = await apiFetch(`/api/v1/bookings/${bookingId}`, {
            method: "PATCH",
            body: JSON.stringify({ status: "CANCELLED" }),
          });
          showToast(
            updated.cancellation_policy_applied
              ? tr("trips.cancelledPolicyToast", { id: bookingId, policy: updated.cancellation_policy_applied })
              : tr("trips.cancelledToast", { id: bookingId }),
            "success"
          );
          await Promise.all([loadRenterBookingsView(), refreshRenterBadge(), loadNotifications()]);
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
      <div class="kpi-label">${escapeHtml(tr("trips.kpiTotal"))}</div>
      <div class="kpi-value">${bookings.length}</div>
      <div class="kpi-sub">${escapeHtml(tr("trips.kpiTotalSub"))}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">${escapeHtml(tr("trips.kpiPending"))}</div>
      <div class="kpi-value">${pending}</div>
      <div class="kpi-sub">${escapeHtml(tr("trips.kpiPendingSub"))}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">${escapeHtml(tr("trips.kpiConfirmed"))}</div>
      <div class="kpi-value">${confirmed}</div>
      <div class="kpi-sub">${escapeHtml(tr("trips.kpiConfirmedSub"))}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">${escapeHtml(tr("trips.kpiVolume"))}</div>
      <div class="kpi-value">${formatCHF(totalSpent)}</div>
      <div class="kpi-sub">${escapeHtml(tr("trips.kpiVolumeSub"))}</div>
    </div>
  `;
}

// ---------------------------------------------------------------------------
// Host Dashboard View (Open to ALL Registered Unified Users)
// ---------------------------------------------------------------------------

async function loadHostDashboardView() {
  const guard = document.getElementById("host-auth-guard");
  const onboarding = document.getElementById("host-onboarding-card");
  const content = document.getElementById("host-content");
  const addBtn = document.getElementById("btn-add-vehicle");

  if (!state.user) {
    guard.classList.remove("hidden");
    if (onboarding) onboarding.classList.add("hidden");
    content.classList.add("hidden");
    addBtn.classList.add("hidden");
    return;
  }

  const isHostActivated = Boolean(state.user.is_host) || state.user.role === "admin";
  if (!isHostActivated) {
    guard.classList.add("hidden");
    if (onboarding) onboarding.classList.remove("hidden");
    content.classList.add("hidden");
    addBtn.classList.add("hidden");
    return;
  }

  guard.classList.add("hidden");
  if (onboarding) onboarding.classList.add("hidden");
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
      <div class="kpi-label">${escapeHtml(tr("host.kpiListed"))}</div>
      <div class="kpi-value">${fleet.length}</div>
      <div class="kpi-sub">${escapeHtml(tr("host.kpiListedSub", { active: activeCars, inactive: fleet.length - activeCars }))}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">${escapeHtml(tr("host.kpiPending"))}</div>
      <div class="kpi-value">${pendingReq}</div>
      <div class="kpi-sub">${escapeHtml(tr("host.kpiPendingSub"))}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">${escapeHtml(tr("host.kpiApproved"))}</div>
      <div class="kpi-value">${confirmedTrips}</div>
      <div class="kpi-sub">${escapeHtml(tr("host.kpiApprovedSub"))}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">${escapeHtml(tr("host.kpiRevenue"))}</div>
      <div class="kpi-value">${formatCHF(earnings)}</div>
      <div class="kpi-sub">${escapeHtml(tr("host.kpiRevenueSub"))}</div>
    </div>
  `;
}

function renderHostFleetTable(fleet) {
  const tbody = document.getElementById("host-fleet-tbody");
  if (fleet.length === 0) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center; padding:24px; color:#64748b;">${escapeHtml(tr("host.noVehicles"))}</td></tr>`;
    return;
  }

  tbody.innerHTML = fleet
    .map(
      (v) => `
      <tr>
        <td><strong>#${v.vehicle_id}</strong></td>
        <td>
          <strong>${escapeHtml(v.make)} ${escapeHtml(v.model)}</strong><br/>
          <span class="muted-note">${v.year} · ${escapeHtml(trVal("cat", v.category))}</span>
        </td>
        <td>${escapeHtml(v.location)}<br/><span class="muted-note">${escapeHtml(v.license_plate)}</span></td>
        <td>${escapeHtml(trVal("fuel", v.fuel_type))} · ${escapeHtml(trVal("trans", v.transmission))} · ${escapeHtml(tr("explore.seatsCount", { count: v.seats }))}</td>
        <td><strong>${formatCHF(v.daily_rate_chf)}</strong></td>
        <td>
          <span class="status-badge ${v.is_active ? "status-ACTIVE" : "status-INACTIVE"}">
            ${escapeHtml(trVal("status", v.is_active ? "ACTIVE" : "INACTIVE"))}
          </span>
        </td>
        <td>
          <div class="table-actions">
            <button class="btn btn-outline btn-sm" data-edit-vehicle="${v.vehicle_id}">${escapeHtml(tr("host.edit"))}</button>
            <button class="btn btn-outline btn-sm" data-block-vehicle="${v.vehicle_id}">${escapeHtml(tr("host.blockDates"))}</button>
            <button class="btn btn-outline btn-sm" data-toggle-vehicle="${v.vehicle_id}" data-next-active="${!v.is_active}">
              ${escapeHtml(tr(v.is_active ? "host.deactivate" : "host.activate"))}
            </button>
            <button class="btn btn-danger-outline btn-sm" data-delete-vehicle="${v.vehicle_id}">${escapeHtml(tr("host.delete"))}</button>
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

  tbody.querySelectorAll("[data-block-vehicle]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = fleet.find((item) => item.vehicle_id === Number(btn.dataset.blockVehicle));
      if (target) openBlockDatesDialog(target);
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
        showToast(tr(nextActive ? "host.vehicleActivated" : "host.vehicleDeactivated", { id }), "success");
        await loadHostDashboardView();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  tbody.querySelectorAll("[data-delete-vehicle]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = Number(btn.dataset.deleteVehicle);
      if (!window.confirm(tr("host.deleteConfirm", { id }))) return;
      try {
        await apiFetch(`/api/v1/vehicles/${id}`, { method: "DELETE" });
        showToast(tr("host.vehicleDeleted", { id }), "success");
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
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center; padding:24px; color:#64748b;">${escapeHtml(tr("host.noRequests"))}</td></tr>`;
    return;
  }

  tbody.innerHTML = bookings
    .map((b) => {
      const actions = [];
      const unreadPill =
        b.unread_messages_count > 0
          ? ` <span class="unread-chat-pill">${b.unread_messages_count}</span>`
          : "";
      actions.push(
        `<button class="btn btn-outline btn-sm" data-host-chat="${b.booking_id}">${escapeHtml(tr("trips.chat"))}${b.messages_count ? ` (${b.messages_count})` : ""}${unreadPill}</button>`
      );
      if (b.status !== "CANCELLED") {
        const hostHoPhase =
          b.status === "CONFIRMED" && b.handover_checkin_confirmed && !b.handover_checkout_confirmed
            ? "CHECK_OUT"
            : "CHECK_IN";
        const hostNeedsCheckin = b.status === "CONFIRMED" && b.handover_checkin_renter_confirmed && !b.handover_checkin_host_confirmed;
        const hostNeedsCheckout = b.status === "CONFIRMED" && b.handover_checkout_renter_confirmed && !b.handover_checkout_host_confirmed;
        const hostDoneCheckinWaiting = b.status === "CONFIRMED" && b.handover_checkin_host_confirmed && !b.handover_checkin_confirmed;
        const hostDoneCheckoutWaiting = b.status === "CONFIRMED" && b.handover_checkout_host_confirmed && !b.handover_checkout_confirmed;
        const hostHoBtnClass =
          hostNeedsCheckin || hostNeedsCheckout
            ? "btn btn-primary btn-sm"
            : hostDoneCheckinWaiting || hostDoneCheckoutWaiting
            ? "btn btn-handover-done btn-sm"
            : "btn btn-outline btn-sm";
        const hostHoLabel = hostNeedsCheckin
          ? tr("host.confirmHandoverBtn")
          : hostNeedsCheckout
          ? tr("host.confirmReturnBtn")
          : hostDoneCheckinWaiting
          ? tr("host.handoverDoneWaitingBtn")
          : hostDoneCheckoutWaiting
          ? tr("host.returnDoneWaitingBtn")
          : b.status === "CONFIRMED" && b.handover_checkin_confirmed && !b.handover_checkout_confirmed
          ? tr("host.returnBtn")
          : tr("host.handover");
        actions.push(
          `<button class="${hostHoBtnClass}" data-host-handover="${b.booking_id}" data-handover-phase="${hostHoPhase}">${escapeHtml(hostHoLabel)}</button>`
        );
      }
      if (b.status === "PENDING") {
        actions.push(
          `<button class="btn btn-success btn-sm" data-host-status="CONFIRMED" data-booking-id="${b.booking_id}">${escapeHtml(tr("host.approve"))}</button>`
        );
        actions.push(
          `<button class="btn btn-danger-outline btn-sm" data-host-status="CANCELLED" data-booking-id="${b.booking_id}">${escapeHtml(tr("host.decline"))}</button>`
        );
      } else if (b.status === "CONFIRMED") {
        if (b.handover_checkout_confirmed) {
          actions.push(
            `<button class="btn btn-primary btn-sm" data-host-status="COMPLETED" data-booking-id="${b.booking_id}">${escapeHtml(tr("host.complete"))}</button>`
          );
        }
        if (!b.handover_checkin_confirmed) {
          actions.push(
            `<button class="btn btn-danger-outline btn-sm" data-host-status="CANCELLED" data-booking-id="${b.booking_id}">${escapeHtml(tr("trips.cancel"))}</button>`
          );
        }
      }

      const hostCustodyBadge =
        b.status === "CONFIRMED" && b.handover_checkout_confirmed
          ? `<div style="margin-top:4px;"><span class="custody-pill custody-pill-done">${escapeHtml(tr("host.returnedBadge"))}</span></div>`
          : b.status === "CONFIRMED" && b.handover_checkout_renter_confirmed && !b.handover_checkout_host_confirmed
          ? `<div style="margin-top:4px;"><span class="custody-pill custody-pill-waiting">${escapeHtml(tr("host.returnPendingBadge"))}</span></div>`
          : b.status === "CONFIRMED" && b.handover_checkout_host_confirmed && !b.handover_checkout_confirmed
          ? `<div style="margin-top:4px;"><span class="custody-pill custody-pill-waiting">${escapeHtml(tr("host.returnWaitingRenterBadge"))}</span></div>`
          : b.status === "CONFIRMED" && b.handover_checkin_confirmed
          ? `<div style="margin-top:4px;"><span class="custody-pill custody-pill-active">${escapeHtml(tr("host.withCustomerBadge"))}</span></div>`
          : b.status === "CONFIRMED" && b.handover_checkin_renter_confirmed && !b.handover_checkin_host_confirmed
          ? `<div style="margin-top:4px;"><span class="custody-pill custody-pill-waiting">${escapeHtml(tr("host.pickupPendingBadge"))}</span></div>`
          : b.status === "CONFIRMED" && b.handover_checkin_host_confirmed && !b.handover_checkin_confirmed
          ? `<div style="margin-top:4px;"><span class="custody-pill custody-pill-waiting">${escapeHtml(tr("host.pickupWaitingRenterBadge"))}</span></div>`
          : "";

      return `
        <tr>
          <td><strong>#${b.booking_id}</strong></td>
          <td>${escapeHtml(b.vehicle_name || `Vehicle #${b.vehicle_id}`)}</td>
          <td>
            <strong>${escapeHtml(b.renter_name || `User #${b.renter_id}`)}</strong><br/>
            <span class="muted-note">${escapeHtml(tr("trips.licenseLabel"))} ${escapeHtml(b.drivers_license_number || (b.drivers_license_image ? tr("host.photoUploaded") : tr("host.none")))}</span>
          </td>
          <td>${escapeHtml(b.start_date)} → ${escapeHtml(b.end_date)}<br/><span class="muted-note">${b.rental_days} ${escapeHtml(dayUnit(b.rental_days))}</span></td>
          <td>
            <strong>${formatCHF(b.total_price_chf)}</strong><br/>
            <span class="muted-note">${escapeHtml(trVal("payment", b.payment_status || "PAID"))}</span>
          </td>
          <td><span class="status-badge status-${escapeHtml(b.status)}">${escapeHtml(trVal("status", b.status))}</span>${hostCustodyBadge}</td>
          <td><div class="table-actions">${actions.join("")}</div></td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll("[data-host-chat]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = bookings.find((item) => item.booking_id === Number(btn.dataset.hostChat));
      if (target) openChatDialog(target);
    });
  });

  tbody.querySelectorAll("[data-host-handover]").forEach((btn) => {
    btn.addEventListener("click", () =>
      openHandoverDialog(Number(btn.dataset.hostHandover), btn.dataset.handoverPhase || null)
    );
  });

  tbody.querySelectorAll("[data-host-status]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const bookingId = Number(btn.dataset.bookingId);
      const nextStatus = btn.dataset.hostStatus;
      if (nextStatus === "CANCELLED") {
        const target = bookings.find((item) => item.booking_id === bookingId);
        const confirmMsg = tr("host.cancelConfirm", {
          id: bookingId,
          amount: formatCHF(target ? target.total_price_chf : 0),
        });
        if (!window.confirm(confirmMsg)) return;
      }
      try {
        await apiFetch(`/api/v1/bookings/${bookingId}`, {
          method: "PATCH",
          body: JSON.stringify({ status: nextStatus }),
        });
        showToast(tr("host.bookingMarked", { id: bookingId, status: trVal("status", nextStatus) }), "success");
        await loadHostDashboardView();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}

// ---------------------------------------------------------------------------
// 1-on-1 Booking Chat <dialog> (No Push Notifications)
// ---------------------------------------------------------------------------

function renderChatHeader(booking) {
  if (!booking || !state.user) return;
  document.getElementById("chat-title").textContent = tr("chat.titleBooking", {
    id: booking.booking_id,
    vehicle: booking.vehicle_name || `Vehicle #${booking.vehicle_id}`,
  });

  const isRenter = state.user.user_id === booking.renter_id;
  const otherParty = isRenter
    ? `${tr("party.Host")}: ${booking.owner_name || `User #${booking.owner_id}`}`
    : `${tr("party.Renter")}: ${booking.renter_name || `User #${booking.renter_id}`}`;
  document.getElementById("chat-subtitle").textContent =
    `${booking.start_date} → ${booking.end_date} · ${trVal("status", booking.status)} · ${otherParty}`;

  const input = document.getElementById("chat-input");
  const sendBtn = document.getElementById("chat-send-btn");
  const isClosed = booking.status === "CANCELLED";
  input.disabled = isClosed;
  sendBtn.disabled = isClosed;
  input.placeholder = isClosed ? tr("chat.placeholderClosed") : tr("chat.placeholder");
}

async function openChatDialog(booking) {
  if (!state.user) {
    openAuthDialog("login");
    return;
  }
  state.activeChatBooking = booking;
  document.getElementById("chat-booking-id").value = booking.booking_id;
  renderChatHeader(booking);

  hideAlert("chat-feedback");
  await loadChatMessages(booking.booking_id);
  document.getElementById("chat-dialog").showModal();
}

async function loadChatMessages(bookingId) {
  const listEl = document.getElementById("chat-messages-list");
  try {
    const messages = await apiFetch(`/api/v1/bookings/${bookingId}/messages`);
    if (messages.length === 0) {
      listEl.innerHTML = `<div class="chat-empty">${escapeHtml(tr("chat.empty"))}</div>`;
      return;
    }

    listEl.innerHTML = messages
      .map((m) => {
        const isMine = state.user && m.sender_id === state.user.user_id;
        return `
          <div class="chat-bubble ${isMine ? "chat-bubble-mine" : "chat-bubble-other"}">
            <div class="chat-bubble-meta">
              <strong>${escapeHtml(m.sender_name || `User #${m.sender_id}`)} (${escapeHtml(trVal("party", m.sender_party || ""))})</strong>
              <span>${escapeHtml(formatTimestamp(m.created_at))}</span>
            </div>
            <div>${escapeHtml(m.content)}</div>
          </div>
        `;
      })
      .join("");
    listEl.scrollTop = listEl.scrollHeight;
  } catch (err) {
    showAlert("chat-feedback", err.message, "error");
  }
}

async function handleChatSubmit(event) {
  event.preventDefault();
  hideAlert("chat-feedback");
  const bookingId = Number(document.getElementById("chat-booking-id").value);
  const input = document.getElementById("chat-input");
  const content = input.value.trim();
  if (!content) return;

  try {
    await apiFetch(`/api/v1/bookings/${bookingId}/messages`, {
      method: "POST",
      body: JSON.stringify({ content }),
    });
    input.value = "";
    await loadChatMessages(bookingId);
    if (state.activeView === "bookings") {
      loadRenterBookingsView();
    } else if (state.activeView === "host") {
      loadHostDashboardView();
    }
  } catch (err) {
    showAlert("chat-feedback", err.message, "error");
  }
}

// ---------------------------------------------------------------------------
// Manual In-Person Handover Protocol <dialog>
// ---------------------------------------------------------------------------

async function openHandoverDialog(bookingId, initialPhase = null) {
  if (!state.user) {
    openAuthDialog("login");
    return;
  }
  hideAlert("ho-feedback");
  state.pendingHandoverPhotos = [];

  try {
    const data = await apiFetch(`/api/v1/bookings/${bookingId}/handover`);
    state.activeHandover = data;
    if (initialPhase === "CHECK_IN" || initialPhase === "CHECK_OUT") {
      state.activeHandoverPhase = initialPhase;
    } else if (data.check_in?.both_confirmed && !data.check_out?.both_confirmed) {
      state.activeHandoverPhase = "CHECK_OUT";
    } else {
      state.activeHandoverPhase = "CHECK_IN";
    }
    document.getElementById("ho-booking-id").value = data.booking_id;

    renderHandoverPhase();
    document.getElementById("handover-dialog").showModal();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderHandoverPhase() {
  const data = state.activeHandover;
  if (!data || !state.user) return;

  document.getElementById("ho-title").textContent = tr("handover.titleBooking", { id: data.booking_id });
  document.getElementById("ho-subtitle").textContent = tr("handover.subtitle", {
    vehicle: data.vehicle_name || tr("host.colVehicle"),
    renter: data.renter_name || `#${data.renter_id}`,
    host: data.owner_name || `#${data.owner_id}`,
  });

  const phaseKey = state.activeHandoverPhase === "CHECK_OUT" ? "check_out" : "check_in";
  const proto = data[phaseKey];

  // Update tabs
  const checkInBtn = document.getElementById("ho-tab-checkin");
  const checkOutBtn = document.getElementById("ho-tab-checkout");
  checkInBtn.classList.toggle("active", state.activeHandoverPhase === "CHECK_IN");
  checkOutBtn.classList.toggle("active", state.activeHandoverPhase === "CHECK_OUT");
  checkInBtn.textContent = `${tr("handover.tabCheckin")}${data.check_in.both_confirmed ? " ✓" : ""}`;
  checkOutBtn.textContent = `${tr("handover.tabCheckout")}${data.check_out.both_confirmed ? " ✓" : ""}`;

  // Renter license info & host manual check
  const licenseTextEl = document.getElementById("ho-renter-license-text");
  const licenseImgEl = document.getElementById("ho-renter-license-img");
  licenseTextEl.textContent =
    data.renter_drivers_license_number ||
    (data.renter_drivers_license_image ? tr("handover.photoProvided") : tr("handover.notOnFile"));
  if (data.renter_drivers_license_image) {
    licenseImgEl.src = data.renter_drivers_license_image;
    licenseImgEl.classList.remove("hidden");
  } else {
    licenseImgEl.classList.add("hidden");
  }

  const isHostOrAdmin = state.user.user_id === data.owner_id || state.user.role === "admin";
  const isRenter = state.user.user_id === data.renter_id;

  const custodyBanner = document.getElementById("ho-custody-banner");
  if (custodyBanner) {
    custodyBanner.classList.remove("hidden", "is-returned");
    if (data.check_out?.both_confirmed) {
      custodyBanner.textContent = tr("handover.custodyReturned");
      custodyBanner.classList.add("is-returned");
    } else if (data.check_in?.both_confirmed) {
      custodyBanner.textContent = isRenter ? tr("handover.custodyWithYou") : tr("handover.custodyWithCustomer");
    } else if (data.booking_status === "CONFIRMED") {
      custodyBanner.textContent = isRenter ? tr("handover.custodyReadyRenter") : tr("handover.custodyReadyHost");
    } else {
      custodyBanner.classList.add("hidden");
    }
  }

  const licenseCheckbox = document.getElementById("ho-license-checked");
  licenseCheckbox.checked = Boolean(proto.license_checked_by_host);
  licenseCheckbox.disabled = !isHostOrAdmin;

  // Dual-party confirmation badges
  const statusEl = document.getElementById("ho-confirm-status");
  statusEl.innerHTML = `
    <div class="handover-confirm-pill ${proto.renter_confirmed ? "confirmed" : ""}">
      <span><strong>${escapeHtml(tr("party.Renter"))} (${escapeHtml(data.renter_name || tr("party.Renter"))}):</strong></span>
      <span>${proto.renter_confirmed ? escapeHtml(tr("handover.confirmed", { time: formatTimestamp(proto.renter_confirmed_at) })) : escapeHtml(tr("handover.pending"))}</span>
    </div>
    <div class="handover-confirm-pill ${proto.host_confirmed ? "confirmed" : ""}">
      <span><strong>${escapeHtml(tr("party.Host"))} (${escapeHtml(data.owner_name || tr("party.Host"))}):</strong></span>
      <span>${proto.host_confirmed ? escapeHtml(tr("handover.confirmed", { time: formatTimestamp(proto.host_confirmed_at) })) : escapeHtml(tr("handover.pending"))}</span>
    </div>
  `;

  // Populate form fields
  document.getElementById("ho-mileage").value = proto.mileage_km !== null && proto.mileage_km !== undefined ? proto.mileage_km : "";
  document.getElementById("ho-notes").value = proto.condition_notes || "";
  document.getElementById("ho-photo-label").value = "";
  document.getElementById("ho-photo-file").value = "";

  // Render photos
  const photosGrid = document.getElementById("ho-photos-grid");
  const allPhotos = proto.photos || [];
  if (allPhotos.length === 0) {
    photosGrid.innerHTML = `<p class="muted-note" style="grid-column:1 / -1; margin:0;">${escapeHtml(tr("handover.noPhotos"))}</p>`;
  } else {
    photosGrid.innerHTML = allPhotos
      .map(
        (p) => `
        <div class="handover-photo-card">
          <img src="${escapeHtml(p.image_data)}" alt="${escapeHtml(p.label)}" />
          <div class="handover-photo-meta">
            <strong>${escapeHtml(p.label)}</strong>
            ${escapeHtml(p.uploaded_by_name)} (${escapeHtml(trVal("party", p.uploaded_by_party))})
          </div>
        </div>
      `
      )
      .join("");
  }

  // Confirm button text & state
  const confirmBtn = document.getElementById("btn-ho-confirm");
  const mySideConfirmed = (isRenter && proto.renter_confirmed) || (isHostOrAdmin && proto.host_confirmed);
  const phaseLabel = tr(state.activeHandoverPhase === "CHECK_IN" ? "handover.phaseCheckin" : "handover.phaseCheckout");
  confirmBtn.disabled = Boolean(mySideConfirmed);
  if (mySideConfirmed) {
    confirmBtn.textContent = tr("handover.confirmedByYou", { phase: phaseLabel });
  } else if (state.activeHandoverPhase === "CHECK_IN") {
    confirmBtn.textContent = isRenter
      ? tr("handover.confirmPickupRenterBtn")
      : tr("handover.confirmPickupHostBtn");
  } else {
    confirmBtn.textContent = isRenter
      ? tr("handover.returnVehicleRenterBtn")
      : tr("handover.returnVehicleHostBtn");
  }
}

async function submitHandoverUpdate({ confirm = false, newPhotos = [] } = {}) {
  if (!state.activeHandover || !state.user) return;
  hideAlert("ho-feedback");

  const bookingId = state.activeHandover.booking_id;
  const phase = state.activeHandoverPhase;
  const isHostOrAdmin =
    state.user.user_id === state.activeHandover.owner_id || state.user.role === "admin";

  const mileageVal = document.getElementById("ho-mileage").value.trim();
  const payload = {
    mileage_km: mileageVal !== "" ? Number(mileageVal) : null,
    condition_notes: document.getElementById("ho-notes").value.trim() || null,
    new_photos: newPhotos,
    confirm,
  };
  if (isHostOrAdmin) {
    payload.license_checked_by_host = document.getElementById("ho-license-checked").checked;
  }

  try {
    const updatedProto = await apiFetch(`/api/v1/bookings/${bookingId}/handover/${phase}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });

    const phaseKey = phase === "CHECK_OUT" ? "check_out" : "check_in";
    state.activeHandover[phaseKey] = updatedProto;
    renderHandoverPhase();

    const phaseLabel = tr(phase === "CHECK_IN" ? "handover.phaseCheckin" : "handover.phaseCheckout");
    if (confirm) {
      showAlert(
        "ho-feedback",
        updatedProto.both_confirmed
          ? tr("handover.bothConfirmedAlert", { phase: phaseLabel })
          : tr("handover.yourConfirmAlert", { phase: phaseLabel }),
        "success"
      );
      showToast(tr("handover.confirmedToast"), "success");
    } else if (newPhotos.length > 0) {
      showAlert("ho-feedback", tr("handover.photoSavedAlert"), "success");
    } else {
      showAlert("ho-feedback", tr("handover.draftSavedAlert"), "success");
    }

    if (state.activeView === "bookings") {
      loadRenterBookingsView();
    } else if (state.activeView === "host") {
      loadHostDashboardView();
    }
  } catch (err) {
    showAlert("ho-feedback", err.message, "error");
  }
}

async function handleHandoverPhotoUpload() {
  const fileInput = document.getElementById("ho-photo-file");
  const file = fileInput.files && fileInput.files[0];
  if (!file) {
    showAlert("ho-feedback", tr("handover.chooseFileWarn"), "warning");
    return;
  }
  const label =
    document.getElementById("ho-photo-label").value.trim() ||
    tr(state.activeHandoverPhase === "CHECK_IN" ? "handover.defaultPhotoCheckin" : "handover.defaultPhotoCheckout");
  try {
    const dataUrl = await readImageFileAsDataUrl(file, 900);
    await submitHandoverUpdate({
      confirm: false,
      newPhotos: [{ label, image_data: dataUrl }],
    });
  } catch (err) {
    showAlert("ho-feedback", err.message, "error");
  }
}

// ---------------------------------------------------------------------------
// Add / Edit Vehicle Dialog
// ---------------------------------------------------------------------------

function openVehicleDialog(vehicle = null) {
  const dialog = document.getElementById("vehicle-dialog");
  hideAlert("vd-feedback");
  state.editingVehicle = vehicle;

  if (vehicle) {
    document.getElementById("vd-title").textContent = tr("vehicle.editTitle", { id: vehicle.vehicle_id });
    document.getElementById("vd-vehicle-id").value = vehicle.vehicle_id;
    document.getElementById("vd-make").value = vehicle.make;
    document.getElementById("vd-model").value = vehicle.model;
    document.getElementById("vd-year").value = vehicle.year;
    document.getElementById("vd-plate").value = vehicle.license_plate;
    document.getElementById("vd-location").value = vehicle.location;
    const pickupInput = document.getElementById("vd-pickup-address");
    if (pickupInput) pickupInput.value = vehicle.pickup_address || "";
    document.getElementById("vd-latitude").value = vehicle.latitude ?? 47.5596;
    document.getElementById("vd-longitude").value = vehicle.longitude ?? 7.5886;
    document.getElementById("vd-category").value = vehicle.category || "Compact";
    document.getElementById("vd-transmission").value = vehicle.transmission;
    document.getElementById("vd-fuel").value = vehicle.fuel_type;
    document.getElementById("vd-seats").value = vehicle.seats;
    document.getElementById("vd-rate").value = vehicle.daily_rate_chf;
    document.getElementById("vd-description").value = vehicle.description || "";
    document.getElementById("vd-active").checked = Boolean(vehicle.is_active);
    document.getElementById("vd-submit-btn").textContent = tr("vehicle.updateBtn");
    state.vehicleFormPhotos = Array.isArray(vehicle.photos)
      ? [...vehicle.photos]
      : vehicle.image_url
      ? [vehicle.image_url]
      : [];
  } else {
    document.getElementById("vd-title").textContent = tr("vehicle.listNewTitle");
    document.getElementById("vehicle-form").reset();
    document.getElementById("vd-vehicle-id").value = "";
    document.getElementById("vd-year").value = 2024;
    document.getElementById("vd-seats").value = 5;
    document.getElementById("vd-latitude").value = 47.5596;
    document.getElementById("vd-longitude").value = 7.5886;
    document.getElementById("vd-active").checked = true;
    document.getElementById("vd-submit-btn").textContent = tr("vehicle.publishBtn");
    state.vehicleFormPhotos = [];
  }
  const photosInput = document.getElementById("vd-photos-file");
  if (photosInput) photosInput.value = "";
  renderVehicleFormPhotos();
  dialog.showModal();
  initVehiclePickerMap(
    Number(document.getElementById("vd-latitude").value || 47.5596),
    Number(document.getElementById("vd-longitude").value || 7.5886)
  );
}

async function handleVehicleFormSubmit(event) {
  event.preventDefault();
  hideAlert("vd-feedback");

  const vehicleId = document.getElementById("vd-vehicle-id").value;
  const latVal = document.getElementById("vd-latitude")?.value;
  const lngVal = document.getElementById("vd-longitude")?.value;
  const payload = {
    make: document.getElementById("vd-make").value.trim(),
    model: document.getElementById("vd-model").value.trim(),
    year: Number(document.getElementById("vd-year").value),
    license_plate: document.getElementById("vd-plate").value.trim(),
    location: document.getElementById("vd-location").value.trim(),
    pickup_address: document.getElementById("vd-pickup-address")?.value.trim() || null,
    latitude: latVal ? Number(latVal) : null,
    longitude: lngVal ? Number(lngVal) : null,
    photos: state.vehicleFormPhotos,
    image_url: state.vehicleFormPhotos.length > 0 ? state.vehicleFormPhotos[0] : null,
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
      showToast(tr("vehicle.updatedToast", { id: vehicleId }), "success");
    } else {
      const created = await apiFetch("/api/v1/vehicles", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      showToast(tr("vehicle.publishedToast", { id: created.vehicle_id }), "success");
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
      <div class="kpi-label">${escapeHtml(tr("admin.kpiUsers"))}</div>
      <div class="kpi-value">${stats.total_users}</div>
      <div class="kpi-sub">${escapeHtml(tr("admin.kpiUsersSub", { active: stats.active_users, members: byRole.user || 0, admins: byRole.admin || 0 }))}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">${escapeHtml(tr("admin.kpiVehicles"))}</div>
      <div class="kpi-value">${stats.total_vehicles}</div>
      <div class="kpi-sub">${escapeHtml(tr("host.kpiListedSub", { active: stats.active_vehicles, inactive: stats.inactive_vehicles }))}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">${escapeHtml(tr("admin.kpiBookings"))}</div>
      <div class="kpi-value">${stats.total_bookings}</div>
      <div class="kpi-sub">${escapeHtml(tr("admin.kpiBookingsSub", { pending: byStatus.PENDING || 0, confirmed: byStatus.CONFIRMED || 0, done: byStatus.COMPLETED || 0 }))}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">${escapeHtml(tr("admin.kpiVolume"))}</div>
      <div class="kpi-value">${formatCHF(stats.total_volume_chf)}</div>
      <div class="kpi-sub">${escapeHtml(tr("admin.kpiVolumeSub", { revenue: formatCHF(stats.confirmed_revenue_chf) }))}</div>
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
            <strong>${escapeHtml(u.name)}</strong> ${isSelf ? `<span class="muted-note">${escapeHtml(tr("admin.you"))}</span>` : ""}<br/>
            <span class="muted-note">${escapeHtml(u.email)}</span>
          </td>
          <td>
            <select class="inline-role-select" data-admin-user-role="${u.user_id}" ${isSelf ? "disabled" : ""}>
              <option value="user" ${u.role === "user" ? "selected" : ""}>${escapeHtml(tr("admin.roleUserUnified"))}</option>
              <option value="admin" ${u.role === "admin" ? "selected" : ""}>${escapeHtml(tr("admin.roleAdminOption"))}</option>
            </select>
          </td>
          <td>
            ${
              u.has_drivers_license
                ? `<span class="status-badge status-ACTIVE">${escapeHtml(u.drivers_license_number || tr("admin.photo"))}</span>`
                : `<span class="muted-note">${escapeHtml(tr("admin.notUploaded"))}</span>`
            }
          </td>
          <td>${escapeHtml(tr("admin.activityStats", { cars: u.vehicles_count, bookings: u.bookings_count }))}</td>
          <td>
            <span class="status-badge ${u.is_active ? "status-ACTIVE" : "status-INACTIVE"}">
              ${escapeHtml(trVal("status", u.is_active ? "ACTIVE" : "DISABLED"))}
            </span>
          </td>
          <td>
            <button
              class="btn ${u.is_active ? "btn-danger-outline" : "btn-success"} btn-sm"
              data-admin-user-toggle="${u.user_id}"
              data-next-active="${!u.is_active}"
              ${isSelf ? "disabled" : ""}
            >
              ${escapeHtml(tr(u.is_active ? "host.deactivate" : "host.activate"))}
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
        showToast(tr("admin.userRoleUpdated", { id: userId, role: sel.value }), "success");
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
        showToast(tr(nextActive ? "admin.userActivated" : "admin.userDeactivated", { id: userId }), "success");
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
            ${escapeHtml(trVal("status", v.is_active ? "ACTIVE" : "INACTIVE"))}
          </span>
        </td>
        <td>
          <div class="table-actions">
            <button class="btn btn-outline btn-sm" data-admin-veh-toggle="${v.vehicle_id}" data-next-active="${!v.is_active}">
              ${escapeHtml(tr(v.is_active ? "host.deactivate" : "host.activate"))}
            </button>
            <button class="btn btn-danger-outline btn-sm" data-admin-veh-delete="${v.vehicle_id}">${escapeHtml(tr("host.delete"))}</button>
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
        showToast(tr(nextActive ? "host.vehicleActivated" : "host.vehicleDeactivated", { id }), "success");
        await loadAdminDashboardView();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  tbody.querySelectorAll("[data-admin-veh-delete]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = Number(btn.dataset.adminVehDelete);
      if (!window.confirm(tr("admin.deleteVehicleConfirm", { id }))) return;
      try {
        await apiFetch(`/api/v1/admin/vehicles/${id}`, { method: "DELETE" });
        showToast(tr("host.vehicleDeleted", { id }), "success");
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
    tbody.innerHTML = `<tr><td colspan="8" style="text-align:center; padding:24px; color:#64748b;">${escapeHtml(tr("admin.noBookingsFilter"))}</td></tr>`;
    return;
  }

  tbody.innerHTML = bookings
    .map((b) => {
      const actions = [];
      if (b.status === "PENDING") {
        actions.push(`<button class="btn btn-success btn-sm" data-admin-bk="${b.booking_id}" data-status="CONFIRMED">${escapeHtml(tr("admin.confirm"))}</button>`);
        actions.push(`<button class="btn btn-danger-outline btn-sm" data-admin-bk="${b.booking_id}" data-status="CANCELLED">${escapeHtml(tr("trips.cancel"))}</button>`);
      } else if (b.status === "CONFIRMED") {
        actions.push(`<button class="btn btn-primary btn-sm" data-admin-bk="${b.booking_id}" data-status="COMPLETED">${escapeHtml(tr("host.complete"))}</button>`);
        actions.push(`<button class="btn btn-danger-outline btn-sm" data-admin-bk="${b.booking_id}" data-status="CANCELLED">${escapeHtml(tr("trips.cancel"))}</button>`);
      }
      return `
        <tr>
          <td><strong>#${b.booking_id}</strong></td>
          <td>${escapeHtml(b.vehicle_name || `Vehicle #${b.vehicle_id}`)}</td>
          <td>${escapeHtml(b.renter_name || `User #${b.renter_id}`)}</td>
          <td>${escapeHtml(b.owner_name || `User #${b.owner_id}`)}</td>
          <td>${escapeHtml(b.start_date)} → ${escapeHtml(b.end_date)} (${b.rental_days}d)</td>
          <td>
            <strong>${formatCHF(b.total_price_chf)}</strong><br/>
            <span class="muted-note">${escapeHtml(trVal("payment", b.payment_status || "PAID"))}</span>
          </td>
          <td><span class="status-badge status-${escapeHtml(b.status)}">${escapeHtml(trVal("status", b.status))}</span></td>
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
        showToast(tr("admin.bookingUpdated", { id: bookingId, status: trVal("status", nextStatus) }), "success");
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

  document.getElementById("btn-open-profile-chip").addEventListener("click", () => switchView("profile"));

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
  document.getElementById("btn-profile-login").addEventListener("click", () => openAuthDialog("login"));
  document.getElementById("btn-admin-login-prompt").addEventListener("click", () => openAuthDialog("login"));

  document.querySelectorAll("[data-auth-tab]").forEach((btn) => {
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
      drivers_license_number: document.getElementById("reg-dl-number").value.trim() || null,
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
      showToast(tr("auth.welcomeToast", { name: state.user.name }), "success");
      await refreshCurrentView();
    } catch (err) {
      showAlert("auth-feedback", err.message, "error");
    }
  });

  // Profile form & optional driver's license photo upload
  document.getElementById("profile-form").addEventListener("submit", handleProfileSubmit);
  document.getElementById("btn-clear-profile-license").addEventListener("click", handleClearProfileLicense);
  document.getElementById("profile-dl-file").addEventListener("change", async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    try {
      state.profileLicenseImageData = await readImageFileAsDataUrl(file, 900);
      state.profileLicenseImageDirty = true;
      renderProfileLicensePreview();
    } catch (err) {
      showAlert("profile-feedback", err.message, "error");
    }
  });
  document.getElementById("btn-profile-clear-dl-img").addEventListener("click", () => {
    state.profileLicenseImageData = null;
    state.profileLicenseImageDirty = true;
    document.getElementById("profile-dl-file").value = "";
    renderProfileLicensePreview();
  });

  // Checkout license photo upload & profile jump button
  document.getElementById("bd-dl-file").addEventListener("change", async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) {
      state.checkoutLicenseImageData = null;
      return;
    }
    try {
      state.checkoutLicenseImageData = await readImageFileAsDataUrl(file, 900);
      document.getElementById("bd-dl-number").required = false;
    } catch (err) {
      showAlert("bd-feedback", err.message, "error");
    }
  });
  document.getElementById("btn-checkout-goto-profile").addEventListener("click", () => {
    document.getElementById("booking-dialog").close();
    switchView("profile");
  });

  // Payment success screen actions
  document.getElementById("btn-success-open-chat").addEventListener("click", () => {
    document.getElementById("booking-dialog").close();
    if (state.lastCreatedBooking) {
      openChatDialog(state.lastCreatedBooking);
    }
  });
  document.getElementById("btn-success-view-bookings").addEventListener("click", () => {
    document.getElementById("booking-dialog").close();
    switchView("bookings");
  });
  document.getElementById("btn-success-close").addEventListener("click", () => {
    document.getElementById("booking-dialog").close();
  });

  // 1-on-1 Chat dialog
  document.getElementById("chat-form").addEventListener("submit", handleChatSubmit);
  document.getElementById("btn-chat-refresh").addEventListener("click", () => {
    const bookingId = Number(document.getElementById("chat-booking-id").value);
    if (bookingId) loadChatMessages(bookingId);
  });

  // Manual Handover Protocol dialog
  document.querySelectorAll("[data-ho-phase]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeHandoverPhase = btn.dataset.hoPhase;
      hideAlert("ho-feedback");
      renderHandoverPhase();
    });
  });
  document.getElementById("handover-form").addEventListener("submit", (e) => {
    e.preventDefault();
    submitHandoverUpdate({ confirm: false });
  });
  document.getElementById("btn-ho-add-photo").addEventListener("click", handleHandoverPhotoUpload);
  document.getElementById("btn-ho-confirm").addEventListener("click", () => {
    submitHandoverUpdate({ confirm: true });
  });

  // Close dialog buttons
  document.querySelectorAll("[data-close-dialog]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const dlg = document.getElementById(btn.dataset.closeDialog);
      if (dlg) dlg.close();
    });
  });

  // Hero search form
  document.getElementById("hero-start-date").addEventListener("change", () => {
    const today = getTodayIso();
    const startVal = document.getElementById("hero-start-date").value;
    const endEl = document.getElementById("hero-end-date");
    endEl.min = addDaysIso(startVal && startVal >= today ? startVal : today, 1);
  });

  document.getElementById("hero-search-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const today = getTodayIso();
    const loc = document.getElementById("hero-location").value.trim();
    const start = document.getElementById("hero-start-date").value;
    const end = document.getElementById("hero-end-date").value;
    const cat = document.getElementById("hero-category").value;

    if (start && start < today) {
      showToast(tr("err.pickupNotPast", { today }), "error");
      return;
    }
    if (end && end <= today) {
      showToast(tr("err.returnFuture"), "error");
      return;
    }
    if (start && end && end <= start) {
      showToast(tr("err.returnAfterPickup"), "error");
      return;
    }

    state.searchDates = { start_date: start, end_date: end };

    const citySelect = document.getElementById("filter-location");
    const matchingOption = Array.from(citySelect.options).find(
      (opt) => opt.value.toLowerCase() === loc.toLowerCase()
    );
    if (matchingOption) {
      state.nearLocation = null;
      citySelect.value = matchingOption.value;
      document.getElementById("filter-q").value = "";
    } else if (loc) {
      const coords = await resolvePlaceToCoords(loc);
      if (coords) {
        state.nearLocation = coords;
        citySelect.value = "";
        document.getElementById("filter-q").value = "";
      } else {
        state.nearLocation = null;
        citySelect.value = "";
        document.getElementById("filter-q").value = loc;
      }
    } else {
      state.nearLocation = null;
      citySelect.value = "";
    }
    document.getElementById("filter-category").value = cat;

    await fetchAndRenderVehicles();
    document.getElementById("vehicle-results-section").scrollIntoView({ behavior: "smooth" });
  });

  // Clear proximity banner button
  const clearNearBtn = document.getElementById("btn-clear-near-search");
  if (clearNearBtn) {
    clearNearBtn.addEventListener("click", () => {
      state.nearLocation = null;
      document.getElementById("hero-location").value = "";
      document.getElementById("filter-q").value = "";
      fetchAndRenderVehicles();
    });
  }

  // Become a Host onboarding modal
  const openBecomeHostBtn = document.getElementById("btn-open-become-host");
  if (openBecomeHostBtn) {
    openBecomeHostBtn.addEventListener("click", () => {
      hideAlert("bh-feedback");
      document.getElementById("become-host-dialog").showModal();
    });
  }
  const confirmBecomeHostBtn = document.getElementById("btn-confirm-become-host");
  if (confirmBecomeHostBtn) {
    confirmBecomeHostBtn.addEventListener("click", async () => {
      hideAlert("bh-feedback");
      try {
        const updatedUser = await apiFetch("/api/v1/auth/become-host", { method: "POST" });
        state.user = updatedUser;
        document.getElementById("become-host-dialog").close();
        showToast(tr("host.activatedToast"), "success");
        await loadHostDashboardView();
      } catch (err) {
        showAlert("bh-feedback", err.message, "error");
      }
    });
  }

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
    state.nearLocation = null;
    searchDebounce = setTimeout(fetchAndRenderVehicles, 260);
  });
  document.getElementById("btn-reset-filters").addEventListener("click", resetExploreFilters);

  // Booking dialog 2-step navigation & form
  document.getElementById("bd-start-date").addEventListener("change", updateBookingLiveCalculation);
  document.getElementById("bd-end-date").addEventListener("change", updateBookingLiveCalculation);
  document.getElementById("booking-form").addEventListener("submit", handleBookingSubmit);

  const nextStepBtn = document.getElementById("bd-next-step-btn");
  if (nextStepBtn) {
    nextStepBtn.addEventListener("click", () => {
      hideAlert("bd-feedback");
      if (!state.user) {
        document.getElementById("booking-dialog").close();
        openAuthDialog("login");
        showToast(tr("booking.loginReserveToast"), "info");
        return;
      }
      const today = getTodayIso();
      const startStr = document.getElementById("bd-start-date").value;
      const endStr = document.getElementById("bd-end-date").value;
      if (!startStr || startStr < today) {
        showAlert("bd-feedback", tr("booking.pastDateError", { today }), "error");
        return;
      }
      if (calcDaysBetween(startStr, endStr) <= 0) {
        showAlert("bd-feedback", tr("booking.invalidDateRange"), "error");
        return;
      }
      setBookingStep(2);
    });
  }

  const backStepBtn = document.getElementById("bd-back-step-btn");
  if (backStepBtn) {
    backStepBtn.addEventListener("click", () => {
      hideAlert("bd-feedback");
      setBookingStep(1);
    });
  }

  // Quick city filter chips
  document.querySelectorAll("[data-city-chip]").forEach((chip) => {
    chip.addEventListener("click", () => {
      const city = chip.dataset.cityChip;
      state.nearLocation = null;
      document.getElementById("filter-location").value = city;
      document.getElementById("hero-location").value = city;
      fetchAndRenderVehicles();
    });
  });

  // Mobile map / list toggle
  const toggleMapBtn = document.getElementById("btn-toggle-map-view");
  if (toggleMapBtn) {
    toggleMapBtn.addEventListener("click", () => {
      const split = document.getElementById("explore-split");
      const showingMap = split.classList.toggle("show-mobile-map");
      toggleMapBtn.textContent = tr(showingMap ? "explore.showList" : "explore.showMap");
      if (showingMap && state.exploreMap) {
        setTimeout(() => state.exploreMap.invalidateSize(), 120);
      }
    });
  }

  // Close account popover when navigating from it
  const closeAccountPopover = () => {
    const pop = document.getElementById("account-popover");
    if (pop && typeof pop.hidePopover === "function") {
      try { pop.hidePopover(); } catch (_e) {}
    }
  };
  document.getElementById("btn-open-profile-chip").addEventListener("click", closeAccountPopover);
  document.getElementById("btn-logout").addEventListener("click", closeAccountPopover);
  document.getElementById("demo-account-select").addEventListener("change", closeAccountPopover);

  // Language switcher buttons (navbar pill + account popover select)
  document.querySelectorAll("[data-lang-btn]").forEach((btn) => {
    btn.addEventListener("click", () => handleLanguageChange(btn.dataset.langBtn));
  });
  const popLangSelect = document.getElementById("popover-lang-select");
  if (popLangSelect) {
    popLangSelect.addEventListener("change", (e) => {
      handleLanguageChange(e.target.value);
      closeAccountPopover();
    });
  }

  // Modern Web Guidance: Light-dismiss fallback for <dialog closedby="any">
  if (!("closedBy" in HTMLDialogElement.prototype)) {
    const outside = (e, dlg) => {
      const r = dlg.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    document.querySelectorAll('dialog[closedby="any"]').forEach((dlg) => {
      let pressedOutside = false;
      dlg.addEventListener("pointerdown", (e) => { pressedOutside = outside(e, dlg); });
      dlg.addEventListener("pointerup", (e) => { if (pressedOutside && outside(e, dlg)) dlg.close(); });
    });
  }
  document.querySelectorAll("dialog").forEach((dlg) => {
    dlg.addEventListener("close", () => { dlg.returnValue = ""; });
  });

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

  // New Feature Event Bindings: Calendar, Reviews, Block Dates, Notifications, Photos & Geocoding
  const calPrev = document.getElementById("cal-prev-month");
  const calNext = document.getElementById("cal-next-month");
  if (calPrev) {
    calPrev.addEventListener("click", () => {
      const now = new Date();
      const minMonth = new Date(now.getFullYear(), now.getMonth(), 1);
      const prevMonth = new Date(state.calendarMonth.getFullYear(), state.calendarMonth.getMonth() - 1, 1);
      if (prevMonth < minMonth) return;
      state.calendarMonth = prevMonth;
      renderAvailabilityCalendar();
    });
  }
  if (calNext) {
    calNext.addEventListener("click", () => {
      state.calendarMonth = new Date(state.calendarMonth.getFullYear(), state.calendarMonth.getMonth() + 1, 1);
      renderAvailabilityCalendar();
    });
  }
  document.getElementById("bd-start-date").addEventListener("change", renderAvailabilityCalendar);
  document.getElementById("bd-end-date").addEventListener("change", renderAvailabilityCalendar);
  const blkStart = document.getElementById("blk-start-date");
  if (blkStart) {
    blkStart.addEventListener("change", () => {
      const today = getTodayIso();
      const endEl = document.getElementById("blk-end-date");
      if (endEl) endEl.min = addDaysIso(blkStart.value && blkStart.value >= today ? blkStart.value : today, 1);
    });
  }
  bindPaymentInputFormatters();

  // Star rating picker & review form
  document.querySelectorAll("#rv-star-picker .star-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const val = Number(btn.dataset.star);
      document.getElementById("rv-rating").value = String(val);
      document.querySelectorAll("#rv-star-picker .star-btn").forEach((b) => {
        b.classList.toggle("active", Number(b.dataset.star) <= val);
      });
    });
  });
  const reviewForm = document.getElementById("review-form");
  if (reviewForm) reviewForm.addEventListener("submit", handleReviewSubmit);

  // Host Block Dates form
  const blockDatesForm = document.getElementById("block-dates-form");
  if (blockDatesForm) blockDatesForm.addEventListener("submit", handleBlockDatesSubmit);

  // Notifications Bell & Mark All Read
  const notifBtn = document.getElementById("btn-notifications");
  if (notifBtn) notifBtn.addEventListener("click", loadNotifications);
  const markAllNotifsBtn = document.getElementById("btn-mark-all-notifs-read");
  if (markAllNotifsBtn) {
    markAllNotifsBtn.addEventListener("click", async () => {
      try {
        await apiFetch("/api/v1/notifications/read-all", { method: "POST" });
        await loadNotifications();
      } catch (_e) {}
    });
  }

  // Host Multi-Photo Upload & Nominatim Address Geocoding
  const vdPhotosInput = document.getElementById("vd-photos-file");
  if (vdPhotosInput) {
    vdPhotosInput.addEventListener("change", async (e) => {
      const files = Array.from(e.target.files || []);
      for (const file of files) {
        try {
          const dataUrl = await readImageFileAsDataUrl(file, 960);
          state.vehicleFormPhotos.push(dataUrl);
        } catch (err) {
          showAlert("vd-feedback", err.message, "error");
        }
      }
      renderVehicleFormPhotos();
    });
  }
  const geocodeBtn = document.getElementById("btn-vd-geocode");
  if (geocodeBtn) geocodeBtn.addEventListener("click", geocodePickupAddress);

  // Admin sub-tabs and actions
  document.querySelectorAll("[data-admin-tab]").forEach((btn) => {
    btn.addEventListener("click", () => setAdminSubtab(btn.dataset.adminTab));
  });
  document.getElementById("admin-booking-status-filter").addEventListener("change", loadAdminDashboardView);
  document.getElementById("btn-admin-refresh").addEventListener("click", loadAdminDashboardView);
  document.getElementById("btn-admin-reset").addEventListener("click", async () => {
    if (!window.confirm(tr("admin.resetConfirm"))) {
      return;
    }
    try {
      await apiFetch("/api/v1/reset", { method: "POST" });
      showToast(tr("admin.resetToast"), "info");
      await loginWithCredentials("admin@easydrive.ch", DEMO_PASSWORDS["admin@easydrive.ch"]);
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}

// ---------------------------------------------------------------------------
// 1. Multi-Photo Carousel & Host Photo Uploads
// ---------------------------------------------------------------------------

function renderModalPhotoCarousel(vehicle) {
  const art = vehicleIllustration(vehicle.category, vehicle.fuel_type);
  const banner = document.getElementById("bd-illustration");
  if (!banner) return;
  banner.style.background = art.bg;

  const photos = state.modalPhotos || [];
  if (photos.length === 0) {
    banner.innerHTML = art.svg;
    return;
  }

  const idx = ((state.modalPhotoIndex % photos.length) + photos.length) % photos.length;
  state.modalPhotoIndex = idx;
  const navHtml =
    photos.length > 1
      ? `
      <button type="button" class="carousel-btn carousel-prev" id="bd-car-prev" aria-label="${escapeHtml(tr("booking.prevPhoto"))}">&lsaquo;</button>
      <button type="button" class="carousel-btn carousel-next" id="bd-car-next" aria-label="${escapeHtml(tr("booking.nextPhoto"))}">&rsaquo;</button>
      <div class="carousel-dots">
        ${photos.map((_, i) => `<span class="carousel-dot ${i === idx ? "active" : ""}"></span>`).join("")}
      </div>
    `
      : "";

  banner.innerHTML = `
    <img src="${escapeHtml(photos[idx])}" alt="${escapeHtml(vehicle.make)} ${escapeHtml(vehicle.model)} photo ${idx + 1}" onerror="this.remove();" />
    ${navHtml}
  `;

  const prev = document.getElementById("bd-car-prev");
  const next = document.getElementById("bd-car-next");
  if (prev) prev.addEventListener("click", () => { state.modalPhotoIndex -= 1; renderModalPhotoCarousel(vehicle); });
  if (next) next.addEventListener("click", () => { state.modalPhotoIndex += 1; renderModalPhotoCarousel(vehicle); });
}

function renderVehicleFormPhotos() {
  const wrap = document.getElementById("vd-photos-preview");
  if (!wrap) return;
  if (!state.vehicleFormPhotos.length) {
    wrap.innerHTML = `<span class="muted-note">${escapeHtml(tr("vehicle.noPhotos"))}</span>`;
    return;
  }
  wrap.innerHTML = state.vehicleFormPhotos
    .map(
      (src, i) => `
      <div class="vd-photo-thumb">
        <img src="${escapeHtml(src)}" alt="Vehicle photo ${i + 1}" />
        <button type="button" class="vd-photo-remove" data-rm-photo="${i}" aria-label="${escapeHtml(tr("vehicle.removePhotoAria"))}">&times;</button>
      </div>
    `
    )
    .join("");
  wrap.querySelectorAll("[data-rm-photo]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.vehicleFormPhotos.splice(Number(btn.dataset.rmPhoto), 1);
      renderVehicleFormPhotos();
    });
  });
}

// ---------------------------------------------------------------------------
// 2. Interactive Availability Calendar & Host Blocked Dates
// ---------------------------------------------------------------------------

function isDateUnavailable(dateStr) {
  return (state.selectedVehicleRanges || []).some((r) => dateStr >= r.start_date && dateStr < r.end_date);
}

function renderAvailabilityCalendar() {
  const grid = document.getElementById("cal-days-grid");
  const label = document.getElementById("cal-month-label");
  if (!grid || !label) return;

  const today = getTodayIso();
  const now = new Date();
  const minMonth = new Date(now.getFullYear(), now.getMonth(), 1);
  if (state.calendarMonth < minMonth) {
    state.calendarMonth = minMonth;
  }

  const year = state.calendarMonth.getFullYear();
  const month = state.calendarMonth.getMonth();
  label.textContent = state.calendarMonth.toLocaleDateString(currentLocale(), { month: "long", year: "numeric" });

  const prevBtn = document.getElementById("cal-prev-month");
  if (prevBtn) {
    prevBtn.disabled = year < now.getFullYear() || (year === now.getFullYear() && month <= now.getMonth());
  }

  const firstDay = new Date(year, month, 1);
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const startOffset = (firstDay.getDay() + 6) % 7; // Monday = 0

  const startVal = document.getElementById("bd-start-date").value;
  const endVal = document.getElementById("bd-end-date").value;

  let html = "";
  for (let i = 0; i < startOffset; i++) {
    html += `<span></span>`;
  }
  for (let d = 1; d <= daysInMonth; d++) {
    const iso = `${year}-${String(month + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
    const isPast = iso < today;
    const unavailable = isDateUnavailable(iso);
    const isDisabled = isPast || unavailable;
    const isSelected = !isPast && (iso === startVal || iso === endVal);
    const isInRange = !isPast && startVal && endVal && iso > startVal && iso < endVal;
    const cls = [
      "cal-day",
      isPast ? "is-past" : "",
      unavailable ? "is-unavailable" : "",
      isSelected ? "is-selected" : "",
      isInRange ? "is-in-range" : "",
    ]
      .filter(Boolean)
      .join(" ");
    const titleAttr = isPast
      ? `title="${escapeHtml(tr("booking.calPastTitle"))}"`
      : unavailable
      ? `title="${escapeHtml(tr("booking.calUnavailable"))}"`
      : "";
    html += `<button type="button" class="${cls}" data-cal-date="${iso}" ${titleAttr} ${isDisabled ? "disabled" : ""}>${d}</button>`;
  }
  grid.innerHTML = html;

  grid.querySelectorAll("[data-cal-date]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const clicked = btn.dataset.calDate;
      if (clicked < today) return;
      const startInput = document.getElementById("bd-start-date");
      const endInput = document.getElementById("bd-end-date");

      // 1st click (or clicking <= start date) sets a new Start Date; 2nd click (> start date) sets End Date
      if (
        !state.calendarPickingEnd ||
        !startInput.value ||
        startInput.value < today ||
        clicked <= startInput.value
      ) {
        startInput.value = clicked;
        const nextDayIso = addDaysIso(clicked, 1);
        endInput.min = nextDayIso;
        endInput.value = nextDayIso;
        state.calendarPickingEnd = true;
      } else {
        endInput.value = clicked;
        state.calendarPickingEnd = false;
      }
      updateBookingLiveCalculation();
      renderAvailabilityCalendar();
    });
  });
}

async function openBlockDatesDialog(vehicle) {
  const dialog = document.getElementById("block-dates-dialog");
  hideAlert("blk-feedback");
  state.activeBlockVehicle = vehicle;
  const today = getTodayIso();
  const defaultStart = addDaysIso(today, 1);
  const defaultEnd = addDaysIso(today, 3);
  const startEl = document.getElementById("blk-start-date");
  const endEl = document.getElementById("blk-end-date");
  document.getElementById("blk-vehicle-id").value = vehicle.vehicle_id;
  document.getElementById("blk-subtitle").textContent = `${vehicle.make} ${vehicle.model} (${vehicle.location})`;
  startEl.min = today;
  startEl.value = defaultStart;
  endEl.min = addDaysIso(defaultStart, 1);
  endEl.value = defaultEnd;
  document.getElementById("blk-reason").value = "";
  await refreshBlockedDatesList(vehicle.vehicle_id);
  dialog.showModal();
}

async function refreshBlockedDatesList(vehicleId) {
  const listEl = document.getElementById("blk-existing-list");
  if (!listEl) return;
  try {
    const ranges = await apiFetch(`/api/v1/vehicles/${vehicleId}/availability`);
    const blocks = ranges.filter((r) => r.status === "BLOCKED");
    if (blocks.length === 0) {
      listEl.innerHTML = `<p class="muted-note" style="margin:0;">${escapeHtml(tr("block.none"))}</p>`;
      return;
    }
    listEl.innerHTML = blocks
      .map(
        (b) => `
        <div class="blk-row">
          <div>
            <strong>${escapeHtml(b.start_date)} → ${escapeHtml(b.end_date)}</strong>
            <div class="muted-note">${escapeHtml(b.reason || tr("block.defaultReason"))}</div>
          </div>
          <button type="button" class="btn btn-danger-outline btn-sm" data-unblock-id="${b.block_id}">${escapeHtml(tr("block.remove"))}</button>
        </div>
      `
      )
      .join("");
    listEl.querySelectorAll("[data-unblock-id]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await apiFetch(`/api/v1/vehicles/${vehicleId}/blocked-dates/${btn.dataset.unblockId}`, {
            method: "DELETE",
          });
          showToast(tr("block.removedToast"), "success");
          await refreshBlockedDatesList(vehicleId);
        } catch (err) {
          showAlert("blk-feedback", err.message, "error");
        }
      });
    });
  } catch (err) {
    showAlert("blk-feedback", err.message, "error");
  }
}

async function handleBlockDatesSubmit(e) {
  e.preventDefault();
  hideAlert("blk-feedback");
  const today = getTodayIso();
  const vehicleId = Number(document.getElementById("blk-vehicle-id").value);
  const startDate = document.getElementById("blk-start-date").value;
  const endDate = document.getElementById("blk-end-date").value;
  if (!startDate || startDate < today) {
    showAlert("blk-feedback", tr("block.pastDateError", { today }), "error");
    return;
  }
  if (calcDaysBetween(startDate, endDate) <= 0) {
    showAlert("blk-feedback", tr("booking.invalidDateRange"), "error");
    return;
  }
  const payload = {
    start_date: startDate,
    end_date: endDate,
    reason: document.getElementById("blk-reason").value.trim() || tr("block.defaultReason"),
  };
  try {
    await apiFetch(`/api/v1/vehicles/${vehicleId}/blocked-dates`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    showToast(tr("block.addedToast"), "success");
    document.getElementById("blk-reason").value = "";
    await refreshBlockedDatesList(vehicleId);
  } catch (err) {
    showAlert("blk-feedback", err.message, "error");
  }
}

// ---------------------------------------------------------------------------
// 3. Post-Trip Reviews & Ratings
// ---------------------------------------------------------------------------

function renderVehicleReviews(reviews, avgRating) {
  const summaryEl = document.getElementById("bd-reviews-summary");
  const listEl = document.getElementById("bd-reviews-list");
  if (!summaryEl || !listEl) return;

  if (!reviews || reviews.length === 0) {
    summaryEl.textContent = tr("booking.noReviewsShort", { rating: Number(avgRating || 5).toFixed(1) });
    listEl.innerHTML = `<p class="muted-note" style="margin:0;">${escapeHtml(tr("booking.beFirstReview"))}</p>`;
    return;
  }

  const unit = tr(reviews.length === 1 ? "booking.reviewSingular" : "booking.reviewPlural");
  summaryEl.textContent = tr("booking.reviewsSummary", {
    rating: Number(avgRating).toFixed(1),
    count: reviews.length,
    unit,
  });
  listEl.innerHTML = reviews
    .map(
      (r) => `
      <div class="review-item">
        <div class="review-item-top">
          <strong>${escapeHtml(r.renter_name || tr("party.Renter"))}</strong>
          <span style="color:#f59e0b;font-weight:700;">${"★".repeat(r.rating)}${"☆".repeat(5 - r.rating)}</span>
        </div>
        ${r.comment ? `<div>${escapeHtml(r.comment)}</div>` : ""}
      </div>
    `
    )
    .join("");
}

function openReviewDialog(booking) {
  const dialog = document.getElementById("review-dialog");
  hideAlert("rv-feedback");
  state.activeReviewBooking = booking;
  document.getElementById("rv-booking-id").value = booking.booking_id;
  document.getElementById("rv-subtitle").textContent = tr("review.subtitle", {
    vehicle: booking.vehicle_name || `Vehicle #${booking.vehicle_id}`,
    id: booking.booking_id,
  });
  document.getElementById("rv-rating").value = "5";
  document.getElementById("rv-comment").value = "";
  document.querySelectorAll("#rv-star-picker .star-btn").forEach((b) => b.classList.add("active"));
  dialog.showModal();
}

async function handleReviewSubmit(e) {
  e.preventDefault();
  hideAlert("rv-feedback");
  const bookingId = Number(document.getElementById("rv-booking-id").value);
  const payload = {
    rating: Number(document.getElementById("rv-rating").value || 5),
    comment: document.getElementById("rv-comment").value.trim() || null,
  };
  try {
    await apiFetch(`/api/v1/bookings/${bookingId}/review`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    document.getElementById("review-dialog").close();
    showToast(tr("review.publishedToast"), "success");
    await Promise.all([loadRenterBookingsView(), fetchAndRenderVehicles()]);
  } catch (err) {
    showAlert("rv-feedback", err.message, "error");
  }
}

// ---------------------------------------------------------------------------
// 4. In-App Notifications
// ---------------------------------------------------------------------------

async function loadNotifications() {
  const badge = document.getElementById("notif-badge");
  const listEl = document.getElementById("notifications-list");
  if (!state.user || !badge || !listEl) return;

  try {
    const items = await apiFetch("/api/v1/notifications");
    const unread = items.filter((n) => !n.is_read).length;
    if (unread > 0) {
      badge.textContent = String(unread);
      badge.classList.remove("hidden");
    } else {
      badge.classList.add("hidden");
    }

    if (items.length === 0) {
      listEl.innerHTML = `<p class="muted-note" style="margin:0.5rem 0;">${escapeHtml(tr("nav.allCaughtUp"))}</p>`;
      return;
    }

    listEl.innerHTML = items
      .map(
        (n) => `
        <div class="notif-item ${n.is_read ? "" : "unread"}" data-notif-id="${n.notification_id}">
          <div class="notif-item-title">${escapeHtml(n.title)}</div>
          <div class="notif-item-msg">${escapeHtml(n.message)}</div>
        </div>
      `
      )
      .join("");

    listEl.querySelectorAll("[data-notif-id]").forEach((el) => {
      el.addEventListener("click", async () => {
        try {
          await apiFetch(`/api/v1/notifications/${el.dataset.notifId}/read`, { method: "POST" });
          await loadNotifications();
        } catch (_e) {}
      });
    });
  } catch (_err) {
    badge.classList.add("hidden");
  }
}

// ---------------------------------------------------------------------------
// 5. Host Map Pin Picker & OpenStreetMap Nominatim Geocoding
// ---------------------------------------------------------------------------

function updatePickerPin(lat, lng) {
  document.getElementById("vd-latitude").value = Number(lat).toFixed(5);
  document.getElementById("vd-longitude").value = Number(lng).toFixed(5);
  const lbl = document.getElementById("vd-coords-label");
  if (lbl) {
    lbl.textContent = tr("vehicle.coordsPinned", {
      lat: Number(lat).toFixed(4),
      lng: Number(lng).toFixed(4),
    });
  }
  if (state.pickerMap && typeof L !== "undefined") {
    if (state.pickerMarker) {
      state.pickerMarker.setLatLng([lat, lng]);
    } else {
      state.pickerMarker = L.marker([lat, lng]).addTo(state.pickerMap);
    }
    state.pickerMap.setView([lat, lng], 14);
  }
}

function initVehiclePickerMap(lat, lng) {
  if (typeof L === "undefined") return;
  const el = document.getElementById("vd-picker-map");
  if (!el) return;
  if (!state.pickerMap) {
    state.pickerMap = L.map(el, { zoomControl: true, scrollWheelZoom: false }).setView([lat, lng], 13);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19,
    }).addTo(state.pickerMap);
    state.pickerMap.on("click", (ev) => {
      updatePickerPin(ev.latlng.lat, ev.latlng.lng);
    });
  }
  updatePickerPin(lat, lng);
  setTimeout(() => {
    if (state.pickerMap) {
      state.pickerMap.invalidateSize();
      state.pickerMap.setView([lat, lng], 13);
    }
  }, 160);
}

async function geocodePickupAddress() {
  const addr = document.getElementById("vd-pickup-address")?.value.trim();
  const city = document.getElementById("vd-location")?.value.trim();
  const query = [addr, city].filter(Boolean).join(", ");
  if (!query) {
    showAlert("vd-feedback", tr("vehicle.geocodeEmpty"), "warning");
    return;
  }
  hideAlert("vd-feedback");
  try {
    const res = await fetch(
      `https://nominatim.openstreetmap.org/search?format=json&limit=1&q=${encodeURIComponent(query)}`
    );
    const data = await res.json();
    if (!Array.isArray(data) || data.length === 0) {
      showAlert("vd-feedback", tr("vehicle.geocodeNotFound"), "warning");
      return;
    }
    const lat = Number(data[0].lat);
    const lng = Number(data[0].lon);
    updatePickerPin(lat, lng);
    showToast(tr("vehicle.geocodeUpdated"), "success");
  } catch (_err) {
    showAlert("vd-feedback", tr("vehicle.geocodeError"), "warning");
  }
}

// ---------------------------------------------------------------------------
// 6. Live Multi-Language Switching (No Page Reload)
// ---------------------------------------------------------------------------

async function handleLanguageChange(lang) {
  if (!window.I18N) return;
  window.I18N.setLang(lang);

  // Update mobile map toggle label
  const toggleMapBtn = document.getElementById("btn-toggle-map-view");
  const split = document.getElementById("explore-split");
  if (toggleMapBtn && split) {
    const showingMap = split.classList.contains("show-mobile-map");
    toggleMapBtn.textContent = tr(showingMap ? "explore.showList" : "explore.showMap");
  }

  updateAuthUI();
  await refreshCurrentView();

  // Re-render any currently open <dialog> modals immediately
  const bookingDlg = document.getElementById("booking-dialog");
  if (bookingDlg && bookingDlg.open && state.selectedVehicle) {
    renderBookingModalVehicleDetails();
    configureCheckoutLicenseSection();
    updateBookingLiveCalculation();
    renderAvailabilityCalendar();
    setBookingStep(state.bookingStep);
    if (state.lastCreatedBooking) {
      renderBookingSuccessSummary(state.lastCreatedBooking);
    }
  }

  const chatDlg = document.getElementById("chat-dialog");
  if (chatDlg && chatDlg.open && state.activeChatBooking) {
    renderChatHeader(state.activeChatBooking);
    await loadChatMessages(state.activeChatBooking.booking_id);
  }

  const handoverDlg = document.getElementById("handover-dialog");
  if (handoverDlg && handoverDlg.open && state.activeHandover) {
    renderHandoverPhase();
  }

  const authDlg = document.getElementById("auth-dialog");
  if (authDlg && authDlg.open) {
    setAuthTab(state.activeAuthTab || "login");
  }

  const vehDlg = document.getElementById("vehicle-dialog");
  if (vehDlg && vehDlg.open) {
    if (state.editingVehicle) {
      document.getElementById("vd-title").textContent = tr("vehicle.editTitle", { id: state.editingVehicle.vehicle_id });
      document.getElementById("vd-submit-btn").textContent = tr("vehicle.updateBtn");
    } else {
      document.getElementById("vd-title").textContent = tr("vehicle.listNewTitle");
      document.getElementById("vd-submit-btn").textContent = tr("vehicle.publishBtn");
    }
    renderVehicleFormPhotos();
    const lat = document.getElementById("vd-latitude")?.value;
    const lng = document.getElementById("vd-longitude")?.value;
    if (lat && lng) updatePickerPin(Number(lat), Number(lng));
  }

  const reviewDlg = document.getElementById("review-dialog");
  if (reviewDlg && reviewDlg.open && state.activeReviewBooking) {
    document.getElementById("rv-subtitle").textContent = tr("review.subtitle", {
      vehicle: state.activeReviewBooking.vehicle_name || `Vehicle #${state.activeReviewBooking.vehicle_id}`,
      id: state.activeReviewBooking.booking_id,
    });
  }

  const blockDlg = document.getElementById("block-dates-dialog");
  if (blockDlg && blockDlg.open && state.activeBlockVehicle) {
    await refreshBlockedDatesList(state.activeBlockVehicle.vehicle_id);
  }
}

async function init() {
  if (window.I18N) {
    window.I18N.applyTranslations(document);
  }
  applyMinDateConstraints();
  bindEvents();
  await loadCurrentUser();
  await fetchAndRenderVehicles();
}

document.addEventListener("DOMContentLoaded", init);
