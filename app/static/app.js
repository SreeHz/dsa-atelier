/* ═══════════════════════════════════════════════════════════════════════════
   THE ALGORITHMIC ATELIER — FRONTEND CONTROLLER
   Pure vanilla JavaScript · Zero CDN dependencies · Pure copy-paste workflow
   ═══════════════════════════════════════════════════════════════════════════ */

(function () {
  "use strict";

  const DRAFT_KEY = "atelier_draft_v1";
  const THEME_KEY = "atelier_theme";
  const LAYOUT_KEY = "atelier_layout";
  const SIDEBAR_KEY = "atelier_sidebar_collapsed";

  // ── Application State ───────────────────────────────────────────────────
  const app = {
    state: null, // Latest /api/state payload
    editingId: null, // null = New Entry, string = Editing existing problem ID
    difficulty: "Medium",
    layout: "2plus1",
    questionMode: "write", // "write" | "preview"
    workflowWrap: false,
    workflowExpanded: false,
    expandedChapters: new Set(),
    activeChapterFilter: null, // topic_id or null
    searchQuery: "",
    titleManuallyEdited: false,
    difficultyManuallyEdited: false,
    deleteConfirmArmed: false,
    deleteConfirmTimer: null,
    isSubmitting: false,
    draftTimer: null,
    previewSeq: 0,

    // Quiet Flow Stopwatch
    swSeconds: 0,
    swRunning: false,
    swManuallyPaused: false,
    swInterval: null,

    // Active Recall Modal
    revisitOpen: false,
    revisitCurrentId: null,
    revisitFilterTopic: "all",
    revisitSeenIds: new Set(),
  };

  // ── DOM References ──────────────────────────────────────────────────────
  const $ = (id) => document.getElementById(id);

  const dom = {
    appShell: $("appShell"),
    sidebarToggleBtn: $("sidebarToggleBtn"),
    masteryStrip: $("masteryStrip"),
    statStreak: $("statStreak"),
    statTotal: $("statTotal"),
    statUnlocked: $("statUnlocked"),

    swUnit: $("stopwatchUnit"),
    swDisplay: $("swDisplay"),
    swToggleBtn: $("swToggleBtn"),
    swResetBtn: $("swResetBtn"),

    revisitBtn: $("revisitBtn"),
    openPdfBtn: $("openPdfBtn"),
    pdfPageBadge: $("pdfPageBadge"),
    themeToggleBtn: $("themeToggleBtn"),
    themeToggleLabel: $("themeToggleLabel"),

    heatmapWeekdays: $("heatmapWeekdays"),
    heatmapGrid: $("heatmapGrid"),
    heatmapSummary: $("heatmapSummary"),
    heatmapBest: $("heatmapBest"),
    ledgerSearch: $("ledgerSearch"),
    ledgerSearchClear: $("ledgerSearchClear"),
    newEntryBtn: $("newEntryBtn"),
    activeFilterBar: $("activeFilterBar"),
    activeFilterText: $("activeFilterText"),
    clearChapterFilterBtn: $("clearChapterFilterBtn"),
    chapterLedger: $("chapterLedger"),

    addChapterTrigger: $("addChapterTrigger"),
    addChapterForm: $("addChapterForm"),
    newChapterInput: $("newChapterInput"),
    cancelChapterBtn: $("cancelChapterBtn"),

    editModeBanner: $("editModeBanner"),
    editModeMeta: $("editModeMeta"),
    deleteEntryBtn: $("deleteEntryBtn"),
    exitEditModeBtn: $("exitEditModeBtn"),

    topicSelect: $("topicSelect"),
    titleInput: $("titleInput"),
    difficultySegment: $("difficultySegment"),
    layoutSegment: $("layoutSegment"),
    insightInput: $("insightInput"),

    windowsGrid: $("windowsGrid"),
    window03: $("window03"),
    expandBackdrop: $("expandBackdrop"),

    questionMetric: $("questionMetric"),
    qWriteBtn: $("qWriteBtn"),
    qPreviewBtn: $("qPreviewBtn"),
    questionInput: $("questionInput"),
    questionPreview: $("questionPreview"),

    pythonMetric: $("pythonMetric"),
    pythonGutter: $("pythonGutter"),
    pythonInput: $("pythonInput"),

    workflowMetric: $("workflowMetric"),
    workflowWrapBtn: $("workflowWrapBtn"),
    workflowExpandBtn: $("workflowExpandBtn"),
    workflowBody: $("workflowBody"),
    workflowInput: $("workflowInput"),

    consoleLed: $("consoleLed"),
    consoleStatus: $("consoleStatus"),
    draftStatus: $("draftStatus"),
    liveClock: $("liveClock"),
    clearDraftBtn: $("clearDraftBtn"),
    executeBtn: $("executeBtn"),
    executeBtnLabel: $("executeBtnLabel"),

    revisitModal: $("revisitModal"),
    revisitChapterFilter: $("revisitChapterFilter"),
    revisitNextBtn: $("revisitNextBtn"),
    revisitOpenWorkbenchBtn: $("revisitOpenWorkbenchBtn"),
    revisitCloseBtn: $("revisitCloseBtn"),
    revisitEmpty: $("revisitEmpty"),
    revisitEmptyCloseBtn: $("revisitEmptyCloseBtn"),
    revisitContent: $("revisitContent"),
    revisitChapterTag: $("revisitChapterTag"),
    revisitDiffTag: $("revisitDiffTag"),
    revisitTimestamp: $("revisitTimestamp"),
    revisitTitle: $("revisitTitle"),
    revisitQuestionHtml: $("revisitQuestionHtml"),
    revisitInsightText: $("revisitInsightText"),
    revisitPythonCode: $("revisitPythonCode"),
    revisitCopyCodeBtn: $("revisitCopyCodeBtn"),
    revisitWorkflowText: $("revisitWorkflowText"),
    revisitPoolCount: $("revisitPoolCount"),
    revisitToggleAllBtn: $("revisitToggleAllBtn"),
    revisitFooter: $("revisitFooter"),

    tooltip: $("atelierTooltip"),
    toastRegion: $("toastRegion"),
  };

  // ── Utilities ───────────────────────────────────────────────────────────
  function pad2(n) {
    return String(Math.max(0, Number(n) || 0)).padStart(2, "0");
  }

  function escapeHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatDuration(sec) {
    const total = Math.max(0, Math.floor(Number(sec) || 0));
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    return `${pad2(h)}:${pad2(m)}:${pad2(s)}`;
  }

  function formatShortDuration(sec) {
    const total = Math.max(0, Math.floor(Number(sec) || 0));
    if (total === 0) return "";
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    if (h > 0) return `${h}h ${m}m`;
    if (m > 0) return `${m}m ${s}s`;
    return `${s}s`;
  }

  function formatCompactDate(loggedDisplay) {
    if (!loggedDisplay) return "";
    // Convert "Nov 28, 2026 · 08:25 PM" -> "Nov 28 · 08:25 PM"
    return loggedDisplay.replace(/,\s*\d{4}\s*·/, " ·");
  }

  function formatClockNow() {
    const now = new Date();
    const days = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    let hours = now.getHours();
    const ampm = hours >= 12 ? "PM" : "AM";
    hours = hours % 12 || 12;
    return `${days[now.getDay()]} ${months[now.getMonth()]} ${pad2(now.getDate())} · ${pad2(hours)}:${pad2(now.getMinutes())} ${ampm}`;
  }

  function formatIsoDateReadable(isoYmd) {
    const parts = String(isoYmd || "").split("-");
    if (parts.length !== 3) return isoYmd;
    const d = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    return `${months[d.getMonth()]} ${d.getDate()}, ${d.getFullYear()}`;
  }

  function weekdayLetter(isoYmd) {
    const parts = String(isoYmd || "").split("-");
    if (parts.length !== 3) return "";
    const d = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
    return ["S", "M", "T", "W", "T", "F", "S"][d.getDay()];
  }

  function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  // ── API Client ──────────────────────────────────────────────────────────
  async function apiRequest(url, options = {}) {
    const opts = {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    };
    const res = await fetch(url, opts);
    let data = null;
    try {
      data = await res.json();
    } catch (_) {
      data = null;
    }
    if (!res.ok) {
      const msg = (data && (data.error || data.message)) || `Request failed (${res.status})`;
      throw new Error(msg);
    }
    return data;
  }

  // ── Theme Management ────────────────────────────────────────────────────
  function syncThemeUI() {
    const theme = document.documentElement.getAttribute("data-theme") === "obsidian" ? "obsidian" : "daylight";
    const isDark = theme === "obsidian";
    dom.themeToggleLabel.textContent = isDark ? "Day" : "Night";
    const nightIcon = dom.themeToggleBtn.querySelector(".theme-icon-night");
    const dayIcon = dom.themeToggleBtn.querySelector(".theme-icon-day");
    if (nightIcon) nightIcon.hidden = isDark;
    if (dayIcon) dayIcon.hidden = !isDark;
  }

  function toggleTheme() {
    const current = document.documentElement.getAttribute("data-theme");
    const next = current === "obsidian" ? "daylight" : "obsidian";
    document.documentElement.setAttribute("data-theme", next);
    try {
      localStorage.setItem(THEME_KEY, next);
    } catch (_) {}
    syncThemeUI();
  }

  // ── Layout & Sidebar Preferences ────────────────────────────────────────
  function setLayout(layout) {
    app.layout = layout === "3col" ? "3col" : "2plus1";
    dom.windowsGrid.classList.toggle("layout-2plus1", app.layout === "2plus1");
    dom.windowsGrid.classList.toggle("layout-3col", app.layout === "3col");
    dom.layoutSegment.querySelectorAll(".layout-opt").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.layout === app.layout);
    });
    try {
      localStorage.setItem(LAYOUT_KEY, app.layout);
    } catch (_) {}
  }

  function setSidebarCollapsed(collapsed) {
    dom.appShell.classList.toggle("sidebar-collapsed", collapsed);
    dom.sidebarToggleBtn.setAttribute("aria-expanded", String(!collapsed));
    try {
      localStorage.setItem(SIDEBAR_KEY, collapsed ? "1" : "0");
    } catch (_) {}
  }

  // ── Quiet Flow Stopwatch ────────────────────────────────────────────────
  function renderStopwatch() {
    dom.swDisplay.textContent = formatDuration(app.swSeconds);
    dom.swUnit.classList.toggle("is-running", app.swRunning);
    const playIcon = dom.swToggleBtn.querySelector(".sw-icon-play");
    const pauseIcon = dom.swToggleBtn.querySelector(".sw-icon-pause");
    if (playIcon) playIcon.hidden = app.swRunning;
    if (pauseIcon) pauseIcon.hidden = !app.swRunning;
  }

  function startStopwatch() {
    if (app.swRunning) return;
    app.swRunning = true;
    app.swManuallyPaused = false;
    renderStopwatch();
    app.swInterval = setInterval(() => {
      app.swSeconds += 1;
      dom.swDisplay.textContent = formatDuration(app.swSeconds);
    }, 1000);
  }

  function pauseStopwatch(manual = false) {
    if (app.swInterval) {
      clearInterval(app.swInterval);
      app.swInterval = null;
    }
    app.swRunning = false;
    if (manual) app.swManuallyPaused = true;
    renderStopwatch();
  }

  function resetStopwatch(seconds = 0) {
    pauseStopwatch(false);
    app.swSeconds = Math.max(0, Number(seconds) || 0);
    app.swManuallyPaused = false;
    renderStopwatch();
  }

  function maybeAutoStartStopwatch() {
    if (!app.swRunning && !app.swManuallyPaused && !app.editingId) {
      startStopwatch();
    }
  }

  // ── Tooltip ─────────────────────────────────────────────────────────────
  function showTooltip(targetEl, primaryText, secondaryText) {
    dom.tooltip.innerHTML = secondaryText
      ? `${escapeHtml(primaryText)}<span class="tt-sub">${escapeHtml(secondaryText)}</span>`
      : escapeHtml(primaryText);
    dom.tooltip.hidden = false;
    const rect = targetEl.getBoundingClientRect();
    const ttRect = dom.tooltip.getBoundingClientRect();
    let left = rect.left + rect.width / 2 - ttRect.width / 2;
    left = Math.max(8, Math.min(window.innerWidth - ttRect.width - 8, left));
    let top = rect.bottom + 7;
    if (top + ttRect.height > window.innerHeight - 8) {
      top = rect.top - ttRect.height - 7;
    }
    dom.tooltip.style.left = `${Math.round(left)}px`;
    dom.tooltip.style.top = `${Math.round(top)}px`;
  }

  function hideTooltip() {
    dom.tooltip.hidden = true;
  }

  // ── Toast Notifications ─────────────────────────────────────────────────
  function showToast({ title, meta = "", pdfUrl = "", variant = "vermilion", duration = 8000 }) {
    const toast = document.createElement("div");
    toast.className = `atelier-toast${variant === "error" ? " toast-error" : variant === "neutral" ? " toast-neutral" : ""}`;
    const actionHtml = pdfUrl
      ? `<div class="toast-actions"><a class="toast-link" href="${escapeHtml(pdfUrl)}" target="_blank" rel="noopener noreferrer">Open Updated PDF &#8599;</a></div>`
      : "";
    toast.innerHTML = `
      <div class="toast-content">
        <div class="toast-title">${escapeHtml(title)}</div>
        ${meta ? `<div class="toast-meta">${escapeHtml(meta)}</div>` : ""}
        ${actionHtml}
      </div>
      <button type="button" class="toast-close" aria-label="Dismiss">&times;</button>
    `;

    let timer = null;
    const remove = () => {
      if (timer) clearTimeout(timer);
      toast.remove();
    };
    toast.querySelector(".toast-close").addEventListener("click", remove);
    toast.addEventListener("mouseenter", () => { if (timer) clearTimeout(timer); });
    toast.addEventListener("mouseleave", () => { timer = setTimeout(remove, 3500); });
    dom.toastRegion.appendChild(toast);
    timer = setTimeout(remove, duration);
  }

  // ── Render Top Instrument Bar & Telemetry ───────────────────────────────
  function renderTopBar() {
    if (!app.state) return;
    const { topics, stats, pdf } = app.state;
    const counts = (stats && stats.chapter_counts) || {};
    const lastLogged = (stats && stats.chapter_last_logged) || {};
    const selectedTopicId = dom.topicSelect.value;

    // 16-Chapter Mastery Strip
    dom.masteryStrip.innerHTML = "";
    topics.forEach((topic) => {
      const count = counts[topic.id] || 0;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "mastery-cell";
      if (count > 0) btn.classList.add("is-unlocked");
      if (topic.id === selectedTopicId) btn.classList.add("is-selected");
      if (topic.id === app.activeChapterFilter) btn.classList.add("is-filtered");
      btn.textContent = pad2(topic.num);
      btn.dataset.topicId = topic.id;
      btn.setAttribute("aria-label", `${pad2(topic.num)} ${topic.name}: ${count} logged`);

      const primaryTt = `${pad2(topic.num)} · ${topic.name}`;
      const subTt = count > 0
        ? `${count} logged${lastLogged[topic.id] ? " · Last " + formatCompactDate(lastLogged[topic.id]) : ""}`
        : "Open chapter · Click to select";

      btn.addEventListener("mouseenter", () => showTooltip(btn, primaryTt, subTt));
      btn.addEventListener("mouseleave", hideTooltip);
      btn.addEventListener("focus", () => showTooltip(btn, primaryTt, subTt));
      btn.addEventListener("blur", hideTooltip);
      btn.addEventListener("click", () => handleMasteryCellClick(topic));
      dom.masteryStrip.appendChild(btn);
    });

    // Telemetry Readout
    const streak = (stats && stats.current_streak) || 0;
    const total = (stats && stats.total_solved) || 0;
    const unlocked = (stats && stats.topics_unlocked) || 0;
    const totalTopics = (stats && stats.total_topics) || topics.length || 16;

    dom.statStreak.textContent = `${pad2(streak)}D`;
    dom.statTotal.textContent = String(total);
    dom.statUnlocked.textContent = `${unlocked}/${totalTopics}`;

    // Live PDF Link & Page Count Badge
    const pdfBase = (pdf && pdf.url) || "/pdf/DSA_Master_Log.pdf";
    const bust = Date.now();
    dom.openPdfBtn.href = `${pdfBase}?t=${bust}`;
    const pages = (pdf && pdf.page_count) ? pdf.page_count : (totalTopics + 1);
    dom.pdfPageBadge.textContent = `${pages}P`;
  }

  function handleMasteryCellClick(topic) {
    // Select topic in composer (when creating new entry)
    if (!app.editingId) {
      dom.topicSelect.value = topic.id;
      scheduleDraftSave();
    }

    // If clicking an already-filtered chapter, clear filter; else expand & focus chapter in ledger
    if (app.activeChapterFilter === topic.id) {
      app.activeChapterFilter = null;
    } else {
      app.expandedChapters.add(topic.id);
      const count = (app.state.stats && app.state.stats.chapter_counts && app.state.stats.chapter_counts[topic.id]) || 0;
      if (count > 0) {
        app.activeChapterFilter = topic.id;
      } else {
        app.activeChapterFilter = null;
      }
    }

    // Ensure sidebar is visible when user clicks mastery strip to inspect a chapter
    if (dom.appShell.classList.contains("sidebar-collapsed")) {
      setSidebarCollapsed(false);
    }

    renderTopBar();
    renderLedger();

    // Smooth scroll + brief flash in ledger
    const targetGroup = dom.chapterLedger.querySelector(`[data-chapter-id="${CSS.escape(topic.id)}"]`);
    if (targetGroup) {
      targetGroup.scrollIntoView({ block: "nearest", behavior: "smooth" });
      targetGroup.classList.add("is-flash");
      setTimeout(() => targetGroup.classList.remove("is-flash"), 500);
    }
  }

  // ── Render 12-Week Execution Heatmap ────────────────────────────────────
  function renderHeatmap() {
    if (!app.state || !app.state.stats) return;
    const heatmap = app.state.stats.heatmap || [];
    dom.heatmapGrid.innerHTML = "";
    dom.heatmapWeekdays.innerHTML = "";

    // Build weekday row labels based on the first 7 days of the 84-day matrix
    for (let r = 0; r < 7; r++) {
      const span = document.createElement("span");
      if (heatmap[r] && (r === 0 || r === 2 || r === 4 || r === 6)) {
        span.textContent = weekdayLetter(heatmap[r].date);
      }
      dom.heatmapWeekdays.appendChild(span);
    }

    let sum84 = 0;
    const lastIdx = heatmap.length - 1;
    heatmap.forEach((day, idx) => {
      const count = Number(day.count) || 0;
      sum84 += count;
      const level = count === 0 ? 0 : count === 1 ? 1 : count === 2 ? 2 : count === 3 ? 3 : 4;
      const cell = document.createElement("div");
      cell.className = `hm-cell lv-${level}${idx === lastIdx ? " is-today" : ""}`;
      cell.setAttribute("role", "gridcell");
      const label = `${formatIsoDateReadable(day.date)}`;
      const sub = count === 0 ? "No executions" : `${count} ${count === 1 ? "execution" : "executions"}`;
      cell.setAttribute("aria-label", `${label}: ${sub}`);
      cell.addEventListener("mouseenter", () => showTooltip(cell, label, sub));
      cell.addEventListener("mouseleave", hideTooltip);
      dom.heatmapGrid.appendChild(cell);
    });

    dom.heatmapSummary.textContent = `84 days · ${sum84} logged`;
    dom.heatmapBest.textContent = `BEST ${pad2(app.state.stats.longest_streak || 0)}D`;
  }

  // ── Render Topic Dropdown ───────────────────────────────────────────────
  function renderTopicSelect(preferredTopicId = null) {
    if (!app.state) return;
    const { topics, stats } = app.state;
    const counts = (stats && stats.chapter_counts) || {};
    const prevValue = preferredTopicId || dom.topicSelect.value;

    dom.topicSelect.innerHTML = "";
    topics.forEach((topic) => {
      const count = counts[topic.id] || 0;
      const opt = document.createElement("option");
      opt.value = topic.id;
      opt.textContent = `${pad2(topic.num)} · ${topic.name} (${count})`;
      dom.topicSelect.appendChild(opt);
    });

    if (prevValue && topics.some((t) => t.id === prevValue)) {
      dom.topicSelect.value = prevValue;
    } else if (topics.length > 0) {
      dom.topicSelect.value = topics[0].id;
    }
  }

  // ── Render Left Chapter Ledger ──────────────────────────────────────────
  function renderLedger() {
    if (!app.state) return;
    const { topics, problems } = app.state;
    const query = app.searchQuery.trim().toLowerCase();

    // Update active filter bar
    if (app.activeChapterFilter) {
      const t = topics.find((x) => x.id === app.activeChapterFilter);
      if (t) {
        dom.activeFilterText.textContent = `Chapter ${pad2(t.num)} · ${t.name}`;
        dom.activeFilterBar.hidden = false;
      } else {
        app.activeChapterFilter = null;
        dom.activeFilterBar.hidden = true;
      }
    } else {
      dom.activeFilterBar.hidden = true;
    }

    // Group problems by topic_id (chronological stack)
    const byTopic = new Map();
    topics.forEach((t) => byTopic.set(t.id, []));
    problems.forEach((p) => {
      if (!byTopic.has(p.topic_id)) byTopic.set(p.topic_id, []);
      byTopic.get(p.topic_id).push(p);
    });

    dom.chapterLedger.innerHTML = "";
    let renderedCount = 0;

    topics.forEach((topic) => {
      if (app.activeChapterFilter && topic.id !== app.activeChapterFilter) {
        return;
      }

      const topicProblems = byTopic.get(topic.id) || [];
      const chapterMatches = !query ||
        topic.name.toLowerCase().includes(query) ||
        pad2(topic.num).includes(query);

      const matchingProblems = query
        ? topicProblems.filter((p) =>
            (p.title || "").toLowerCase().includes(query) ||
            (p.key_insight || "").toLowerCase().includes(query) ||
            (p.difficulty || "").toLowerCase().includes(query)
          )
        : topicProblems;

      if (query && !chapterMatches && matchingProblems.length === 0) {
        return;
      }

      renderedCount += 1;
      const listToShow = (query && !chapterMatches) ? matchingProblems : topicProblems;
      const hasEntries = topicProblems.length > 0;
      const isExpanded = Boolean(query) || app.expandedChapters.has(topic.id) || app.activeChapterFilter === topic.id;

      const group = document.createElement("div");
      group.className = `chapter-group${hasEntries ? " has-entries" : ""}${isExpanded ? " is-expanded" : ""}`;
      group.dataset.chapterId = topic.id;

      const row = document.createElement("button");
      row.type = "button";
      row.className = "chapter-row";
      row.setAttribute("aria-expanded", String(isExpanded));
      row.innerHTML = `
        <svg class="chapter-chevron" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">
          <polyline points="4,2.2 8.2,6 4,9.8"/>
        </svg>
        <span class="chapter-num">${pad2(topic.num)}</span>
        <span class="chapter-name" title="${escapeHtml(topic.name)}">${escapeHtml(topic.name)}</span>
        <span class="chapter-count">${topicProblems.length}</span>
      `;

      row.addEventListener("click", () => {
        if (app.expandedChapters.has(topic.id)) {
          app.expandedChapters.delete(topic.id);
        } else {
          app.expandedChapters.add(topic.id);
        }
        if (!app.editingId) {
          dom.topicSelect.value = topic.id;
          renderTopBar();
          scheduleDraftSave();
        }
        renderLedger();
      });

      const entriesWrap = document.createElement("div");
      entriesWrap.className = "chapter-entries";

      if (listToShow.length === 0) {
        const empty = document.createElement("div");
        empty.className = "chapter-empty-note";
        empty.textContent = "Open chapter — ready for first entry";
        entriesWrap.appendChild(empty);
      } else {
        listToShow.forEach((prob) => {
          const item = document.createElement("button");
          item.type = "button";
          item.className = `problem-item${app.editingId === prob.id ? " is-editing" : ""}`;
          const diffClass = `diff-${String(prob.difficulty || "Medium").toLowerCase()}`;
          const compactTime = formatCompactDate(prob.logged_display);
          item.title = `${prob.title} · ${prob.difficulty} · ${prob.logged_display || ""}`;
          item.innerHTML = `
            <span class="diff-dot ${diffClass}" aria-hidden="true"></span>
            <span class="problem-item-info">
              <span class="problem-item-title">${escapeHtml(prob.title)}</span>
              <span class="problem-item-time">${escapeHtml(compactTime)}</span>
            </span>
          `;
          item.addEventListener("click", () => loadProblemIntoEditor(prob));
          entriesWrap.appendChild(item);
        });
      }

      group.appendChild(row);
      group.appendChild(entriesWrap);
      dom.chapterLedger.appendChild(group);
    });

    if (renderedCount === 0) {
      const none = document.createElement("div");
      none.className = "ledger-no-results";
      none.textContent = `No chapters or entries matching "${app.searchQuery}".`;
      dom.chapterLedger.appendChild(none);
    }

    dom.newEntryBtn.classList.toggle("is-highlighted", Boolean(app.editingId));
  }

  // ── Difficulty & Edit Mode ──────────────────────────────────────────────
  function setDifficulty(diff, manual = false) {
    const normalized = ["Easy", "Medium", "Hard"].includes(diff) ? diff : "Medium";
    app.difficulty = normalized;
    if (manual) app.difficultyManuallyEdited = true;
    dom.difficultySegment.querySelectorAll(".diff-opt").forEach((btn) => {
      const active = btn.dataset.diff === normalized;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-checked", String(active));
    });
  }

  function resetDeleteConfirm() {
    app.deleteConfirmArmed = false;
    if (app.deleteConfirmTimer) {
      clearTimeout(app.deleteConfirmTimer);
      app.deleteConfirmTimer = null;
    }
    dom.deleteEntryBtn.textContent = "Delete Entry";
    dom.deleteEntryBtn.classList.remove("is-confirming");
  }

  function loadProblemIntoEditor(problem) {
    app.editingId = problem.id;
    app.titleManuallyEdited = true;
    app.difficultyManuallyEdited = true;
    resetDeleteConfirm();

    dom.topicSelect.value = problem.topic_id;
    dom.titleInput.value = problem.title || "";
    setDifficulty(problem.difficulty || "Medium", true);
    dom.insightInput.value = problem.key_insight || "";
    dom.questionInput.value = problem.question_md || "";
    dom.pythonInput.value = problem.python_code || "";
    dom.workflowInput.value = problem.workflow_text || "";

    // Seed stopwatch with stored solve_duration_sec (paused)
    resetStopwatch(problem.solve_duration_sec || 0);

    // Ensure Write mode or update preview
    if (app.questionMode === "preview") {
      refreshMarkdownPreview();
    }
    updateAllEditorMetrics();

    // Update Edit Mode UI
    const durLabel = formatShortDuration(problem.solve_duration_sec);
    dom.editModeMeta.textContent = `Logged ${problem.logged_display || ""}${durLabel ? " · " + durLabel : ""}`;
    dom.editModeBanner.hidden = false;
    dom.executeBtnLabel.textContent = "UPDATE & REBUILD PDF";
    dom.clearDraftBtn.textContent = "Cancel Edit";
    dom.draftStatus.textContent = "Editing archived entry";

    app.expandedChapters.add(problem.topic_id);
    renderTopBar();
    renderLedger();
  }

  function enterNewEntryMode({ restoreDraft = false, keepTopic = true } = {}) {
    const prevTopic = dom.topicSelect.value;
    app.editingId = null;
    app.titleManuallyEdited = false;
    app.difficultyManuallyEdited = false;
    resetDeleteConfirm();

    dom.editModeBanner.hidden = true;
    dom.executeBtnLabel.textContent = "EXECUTE · COMMIT TO PDF";
    dom.clearDraftBtn.textContent = "Clear Draft";

    if (restoreDraft && loadDraftFromStorage()) {
      // Loaded from localStorage draft
    } else {
      if (!keepTopic && app.state && app.state.topics.length) {
        dom.topicSelect.value = app.state.topics[0].id;
      } else if (prevTopic) {
        dom.topicSelect.value = prevTopic;
      }
      dom.titleInput.value = "";
      setDifficulty("Medium", false);
      dom.insightInput.value = "";
      dom.questionInput.value = "";
      dom.pythonInput.value = "";
      dom.workflowInput.value = "";
      dom.draftStatus.textContent = "Clean slate";
    }

    resetStopwatch(0);
    setQuestionMode("write");
    updateAllEditorMetrics();
    renderTopBar();
    renderLedger();
  }

  // ── Draft Autosave (localStorage, New Entry mode only) ──────────────────
  function hasDraftContent() {
    return Boolean(
      dom.titleInput.value.trim() ||
      dom.insightInput.value.trim() ||
      dom.questionInput.value.trim() ||
      dom.pythonInput.value.trim() ||
      dom.workflowInput.value.trim()
    );
  }

  function saveDraftNow() {
    if (app.editingId) return;
    try {
      if (!hasDraftContent()) {
        localStorage.removeItem(DRAFT_KEY);
        dom.draftStatus.textContent = "Clean slate";
        return;
      }
      const payload = {
        topic_id: dom.topicSelect.value,
        title: dom.titleInput.value,
        difficulty: app.difficulty,
        key_insight: dom.insightInput.value,
        question_md: dom.questionInput.value,
        python_code: dom.pythonInput.value,
        workflow_text: dom.workflowInput.value,
        saved_at: Date.now(),
      };
      localStorage.setItem(DRAFT_KEY, JSON.stringify(payload));
      dom.draftStatus.textContent = "Draft autosaved";
    } catch (_) {
      // Ignore quota errors on extreme inputs
    }
  }

  function scheduleDraftSave() {
    if (app.editingId) return;
    if (app.draftTimer) clearTimeout(app.draftTimer);
    app.draftTimer = setTimeout(saveDraftNow, 320);
  }

  function clearDraftStorage() {
    try {
      localStorage.removeItem(DRAFT_KEY);
    } catch (_) {}
  }

  function loadDraftFromStorage() {
    try {
      const raw = localStorage.getItem(DRAFT_KEY);
      if (!raw) return false;
      const draft = JSON.parse(raw);
      if (!draft || typeof draft !== "object") return false;
      const anyText = Boolean(
        (draft.title || "").trim() ||
        (draft.key_insight || "").trim() ||
        (draft.question_md || "").trim() ||
        (draft.python_code || "").trim() ||
        (draft.workflow_text || "").trim()
      );
      if (!anyText) return false;

      if (draft.topic_id && app.state && app.state.topics.some((t) => t.id === draft.topic_id)) {
        dom.topicSelect.value = draft.topic_id;
      }
      dom.titleInput.value = draft.title || "";
      app.titleManuallyEdited = Boolean((draft.title || "").trim());
      setDifficulty(draft.difficulty || "Medium", false);
      dom.insightInput.value = draft.key_insight || "";
      dom.questionInput.value = draft.question_md || "";
      dom.pythonInput.value = draft.python_code || "";
      dom.workflowInput.value = draft.workflow_text || "";
      dom.draftStatus.textContent = "Draft restored";
      return true;
    } catch (_) {
      return false;
    }
  }

  // ── Window 01: Markdown Auto-Extract + Live Preview ─────────────────────
  function autoExtractFromQuestion(md) {
    if (!md) return;
    // Auto-populate Problem Title from first heading if user hasn't manually edited title
    if (!app.titleManuallyEdited || !dom.titleInput.value.trim()) {
      const headingMatch = md.match(/^\s*#{1,3}\s+(.+)$/m);
      if (headingMatch) {
        const cleaned = headingMatch[1]
          .replace(/\*\*(.*?)\*\*/g, "$1")
          .replace(/`([^`]+)`/g, "$1")
          .replace(/\s+#+\s*$/, "")
          .trim();
        if (cleaned) {
          dom.titleInput.value = cleaned;
          dom.titleInput.classList.remove("is-invalid");
        }
      }
    }

    // Auto-detect Difficulty from **Difficulty:** Easy|Medium|Hard if untouched
    if (!app.difficultyManuallyEdited) {
      const diffMatch = md.match(/(?:\*\*)?Difficulty(?:\*\*)?\s*:?\s*(?:\*\*)?\s*(Easy|Medium|Hard)\b/i);
      if (diffMatch) {
        const raw = diffMatch[1].toLowerCase();
        const canonical = raw === "easy" ? "Easy" : raw === "hard" ? "Hard" : "Medium";
        setDifficulty(canonical, false);
      }
    }
  }

  function updateQuestionMetric() {
    const len = dom.questionInput.value.length;
    dom.questionMetric.textContent = `${len.toLocaleString()} chars`;
  }

  async function refreshMarkdownPreview() {
    const md = dom.questionInput.value;
    if (!md.trim()) {
      dom.questionPreview.innerHTML = `<p class="md-preview-empty">Nothing to preview yet. Paste Markdown &amp; LaTeX math in Write mode.</p>`;
      return;
    }
    const seq = ++app.previewSeq;
    dom.questionPreview.innerHTML = `<p class="md-preview-empty">Typesetting Markdown &amp; math...</p>`;
    try {
      const data = await apiRequest("/api/preview-md", {
        method: "POST",
        body: JSON.stringify({ markdown: md }),
      });
      if (seq === app.previewSeq) {
        dom.questionPreview.innerHTML = data.html || "";
      }
    } catch (err) {
      if (seq === app.previewSeq) {
        dom.questionPreview.innerHTML = `<p class="md-preview-empty">Preview unavailable: ${escapeHtml(err.message)}</p>`;
      }
    }
  }

  function setQuestionMode(mode) {
    app.questionMode = mode === "preview" ? "preview" : "write";
    const isPreview = app.questionMode === "preview";
    dom.qWriteBtn.classList.toggle("is-active", !isPreview);
    dom.qWriteBtn.setAttribute("aria-selected", String(!isPreview));
    dom.qPreviewBtn.classList.toggle("is-active", isPreview);
    dom.qPreviewBtn.setAttribute("aria-selected", String(isPreview));
    dom.questionInput.hidden = isPreview;
    dom.questionPreview.hidden = !isPreview;
    if (isPreview) {
      refreshMarkdownPreview();
    }
  }

  // ── Window 02: Python Editor Gutter & Smart Indentation ─────────────────
  function updatePythonGutterAndMetric() {
    const text = dom.pythonInput.value;
    const lineCount = text ? text.split("\n").length : 1;
    dom.pythonMetric.textContent = `${lineCount.toLocaleString()} ${lineCount === 1 ? "line" : "lines"} · ${text.length.toLocaleString()} chars`;

    const currentLines = Number(dom.pythonGutter.dataset.lines || 0);
    if (currentLines !== lineCount) {
      const nums = new Array(lineCount);
      for (let i = 0; i < lineCount; i++) nums[i] = i + 1;
      dom.pythonGutter.textContent = nums.join("\n");
      dom.pythonGutter.dataset.lines = String(lineCount);
    }
    dom.pythonGutter.scrollTop = dom.pythonInput.scrollTop;
  }

  function handlePythonKeydown(e) {
    const el = dom.pythonInput;
    const val = el.value;
    const start = el.selectionStart;
    const end = el.selectionEnd;

    if (e.key === "Tab") {
      e.preventDefault();
      if (e.shiftKey) {
        // Outdent current line or selected lines by up to 4 spaces
        const lineStart = val.lastIndexOf("\n", start - 1) + 1;
        const selected = val.slice(lineStart, end);
        const lines = selected.split("\n");
        let removedFirst = 0;
        let totalRemoved = 0;
        const updated = lines.map((line, idx) => {
          const match = line.match(/^ {1,4}|\t/);
          if (match) {
            const cut = match[0].length;
            if (idx === 0) removedFirst = cut;
            totalRemoved += cut;
            return line.slice(cut);
          }
          return line;
        }).join("\n");
        el.value = val.slice(0, lineStart) + updated + val.slice(end);
        el.selectionStart = Math.max(lineStart, start - removedFirst);
        el.selectionEnd = Math.max(el.selectionStart, end - totalRemoved);
      } else if (start !== end && val.slice(start, end).includes("\n")) {
        // Indent multi-line selection
        const lineStart = val.lastIndexOf("\n", start - 1) + 1;
        const selected = val.slice(lineStart, end);
        const lines = selected.split("\n");
        const updated = lines.map((l) => "    " + l).join("\n");
        el.value = val.slice(0, lineStart) + updated + val.slice(end);
        el.selectionStart = start + 4;
        el.selectionEnd = end + lines.length * 4;
      } else {
        // Insert 4 spaces
        el.value = val.slice(0, start) + "    " + val.slice(end);
        el.selectionStart = el.selectionEnd = start + 4;
      }
      updatePythonGutterAndMetric();
      scheduleDraftSave();
      return;
    }

    if (e.key === "Enter" && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();
      const lineStart = val.lastIndexOf("\n", start - 1) + 1;
      const currentLineBeforeCursor = val.slice(lineStart, start);
      const indentMatch = currentLineBeforeCursor.match(/^[ \t]*/);
      let indent = indentMatch ? indentMatch[0] : "";
      const trimmed = currentLineBeforeCursor.trimEnd();
      if (trimmed.endsWith(":")) {
        indent += "    ";
      }
      const insert = "\n" + indent;
      el.value = val.slice(0, start) + insert + val.slice(end);
      el.selectionStart = el.selectionEnd = start + insert.length;
      updatePythonGutterAndMetric();
      scheduleDraftSave();
    }
  }

  // ── Window 03: Execution Workflow Ruler, Wrap & Expand ──────────────────
  function updateWorkflowMetric() {
    const text = dom.workflowInput.value;
    const chars = text.length;
    if (chars === 0) {
      dom.workflowMetric.textContent = "0 chars · 0 lines · max col 0 / 88";
      dom.workflowMetric.classList.remove("warn-col");
      return;
    }

    let lines = 1;
    let maxCol = 0;
    let col = 0;
    for (let i = 0; i < chars; i++) {
      const ch = text.charCodeAt(i);
      if (ch === 10) { // \n
        if (col > maxCol) maxCol = col;
        col = 0;
        lines += 1;
      } else if (ch === 9) { // \t
        col += 4;
      } else if (ch !== 13) { // ignore \r
        col += 1;
      }
    }
    if (col > maxCol) maxCol = col;

    dom.workflowMetric.textContent = `${chars.toLocaleString()} chars · ${lines.toLocaleString()} lines · max col ${maxCol} / 88`;
    dom.workflowMetric.classList.toggle("warn-col", maxCol > 88);
    dom.workflowMetric.title = maxCol > 88
      ? `Max line width is ${maxCol} cols (> 88) — long ASCII lines may wrap in A4 PDF`
      : "PDF monograph comfortably fits ~88 monospace columns";
  }

  function setWorkflowWrap(wrapped) {
    app.workflowWrap = Boolean(wrapped);
    dom.workflowBody.classList.toggle("is-wrapped", app.workflowWrap);
    dom.workflowInput.setAttribute("wrap", app.workflowWrap ? "soft" : "off");
    dom.workflowWrapBtn.setAttribute("aria-pressed", String(app.workflowWrap));
    dom.workflowWrapBtn.textContent = app.workflowWrap ? "Wrap: On" : "Wrap: Off";
  }

  function setWorkflowExpanded(expanded) {
    app.workflowExpanded = Boolean(expanded);
    dom.window03.classList.toggle("is-expanded", app.workflowExpanded);
    dom.expandBackdrop.hidden = !app.workflowExpanded;
    dom.workflowExpandBtn.setAttribute("aria-pressed", String(app.workflowExpanded));
    dom.workflowExpandBtn.textContent = app.workflowExpanded ? "Collapse (Esc)" : "Expand";
    if (app.workflowExpanded) {
      dom.workflowInput.focus();
    }
  }

  function updateAllEditorMetrics() {
    updateQuestionMetric();
    updatePythonGutterAndMetric();
    updateWorkflowMetric();
  }

  // ── Mechanical EXECUTE / UPDATE / DELETE Pipeline ───────────────────────
  function setConsoleStatus(text, ledMode = "ready") {
    dom.consoleStatus.textContent = text;
    dom.consoleLed.classList.toggle("is-busy", ledMode === "busy");
    dom.consoleLed.classList.toggle("is-error", ledMode === "error");
  }

  async function handleExecute() {
    if (app.isSubmitting) return;

    const topic_id = dom.topicSelect.value;
    const title = dom.titleInput.value.trim();
    const key_insight = dom.insightInput.value.trim();
    const question_md = dom.questionInput.value;
    const python_code = dom.pythonInput.value;
    const workflow_text = dom.workflowInput.value;

    // Validate
    dom.topicSelect.classList.remove("is-invalid");
    dom.titleInput.classList.remove("is-invalid");

    if (!topic_id) {
      dom.topicSelect.classList.add("is-invalid");
      dom.topicSelect.focus();
      setConsoleStatus("VALIDATION ERROR · SELECT A DSA CHAPTER", "error");
      showToast({ title: "Chapter required", meta: "Select a DSA chapter before executing.", variant: "error" });
      return;
    }

    if (!title) {
      dom.titleInput.classList.add("is-invalid");
      dom.titleInput.focus();
      setConsoleStatus("VALIDATION ERROR · ENTER A PROBLEM TITLE", "error");
      showToast({ title: "Problem title required", meta: "Enter a title or paste a # heading in Window 01.", variant: "error" });
      return;
    }

    if (!question_md.trim() && !python_code.trim() && !workflow_text.trim()) {
      dom.questionInput.focus();
      setConsoleStatus("VALIDATION ERROR · AT LEAST ONE WINDOW MUST HAVE CONTENT", "error");
      showToast({ title: "Empty workbench", meta: "Paste content into Question, Python Answer, or Execution Workflow.", variant: "error" });
      return;
    }

    app.isSubmitting = true;
    dom.executeBtn.disabled = true;
    const isEdit = Boolean(app.editingId);
    const durationSec = app.swSeconds;
    pauseStopwatch(false);

    // Mechanical step progression readout
    setConsoleStatus("VALIDATING →", "busy");
    await sleep(90);
    setConsoleStatus("VALIDATING → STACKING →", "busy");
    const typesetTimer = setTimeout(() => {
      if (app.isSubmitting) {
        setConsoleStatus("VALIDATING → STACKING → TYPESETTING PDF…", "busy");
      }
    }, 150);

    try {
      const payload = {
        topic_id,
        title,
        difficulty: app.difficulty,
        key_insight,
        question_md,
        python_code,
        workflow_text,
        solve_duration_sec: durationSec,
      };

      const url = isEdit ? `/api/problems/${encodeURIComponent(app.editingId)}` : "/api/problems";
      const method = isEdit ? "PUT" : "POST";
      const result = await apiRequest(url, {
        method,
        body: JSON.stringify(payload),
      });

      clearTimeout(typesetTimer);
      app.state = result.state;
      const problem = result.problem;
      const pages = (app.state.pdf && app.state.pdf.page_count) || 0;
      const secStr = ((Number(result.build_ms) || 0) / 1000).toFixed(1) + "s";

      setConsoleStatus(`VALIDATING → STACKING → TYPESETTING PDF → COMMITTED · ${pages} PAGES · ${secStr}`, "ready");

      // Expand the topic that was just updated so the user sees it immediately in the ledger
      app.expandedChapters.add(topic_id);

      if (isEdit) {
        renderTopicSelect(topic_id);
        renderHeatmap();
        renderTopBar();
        renderLedger();
        dom.editModeMeta.textContent = `Logged ${problem.logged_display || ""} · Updated just now`;
      } else {
        clearDraftStorage();
        renderTopicSelect(topic_id);
        renderHeatmap();
        enterNewEntryMode({ restoreDraft: false, keepTopic: true });
      }

      const pdfUrl = `${(app.state.pdf && app.state.pdf.url) || "/pdf/DSA_Master_Log.pdf"}?t=${Date.now()}`;
      showToast({
        title: isEdit ? `Updated: ${problem.title}` : `Committed: ${problem.title}`,
        meta: `${problem.logged_display || ""} · ${pages} pages · ${secStr}`,
        pdfUrl,
      });
    } catch (err) {
      clearTimeout(typesetTimer);
      setConsoleStatus(`EXECUTION FAILED · ${err.message.toUpperCase()}`, "error");
      showToast({ title: "Commit failed", meta: err.message, variant: "error" });
    } finally {
      app.isSubmitting = false;
      dom.executeBtn.disabled = false;
    }
  }

  async function handleDeleteEntry() {
    if (!app.editingId || app.isSubmitting) return;
    if (!app.deleteConfirmArmed) {
      app.deleteConfirmArmed = true;
      dom.deleteEntryBtn.textContent = "Confirm Delete?";
      dom.deleteEntryBtn.classList.add("is-confirming");
      app.deleteConfirmTimer = setTimeout(resetDeleteConfirm, 4500);
      return;
    }

    resetDeleteConfirm();
    app.isSubmitting = true;
    dom.executeBtn.disabled = true;
    setConsoleStatus("REMOVING ENTRY → REBUILDING PDF…", "busy");

    try {
      const result = await apiRequest(`/api/problems/${encodeURIComponent(app.editingId)}`, {
        method: "DELETE",
      });
      app.state = result.state;
      const pages = (app.state.pdf && app.state.pdf.page_count) || 0;
      const secStr = ((Number(result.build_ms) || 0) / 1000).toFixed(1) + "s";

      renderTopicSelect();
      renderHeatmap();
      enterNewEntryMode({ restoreDraft: false, keepTopic: true });

      setConsoleStatus(`DELETED → PDF REBUILT · ${pages} PAGES · ${secStr}`, "ready");
      const pdfUrl = `${(app.state.pdf && app.state.pdf.url) || "/pdf/DSA_Master_Log.pdf"}?t=${Date.now()}`;
      showToast({
        title: "Entry removed from archive",
        meta: `Monograph rebuilt · ${pages} pages · ${secStr}`,
        pdfUrl,
        variant: "neutral",
      });
    } catch (err) {
      setConsoleStatus(`DELETE FAILED · ${err.message.toUpperCase()}`, "error");
      showToast({ title: "Delete failed", meta: err.message, variant: "error" });
    } finally {
      app.isSubmitting = false;
      dom.executeBtn.disabled = false;
    }
  }

  // ── Inline + Add Chapter ────────────────────────────────────────────────
  function toggleAddChapterForm(show) {
    dom.addChapterTrigger.hidden = show;
    dom.addChapterForm.hidden = !show;
    if (show) {
      dom.newChapterInput.value = "";
      dom.newChapterInput.focus();
    }
  }

  async function handleAddChapter(e) {
    e.preventDefault();
    const name = dom.newChapterInput.value.trim();
    if (!name) return;

    setConsoleStatus("ADDING CHAPTER → REBUILDING PDF…", "busy");
    try {
      const result = await apiRequest("/api/topics", {
        method: "POST",
        body: JSON.stringify({ name }),
      });
      app.state = result.state;
      const topic = result.topic;
      toggleAddChapterForm(false);

      renderTopicSelect(app.editingId ? dom.topicSelect.value : topic.id);
      renderHeatmap();
      renderTopBar();
      renderLedger();

      const pages = (app.state.pdf && app.state.pdf.page_count) || 0;
      const secStr = ((Number(result.build_ms) || 0) / 1000).toFixed(1) + "s";
      setConsoleStatus(`CHAPTER ${pad2(topic.num)} ADDED · ${pages} PAGES · ${secStr}`, "ready");

      const pdfUrl = `${(app.state.pdf && app.state.pdf.url) || "/pdf/DSA_Master_Log.pdf"}?t=${Date.now()}`;
      showToast({
        title: `Chapter ${pad2(topic.num)} added: ${topic.name}`,
        meta: `Monograph expanded · ${pages} pages · ${secStr}`,
        pdfUrl,
      });
    } catch (err) {
      setConsoleStatus(`ADD CHAPTER FAILED · ${err.message.toUpperCase()}`, "error");
      showToast({ title: "Could not add chapter", meta: err.message, variant: "error" });
    }
  }

  // ── Active Recall Modal (↻ Revisit) ─────────────────────────────────────
  function setShutterState(shutterEl, isOpen) {
    const btn = shutterEl.querySelector(".shutter-trigger");
    const panel = shutterEl.querySelector(".shutter-panel");
    const badge = shutterEl.querySelector("[data-state-label]");
    shutterEl.classList.toggle("is-open", isOpen);
    btn.setAttribute("aria-expanded", String(isOpen));
    panel.hidden = !isOpen;
    badge.textContent = isOpen ? "REVEALED" : "CONCEALED";
  }

  function concealAllShutters() {
    dom.revisitModal.querySelectorAll(".recall-shutter").forEach((s) => setShutterState(s, false));
    syncRevealAllButton();
  }

  function syncRevealAllButton() {
    const shutters = Array.from(dom.revisitModal.querySelectorAll(".recall-shutter"));
    const allOpen = shutters.length > 0 && shutters.every((s) => s.classList.contains("is-open"));
    dom.revisitToggleAllBtn.textContent = allOpen ? "Conceal All" : "Reveal All";
  }

  function getRevisitPool() {
    if (!app.state) return [];
    const all = app.state.problems || [];
    if (app.revisitFilterTopic === "all") return all;
    return all.filter((p) => p.topic_id === app.revisitFilterTopic);
  }

  function populateRevisitChapterFilter() {
    if (!app.state) return;
    const { topics, stats } = app.state;
    const counts = (stats && stats.chapter_counts) || {};
    const prev = app.revisitFilterTopic;
    dom.revisitChapterFilter.innerHTML = `<option value="all">All Solved Chapters (${(app.state.problems || []).length})</option>`;
    topics.forEach((t) => {
      const c = counts[t.id] || 0;
      if (c > 0) {
        const opt = document.createElement("option");
        opt.value = t.id;
        opt.textContent = `${pad2(t.num)} · ${t.name} (${c})`;
        dom.revisitChapterFilter.appendChild(opt);
      }
    });
    if (Array.from(dom.revisitChapterFilter.options).some((o) => o.value === prev)) {
      dom.revisitChapterFilter.value = prev;
    } else {
      app.revisitFilterTopic = "all";
      dom.revisitChapterFilter.value = "all";
    }
  }

  async function renderRevisitProblem(problem) {
    if (!problem) {
      dom.revisitEmpty.hidden = false;
      dom.revisitContent.hidden = true;
      dom.revisitFooter.hidden = true;
      dom.revisitNextBtn.disabled = true;
      dom.revisitOpenWorkbenchBtn.disabled = true;
      return;
    }

    app.revisitCurrentId = problem.id;
    dom.revisitEmpty.hidden = true;
    dom.revisitContent.hidden = false;
    dom.revisitFooter.hidden = false;
    dom.revisitNextBtn.disabled = false;
    dom.revisitOpenWorkbenchBtn.disabled = false;

    const topic = (app.state.topics || []).find((t) => t.id === problem.topic_id);
    dom.revisitChapterTag.textContent = topic ? `${pad2(topic.num)} · ${topic.name}` : problem.topic_id;

    const diff = problem.difficulty || "Medium";
    dom.revisitDiffTag.textContent = diff;
    dom.revisitDiffTag.className = `revisit-diff-tag diff-${diff.toLowerCase()}`;

    const dur = formatShortDuration(problem.solve_duration_sec);
    dom.revisitTimestamp.textContent = `${problem.logged_display || ""}${dur ? " · " + dur : ""}`;
    dom.revisitTitle.textContent = problem.title || "Untitled Problem";

    // Fill concealed shutters
    dom.revisitInsightText.textContent = (problem.key_insight || "").trim() || "No core insight recorded for this entry.";
    dom.revisitPythonCode.textContent = (problem.python_code || "").trim() || "# No Python solution recorded for this entry.";
    dom.revisitWorkflowText.textContent = (problem.workflow_text || "").trim() || "No execution workflow recorded for this entry.";
    concealAllShutters();

    const pool = getRevisitPool();
    dom.revisitPoolCount.textContent = `${pool.length} ${pool.length === 1 ? "entry" : "entries"} in recall pool`;

    // Render Markdown question via /api/preview-md
    if (!(problem.question_md || "").trim()) {
      dom.revisitQuestionHtml.innerHTML = `<p class="md-preview-empty">No question text recorded.</p>`;
    } else {
      dom.revisitQuestionHtml.innerHTML = `<p class="md-preview-empty">Loading rendered question...</p>`;
      try {
        const res = await apiRequest("/api/preview-md", {
          method: "POST",
          body: JSON.stringify({ markdown: problem.question_md }),
        });
        if (app.revisitCurrentId === problem.id) {
          dom.revisitQuestionHtml.innerHTML = res.html || "";
        }
      } catch (err) {
        if (app.revisitCurrentId === problem.id) {
          dom.revisitQuestionHtml.textContent = problem.question_md;
        }
      }
    }
  }

  function pickNextRevisitProblem() {
    const pool = getRevisitPool();
    if (pool.length === 0) {
      renderRevisitProblem(null);
      return;
    }
    let candidates = pool.filter((p) => !app.revisitSeenIds.has(p.id));
    if (candidates.length === 0) {
      app.revisitSeenIds.clear();
      candidates = pool.filter((p) => p.id !== app.revisitCurrentId);
      if (candidates.length === 0) candidates = pool;
    }
    const chosen = candidates[Math.floor(Math.random() * candidates.length)];
    app.revisitSeenIds.add(chosen.id);
    renderRevisitProblem(chosen);
  }

  function openRevisitModal() {
    app.revisitOpen = true;
    populateRevisitChapterFilter();
    dom.revisitModal.hidden = false;
    pickNextRevisitProblem();
  }

  function closeRevisitModal() {
    app.revisitOpen = false;
    dom.revisitModal.hidden = true;
  }

  // ── Initial State Hydration ─────────────────────────────────────────────
  async function loadInitialState() {
    setConsoleStatus("LOADING ARCHIVE…", "busy");
    try {
      app.state = await apiRequest("/api/state");
      // Expand any chapters that already contain logged entries by default
      const counts = (app.state.stats && app.state.stats.chapter_counts) || {};
      (app.state.topics || []).forEach((t) => {
        if ((counts[t.id] || 0) > 0) app.expandedChapters.add(t.id);
      });

      renderTopicSelect();
      const restored = loadDraftFromStorage();
      renderHeatmap();
      renderTopBar();
      renderLedger();
      updateAllEditorMetrics();

      const total = (app.state.stats && app.state.stats.total_solved) || 0;
      const pages = (app.state.pdf && app.state.pdf.page_count) || 17;
      setConsoleStatus(`READY · ${total} LOGGED · ${pages}P MONOGRAPH`, "ready");
      if (!restored) {
        dom.draftStatus.textContent = "Clean slate";
      }
    } catch (err) {
      setConsoleStatus(`OFFLINE · ${err.message.toUpperCase()}`, "error");
      showToast({ title: "Could not reach Atelier server", meta: err.message, variant: "error" });
    }
  }

  // ── Event Binding ───────────────────────────────────────────────────────
  function bindEvents() {
    // Theme toggle
    dom.themeToggleBtn.addEventListener("click", toggleTheme);

    // Sidebar toggle
    dom.sidebarToggleBtn.addEventListener("click", () => {
      setSidebarCollapsed(!dom.appShell.classList.contains("sidebar-collapsed"));
    });

    // Stopwatch controls
    dom.swToggleBtn.addEventListener("click", () => {
      if (app.swRunning) pauseStopwatch(true);
      else startStopwatch();
    });
    dom.swResetBtn.addEventListener("click", () => resetStopwatch(0));

    // Revisit modal open/close
    dom.revisitBtn.addEventListener("click", openRevisitModal);
    dom.revisitCloseBtn.addEventListener("click", closeRevisitModal);
    dom.revisitEmptyCloseBtn.addEventListener("click", closeRevisitModal);
    dom.revisitModal.addEventListener("click", (e) => {
      if (e.target === dom.revisitModal) closeRevisitModal();
    });
    dom.revisitNextBtn.addEventListener("click", pickNextRevisitProblem);
    dom.revisitChapterFilter.addEventListener("change", () => {
      app.revisitFilterTopic = dom.revisitChapterFilter.value;
      app.revisitSeenIds.clear();
      pickNextRevisitProblem();
    });
    dom.revisitOpenWorkbenchBtn.addEventListener("click", () => {
      if (!app.state || !app.revisitCurrentId) return;
      const prob = (app.state.problems || []).find((p) => p.id === app.revisitCurrentId);
      if (prob) {
        closeRevisitModal();
        loadProblemIntoEditor(prob);
      }
    });
    dom.revisitModal.querySelectorAll(".recall-shutter").forEach((shutter) => {
      shutter.querySelector(".shutter-trigger").addEventListener("click", () => {
        setShutterState(shutter, !shutter.classList.contains("is-open"));
        syncRevealAllButton();
      });
    });
    dom.revisitToggleAllBtn.addEventListener("click", () => {
      const shutters = Array.from(dom.revisitModal.querySelectorAll(".recall-shutter"));
      const shouldOpen = !shutters.every((s) => s.classList.contains("is-open"));
      shutters.forEach((s) => setShutterState(s, shouldOpen));
      syncRevealAllButton();
    });
    dom.revisitCopyCodeBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(dom.revisitPythonCode.textContent || "");
        dom.revisitCopyCodeBtn.textContent = "Copied";
        setTimeout(() => { dom.revisitCopyCodeBtn.textContent = "Copy Code"; }, 1400);
      } catch (_) {}
    });

    // Sidebar search & filter
    dom.ledgerSearch.addEventListener("input", () => {
      app.searchQuery = dom.ledgerSearch.value;
      dom.ledgerSearchClear.hidden = !app.searchQuery;
      renderLedger();
    });
    dom.ledgerSearchClear.addEventListener("click", () => {
      app.searchQuery = "";
      dom.ledgerSearch.value = "";
      dom.ledgerSearchClear.hidden = true;
      renderLedger();
      dom.ledgerSearch.focus();
    });
    dom.clearChapterFilterBtn.addEventListener("click", () => {
      app.activeChapterFilter = null;
      renderTopBar();
      renderLedger();
    });
    dom.newEntryBtn.addEventListener("click", () => {
      enterNewEntryMode({ restoreDraft: false, keepTopic: true });
      dom.titleInput.focus();
    });

    // Add custom chapter
    dom.addChapterTrigger.addEventListener("click", () => toggleAddChapterForm(true));
    dom.cancelChapterBtn.addEventListener("click", () => toggleAddChapterForm(false));
    dom.addChapterForm.addEventListener("submit", handleAddChapter);

    // Edit Mode banner actions
    dom.exitEditModeBtn.addEventListener("click", () => {
      enterNewEntryMode({ restoreDraft: true, keepTopic: true });
    });
    dom.deleteEntryBtn.addEventListener("click", handleDeleteEntry);

    // Metadata controls
    dom.topicSelect.addEventListener("change", () => {
      dom.topicSelect.classList.remove("is-invalid");
      renderTopBar();
      scheduleDraftSave();
    });
    dom.titleInput.addEventListener("input", () => {
      app.titleManuallyEdited = Boolean(dom.titleInput.value.trim());
      dom.titleInput.classList.remove("is-invalid");
      scheduleDraftSave();
    });
    dom.insightInput.addEventListener("input", scheduleDraftSave);

    dom.difficultySegment.querySelectorAll(".diff-opt").forEach((btn) => {
      btn.addEventListener("click", () => {
        setDifficulty(btn.dataset.diff, true);
        scheduleDraftSave();
      });
    });

    dom.layoutSegment.querySelectorAll(".layout-opt").forEach((btn) => {
      btn.addEventListener("click", () => setLayout(btn.dataset.layout));
    });

    // Window 01: Question Markdown
    dom.qWriteBtn.addEventListener("click", () => setQuestionMode("write"));
    dom.qPreviewBtn.addEventListener("click", () => setQuestionMode("preview"));
    dom.questionInput.addEventListener("input", () => {
      maybeAutoStartStopwatch();
      autoExtractFromQuestion(dom.questionInput.value);
      updateQuestionMetric();
      scheduleDraftSave();
    });

    // Window 02: Python Editor
    dom.pythonInput.addEventListener("input", () => {
      maybeAutoStartStopwatch();
      updatePythonGutterAndMetric();
      scheduleDraftSave();
    });
    dom.pythonInput.addEventListener("scroll", () => {
      dom.pythonGutter.scrollTop = dom.pythonInput.scrollTop;
    });
    dom.pythonInput.addEventListener("keydown", handlePythonKeydown);

    // Window 03: Execution Workflow
    dom.workflowInput.addEventListener("input", () => {
      maybeAutoStartStopwatch();
      updateWorkflowMetric();
      scheduleDraftSave();
    });
    dom.workflowWrapBtn.addEventListener("click", () => setWorkflowWrap(!app.workflowWrap));
    dom.workflowExpandBtn.addEventListener("click", () => setWorkflowExpanded(!app.workflowExpanded));
    dom.expandBackdrop.addEventListener("click", () => setWorkflowExpanded(false));

    // Console bar actions
    dom.executeBtn.addEventListener("click", handleExecute);
    dom.clearDraftBtn.addEventListener("click", () => {
      if (app.editingId) {
        enterNewEntryMode({ restoreDraft: true, keepTopic: true });
      } else {
        clearDraftStorage();
        enterNewEntryMode({ restoreDraft: false, keepTopic: true });
        setConsoleStatus("DRAFT CLEARED", "ready");
      }
    });

    // Global keyboard shortcuts
    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        if (!app.revisitOpen) {
          e.preventDefault();
          handleExecute();
        }
      } else if (e.key === "Escape") {
        if (app.revisitOpen) {
          closeRevisitModal();
        } else if (app.workflowExpanded) {
          setWorkflowExpanded(false);
        } else if (!dom.addChapterForm.hidden) {
          toggleAddChapterForm(false);
        }
      }
    });
  }

  // ── Bootstrap ───────────────────────────────────────────────────────────
  function init() {
    syncThemeUI();

    try {
      const savedLayout = localStorage.getItem(LAYOUT_KEY);
      if (savedLayout === "3col" || savedLayout === "2plus1") {
        setLayout(savedLayout);
      }
      if (localStorage.getItem(SIDEBAR_KEY) === "1") {
        setSidebarCollapsed(true);
      }
    } catch (_) {}

    // Start live local clock
    dom.liveClock.textContent = formatClockNow();
    setInterval(() => {
      dom.liveClock.textContent = formatClockNow();
    }, 15000);

    renderStopwatch();
    updateAllEditorMetrics();
    bindEvents();
    loadInitialState();
  }

  init();
})();
