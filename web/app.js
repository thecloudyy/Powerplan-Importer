(() => {
  const state = {
    system: null,
    settings: {},
    plansDir: "",
    defaultPlansDir: "",
    library: [],
    schemes: [],
    browseFilter: "all",
    sortBy: "recommended",
    searchQuery: "",
    activeView: "browse",
    inspectData: null,
    inspectFilter: "",
    busyItems: new Set(),
  };

  const els = {
    navItems: document.querySelectorAll(".nav-item"),
    views: document.querySelectorAll(".view"),
    viewTitle: document.getElementById("view-title"),
    navBrowseCount: document.getElementById("nav-browse-count"),
    navInstalledCount: document.getElementById("nav-installed-count"),
    activePlanDot: document.getElementById("active-plan-dot"),
    activePlanName: document.getElementById("active-plan-name"),
    activePlanGuid: document.getElementById("active-plan-guid"),
    btnResetBalanced: document.getElementById("btn-reset-balanced"),
    btnRefresh: document.getElementById("btn-refresh"),
    searchInput: document.getElementById("search-input"),
    btnClearSearch: document.getElementById("btn-clear-search"),
    browseFilters: document.getElementById("browse-filters"),
    sortSelect: document.getElementById("sort-select"),
    browseSummary: document.getElementById("browse-summary"),
    browseList: document.getElementById("browse-list"),
    installedSummary: document.getElementById("installed-summary"),
    installedList: document.getElementById("installed-list"),
    btnCleanDuplicates: document.getElementById("btn-clean-duplicates"),
    btnRestoreUltimate: document.getElementById("btn-restore-ultimate"),
    customTarget: document.getElementById("custom-target"),
    btnPickPow: document.getElementById("btn-pick-pow"),
    optActivateAfter: document.getElementById("opt-activate-after"),
    btnCustomInstall: document.getElementById("btn-custom-install"),
    libraryDirInput: document.getElementById("library-dir-input"),
    btnPickFolder: document.getElementById("btn-pick-folder"),
    btnResetFolder: document.getElementById("btn-reset-folder"),
    systemInfoGrid: document.getElementById("system-info-grid"),
    btnQuickBalanced: document.getElementById("btn-quick-balanced"),
    btnQuickUltimate: document.getElementById("btn-quick-ultimate"),
    logDrawer: document.getElementById("log-drawer"),
    logToggle: document.getElementById("log-toggle"),
    logBody: document.getElementById("log-body"),
    logLatest: document.getElementById("log-latest"),
    btnClearLog: document.getElementById("btn-clear-log"),
    inspectModal: document.getElementById("inspect-modal"),
    inspectModalTitle: document.getElementById("inspect-modal-title"),
    inspectFilter: document.getElementById("inspect-filter"),
    inspectEntries: document.getElementById("inspect-entries"),
    btnCloseInspect: document.getElementById("btn-close-inspect"),
    toastContainer: document.getElementById("toast-container"),
  };

  const viewTitles = {
    browse: ".pow Library",
    installed: "Windows Power Plans",
    custom: "Custom Import & Library Folder",
    system: "System & Presets",
  };

  function api() {
    return window.pywebview.api;
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function showToast(message, type = "info") {
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    els.toastContainer.appendChild(el);
    setTimeout(() => el.remove(), 4200);
  }

  function appendLog(res) {
    if (!res || !res.command) return;
    const entry = document.createElement("div");
    entry.className = "log-entry";
    const time = new Date().toLocaleTimeString();
    const statusLabel = res.ok ? "OK" : `ERR (${res.returncode})`;
    let html = `<div class="log-cmd">[${time}] $ ${escapeHtml(res.command)} — ${statusLabel}</div>`;
    if (res.stdout) {
      html += `<div class="log-out">${escapeHtml(res.stdout)}</div>`;
    }
    if (res.stderr) {
      html += `<div class="log-err">${escapeHtml(res.stderr)}</div>`;
    }
    if (res.error) {
      html += `<div class="log-err">${escapeHtml(res.error)}</div>`;
    }
    entry.innerHTML = html;
    els.logBody.prepend(entry);
    els.logLatest.textContent = `${res.command} (${statusLabel})`;
  }

  function switchView(viewName) {
    state.activeView = viewName;
    els.navItems.forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === viewName);
    });
    els.views.forEach((sec) => {
      sec.classList.toggle("active", sec.id === `view-${viewName}`);
    });
    els.viewTitle.textContent = viewTitles[viewName] || "PowerPlan Importer";
  }

  function applyStatePayload(payload, logSchemes = false) {
    state.system = payload.system || state.system;
    state.settings = payload.settings || state.settings;
    state.plansDir = payload.plans_dir || state.plansDir;
    state.defaultPlansDir = payload.default_plans_dir || state.defaultPlansDir;
    state.library = payload.library || [];

    const schemesRes = payload.schemes_result;
    if (schemesRes) {
      if (logSchemes) appendLog(schemesRes);
      if (schemesRes.ok && schemesRes.data) {
        state.schemes = schemesRes.data.schemes || [];
      }
    }

    els.libraryDirInput.value = state.plansDir || "";
    if (typeof state.settings.activate_on_import === "boolean") {
      els.optActivateAfter.checked = state.settings.activate_on_import;
    }

    renderActivePlanCard();
    renderBrowse();
    renderInstalled();
    renderSystemInfo();
  }

  function renderActivePlanCard() {
    const active = state.schemes.find((s) => s.active);
    if (active) {
      els.activePlanDot.className = "status-dot ok";
      els.activePlanName.textContent = active.name;
      els.activePlanGuid.textContent = active.guid;
      els.btnResetBalanced.disabled = active.is_builtin_balanced;
    } else {
      els.activePlanDot.className = "status-dot error";
      els.activePlanName.textContent = "Unknown";
      els.activePlanGuid.textContent = "Could not detect active scheme";
      els.btnResetBalanced.disabled = false;
    }
  }

  function getBuiltinPresets() {
    const active = state.schemes.find((s) => s.active);
    const activeGuid = active ? active.guid.toLowerCase() : "";
    const activeName = active ? active.name.toLowerCase() : "";

    return [
      {
        is_builtin_preset: true,
        preset_key: "balanced",
        name: "Balanced (Built-in Windows)",
        filename: "Balanced (Built-in Windows)",
        path: "builtin:balanced",
        size_bytes: 0,
        size_kb: 0,
        recommended: true,
        compat: "compatible",
        note: "Best everyday Windows 11 plan — balances performance and idle power/temps",
        categories: ["recommended", "balanced"],
        is_active: activeGuid === "381b4222-f694-41f0-9685-ff5bb260df2e" || activeName === "balanced",
      },
      {
        is_builtin_preset: true,
        preset_key: "high_performance",
        name: "High Performance (Built-in Windows)",
        filename: "High Performance (Built-in Windows)",
        path: "builtin:high_performance",
        size_bytes: 0,
        size_kb: 0,
        recommended: true,
        compat: "compatible",
        note: "Built-in Windows High Performance plan — keeps clocks high for maximum responsiveness",
        categories: ["recommended", "performance"],
        is_active: activeGuid === "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c" || activeName === "high performance",
      },
    ];
  }

  function renderBrowse() {
    const q = state.searchQuery.trim().toLowerCase();
    const filter = state.browseFilter;
    const sortBy = state.sortBy;

    const allItems = [...getBuiltinPresets(), ...state.library];
    els.navBrowseCount.textContent = String(allItems.length);
    els.btnClearSearch.classList.toggle("hidden", !q);

    let items = allItems.filter((item) => {
      if (q) {
        const hay = `${item.filename} ${item.note} ${(item.categories || []).join(" ")}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      if (filter === "all") return true;
      return (item.categories || []).includes(filter);
    });

    items.sort((a, b) => {
      if (sortBy === "recommended") {
        if (Boolean(a.is_builtin_preset) !== Boolean(b.is_builtin_preset)) {
          return a.is_builtin_preset ? -1 : 1;
        }
        if (a.recommended !== b.recommended) return a.recommended ? -1 : 1;
        const rank = (c) => (c === "compatible" ? 0 : c === "warning" ? 1 : 2);
        if (rank(a.compat) !== rank(b.compat)) return rank(a.compat) - rank(b.compat);
        return a.name.localeCompare(b.name);
      }
      if (sortBy === "size_desc") return b.size_bytes - a.size_bytes;
      if (sortBy === "size_asc") return a.size_bytes - b.size_bytes;
      return a.name.localeCompare(b.name);
    });

    const recCount = allItems.filter((i) => i.recommended).length;
    els.browseSummary.textContent = `Showing ${items.length} of ${allItems.length} plans (${recCount} recommended for your ${state.system?.cpu_vendor || ""} CPU)`;

    if (items.length === 0) {
      els.browseList.innerHTML = `<div class="empty-state">No .pow plans match your filter.</div>`;
      return;
    }

    els.browseList.innerHTML = items
      .map((item) => {
        const busy = state.busyItems.has(item.path);
        const tags = [];
        if (item.is_builtin_preset) {
          tags.push(`<span class="tag">Built-in</span>`);
          if (item.is_active) {
            tags.push(`<span class="tag tag-active">Active</span>`);
          }
        } else {
          tags.push(`<span class="tag tag-mono">${item.size_kb} KB</span>`);
        }
        if (item.recommended) {
          tags.push(`<span class="tag tag-recommended">Recommended</span>`);
        }
        if (item.compat === "mismatch") {
          tags.push(`<span class="tag tag-mismatch">CPU Mismatch</span>`);
        } else if (item.compat === "warning") {
          tags.push(`<span class="tag tag-warning">Caution</span>`);
        }

        const metaText = item.note || item.filename;
        const actionsHtml = item.is_builtin_preset
          ? item.is_active
            ? `<button class="btn btn-secondary btn-sm" disabled>Active</button>`
            : `<button class="btn btn-primary btn-sm" data-action="activate-preset" data-preset="${escapeHtml(item.preset_key)}" data-path="${escapeHtml(item.path)}" ${busy ? "disabled" : ""}>${busy ? "Working..." : "Activate"}</button>`
          : `
              <button class="btn btn-secondary btn-sm" data-action="import" data-path="${escapeHtml(item.path)}" ${busy ? "disabled" : ""}>
                ${busy ? "Working..." : "Import"}
              </button>
              <button class="btn btn-primary btn-sm" data-action="import-activate" data-path="${escapeHtml(item.path)}" ${busy ? "disabled" : ""}>
                ${busy ? "Working..." : "Import & Activate"}
              </button>
            `;

        return `
          <div class="item-card ${item.is_active ? "active-scheme" : ""}">
            <div class="item-info">
              <div class="item-header">
                <span class="item-name">${escapeHtml(item.name)}</span>
                ${tags.join("")}
              </div>
              <div class="item-meta" title="${escapeHtml(item.path)}">${escapeHtml(metaText)}</div>
            </div>
            <div class="item-actions">
              ${actionsHtml}
            </div>
          </div>
        `;
      })
      .join("");
  }

  function renderInstalled() {
    els.navInstalledCount.textContent = String(state.schemes.length);
    const dupCount = state.schemes.filter((s) => s.is_duplicate).length;
    els.btnCleanDuplicates.classList.toggle("hidden", dupCount === 0);

    const active = state.schemes.find((s) => s.active);
    els.installedSummary.textContent = `${state.schemes.length} Windows power scheme(s) installed${active ? ` — Active: ${active.name}` : ""}`;

    if (state.schemes.length === 0) {
      els.installedList.innerHTML = `<div class="empty-state">No power schemes found.</div>`;
      return;
    }

    els.installedList.innerHTML = state.schemes
      .map((s) => {
        const busy = state.busyItems.has(s.guid);
        const tags = [`<span class="tag tag-mono">${escapeHtml(s.guid)}</span>`];
        if (s.active) {
          tags.push(`<span class="tag tag-active">Active</span>`);
        }
        if (s.is_duplicate) {
          tags.push(`<span class="tag tag-warning">Duplicate</span>`);
        }
        if (s.is_builtin_balanced) {
          tags.push(`<span class="tag">Built-in</span>`);
        }

        return `
          <div class="item-card ${s.active ? "active-scheme" : ""}">
            <div class="item-info">
              <div class="item-header">
                <span class="item-name">${escapeHtml(s.name)}</span>
                ${tags.join("")}
              </div>
              <div class="item-meta">powercfg -setactive ${escapeHtml(s.guid)}</div>
            </div>
            <div class="item-actions">
              <button class="btn btn-secondary btn-sm" data-action="inspect" data-guid="${escapeHtml(s.guid)}" data-name="${escapeHtml(s.name)}">
                Inspect
              </button>
              <button class="btn btn-secondary btn-sm" data-action="export" data-guid="${escapeHtml(s.guid)}" data-name="${escapeHtml(s.name)}">
                Export
              </button>
              ${
                s.active
                  ? `<button class="btn btn-secondary btn-sm" disabled>Active</button>`
                  : `<button class="btn btn-primary btn-sm" data-action="activate" data-guid="${escapeHtml(s.guid)}" ${busy ? "disabled" : ""}>Activate</button>`
              }
              <button class="btn btn-danger btn-sm" data-action="delete" data-guid="${escapeHtml(s.guid)}" data-name="${escapeHtml(s.name)}" ${s.active || s.is_builtin_balanced || busy ? "disabled" : ""} title="${s.active ? "Switch to another plan before deleting" : "Delete this power scheme"}">
                Delete
              </button>
            </div>
          </div>
        `;
      })
      .join("");
  }

  function renderSystemInfo() {
    const sys = state.system;
    if (!sys) return;
    const cells = [
      { label: "Processor", val: sys.cpu_name },
      { label: "CPU Vendor", val: sys.cpu_vendor },
      { label: "Motherboard", val: sys.board },
      { label: "Operating System", val: sys.os_label },
      { label: "Form Factor", val: `${sys.form_factor}${sys.has_battery ? (sys.ac_online ? " (Plugged In)" : " (On Battery)") : ""}` },
      { label: "Library Folder", val: state.plansDir || state.defaultPlansDir },
    ];
    els.systemInfoGrid.innerHTML = cells
      .map(
        (c) => `
        <div class="info-cell">
          <div class="info-cell-label">${escapeHtml(c.label)}</div>
          <div class="info-cell-val">${escapeHtml(c.val)}</div>
        </div>
      `
      )
      .join("");
  }

  function renderInspectModal() {
    const data = state.inspectData;
    if (!data) return;
    const q = state.inspectFilter.trim().toLowerCase();
    const groups = data.subgroups || [];

    const htmlParts = [];
    for (const grp of groups) {
      const matchingSettings = (grp.settings || []).filter((st) => {
        if (!q) return true;
        return (
          grp.name.toLowerCase().includes(q) ||
          st.name.toLowerCase().includes(q)
        );
      });
      if (matchingSettings.length === 0) continue;

      const rowsHtml = matchingSettings
        .map(
          (st) => `
          <div class="inspect-row">
            <span>${escapeHtml(st.name)}</span>
            <span class="inspect-val">AC: ${escapeHtml(st.ac || "-")} | DC: ${escapeHtml(st.dc || "-")}</span>
          </div>
        `
        )
        .join("");

      htmlParts.push(`
        <div class="inspect-group">
          <div class="inspect-group-title">${escapeHtml(grp.name)}</div>
          ${rowsHtml}
        </div>
      `);
    }

    els.inspectEntries.innerHTML =
      htmlParts.length > 0
        ? htmlParts.join("")
        : `<div class="empty-state">No settings match your filter.</div>`;
  }

  async function refreshAll(logSchemes = true) {
    els.btnRefresh.disabled = true;
    try {
      const payload = await api().refresh_all();
      applyStatePayload(payload, logSchemes);
    } catch (err) {
      showToast(`Refresh failed: ${err}`, "error");
    } finally {
      els.btnRefresh.disabled = false;
    }
  }

  async function handleImportPow(path, activate) {
    state.busyItems.add(path);
    renderBrowse();
    try {
      const res = await api().import_pow(path, activate);
      appendLog(res);
      if (res.data && res.data.activate_result) {
        appendLog(res.data.activate_result);
      }
      if (res.ok) {
        const guid = res.data?.guid || "";
        showToast(
          activate ? `Imported & activated (${guid})` : `Imported (${guid})`,
          "success"
        );
        await refreshAll(false);
      } else {
        showToast(res.error || "Import failed", "error");
      }
    } finally {
      state.busyItems.delete(path);
      renderBrowse();
    }
  }

  async function handleActivatePreset(preset, path) {
    state.busyItems.add(path);
    renderBrowse();
    try {
      const res = await api().activate_builtin_preset(preset);
      appendLog(res);
      if (res.ok) {
        showToast(
          preset === "balanced" ? "Activated Balanced plan" : "Activated High Performance plan",
          "success"
        );
        await refreshAll(false);
      } else {
        showToast(res.error || "Failed to activate preset", "error");
      }
    } finally {
      state.busyItems.delete(path);
      renderBrowse();
    }
  }

  async function handleActivate(guid) {
    state.busyItems.add(guid);
    renderInstalled();
    try {
      const res = await api().activate_scheme(guid);
      appendLog(res);
      if (res.ok) {
        showToast("Power plan activated", "success");
        await refreshAll(false);
      } else {
        showToast(res.error || "Failed to activate", "error");
      }
    } finally {
      state.busyItems.delete(guid);
      renderInstalled();
    }
  }

  async function handleDelete(guid, name) {
    state.busyItems.add(guid);
    renderInstalled();
    try {
      const res = await api().delete_scheme(guid);
      appendLog(res);
      if (res.ok) {
        showToast(`Deleted "${name}"`, "success");
        await refreshAll(false);
      } else {
        showToast(res.error || "Failed to delete", "error");
      }
    } finally {
      state.busyItems.delete(guid);
      renderInstalled();
    }
  }

  async function handleInspect(guid, name) {
    els.inspectModalTitle.textContent = `Settings: ${name}`;
    els.inspectFilter.value = "";
    state.inspectFilter = "";
    els.inspectEntries.innerHTML = `<div class="empty-state">Querying powercfg...</div>`;
    els.inspectModal.classList.remove("hidden");

    const res = await api().query_scheme(guid);
    appendLog(res);
    if (res.ok && res.data) {
      state.inspectData = res.data;
      renderInspectModal();
    } else {
      els.inspectEntries.innerHTML = `<div class="empty-state">${escapeHtml(res.error || "Failed to query plan")}</div>`;
    }
  }

  // Event listeners
  els.navItems.forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  els.btnRefresh.addEventListener("click", () => refreshAll(true));

  els.searchInput.addEventListener("input", (e) => {
    state.searchQuery = e.target.value;
    renderBrowse();
  });

  els.btnClearSearch.addEventListener("click", () => {
    state.searchQuery = "";
    els.searchInput.value = "";
    renderBrowse();
  });

  els.browseFilters.addEventListener("click", (e) => {
    const chip = e.target.closest(".chip");
    if (!chip) return;
    state.browseFilter = chip.dataset.filter;
    els.browseFilters.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
    chip.classList.add("active");
    renderBrowse();
  });

  els.sortSelect.addEventListener("change", (e) => {
    state.sortBy = e.target.value;
    renderBrowse();
  });

  els.browseList.addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const action = btn.dataset.action;
    const path = btn.dataset.path;
    if (action === "import") handleImportPow(path, false);
    if (action === "import-activate") handleImportPow(path, true);
    if (action === "activate-preset") handleActivatePreset(btn.dataset.preset, path);
  });

  els.installedList.addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const { action, guid, name } = btn.dataset;
    if (action === "activate") handleActivate(guid);
    if (action === "delete") handleDelete(guid, name);
    if (action === "inspect") handleInspect(guid, name);
    if (action === "export") {
      const res = await api().export_scheme(guid, name);
      if (res.cancelled) return;
      appendLog(res);
      showToast(res.ok ? "Exported power plan" : (res.error || "Export failed"), res.ok ? "success" : "error");
    }
  });

  els.btnResetBalanced.addEventListener("click", async () => {
    const res = await api().reset_to_balanced();
    appendLog(res);
    if (res.ok) {
      showToast("Switched to Balanced", "success");
      await refreshAll(false);
    } else {
      showToast(res.error || "Failed to switch", "error");
    }
  });

  els.btnQuickBalanced.addEventListener("click", () => els.btnResetBalanced.click());

  async function restoreUltimate(activate) {
    const res = await api().restore_ultimate_performance(activate);
    appendLog(res);
    if (res.ok) {
      showToast(
        activate ? "Restored & activated Ultimate Performance" : "Restored Ultimate Performance",
        "success"
      );
      await refreshAll(false);
    } else {
      showToast(res.error || "Failed to restore Ultimate Performance", "error");
    }
  }

  els.btnRestoreUltimate.addEventListener("click", () => restoreUltimate(false));
  els.btnQuickUltimate.addEventListener("click", () => restoreUltimate(true));

  els.btnCleanDuplicates.addEventListener("click", async () => {
    els.btnCleanDuplicates.disabled = true;
    try {
      const res = await api().clean_duplicates();
      for (const d of res.deleted || []) {
        appendLog(d.result);
      }
      if (res.ok) {
        showToast(`Removed ${res.deleted_count} duplicate scheme(s)`, "success");
      } else {
        showToast(res.error || "Some duplicates could not be removed", "error");
      }
      await refreshAll(false);
    } finally {
      els.btnCleanDuplicates.disabled = false;
    }
  });

  els.btnPickPow.addEventListener("click", async () => {
    const res = await api().pick_pow_file();
    if (res.ok && res.path) {
      els.customTarget.value = res.path;
    }
  });

  els.optActivateAfter.addEventListener("change", async (e) => {
    await api().update_settings({ activate_on_import: e.target.checked });
  });

  els.btnCustomInstall.addEventListener("click", async () => {
    const path = els.customTarget.value.trim();
    if (!path) {
      showToast("Please select or enter a .pow file path", "error");
      return;
    }
    await handleImportPow(path, els.optActivateAfter.checked);
  });

  els.btnPickFolder.addEventListener("click", async () => {
    const res = await api().pick_plans_folder();
    if (res.ok && res.path) {
      showToast("Library folder updated", "success");
      await refreshAll(false);
    }
  });

  els.btnResetFolder.addEventListener("click", async () => {
    await api().reset_plans_folder();
    showToast("Reset to default Power Plans folder", "success");
    await refreshAll(false);
  });

  els.logToggle.addEventListener("click", (e) => {
    if (e.target === els.btnClearLog) return;
    els.logDrawer.classList.toggle("open");
  });

  els.btnClearLog.addEventListener("click", (e) => {
    e.stopPropagation();
    els.logBody.innerHTML = "";
    els.logLatest.textContent = "Cleared";
  });

  els.btnCloseInspect.addEventListener("click", () => {
    els.inspectModal.classList.add("hidden");
  });

  els.inspectModal.addEventListener("click", (e) => {
    if (e.target === els.inspectModal) {
      els.inspectModal.classList.add("hidden");
    }
  });

  els.inspectFilter.addEventListener("input", (e) => {
    state.inspectFilter = e.target.value;
    renderInspectModal();
  });

  window.addEventListener("pywebviewready", async () => {
    try {
      const payload = await api().get_initial_state();
      applyStatePayload(payload, true);
    } catch (err) {
      showToast(`Startup error: ${err}`, "error");
    }
  });
})();
