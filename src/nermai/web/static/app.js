(function () {
  "use strict";

  // ---------- theme ----------
  function applyTheme(t) {
    document.documentElement.setAttribute("data-theme", t);
    try { localStorage.setItem("nermai-theme", t); } catch (e) {}
  }
  function initTheme() {
    let saved = null;
    try { saved = localStorage.getItem("nermai-theme"); } catch (e) {}
    if (saved) applyTheme(saved);
    const btn = document.getElementById("theme-toggle");
    if (btn) {
      btn.addEventListener("click", function () {
        const cur = document.documentElement.getAttribute("data-theme") || "auto";
        applyTheme(cur === "dark" ? "light" : "dark");
      });
    }
  }
  initTheme();

  // ---------- i18n ----------
  let translations = {};
  function applyI18n() {
    document.querySelectorAll("[data-i18n]").forEach(function (el) {
      const key = el.getAttribute("data-i18n");
      if (translations[key]) el.textContent = translations[key];
    });
  }
  function t(key, fallback) {
    return translations[key] || fallback || key;
  }
  function initI18n() {
    const sel = document.getElementById("lang-select");
    if (!sel) return;
    let saved = "en";
    try { saved = localStorage.getItem("nermai-lang") || "en"; } catch (e) {}
    sel.value = saved;
    function load(lang) {
      fetch("/i18n/" + lang).then(function (r) { return r.json(); }).then(function (data) {
        translations = data;
        applyI18n();
        if (window.NERMAI_REPORT_READY) window.NERMAI_REPORT_READY();
      }).catch(function () {});
    }
    load(saved);
    sel.addEventListener("change", function () {
      try { localStorage.setItem("nermai-lang", sel.value); } catch (e) {}
      load(sel.value);
    });
  }
  initI18n();

  // ---------- report page ----------
  const dataEl = document.getElementById("report-data");
  if (!dataEl) return; // not the report page

  const report = JSON.parse(dataEl.textContent);
  const checklist = JSON.parse(document.getElementById("checklist-data").textContent);
  const reportId = window.NERMAI_REPORT_ID;

  const MATCH_TYPE_LABELS = {
    quoted_cited: "Quoted & cited", cited_paraphrase: "Cited paraphrase",
    uncited_verbatim: "Uncited verbatim", uncited_paraphrase: "Uncited paraphrase",
    common_phrase: "Common phrase", self_overlap: "Self-overlap",
    own_reference_overlap: "Own reference overlap", unclear: "Unclear",
  };
  const ACTION_TYPES = ["quoted_cited", "cited_paraphrase", "common_phrase", "unclear"];

  let activeFilters = new Set(Object.keys(MATCH_TYPE_LABELS));
  let selectedMatchId = null;

  function effectiveType(m) { return m.user_override || m.match_type; }

  function renderOverview() {
    const ov = report.overview;
    const el = document.getElementById("overview-panel");
    let sourcesHtml = ov.by_source.slice(0, 8).map(function (s) {
      return '<div class="source-row"><span>' + escapeHtml(s.title) + ' <span class="muted">[' + s.collection + ']</span></span><span>' + s.matched_tokens + ' w</span></div>';
    }).join("");
    el.innerHTML =
      '<div class="stat-block"><div class="muted">' + t("overall_ratio", "Overall matched ratio") + '</div>' +
      '<div class="stat-value">' + (ov.overall_ratio * 100).toFixed(1) + '%</div>' +
      '<div class="muted">' + ov.total_tokens + ' words, ' + ov.match_count + ' matches</div>' +
      '<div class="muted">' + t("excl_common", "excl. common phrases") + ': ' + (ov.overall_ratio_excluding_common_phrase * 100).toFixed(1) + '%</div></div>' +
      '<div class="stat-block"><div class="muted">' + t("top_sources", "Top sources") + '</div>' + (sourcesHtml || '<p class="muted">None</p>') + '</div>' +
      '<div class="stat-block"><div class="muted">' + t("max_single_source", "Largest single-source overlap") + '</div>' +
      '<div>' + (ov.max_single_source_id || t("none", "none")) + ' (' + (ov.max_single_source_ratio * 100).toFixed(1) + '%)</div></div>';
  }

  function renderFilterBar() {
    const el = document.getElementById("filter-bar");
    el.innerHTML = Object.keys(MATCH_TYPE_LABELS).map(function (key) {
      const active = activeFilters.has(key) ? " active" : "";
      return '<span class="filter-chip' + active + '" data-type="' + key + '">' + (t("mt_" + key, MATCH_TYPE_LABELS[key])) + '</span>';
    }).join("");
    el.querySelectorAll(".filter-chip").forEach(function (chip) {
      chip.addEventListener("click", function () {
        const type = chip.getAttribute("data-type");
        if (activeFilters.has(type)) activeFilters.delete(type); else activeFilters.add(type);
        renderFilterBar();
        renderMatchList();
      });
    });
  }

  function escapeHtml(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function renderMatchList() {
    const el = document.getElementById("match-list");
    const visible = report.matches.filter(function (m) { return activeFilters.has(effectiveType(m)); });
    if (visible.length === 0) {
      el.innerHTML = '<p class="muted">' + t("no_matches", "No matches in this filter.") + '</p>';
      return;
    }
    el.innerHTML = visible.map(function (m) {
      const sel = m.match_id === selectedMatchId ? " selected" : "";
      return '<div class="match-item' + sel + '" data-id="' + m.match_id + '">' +
        '<span class="badge">' + (t("mt_" + effectiveType(m), MATCH_TYPE_LABELS[effectiveType(m)])) + '</span>' +
        '<span class="muted">' + Math.round(m.similarity * 100) + '%</span>' +
        '<div class="snippet">' + escapeHtml(m.draft_text.slice(0, 90)) + '</div>' +
        '<div class="muted">' + escapeHtml(m.source.title) + '</div></div>';
    }).join("");
    el.querySelectorAll(".match-item").forEach(function (item) {
      item.addEventListener("click", function () { selectMatch(item.getAttribute("data-id")); });
    });
  }

  function findMatch(id) {
    return report.matches.find(function (m) { return m.match_id === id; });
  }

  function selectMatch(id) {
    selectedMatchId = id;
    renderMatchList();
    const m = findMatch(id);
    if (!m) return;
    document.getElementById("draft-text").innerHTML = "<mark>" + escapeHtml(m.draft_text) + "</mark>";
    document.getElementById("source-text").innerHTML = escapeHtml(m.source_text || "");
    let metaHtml = escapeHtml(m.source.title) + " &middot; " + escapeHtml(m.source.collection);
    if (m.source.url) metaHtml += ' &middot; <a href="' + escapeHtml(m.source.url) + '" target="_blank" rel="noopener">' + t("open_source", "open source") + "</a>";
    if (m.source.doi) metaHtml += " &middot; DOI: " + escapeHtml(m.source.doi);
    metaHtml += "<br><br><strong>" + t("why", "Why classified this way") + ":</strong> " + escapeHtml(m.rationale);
    document.getElementById("source-meta").innerHTML = metaHtml;
    renderMatchActions(m);
  }

  function renderMatchActions(m) {
    const el = document.getElementById("match-actions");
    el.innerHTML = ACTION_TYPES.map(function (type) {
      const sel = (m.user_override === type) ? " selected-action" : "";
      return '<button class="' + sel.trim() + '" data-type="' + type + '">' + t("mark_as", "Mark as") + " " + t("mt_" + type, MATCH_TYPE_LABELS[type]) + "</button>";
    }).join("") + '<button data-type="needs_rewrite">' + t("needs_rewrite", "Needs rewrite") + "</button>";

    el.querySelectorAll("button").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const type = btn.getAttribute("data-type");
        const override = type === "needs_rewrite" ? "unclear" : type;
        fetch("/report/" + reportId + "/match/" + m.match_id + "/override", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ match_type: override, note: type === "needs_rewrite" ? "needs rewrite" : "" }),
        }).then(function () {
          m.user_override = override;
          renderMatchList();
          renderMatchActions(m);
        });
      });
    });
  }

  // ---------- tabs ----------
  function renderTab(name) {
    const el = document.getElementById("tab-panel");
    if (name === "references") {
      if (!report.references.length) { el.innerHTML = "<p class='muted'>" + t("no_refs", "No references found.") + "</p>"; return; }
      el.innerHTML = "<table><tr><th>#</th><th>" + t("title", "Title") + "</th><th>" + t("status", "Status") + "</th><th>" + t("style_diffs", "IEEE style differences") + "</th></tr>" +
        report.references.map(function (r) {
          return "<tr><td>" + r.order_in_list + "</td><td>" + escapeHtml(r.title || r.raw_text) + "</td><td>" + r.verification + "</td><td>" + escapeHtml((r.ieee_style_diffs || []).join("; ")) + "</td></tr>";
        }).join("") + "</table>";
    } else if (name === "hidden") {
      if (!report.hidden_findings.length) { el.innerHTML = "<p class='muted'>" + t("no_hidden", "Nothing found.") + "</p>"; return; }
      el.innerHTML = "<ul>" + report.hidden_findings.map(function (f) {
        return "<li><b>" + f.kind.replace(/_/g, " ") + "</b> - " + escapeHtml(f.description) + "</li>";
      }).join("") + "</ul>";
    } else if (name === "style") {
      if (!report.style_issues.length) { el.innerHTML = "<p class='muted'>" + t("no_style", "Nothing found.") + "</p>"; return; }
      el.innerHTML = "<ul>" + report.style_issues.map(function (s) {
        return "<li><b>" + s.kind + "</b>: " + escapeHtml(s.message) + (s.suggestion ? " <br><span class='muted'>" + escapeHtml(s.suggestion) + "</span>" : "") + "</li>";
      }).join("") + "</ul>";
    } else if (name === "cannot_see") {
      el.innerHTML = "<ul>" + report.cannot_see.map(function (c) { return "<li>" + escapeHtml(c) + "</li>"; }).join("") + "</ul>";
    } else if (name === "checklist") {
      el.innerHTML = "<ul>" + checklist.map(function (c) { return "<li>" + escapeHtml(c) + "</li>"; }).join("") + "</ul>";
    }
  }

  function initTabs() {
    const tabs = document.getElementById("tabs");
    tabs.querySelectorAll("button").forEach(function (btn) {
      btn.addEventListener("click", function () {
        tabs.querySelectorAll("button").forEach(function (b) { b.classList.remove("active"); });
        btn.classList.add("active");
        renderTab(btn.getAttribute("data-tab"));
      });
    });
    tabs.querySelector("button").classList.add("active");
    renderTab(tabs.querySelector("button").getAttribute("data-tab"));
  }

  // ---------- keyboard shortcuts ----------
  document.addEventListener("keydown", function (e) {
    if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT" || e.target.tagName === "TEXTAREA") return;
    const visible = report.matches.filter(function (m) { return activeFilters.has(effectiveType(m)); });
    const idx = visible.findIndex(function (m) { return m.match_id === selectedMatchId; });
    if (e.key === "j" || e.key === "ArrowDown") {
      const next = visible[Math.min(idx + 1, visible.length - 1)] || visible[0];
      if (next) selectMatch(next.match_id);
    } else if (e.key === "k" || e.key === "ArrowUp") {
      const prev = visible[Math.max(idx - 1, 0)] || visible[0];
      if (prev) selectMatch(prev.match_id);
    } else if (e.key === "t") {
      document.getElementById("theme-toggle").click();
    }
  });

  // ---------- delete ----------
  document.getElementById("delete-btn").addEventListener("click", function () {
    if (!confirm(t("confirm_delete", "Delete this manuscript and its report? This cannot be undone."))) return;
    fetch("/report/" + reportId, { method: "DELETE" }).then(function () { window.location.href = "/"; });
  });

  function renderAll() {
    document.getElementById("doc-title").textContent = report.doc_title || report.source_path;
    document.getElementById("interpretation-note").textContent = report.interpretation_note;
    document.getElementById("privacy-note").textContent = report.privacy_note;
    renderOverview();
    renderFilterBar();
    renderMatchList();
    if (report.matches.length) selectMatch(report.matches[0].match_id);
    const activeTabBtn = document.querySelector("#tabs button.active");
    if (activeTabBtn) renderTab(activeTabBtn.getAttribute("data-tab"));
  }

  window.NERMAI_REPORT_READY = renderAll;
  initTabs();
  renderAll();
})();
