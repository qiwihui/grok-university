(function () {
  // 1. Theme toggle
  var root = document.documentElement;
  var savedTheme = localStorage.getItem("groku-theme");
  if (savedTheme === "dark" || (!savedTheme && window.matchMedia("(prefers-color-scheme: dark)").matches)) {
    root.setAttribute("data-theme", "dark");
  }
  document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      localStorage.setItem("groku-theme", next);
    });
  });

  // 2. Language switcher
  var langSelect = document.getElementById("lang-select");
  if (langSelect) {
    langSelect.addEventListener("change", function () {
      var chosen = langSelect.value;
      var pathRest = langSelect.getAttribute("data-rest") || "/";
      localStorage.setItem("groku-lang", chosen);
      window.location.href = "/" + chosen + pathRest;
    });
  }

  // 3. Mobile syllabus drawer
  var menuBtn = document.querySelector("[data-menu-toggle]");
  var sidebar = document.querySelector(".sidebar");
  if (menuBtn && sidebar) {
    menuBtn.addEventListener("click", function () {
      sidebar.classList.toggle("open");
    });
  }

  // 4. Watch / Read tab switcher
  document.querySelectorAll(".tab-container").forEach(function (box) {
    var tabs = box.querySelectorAll('[role="tab"]');
    var panels = box.querySelectorAll('[role="tabpanel"]');
    tabs.forEach(function (tab) {
      function activate() {
        var targetId = tab.getAttribute("aria-controls");
        tabs.forEach(function (t) {
          t.setAttribute("aria-selected", t === tab ? "true" : "false");
        });
        panels.forEach(function (p) {
          p.setAttribute("aria-expanded", p.id === targetId ? "true" : "false");
        });
      }
      tab.addEventListener("click", activate);
      tab.addEventListener("keydown", function (e) {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          activate();
        }
      });
    });
  });

  // 5. Transcript bilingual toggle (also syncs paired .synced-player caption bar)
  document.querySelectorAll("[data-toggle-en]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var box = btn.closest(".transcript-box");
      if (!box) return;
      var shown = box.classList.toggle("show-en");
      btn.textContent = shown ? btn.getAttribute("data-hide-label") : btn.getAttribute("data-show-label");
      var subKey = box.getAttribute("data-sync-for");
      if (subKey) {
        var player = document.querySelector('.synced-player[data-sub-key="' + subKey + '"]');
        if (player) player.classList.toggle("show-en", shown);
      }
    });
  });

  // 6. Code block copy button
  var copyLabel = document.body.getAttribute("data-copy-label") || "Copy";
  var copiedLabel = document.body.getAttribute("data-copied-label") || "Copied";
  document.querySelectorAll(".lesson-content pre").forEach(function (pre) {
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "copy-code-btn";
    btn.textContent = copyLabel;
    btn.addEventListener("click", function () {
      var code = pre.querySelector("code");
      var txt = code ? code.innerText : pre.innerText;
      navigator.clipboard && navigator.clipboard.writeText(txt).then(function () {
        btn.textContent = copiedLabel;
        setTimeout(function () { btn.textContent = copyLabel; }, 1500);
      });
    });
    pre.appendChild(btn);
  });

  // 7. Right-side "On this page" TOC
  var tocList = document.getElementById("toc-list");
  var contentEl = document.querySelector(".lesson-content");
  if (tocList && contentEl) {
    var headings = contentEl.querySelectorAll("h2, h3");
    if (headings.length === 0) {
      var tocCol = document.querySelector(".toc-col");
      if (tocCol) tocCol.style.display = "none";
    } else {
      headings.forEach(function (h, idx) {
        if (!h.id) h.id = "sec-" + idx;
        var li = document.createElement("li");
        li.className = h.tagName.toLowerCase() === "h3" ? "toc-h3" : "toc-h2";
        var a = document.createElement("a");
        a.href = "#" + h.id;
        a.textContent = h.textContent;
        li.appendChild(a);
        tocList.appendChild(li);
      });
    }
  }

  // Shared storage helpers for Dashboard, Overviews, and Lessons
  function isLessonDone(key) {
    return localStorage.getItem("groku-done:" + key) === "1";
  }

  function getSavedMap() {
    try {
      return JSON.parse(localStorage.getItem("groku-saved") || "{}") || {};
    } catch (_e) {
      return {};
    }
  }

  function setSaved(slug, val) {
    var m = getSavedMap();
    if (val) m[slug] = 1;
    else delete m[slug];
    localStorage.setItem("groku-saved", JSON.stringify(m));
  }

  function getRecentList() {
    try {
      var arr = JSON.parse(localStorage.getItem("groku-recent") || "[]");
      return Array.isArray(arr) ? arr : [];
    } catch (_e) {
      return [];
    }
  }

  function recordVisit(courseSlug, lessonSlug) {
    if (!courseSlug) return;
    var list = getRecentList().filter(function (item) {
      return item && item.courseSlug !== courseSlug;
    });
    list.unshift({ courseSlug: courseSlug, lessonSlug: lessonSlug || "", ts: Date.now() });
    localStorage.setItem("groku-recent", JSON.stringify(list.slice(0, 30)));
  }

  // Record lesson/article visits automatically
  var completeBtn = document.querySelector("[data-complete-key]");
  if (completeBtn) {
    var ck = completeBtn.getAttribute("data-complete-key") || "";
    var parts = ck.split("/");
    if (parts.length === 2) recordVisit(parts[0], parts[1]);
  }

  // 8. Save / Bookmark toggle buttons
  function syncSaveButtons() {
    var saved = getSavedMap();
    document.querySelectorAll("[data-save-slug]").forEach(function (btn) {
      var slug = btn.getAttribute("data-save-slug");
      var on = !!saved[slug];
      btn.classList.toggle("saved", on);
      var saveLbl = btn.getAttribute("data-save-label") || "Save";
      var savedLbl = btn.getAttribute("data-saved-label") || "Saved";
      btn.textContent = (on ? "★ " : "☆ ") + (on ? savedLbl : saveLbl);
    });
  }
  syncSaveButtons();
  document.querySelectorAll("[data-save-slug]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var slug = btn.getAttribute("data-save-slug");
      var saved = getSavedMap();
      setSaved(slug, !saved[slug]);
      syncSaveButtons();
    });
  });

  // 9. Lesson & Course Overview progress bars + dynamic Start/Continue CTA
  function renderProgress() {
    var items = document.querySelectorAll(".syllabus-item[data-lesson-key]");
    if (items.length) {
      var doneCount = 0;
      items.forEach(function (li) {
        var k = li.getAttribute("data-lesson-key");
        var isDone = isLessonDone(k);
        li.classList.toggle("done", isDone);
        var dot = li.querySelector(".syllabus-dot");
        if (dot && isDone) dot.textContent = "✓";
        else if (dot) dot.textContent = "";
        if (isDone) doneCount++;
      });
      var fill = document.querySelector(".progress-bar-fill");
      if (fill) fill.style.width = Math.round((doneCount / items.length) * 100) + "%";
    }

    // Course Overview page syllabus & dynamic Start/Continue CTA
    var ovRows = document.querySelectorAll(".overview-syllabus-row[data-lesson-key]");
    if (ovRows.length) {
      var ovDone = 0;
      var firstUnfinishedHref = null;
      var firstHref = null;
      ovRows.forEach(function (row, idx) {
        var k = row.getAttribute("data-lesson-key");
        var href = row.getAttribute("href");
        if (!firstHref && href) firstHref = href;
        var isDone = isLessonDone(k);
        row.classList.toggle("done", isDone);
        var numEl = row.querySelector(".overview-num");
        if (numEl) numEl.textContent = isDone ? "✓" : String(idx + 1);
        if (isDone) ovDone++;
        else if (!firstUnfinishedHref && href) firstUnfinishedHref = href;
      });
      var ovFill = document.querySelector("[data-overview-progress-fill]");
      if (ovFill) ovFill.style.width = Math.round((ovDone / ovRows.length) * 100) + "%";
      var ovCount = document.querySelector("[data-overview-progress-text]");
      if (ovCount) ovCount.textContent = ovDone + " / " + ovRows.length;

      var cta = document.querySelector("[data-course-cta]");
      if (cta) {
        if (ovDone === 0) {
          cta.textContent = cta.getAttribute("data-start-label") || "Start Course";
          if (firstHref) cta.setAttribute("href", firstHref);
        } else if (ovDone < ovRows.length) {
          cta.textContent = cta.getAttribute("data-resume-label") || "Continue";
          if (firstUnfinishedHref) cta.setAttribute("href", firstUnfinishedHref);
        } else {
          cta.textContent = cta.getAttribute("data-review-label") || "Review";
          if (firstHref) cta.setAttribute("href", firstHref);
        }
      }
    }
  }
  renderProgress();

  if (completeBtn) {
    var key = completeBtn.getAttribute("data-complete-key");
    var syncBtn = function () {
      var isDone = isLessonDone(key);
      completeBtn.textContent = isDone ? completeBtn.getAttribute("data-done-label") : completeBtn.getAttribute("data-todo-label");
    };
    syncBtn();
    completeBtn.addEventListener("click", function () {
      var cur = isLessonDone(key);
      localStorage.setItem("groku-done:" + key, cur ? "0" : "1");
      syncBtn();
      renderProgress();
    });
  }

  // 10. Catalog search, filters, and subtle local progress badges
  var searchInput = document.getElementById("catalog-search");
  var cards = document.querySelectorAll(".card[data-slug]");
  if (cards.length) {
    var activeArea = "all";
    var activeType = "all";
    var countEl = document.getElementById("catalog-count");
    var countSuffix = countEl ? countEl.getAttribute("data-suffix") || "" : "";
    var emptyEl = document.getElementById("catalog-empty");
    var savedMap = getSavedMap();

    cards.forEach(function (c) {
      var slug = c.getAttribute("data-slug");
      var lessonsStr = c.getAttribute("data-lesson-slugs") || "";
      var lslugs = lessonsStr ? lessonsStr.split(",") : [];
      var done = 0;
      lslugs.forEach(function (ls) {
        if (isLessonDone(slug + "/" + ls)) done++;
      });
      var pillEl = c.querySelector(".card-progress-pill");
      if (pillEl) {
        var bits = [];
        if (done > 0 && lslugs.length > 0) bits.push(done + "/" + lslugs.length);
        if (savedMap[slug]) bits.push("★");
        pillEl.textContent = bits.join(" · ");
      }
    });

    function applyFilter() {
      var q = (searchInput ? searchInput.value : "").trim().toLowerCase();
      var visible = 0;
      cards.forEach(function (c) {
        var area = c.getAttribute("data-area");
        var ctype = c.getAttribute("data-type");
        var hay = (c.getAttribute("data-search") || "").toLowerCase();
        var okArea = activeArea === "all" || area === activeArea;
        var okType = activeType === "all" || ctype === activeType;
        var okSearch = !q || hay.indexOf(q) !== -1;
        var show = okArea && okType && okSearch;
        c.style.display = show ? "flex" : "none";
        if (show) visible++;
      });
      if (countEl) countEl.textContent = visible + " " + countSuffix;
      if (emptyEl) emptyEl.style.display = visible === 0 ? "block" : "none";
    }

    document.querySelectorAll("[data-filter-area]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        activeArea = btn.getAttribute("data-filter-area");
        document.querySelectorAll("[data-filter-area]").forEach(function (b) { b.classList.toggle("active", b === btn); });
        applyFilter();
      });
    });
    document.querySelectorAll("[data-filter-type]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        activeType = btn.getAttribute("data-filter-type");
        document.querySelectorAll("[data-filter-type]").forEach(function (b) { b.classList.toggle("active", b === btn); });
        applyFilter();
      });
    });
    if (searchInput) searchInput.addEventListener("input", applyFilter);
  }

  // 11. Learner Dashboard Controller
  var manifestEl = document.getElementById("groku-manifest");
  if (manifestEl) {
    var manifest = JSON.parse(manifestEl.textContent || "{}");
    var items = manifest.items || [];
    var labels = manifest.labels || {};
    var activeTab = "inProgress";
    var dashArea = "all";
    var dashQuery = "";

    var dashListEl = document.getElementById("dash-list");
    var dashEmptyEl = document.getElementById("dash-empty");
    var spotlightEl = document.getElementById("dash-spotlight");
    var dashSearchEl = document.getElementById("dash-search");

    function esc(s) {
      return String(s || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function computeState() {
      var saved = getSavedMap();
      var recent = getRecentList();
      var recentOrder = {};
      recent.forEach(function (r, idx) {
        if (r && r.courseSlug && recentOrder[r.courseSlug] === undefined) {
          recentOrder[r.courseSlug] = { idx: idx, lessonSlug: r.lessonSlug || "" };
        }
      });

      var totalLessons = 0;
      var totalDoneLessons = 0;
      var inProgress = [];
      var completed = [];
      var savedItems = [];

      var enriched = items.map(function (it) {
        var openL = it.openLessons || [];
        var doneCount = 0;
        var nextLesson = openL[0] || null;
        openL.forEach(function (l) {
          if (isLessonDone(it.slug + "/" + l.slug)) {
            doneCount++;
          } else if (nextLesson && isLessonDone(it.slug + "/" + nextLesson.slug)) {
            nextLesson = l;
          }
        });
        if (doneCount > 0 && doneCount < openL.length) {
          for (var i = 0; i < openL.length; i++) {
            if (!isLessonDone(it.slug + "/" + openL[i].slug)) {
              nextLesson = openL[i];
              break;
            }
          }
        }

        totalLessons += openL.length;
        totalDoneLessons += doneCount;

        var rec = recentOrder[it.slug];
        var isCompleted = openL.length > 0 && doneCount === openL.length;
        var isInProg = !isCompleted && (doneCount > 0 || !!rec);
        var isSaved = !!saved[it.slug];

        var obj = Object.assign({}, it, {
          doneCount: doneCount,
          totalCount: openL.length,
          pct: openL.length ? Math.round((doneCount / openL.length) * 100) : 0,
          isCompleted: isCompleted,
          isInProgress: isInProg,
          isSaved: isSaved,
          recentRank: rec ? rec.idx : 9999,
          actionUrl: (isInProg && nextLesson) ? nextLesson.url : it.url,
          actionLabel: isCompleted ? labels.reviewCourse : (isInProg ? labels.resumeCourse : labels.startCourse),
        });

        if (isInProg) inProgress.push(obj);
        if (isCompleted) completed.push(obj);
        if (isSaved) savedItems.push(obj);
        return obj;
      });

      inProgress.sort(function (a, b) { return a.recentRank - b.recentRank; });

      // Update KPIs
      var kpiInProg = document.getElementById("kpi-in-progress");
      var kpiComp = document.getElementById("kpi-completed");
      var kpiLessons = document.getElementById("kpi-lessons");
      var kpiSaved = document.getElementById("kpi-saved");
      if (kpiInProg) kpiInProg.textContent = String(inProgress.length);
      if (kpiComp) kpiComp.textContent = String(completed.length);
      if (kpiLessons) kpiLessons.textContent = totalDoneLessons + " / " + totalLessons;
      if (kpiSaved) kpiSaved.textContent = String(savedItems.length);

      // Update tab counts
      var tabCounts = { inProgress: inProgress.length, saved: savedItems.length, completed: completed.length, all: enriched.length };
      document.querySelectorAll("[data-dash-tab]").forEach(function (btn) {
        var key = btn.getAttribute("data-dash-tab");
        var base = btn.getAttribute("data-tab-label") || "";
        btn.textContent = base + " (" + (tabCounts[key] || 0) + ")";
        btn.classList.toggle("active", key === activeTab);
      });

      // Render Spotlight
      if (spotlightEl) {
        if (inProgress.length > 0) {
          var top = inProgress[0];
          spotlightEl.innerHTML =
            "<h2>" + esc(labels.continueLearning) + "</h2>" +
            '<div class="spotlight-grid">' +
            renderCardHtml(top) +
            "</div>";
        } else {
          var starters = enriched.filter(function (x) { return x.isStarter; });
          spotlightEl.innerHTML =
            "<h2>" + esc(labels.recommendedStart) + "</h2>" +
            '<div class="spotlight-grid">' +
            starters.map(renderCardHtml).join("") +
            "</div>";
        }
      }

      // Filter list for activeTab
      var pool = enriched;
      if (activeTab === "inProgress") pool = inProgress;
      else if (activeTab === "saved") pool = savedItems;
      else if (activeTab === "completed") pool = completed;

      var q = dashQuery.trim().toLowerCase();
      var filtered = pool.filter(function (it) {
        var okArea = dashArea === "all" || it.productArea === dashArea;
        var okQ = !q || (it.title + " " + it.description + " " + it.slug).toLowerCase().indexOf(q) !== -1;
        return okArea && okQ;
      });

      if (dashListEl) {
        dashListEl.innerHTML = filtered.map(renderCardHtml).join("");
      }
      if (dashEmptyEl) {
        dashEmptyEl.style.display = filtered.length === 0 ? "block" : "none";
        var msg = labels.emptyInProgress;
        if (activeTab === "saved") msg = labels.emptySaved;
        else if (activeTab === "completed") msg = labels.emptyCompleted;
        else if (activeTab === "all") msg = labels.noResults;
        dashEmptyEl.textContent = msg;
      }

      // Wire save buttons inside rendered dashboard cards
      document.querySelectorAll("[data-dash-save]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          var s = btn.getAttribute("data-dash-save");
          var cur = getSavedMap();
          setSaved(s, !cur[s]);
          computeState();
        });
      });
    }

    function renderCardHtml(it) {
      var saveTxt = (it.isSaved ? "★ " + labels.savedCourse : "☆ " + labels.saveCourse);
      return (
        '<div class="dash-card">' +
          '<a class="card-cover" href="' + esc(it.url) + '">' +
            '<img src="' + esc(it.coverImage) + '" alt="' + esc(it.title) + '" loading="lazy" />' +
          "</a>" +
          '<div class="dash-card-body">' +
            '<div class="card-badges">' +
              '<span class="badge badge-accent">' + esc(it.areaLabel) + "</span>" +
              '<span class="badge">' + esc(it.typeLabel) + "</span>" +
            "</div>" +
            '<a href="' + esc(it.url) + '" style="color:var(--text)"><h3 class="card-title">' + esc(it.title) + "</h3></a>" +
            '<div class="overview-meta-row" style="margin-bottom:4px">' +
              "<span>" + it.doneCount + " / " + it.totalCount + " " + esc(labels.openLessonsLabel) + "</span>" +
              "<span>" + it.pct + "%</span>" +
            "</div>" +
            '<div class="progress-bar-wrap" style="margin-bottom:4px"><div class="progress-bar-fill" style="width:' + it.pct + '%"></div></div>' +
            '<div class="dash-card-actions">' +
              '<button type="button" class="btn-ghost btn-save' + (it.isSaved ? " saved" : "") + '" data-dash-save="' + esc(it.slug) + '">' + esc(saveTxt) + "</button>" +
              '<a class="cta-btn cta-btn-inline" href="' + esc(it.actionUrl) + '">' + esc(it.actionLabel) + " →</a>" +
            "</div>" +
          "</div>" +
        "</div>"
      );
    }

    document.querySelectorAll("[data-dash-tab]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        activeTab = btn.getAttribute("data-dash-tab");
        computeState();
      });
    });
    document.querySelectorAll("[data-dash-area]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        dashArea = btn.getAttribute("data-dash-area");
        document.querySelectorAll("[data-dash-area]").forEach(function (b) { b.classList.toggle("active", b === btn); });
        computeState();
      });
    });
    if (dashSearchEl) {
      dashSearchEl.addEventListener("input", function () {
        dashQuery = dashSearchEl.value || "";
        computeState();
      });
    }

    // Export / Import / Reset controls
    var exportBtn = document.getElementById("dash-export");
    var importBtn = document.getElementById("dash-import-btn");
    var importInput = document.getElementById("dash-import-file");
    var resetBtn = document.getElementById("dash-reset");

    if (exportBtn) {
      exportBtn.addEventListener("click", function () {
        var dump = {};
        for (var i = 0; i < localStorage.length; i++) {
          var k = localStorage.key(i);
          if (k && k.indexOf("groku-") === 0) dump[k] = localStorage.getItem(k);
        }
        var blob = new Blob([JSON.stringify(dump, null, 2)], { type: "application/json" });
        var a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = "grok-university-progress.json";
        a.click();
      });
    }
    if (importBtn && importInput) {
      importBtn.addEventListener("click", function () { importInput.click(); });
      importInput.addEventListener("change", function () {
        var file = importInput.files && importInput.files[0];
        if (!file) return;
        var reader = new FileReader();
        reader.onload = function () {
          try {
            var obj = JSON.parse(String(reader.result || "{}"));
            Object.keys(obj).forEach(function (k) {
              if (k.indexOf("groku-") === 0) localStorage.setItem(k, String(obj[k]));
            });
            computeState();
          } catch (_err) {}
        };
        reader.readAsText(file);
      });
    }
    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        if (!window.confirm(labels.resetConfirm || "Reset all progress?")) return;
        var toDel = [];
        for (var i = 0; i < localStorage.length; i++) {
          var k = localStorage.key(i);
          if (k && (k.indexOf("groku-done:") === 0 || k === "groku-saved" || k === "groku-recent")) {
            toDel.push(k);
          }
        }
        toDel.forEach(function (k) { localStorage.removeItem(k); });
        computeState();
      });
    }

    computeState();
  }

  // 12. Chinese Audio Listen Card speed controls
  document.querySelectorAll(".audio-listen-card").forEach(function (card) {
    var audio = card.querySelector("audio");
    var btns = card.querySelectorAll(".speed-pill[data-rate]");
    if (!audio || !btns.length) return;

    function setRate(r) {
      var rate = parseFloat(r) || 1;
      audio.playbackRate = rate;
      localStorage.setItem("groku-audio-rate", String(rate));
      btns.forEach(function (b) {
        b.classList.toggle("active", parseFloat(b.getAttribute("data-rate")) === rate);
      });
    }

    var savedRate = localStorage.getItem("groku-audio-rate");
    if (savedRate) setRate(savedRate);
    btns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        setRate(btn.getAttribute("data-rate"));
      });
    });
  });

  // 13. Playback-Synced Video Subtitles (Mux HLS + Wistia E-v1.js)
  var syncedPlayers = document.querySelectorAll(".synced-player[data-sub-key]");
  if (syncedPlayers.length) {
    function formatTs(sec) {
      var s = Math.max(0, Math.floor(sec || 0));
      var h = Math.floor(s / 3600);
      var m = Math.floor((s % 3600) / 60);
      var r = s % 60;
      var mm = (m < 10 ? "0" : "") + m;
      var rr = (r < 10 ? "0" : "") + r;
      return h > 0 ? h + ":" + mm + ":" + rr : mm + ":" + rr;
    }

    syncedPlayers.forEach(function (playerEl) {
      var provider = playerEl.getAttribute("data-provider");
      var videoId = playerEl.getAttribute("data-video-id");
      var subKey = playerEl.getAttribute("data-sub-key");
      var zhBar = playerEl.querySelector(".synced-caption-zh");
      var enBar = playerEl.querySelector(".synced-caption-en");
      var box = document.querySelector('.transcript-box[data-sync-for="' + subKey + '"]');
      var listEl = box ? box.querySelector(".transcript-list") : null;
      var autoScrollBtn = box ? box.querySelector("[data-toggle-autoscroll]") : null;
      var autoScroll = true;

      if (autoScrollBtn) {
        autoScrollBtn.classList.add("active");
        autoScrollBtn.addEventListener("click", function () {
          autoScroll = !autoScroll;
          autoScrollBtn.classList.toggle("active", autoScroll);
        });
      }

      var cues = []; // [[start, end, zh, en], ...]
      var rowEls = [];
      var activeIdx = -1;
      var seekHandler = null;

      function findCueIndex(t) {
        var lo = 0;
        var hi = cues.length - 1;
        while (lo <= hi) {
          var mid = (lo + hi) >> 1;
          var c = cues[mid];
          if (t < c[0]) hi = mid - 1;
          else if (t >= c[1]) lo = mid + 1;
          else return mid;
        }
        return -1;
      }

      function syncAt(t) {
        if (!cues.length) return;
        var idx = findCueIndex(t);
        if (idx === activeIdx) return;
        if (activeIdx >= 0 && rowEls[activeIdx]) {
          rowEls[activeIdx].classList.remove("active");
        }
        activeIdx = idx;
        if (idx >= 0) {
          var c = cues[idx];
          if (zhBar) zhBar.textContent = c[2] || "";
          if (enBar) enBar.textContent = c[3] || "";
          var row = rowEls[idx];
          if (row) {
            row.classList.add("active");
            if (autoScroll && listEl) {
              var topOffset = row.offsetTop - listEl.offsetTop - listEl.clientHeight / 3;
              listEl.scrollTo({ top: Math.max(0, topOffset), behavior: "smooth" });
            }
          }
        }
      }

      function renderCues(arr) {
        cues = Array.isArray(arr) ? arr : [];
        if (!listEl) return;
        var frag = document.createDocumentFragment();
        rowEls = cues.map(function (c, i) {
          var row = document.createElement("div");
          row.className = "transcript-row clickable";
          row.setAttribute("data-start", String(c[0]));
          row.setAttribute("data-end", String(c[1]));

          var ts = document.createElement("div");
          ts.className = "transcript-ts";
          ts.textContent = formatTs(c[0]);

          var body = document.createElement("div");
          var zhDiv = document.createElement("div");
          zhDiv.textContent = c[2] || "";
          var enDiv = document.createElement("div");
          enDiv.className = "transcript-en";
          enDiv.textContent = c[3] || "";
          body.appendChild(zhDiv);
          body.appendChild(enDiv);
          row.appendChild(ts);
          row.appendChild(body);

          row.addEventListener("click", function () {
            if (zhBar) zhBar.textContent = c[2] || "";
            if (enBar) enBar.textContent = c[3] || "";
            if (activeIdx >= 0 && rowEls[activeIdx]) rowEls[activeIdx].classList.remove("active");
            activeIdx = i;
            row.classList.add("active");
            if (seekHandler) seekHandler(c[0]);
          });

          frag.appendChild(row);
          return row;
        });
        listEl.innerHTML = "";
        listEl.appendChild(frag);
        var countSpan = box ? box.querySelector("[data-cue-count]") : null;
        if (countSpan) countSpan.textContent = "(" + cues.length + ")";
      }

      fetch("/assets/subs/" + subKey + ".json")
        .then(function (r) { return r.ok ? r.json() : []; })
        .then(renderCues)
        .catch(function () {});

      if (provider === "mux") {
        var videoEl = playerEl.querySelector("video.synced-video");
        var hlsSrc = playerEl.getAttribute("data-hls-src");
        if (videoEl && hlsSrc) {
          if (videoEl.canPlayType("application/vnd.apple.mpegurl")) {
            videoEl.src = hlsSrc;
          } else if (window.Hls && window.Hls.isSupported()) {
            var hls = new window.Hls();
            hls.loadSource(hlsSrc);
            hls.attachMedia(videoEl);
            hls.on(window.Hls.Events.ERROR, function (_ev, data) {
              if (data && data.fatal) {
                var frame = playerEl.querySelector(".video-frame");
                if (frame) {
                  frame.innerHTML = '<iframe src="https://player.mux.com/' + encodeURIComponent(videoId) + '?accent-color=%23EB5600" allow="accelerometer; gyroscope; autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>';
                }
              }
            });
          } else {
            var frame = playerEl.querySelector(".video-frame");
            if (frame) {
              frame.innerHTML = '<iframe src="https://player.mux.com/' + encodeURIComponent(videoId) + '?accent-color=%23EB5600" allow="accelerometer; gyroscope; autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>';
            }
          }

          videoEl.addEventListener("timeupdate", function () {
            syncAt(videoEl.currentTime);
          });
          videoEl.addEventListener("seeked", function () {
            syncAt(videoEl.currentTime);
          });
          seekHandler = function (t) {
            try {
              videoEl.currentTime = t;
              var p = videoEl.play();
              if (p && p.catch) p.catch(function () {});
            } catch (_e) {}
          };
        }
      } else if (provider === "wistia" && videoId) {
        var wInstance = null;
        var pendingSeek = null;
        seekHandler = function (t) {
          if (wInstance) {
            try {
              wInstance.time(t);
              wInstance.play();
            } catch (_e) {}
          } else {
            pendingSeek = t;
          }
        };
        window._wq = window._wq || [];
        window._wq.push({
          id: videoId,
          onReady: function (video) {
            wInstance = video;
            video.bind("timechange", function (t) {
              syncAt(t);
            });
            if (pendingSeek !== null) {
              var t0 = pendingSeek;
              pendingSeek = null;
              try {
                video.time(t0);
                video.play();
              } catch (_e) {}
            }
          },
        });
      }
    });
  }
})();
