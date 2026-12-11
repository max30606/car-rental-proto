/* ==========================================================================
   ApexDrive NJ — Client Interactivity
   - Mobile navbar toggle
   - Confirm modal helper (for storefront & admin POST actions)
   - /fleet live AJAX filter & sort via GET /api/cars (preserving SSR fallback)
   - /cars/<id> live availability & price calculator via GET /api/cars/<id>/availability
   - Admin Chart.js hydration via GET /api/admin/metrics
   ========================================================================== */

(function () {
  "use strict";

  function escapeHtml(value) {
    if (value === null || value === undefined) return "";
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatCurrency(value) {
    const num = Number(value);
    if (!Number.isFinite(num)) return "$0.00";
    return (num < 0 ? "-$" : "$") + Math.abs(num).toLocaleString("en-US", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  }

  function statusBadgeClass(status) {
    if (status === "Rented") return "status-rented";
    if (status === "Under Maintenance") return "status-maintenance";
    return "status-available";
  }

  // ------------------------------------------------------------------------
  // Mobile Nav Toggle
  // ------------------------------------------------------------------------
  function initMobileNav() {
    const btn = document.getElementById("nav-toggle-btn");
    const panel = document.getElementById("nav-mobile-panel");
    if (!btn || !panel) return;

    btn.addEventListener("click", function () {
      const open = panel.classList.toggle("open");
      btn.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }

  // ------------------------------------------------------------------------
  // Confirm Modal Helper (supports data-confirm="..." on <form> or <button>)
  // ------------------------------------------------------------------------
  function initConfirmHelper() {
    const backdrop = document.getElementById("confirm-modal-backdrop");
    const msgEl = document.getElementById("confirm-modal-message");
    const okBtn = document.getElementById("confirm-modal-ok");
    const cancelBtn = document.getElementById("confirm-modal-cancel");
    const closeBtn = document.getElementById("confirm-modal-close");

    let pendingSubmitForm = null;

    function closeModal() {
      if (backdrop) backdrop.classList.remove("open");
      pendingSubmitForm = null;
    }

    function openConfirmModal(message, onConfirm) {
      if (!backdrop || !msgEl || !okBtn) {
        if (window.confirm(message)) onConfirm();
        return;
      }
      msgEl.textContent = message;
      backdrop.classList.add("open");
      pendingSubmitForm = onConfirm;
    }

    if (okBtn) {
      okBtn.addEventListener("click", function () {
        const action = pendingSubmitForm;
        closeModal();
        if (typeof action === "function") action();
      });
    }
    [cancelBtn, closeBtn].forEach(function (el) {
      if (el) el.addEventListener("click", closeModal);
    });
    if (backdrop) {
      backdrop.addEventListener("click", function (e) {
        if (e.target === backdrop) closeModal();
      });
    }

    document.addEventListener("submit", function (event) {
      const form = event.target;
      if (!form || form.tagName !== "FORM") return;
      if (form.dataset.confirmed === "true") {
        form.dataset.confirmed = "";
        return;
      }
      const message = form.getAttribute("data-confirm");
      if (!message) return;

      event.preventDefault();
      openConfirmModal(message, function () {
        form.dataset.confirmed = "true";
        form.submit();
      });
    });

    window.ApexDrive = window.ApexDrive || {};
    window.ApexDrive.confirm = openConfirmModal;
  }

  // ------------------------------------------------------------------------
  // Live Fleet Filter / Sort (/fleet -> GET /api/cars)
  // ------------------------------------------------------------------------
  function renderCarCard(car) {
    const statusCls = statusBadgeClass(car.rental_status);
    const carUrl = "/cars/" + encodeURIComponent(car.car_id);
    const title = `${escapeHtml(car.year_of_manufacture)} ${escapeHtml(car.brand)} ${escapeHtml(car.model)}`;
    return `
      <article class="car-card">
        <a href="${carUrl}" class="car-card-media">
          <img src="${escapeHtml(car.image_url)}" alt="${title}" loading="lazy">
        </a>
        <div class="car-card-body">
          <div class="car-card-eyebrow">
            <span>${escapeHtml(car.category)}</span>
            <span class="status-tag ${statusCls}">${escapeHtml(car.rental_status)}</span>
          </div>
          <h2 class="car-card-title">
            <a href="${carUrl}" style="color: inherit;">${title}</a>
          </h2>
          <div class="car-card-meta">${escapeHtml(car.branch_city)} &middot; ${escapeHtml(car.license_plate_number)}</div>
          <div class="car-specs-line">
            ${escapeHtml(car.seats)} Seats &middot; ${escapeHtml(car.transmission)} &middot; ${escapeHtml(car.fuel_type)}
          </div>
          <div class="car-card-footer">
            <div class="car-price">From ${formatCurrency(car.daily_rate)}/day</div>
            <a href="${carUrl}" class="link-arrow" style="font-size: 14px;">View details ›</a>
          </div>
        </div>
      </article>
    `;
  }

  function initFleetLiveFilter() {
    const form = document.getElementById("fleet-filter-form");
    const grid = document.getElementById("fleet-grid");
    const countEl = document.getElementById("fleet-result-count");
    if (!form || !grid) return;

    let debounceTimer = null;
    let activeController = null;

    function buildQueryParams() {
      const formData = new FormData(form);
      const params = new URLSearchParams();
      formData.forEach(function (value, key) {
        const trimmed = String(value).trim();
        if (trimmed !== "") {
          params.set(key, trimmed);
        }
      });
      return params;
    }

    async function fetchAndRenderFleet() {
      const params = buildQueryParams();
      const queryString = params.toString();
      const apiUrl = "/api/cars" + (queryString ? "?" + queryString : "");

      if (activeController) activeController.abort();
      activeController = new AbortController();

      grid.style.opacity = "0.6";
      try {
        const resp = await fetch(apiUrl, {
          headers: { Accept: "application/json" },
          signal: activeController.signal,
        });
        if (!resp.ok) throw new Error("Failed to load fleet");
        const data = await resp.json();
        const cars = Array.isArray(data.cars) ? data.cars : [];

        if (countEl) {
          const plural = cars.length === 1 ? "" : "s";
          countEl.innerHTML = `Showing <strong>${cars.length}</strong> vehicle${plural}`;
        }

        if (cars.length === 0) {
          grid.innerHTML = `
            <div class="empty-state" style="grid-column: 1 / -1;">
              <h3>No vehicles match your filters</h3>
              <p class="text-muted">Try clearing one or more filters to view all available vehicles.</p>
              <a href="/fleet" class="btn btn-primary btn-sm">Reset Filters</a>
            </div>
          `;
        } else {
          grid.innerHTML = cars.map(renderCarCard).join("");
        }

        const nextUrl = "/fleet" + (queryString ? "?" + queryString : "");
        if (window.history && window.history.replaceState) {
          window.history.replaceState(null, "", nextUrl);
        }
      } catch (err) {
        if (err.name !== "AbortError") {
          console.error("Fleet filter error:", err);
        }
      } finally {
        grid.style.opacity = "1";
      }
    }

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      fetchAndRenderFleet();
    });

    const inputs = form.querySelectorAll("select, input");
    inputs.forEach(function (input) {
      const eventName = input.tagName === "SELECT" ? "change" : "input";
      input.addEventListener(eventName, function () {
        clearTimeout(debounceTimer);
        debounceTimer = setTimeout(fetchAndRenderFleet, input.tagName === "SELECT" ? 50 : 220);
      });
    });
  }

  // ------------------------------------------------------------------------
  // Live Car Availability & Price Calculator (/cars/<id>)
  // ------------------------------------------------------------------------
  function initCarAvailabilityCalculator() {
    const panel = document.getElementById("booking-panel");
    const startInput = document.getElementById("start_date");
    const endInput = document.getElementById("end_date");
    const statusBox = document.getElementById("availability-status");
    const daysEl = document.getElementById("calc-days");
    const rateEl = document.getElementById("calc-rate");
    const totalEl = document.getElementById("calc-total");
    const submitBtn = document.getElementById("book-submit-btn");

    if (!panel || !startInput || !endInput || !statusBox) return;

    const carId = panel.getAttribute("data-car-id");
    let activeController = null;

    function setSubmitEnabled(available) {
      if (!submitBtn) return;
      if (submitBtn.tagName === "BUTTON") {
        // Only enable if it's the actual customer Book Now button (not the admin disabled notice)
        if (submitBtn.type === "submit") {
          submitBtn.disabled = !available;
        }
      } else if (submitBtn.tagName === "A") {
        submitBtn.setAttribute("aria-disabled", available ? "false" : "true");
      }
    }

    async function refreshAvailability() {
      const startDate = startInput.value;
      const endDate = endInput.value;
      if (!startDate || !endDate) return;

      if (activeController) activeController.abort();
      activeController = new AbortController();

      const params = new URLSearchParams({
        start_date: startDate,
        end_date: endDate,
      });

      try {
        const resp = await fetch(`/api/cars/${encodeURIComponent(carId)}/availability?${params.toString()}`, {
          headers: { Accept: "application/json" },
          signal: activeController.signal,
        });
        const data = await resp.json();

        const isAvailable = Boolean(data.available);
        statusBox.className = "alert mt-2 " + (isAvailable ? "alert-success" : "alert-danger");
        statusBox.style.marginBottom = "0.75rem";
        statusBox.innerHTML = `<span>${escapeHtml(
          isAvailable ? "Available for selected dates." : (data.reason || data.error || "Unavailable for selected dates.")
        )}</span>`;

        if (daysEl && data.days !== undefined) {
          const d = Number(data.days) || 0;
          daysEl.textContent = `${d} day${d === 1 ? "" : "s"}`;
        }
        if (rateEl && data.daily_rate !== undefined) {
          rateEl.textContent = formatCurrency(data.daily_rate);
        }
        if (totalEl && data.total_cost !== undefined) {
          totalEl.textContent = formatCurrency(data.total_cost);
        }

        setSubmitEnabled(isAvailable);
      } catch (err) {
        if (err.name !== "AbortError") {
          console.error("Availability check failed:", err);
        }
      }
    }

    startInput.addEventListener("change", refreshAvailability);
    endInput.addEventListener("change", refreshAvailability);
  }

  // ------------------------------------------------------------------------
  // Admin Chart.js Hydration Helper (/api/admin/metrics)
  // ------------------------------------------------------------------------
  async function initAdminCharts() {
    const payCanvas = document.getElementById("chart-payment-methods");
    const catCanvas = document.getElementById("chart-categories");
    const statusCanvas = document.getElementById("chart-fleet-status");
    if (!payCanvas && !catCanvas && !statusCanvas) return;
    if (typeof window.Chart === "undefined") return;

    try {
      const resp = await fetch("/api/admin/metrics", {
        headers: { Accept: "application/json" },
      });
      if (!resp.ok) return;
      const metrics = await resp.json();

      if (payCanvas && Array.isArray(metrics.revenue_by_payment_method)) {
        new window.Chart(payCanvas, {
          type: "doughnut",
          data: {
            labels: metrics.revenue_by_payment_method.map((r) => r.payment_method),
            datasets: [
              {
                data: metrics.revenue_by_payment_method.map((r) => r.total),
                backgroundColor: ["#2563EB", "#059669", "#D97706", "#7C3AED", "#0EA5E9"],
                borderWidth: 2,
                borderColor: "#FFFFFF",
              },
            ],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
              legend: { position: "bottom" },
            },
          },
        });
      }

      if (catCanvas && Array.isArray(metrics.revenue_by_category)) {
        new window.Chart(catCanvas, {
          type: "bar",
          data: {
            labels: metrics.revenue_by_category.map((r) => r.category),
            datasets: [
              {
                label: "Revenue ($)",
                data: metrics.revenue_by_category.map((r) => r.total),
                backgroundColor: "#2563EB",
                borderRadius: 6,
              },
            ],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
              legend: { display: false },
            },
            scales: {
              y: { beginAtZero: true },
            },
          },
        });
      }

      if (statusCanvas && Array.isArray(metrics.fleet_status_breakdown)) {
        const colorMap = {
          Available: "#059669",
          Rented: "#D97706",
          "Under Maintenance": "#DC2626",
        };
        new window.Chart(statusCanvas, {
          type: "pie",
          data: {
            labels: metrics.fleet_status_breakdown.map((r) => r.status),
            datasets: [
              {
                data: metrics.fleet_status_breakdown.map((r) => r.count),
                backgroundColor: metrics.fleet_status_breakdown.map(
                  (r) => colorMap[r.status] || "#64748B"
                ),
                borderWidth: 2,
                borderColor: "#FFFFFF",
              },
            ],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
              legend: { position: "bottom" },
            },
          },
        });
      }
    } catch (err) {
      console.error("Failed to hydrate admin charts:", err);
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    initMobileNav();
    initConfirmHelper();
    initFleetLiveFilter();
    initCarAvailabilityCalculator();
    initAdminCharts();
  });
})();
