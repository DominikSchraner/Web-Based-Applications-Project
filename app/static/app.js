/**
 * EasyDrive Client Application (Milestone 3 Integration)
 * Connects the HTML/CSS interface to the FastAPI + SQLite backend (`/api/v1/*`).
 */

(() => {
  const state = {
    vehicles: [],
    allVehiclesById: new Map(),
    bookings: [],
    selectedVehicle: null,
    likedVehicles: new Set([105, 301]),
    filters: {
      location: "",
      start_date: "2026-12-10",
      end_date: "2026-12-12",
      car_type: "Any",
    },
  };

  // DOM References
  const navTabs = document.querySelectorAll(".nav-tab");
  const viewExplore = document.getElementById("view-explore");
  const viewCatalog = document.getElementById("view-catalog");
  const viewBookings = document.getElementById("view-bookings");
  const viewHost = document.getElementById("view-host");
  const activeUserSelect = document.getElementById("active-user-select");
  const navBookingBadge = document.getElementById("nav-booking-badge");
  const globalToast = document.getElementById("global-toast");

  const heroForm = document.getElementById("hero-search-form");
  const pillForm = document.getElementById("pill-search-form");
  const cityChips = document.querySelectorAll(".chip");
  const vehiclesContainer = document.getElementById("vehicles-container");

  // Modal Dialog References
  const bookingDialog = document.getElementById("booking-dialog");
  const modalForm = document.getElementById("modal-booking-form");
  const modalStartInput = document.getElementById("modal-start-date");
  const modalEndInput = document.getElementById("modal-end-date");
  const modalNotesInput = document.getElementById("modal-notes");
  const modalFeedback = document.getElementById("modal-feedback");
  const submitBookingBtn = document.getElementById("btn-submit-booking");

  // Modern Web Guidance: Fallback for <dialog closedby="any"> on browsers without native support
  if (bookingDialog && !("closedBy" in HTMLDialogElement.prototype)) {
    const isOutside = (e, dlg) => {
      const r = dlg.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    let pressedOutside = false;
    bookingDialog.addEventListener("pointerdown", (e) => {
      pressedOutside = isOutside(e, bookingDialog);
    });
    bookingDialog.addEventListener("pointerup", (e) => {
      if (pressedOutside && isOutside(e, bookingDialog)) {
        bookingDialog.close();
      }
    });
  }

  if (bookingDialog) {
    bookingDialog.addEventListener("close", () => {
      bookingDialog.returnValue = "";
    });
  }

  function showToast(message, type = "success") {
    globalToast.textContent = message;
    globalToast.className = `toast-banner ${type}`;
    globalToast.hidden = false;
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => {
      globalToast.hidden = true;
    }, 6000);
  }

  function getActiveUserId() {
    return Number(activeUserSelect.value || 42);
  }

  function switchView(viewName) {
    navTabs.forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === viewName);
    });

    if (viewName === "explore") {
      viewExplore.hidden = false;
      viewCatalog.hidden = false;
      viewBookings.hidden = true;
      viewHost.hidden = true;
    } else if (viewName === "catalog") {
      viewExplore.hidden = true;
      viewCatalog.hidden = false;
      viewBookings.hidden = true;
      viewHost.hidden = true;
    } else if (viewName === "bookings") {
      viewExplore.hidden = true;
      viewCatalog.hidden = true;
      viewBookings.hidden = false;
      viewHost.hidden = true;
      loadBookings();
    } else if (viewName === "host") {
      viewExplore.hidden = true;
      viewCatalog.hidden = true;
      viewBookings.hidden = true;
      viewHost.hidden = false;
      loadHostDashboard();
    }
  }

  navTabs.forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  document.getElementById("btn-become-host").addEventListener("click", () => {
    activeUserSelect.value = "12";
    switchView("host");
    showToast("Switched to Host #12 (Lukas Meier) — Owner Dashboard opened.", "success");
  });

  activeUserSelect.addEventListener("change", () => {
    loadBookings();
    if (!viewHost.hidden) loadHostDashboard();
  });

  document.getElementById("btn-reset-db").addEventListener("click", async () => {
    const res = await fetch("/api/v1/reset", { method: "POST" });
    if (res.ok) {
      const data = await res.json();
      await fetchAllCatalogReference();
      await fetchFilteredVehicles();
      await loadBookings();
      if (!viewHost.hidden) await loadHostDashboard();
      showToast(
        `SQLite database (${data.database}) reset: ${data.vehicles_count} vehicles, ${data.bookings_count} bookings.`,
        "success"
      );
    }
  });

  function formatDateRangeShort(startStr, endStr) {
    if (!startStr || !endStr) return "Flexible dates";
    const s = new Date(`${startStr}T00:00:00`);
    const e = new Date(`${endStr}T00:00:00`);
    if (Number.isNaN(s.getTime()) || Number.isNaN(e.getTime())) return `${startStr} – ${endStr}`;
    const fmt = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric" });
    return `${fmt.format(s)}–${e.getDate()}`;
  }

  function computeRentalDays(startStr, endStr) {
    if (!startStr || !endStr) return 1;
    const s = new Date(`${startStr}T00:00:00`);
    const e = new Date(`${endStr}T00:00:00`);
    const diff = Math.round((e - s) / (1000 * 60 * 60 * 24));
    return diff > 0 ? diff : 0;
  }

  async function fetchAllCatalogReference() {
    const res = await fetch("/api/v1/vehicles?include_inactive=true");
    if (res.ok) {
      const list = await res.json();
      state.allVehiclesById.clear();
      list.forEach((v) => state.allVehiclesById.set(v.vehicle_id, v));
    }
  }

  async function fetchFilteredVehicles() {
    const params = new URLSearchParams();
    if (state.filters.location) params.set("location", state.filters.location);
    if (state.filters.start_date) params.set("start_date", state.filters.start_date);
    if (state.filters.end_date) params.set("end_date", state.filters.end_date);
    if (state.filters.car_type && state.filters.car_type !== "Any") {
      params.set("car_type", state.filters.car_type);
    }

    const res = await fetch(`/api/v1/vehicles?${params.toString()}`);
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      const msg = err?.detail?.message || "Invalid search date range (end_date must be after start_date).";
      showToast(msg, "error");
      return;
    }

    state.vehicles = await res.json();
    renderVehicleSections();
  }

  function createVehicleCardElement(v) {
    const days = Math.max(1, computeRentalDays(state.filters.start_date, state.filters.end_date));
    const totalChf = (days * Number(v.daily_rate_chf)).toFixed(0);
    const shortDates = formatDateRangeShort(state.filters.start_date, state.filters.end_date);
    const isLiked = state.likedVehicles.has(v.vehicle_id);

    const card = document.createElement("article");
    card.className = "car-card";
    card.tabIndex = 0;
    card.setAttribute("role", "button");
    card.setAttribute(
      "aria-label",
      `${v.make} ${v.model} in ${v.location}, CHF ${v.daily_rate_chf} per day, CHF ${totalChf} total`
    );

    card.innerHTML = `
      <div class="car-card-media">
        <img src="${v.image_url}" alt="${v.make} ${v.model} (${v.year})" loading="lazy">
        <span class="guest-badge">Guest favorite</span>
        <button type="button" class="fav-heart-btn ${isLiked ? "liked" : ""}" aria-label="Save ${v.make} ${v.model} to favorites">
          ♥
        </button>
      </div>
      <h3 class="car-card-title">${v.make} ${v.model} in ${v.location}</h3>
      <p class="car-card-sub">${shortDates} · Private host · ${v.category || v.fuel_type}</p>
      <p class="car-card-price">CHF ${totalChf} total <span style="color:#64748b;font-weight:400;">(CHF ${Number(v.daily_rate_chf).toFixed(0)}/day)</span> · ★ ${Number(v.rating || 5.0).toFixed(1)}</p>
    `;

    const heartBtn = card.querySelector(".fav-heart-btn");
    heartBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      if (state.likedVehicles.has(v.vehicle_id)) {
        state.likedVehicles.delete(v.vehicle_id);
        heartBtn.classList.remove("liked");
      } else {
        state.likedVehicles.add(v.vehicle_id);
        heartBtn.classList.add("liked");
      }
    });

    card.addEventListener("click", () => openBookingModal(v));
    card.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openBookingModal(v);
      }
    });

    return card;
  }

  function renderVehicleSections() {
    vehiclesContainer.innerHTML = "";

    if (state.vehicles.length === 0) {
      vehiclesContainer.innerHTML = `
        <div class="booking-card">
          <h3>No available vehicles match your filter</h3>
          <p class="section-sub">Try clearing the destination filter or selecting different dates.</p>
        </div>
      `;
      return;
    }

    // Group vehicles cleanly like Mockup 2 ("Cars in Basel & Zurich →", "Cars in Munich →", "Drive in Lake Como →")
    const groups = new Map();
    for (const v of state.vehicles) {
      let groupTitle = `Cars in ${v.location}`;
      if (v.location === "Lake Como") groupTitle = "Drive in Lake Como";
      if (!groups.has(groupTitle)) groups.set(groupTitle, []);
      groups.get(groupTitle).push(v);
    }

    for (const [title, items] of groups.entries()) {
      const section = document.createElement("section");
      section.className = "city-section";
      section.innerHTML = `<h2 class="city-section-title">${title} <span aria-hidden="true">→</span></h2>`;
      const grid = document.createElement("div");
      grid.className = "cards-grid";
      items.forEach((v) => grid.appendChild(createVehicleCardElement(v)));
      section.appendChild(grid);
      vehiclesContainer.appendChild(section);
    }
  }

  function syncSearchInputs() {
    document.getElementById("hero-location").value = state.filters.location;
    document.getElementById("hero-start-date").value = state.filters.start_date;
    document.getElementById("hero-end-date").value = state.filters.end_date;
    document.getElementById("hero-car-type").value = state.filters.car_type;

    document.getElementById("pill-location").value = state.filters.location;
    document.getElementById("pill-start").value = state.filters.start_date;
    document.getElementById("pill-end").value = state.filters.end_date;
    document.getElementById("pill-type").value = state.filters.car_type;

    cityChips.forEach((chip) => {
      chip.classList.toggle("active", chip.dataset.city.toLowerCase() === state.filters.location.toLowerCase());
    });
  }

  heroForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    state.filters.location = document.getElementById("hero-location").value.trim();
    state.filters.start_date = document.getElementById("hero-start-date").value;
    state.filters.end_date = document.getElementById("hero-end-date").value;
    state.filters.car_type = document.getElementById("hero-car-type").value;
    syncSearchInputs();
    await fetchFilteredVehicles();
    document.getElementById("view-catalog").scrollIntoView({ behavior: "smooth" });
  });

  pillForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    state.filters.location = document.getElementById("pill-location").value.trim();
    state.filters.start_date = document.getElementById("pill-start").value;
    state.filters.end_date = document.getElementById("pill-end").value;
    state.filters.car_type = document.getElementById("pill-type").value;
    syncSearchInputs();
    await fetchFilteredVehicles();
  });

  cityChips.forEach((chip) => {
    chip.addEventListener("click", async () => {
      state.filters.location = chip.dataset.city;
      syncSearchInputs();
      await fetchFilteredVehicles();
    });
  });

  // Modal Dialog & Booking Submission Logic
  function updateModalPricePreview() {
    if (!state.selectedVehicle) return;
    const rate = Number(state.selectedVehicle.daily_rate_chf);
    const days = computeRentalDays(modalStartInput.value, modalEndInput.value);
    const labelEl = document.getElementById("modal-calc-label");
    const subEl = document.getElementById("modal-calc-subtotal");
    const totalEl = document.getElementById("modal-calc-total");

    if (days <= 0) {
      labelEl.textContent = `Invalid range (end_date must be after start_date)`;
      subEl.textContent = "—";
      totalEl.textContent = "—";
    } else {
      const total = (days * rate).toFixed(2);
      labelEl.textContent = `CHF ${rate.toFixed(2)} × ${days} day${days > 1 ? "s" : ""}`;
      subEl.textContent = `CHF ${total}`;
      totalEl.textContent = `CHF ${total}`;
    }
  }

  function openBookingModal(vehicle) {
    state.selectedVehicle = vehicle;
    document.getElementById("modal-vehicle-id").value = vehicle.vehicle_id;
    document.getElementById("dialog-vehicle-title").textContent = `${vehicle.make} ${vehicle.model} (${vehicle.year})`;
    document.getElementById("dialog-vehicle-subtitle").textContent = `${vehicle.location} · License Plate: ${vehicle.license_plate}`;
    const imgEl = document.getElementById("dialog-vehicle-img");
    imgEl.src = vehicle.image_url;
    imgEl.alt = `${vehicle.make} ${vehicle.model}`;

    document.getElementById("spec-transmission").textContent = `⚙ ${vehicle.transmission}`;
    document.getElementById("spec-fuel").textContent = `⚡ ${vehicle.fuel_type}`;
    document.getElementById("spec-seats").textContent = `💺 ${vehicle.seats} Seats`;
    document.getElementById("spec-owner").textContent = `👤 Host #${vehicle.owner_id}`;
    document.getElementById("modal-daily-rate").textContent = `CHF ${Number(vehicle.daily_rate_chf).toFixed(2)}`;
    document.getElementById("modal-rating").textContent = `★ ${Number(vehicle.rating || 5.0).toFixed(1)}`;

    modalStartInput.value = state.filters.start_date || "2026-12-10";
    modalEndInput.value = state.filters.end_date || "2026-12-12";
    modalNotesInput.value = "Weekend trip, pickup at 09:00.";
    modalFeedback.hidden = true;
    updateModalPricePreview();

    bookingDialog.showModal();
  }

  modalStartInput.addEventListener("input", () => {
    modalFeedback.hidden = true;
    updateModalPricePreview();
  });
  modalEndInput.addEventListener("input", () => {
    modalFeedback.hidden = true;
    updateModalPricePreview();
  });

  // Coaching test preset buttons inside the modal
  document.getElementById("preset-valid").addEventListener("click", () => {
    modalStartInput.value = "2026-12-10";
    modalEndInput.value = "2026-12-12";
    updateModalPricePreview();
    modalFeedback.hidden = true;
  });

  document.getElementById("preset-conflict").addEventListener("click", () => {
    modalStartInput.value = "2026-12-01";
    modalEndInput.value = "2026-12-03";
    updateModalPricePreview();
    modalFeedback.hidden = true;
  });

  document.getElementById("preset-invalid-dates").addEventListener("click", () => {
    modalStartInput.value = "2026-12-15";
    modalEndInput.value = "2026-12-14";
    updateModalPricePreview();
    modalFeedback.hidden = true;
  });

  modalForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.selectedVehicle) return;

    const payload = {
      vehicle_id: Number(state.selectedVehicle.vehicle_id),
      renter_id: getActiveUserId(),
      start_date: modalStartInput.value,
      end_date: modalEndInput.value,
      notes: modalNotesInput.value.trim() || null,
    };

    submitBookingBtn.disabled = true;
    modalFeedback.hidden = true;

    try {
      const response = await fetch("/api/v1/bookings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      const body = await response.json();

      if (!response.ok) {
        let errorMessage = "Booking request failed.";
        if (response.status === 422 && Array.isArray(body.detail)) {
          errorMessage = `422 Validation Error: ${body.detail[0]?.msg || "Invalid date range."}`;
        } else if (body.detail?.message) {
          errorMessage = `${response.status} ${body.detail.error}: ${body.detail.message}`;
        }
        modalFeedback.textContent = `❌ ${errorMessage}`;
        modalFeedback.className = "modal-alert error";
        modalFeedback.hidden = false;
        return;
      }

      // 201 Created — Saved in SQLite!
      modalFeedback.textContent = `✓ Saved to SQLite! Booking #${body.booking_id} created (${body.rental_days} days · CHF ${Number(body.total_price_chf).toFixed(2)} · Status: ${body.status}).`;
      modalFeedback.className = "modal-alert success";
      modalFeedback.hidden = false;

      await loadBookings();
      await fetchFilteredVehicles();
      showToast(
        `Booking #${body.booking_id} saved in SQLite (CHF ${Number(body.total_price_chf).toFixed(2)}, status: ${body.status}).`,
        "success"
      );
    } finally {
      submitBookingBtn.disabled = false;
    }
  });

  // Renter Bookings View
  const bookingFilterMode = document.getElementById("booking-filter-mode");
  bookingFilterMode.addEventListener("change", () => loadBookings());

  async function loadBookings() {
    const allRes = await fetch("/api/v1/bookings");
    if (!allRes.ok) return;
    const allBookings = await allRes.json();
    state.bookings = allBookings;

    const currentUserId = getActiveUserId();
    const myCount = allBookings.filter((b) => b.renter_id === currentUserId).length;
    navBookingBadge.textContent = String(myCount);

    const listEl = document.getElementById("renter-bookings-list");
    listEl.innerHTML = "";

    const mode = bookingFilterMode.value;
    const displayed =
      mode === "current_user"
        ? allBookings.filter((b) => b.renter_id === currentUserId)
        : allBookings;

    if (displayed.length === 0) {
      listEl.innerHTML = `
        <div class="booking-card">
          <h3>No bookings found for User #${currentUserId}</h3>
          <p class="section-sub">Switch "View mode" to "All Bookings in Database" or create a new booking from the Cars tab.</p>
        </div>
      `;
      return;
    }

    for (const b of displayed) {
      const car = state.allVehiclesById.get(b.vehicle_id);
      const carName = car ? `${car.make} ${car.model} (${car.location})` : `Vehicle #${b.vehicle_id}`;

      const card = document.createElement("article");
      card.className = "booking-card";
      card.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.5rem;">
          <strong>Booking #${b.booking_id}</strong>
          <span class="status-badge status-${b.status}">${b.status}</span>
        </div>
        <div style="font-weight:700;margin-bottom:0.25rem;">${carName}</div>
        <div style="font-size:0.88rem;color:#475569;">
          Dates: <strong>${b.start_date}</strong> → <strong>${b.end_date}</strong> (${b.rental_days} days)<br>
          Total Price: <strong>CHF ${Number(b.total_price_chf).toFixed(2)}</strong> · Renter #${b.renter_id}
        </div>
        ${b.notes ? `<div style="font-size:0.82rem;color:#64748b;margin-top:0.35rem;">"${b.notes}"</div>` : ""}
        <div class="btn-row">
          ${
            b.status !== "CANCELLED"
              ? `<button type="button" class="btn-sm btn-danger" data-cancel-id="${b.booking_id}">Cancel Booking</button>`
              : ""
          }
        </div>
      `;

      const cancelBtn = card.querySelector("[data-cancel-id]");
      if (cancelBtn) {
        cancelBtn.addEventListener("click", async () => {
          const res = await fetch(`/api/v1/bookings/${b.booking_id}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ status: "CANCELLED" }),
          });
          if (res.ok) {
            showToast(`Booking #${b.booking_id} cancelled in SQLite.`, "success");
            await loadBookings();
            await fetchFilteredVehicles();
          }
        });
      }

      listEl.appendChild(card);
    }
  }

  // Host / Owner Dashboard (Approvals + Fleet CRUD)
  async function loadHostDashboard() {
    await fetchAllCatalogReference();
    await loadBookings();

    const requestsList = document.getElementById("host-requests-list");
    const fleetList = document.getElementById("host-fleet-list");
    requestsList.innerHTML = "";
    fleetList.innerHTML = "";

    for (const b of state.bookings) {
      const car = state.allVehiclesById.get(b.vehicle_id);
      const carTitle = car ? `${car.make} ${car.model} (#${car.vehicle_id})` : `Vehicle #${b.vehicle_id}`;

      const item = document.createElement("div");
      item.className = "host-item-card";
      item.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong>Booking #${b.booking_id} · ${carTitle}</strong>
          <span class="status-badge status-${b.status}">${b.status}</span>
        </div>
        <div style="font-size:0.86rem;color:#475569;margin-top:0.3rem;">
          Renter #${b.renter_id} · ${b.start_date} to ${b.end_date} · <strong>CHF ${Number(b.total_price_chf).toFixed(2)}</strong>
        </div>
        <div class="btn-row">
          ${
            b.status === "PENDING"
              ? `<button type="button" class="btn-sm btn-approve" data-approve="${b.booking_id}">Approve (CONFIRMED)</button>`
              : ""
          }
          ${
            b.status !== "CANCELLED"
              ? `<button type="button" class="btn-sm btn-danger" data-decline="${b.booking_id}">Decline / Cancel</button>`
              : ""
          }
        </div>
      `;

      const approveBtn = item.querySelector("[data-approve]");
      if (approveBtn) {
        approveBtn.addEventListener("click", async () => {
          const res = await fetch(`/api/v1/bookings/${b.booking_id}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ status: "CONFIRMED" }),
          });
          if (res.ok) {
            showToast(`Booking #${b.booking_id} approved (CONFIRMED) in SQLite.`, "success");
            loadHostDashboard();
          }
        });
      }

      const declineBtn = item.querySelector("[data-decline]");
      if (declineBtn) {
        declineBtn.addEventListener("click", async () => {
          const res = await fetch(`/api/v1/bookings/${b.booking_id}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ status: "CANCELLED" }),
          });
          if (res.ok) {
            showToast(`Booking #${b.booking_id} set to CANCELLED in SQLite.`, "success");
            loadHostDashboard();
          }
        });
      }

      requestsList.appendChild(item);
    }

    for (const v of state.allVehiclesById.values()) {
      const card = document.createElement("div");
      card.className = "host-item-card";
      card.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong>#${v.vehicle_id} ${v.make} ${v.model} (${v.location})</strong>
          <span class="status-badge ${v.is_active ? "status-CONFIRMED" : "status-CANCELLED"}">
            ${v.is_active ? "ACTIVE" : "INACTIVE"}
          </span>
        </div>
        <div style="font-size:0.85rem;color:#475569;margin-top:0.25rem;">
          Plate: ${v.license_plate} · CHF ${Number(v.daily_rate_chf).toFixed(2)}/day · Owner #${v.owner_id}
        </div>
        <div class="btn-row">
          <button type="button" class="btn-sm btn-secondary" data-toggle-car="${v.vehicle_id}">
            ${v.is_active ? "Deactivate Listing" : "Activate Listing"}
          </button>
          <button type="button" class="btn-sm btn-danger" data-delete-car="${v.vehicle_id}">
            Delete Vehicle (Rule 5 Check)
          </button>
        </div>
      `;

      card.querySelector("[data-toggle-car]").addEventListener("click", async () => {
        const res = await fetch(`/api/v1/vehicles/${v.vehicle_id}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ is_active: !v.is_active }),
        });
        if (res.ok) {
          showToast(
            `Vehicle #${v.vehicle_id} is now ${!v.is_active ? "ACTIVE" : "DEACTIVATED"} in SQLite.`,
            "success"
          );
          await loadHostDashboard();
          await fetchFilteredVehicles();
        }
      });

      card.querySelector("[data-delete-car]").addEventListener("click", async () => {
        const res = await fetch(`/api/v1/vehicles/${v.vehicle_id}`, { method: "DELETE" });
        const body = await res.json().catch(() => ({}));
        if (!res.ok) {
          showToast(
            `409 Conflict (${body.detail?.error || "Rule 5"}): ${body.detail?.message || "Cannot delete car with active bookings."}`,
            "error"
          );
          return;
        }
        showToast(`Vehicle #${v.vehicle_id} deleted from SQLite.`, "success");
        await loadHostDashboard();
        await fetchFilteredVehicles();
      });

      fleetList.appendChild(card);
    }
  }

  // Add Vehicle Form Submission (POST /api/v1/vehicles)
  const addVehicleForm = document.getElementById("add-vehicle-form");
  addVehicleForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const createBtn = document.getElementById("btn-create-vehicle");
    createBtn.disabled = true;

    const activeId = getActiveUserId();
    const ownerId = activeId === 12 || activeId === 15 ? activeId : 12;

    const payload = {
      owner_id: ownerId,
      make: document.getElementById("new-make").value.trim(),
      model: document.getElementById("new-model").value.trim(),
      year: Number(document.getElementById("new-year").value),
      license_plate: document.getElementById("new-plate").value.trim(),
      location: document.getElementById("new-location").value.trim(),
      category: document.getElementById("new-category").value,
      fuel_type: document.getElementById("new-fuel").value,
      daily_rate_chf: Number(document.getElementById("new-rate").value),
      transmission: "automatic",
      seats: 5,
      is_active: true,
      rating: 5.0,
      image_url:
        document.getElementById("new-image").value.trim() ||
        "https://images.unsplash.com/photo-1549399542-7e3f8b79c341?auto=format&fit=crop&w=800&q=80",
    };

    try {
      const res = await fetch("/api/v1/vehicles", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        showToast("Failed to create vehicle listing.", "error");
        return;
      }
      addVehicleForm.reset();
      showToast(`Created Vehicle #${data.vehicle_id} (${data.make} ${data.model}) in SQLite!`, "success");
      await loadHostDashboard();
      await fetchFilteredVehicles();
    } finally {
      createBtn.disabled = false;
    }
  });

  // Initial Boot
  (async function init() {
    syncSearchInputs();
    await fetchAllCatalogReference();
    await fetchFilteredVehicles();
    await loadBookings();
  })();
})();
