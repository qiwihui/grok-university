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

  // 5. Transcript bilingual toggle
  document.querySelectorAll("[data-toggle-en]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var box = btn.closest(".transcript-box");
      if (!box) return;
      var shown = box.classList.toggle("show-en");
      btn.textContent = shown ? btn.getAttribute("data-hide-label") : btn.getAttribute("data-show-label");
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

  // 8. Lesson completion tracker in localStorage
  var completeBtn = document.querySelector("[data-complete-key]");
  function renderProgress() {
    var items = document.querySelectorAll(".syllabus-item[data-lesson-key]");
    if (!items.length) return;
    var doneCount = 0;
    items.forEach(function (li) {
      var k = li.getAttribute("data-lesson-key");
      var isDone = localStorage.getItem("groku-done:" + k) === "1";
      li.classList.toggle("done", isDone);
      var dot = li.querySelector(".syllabus-dot");
      if (dot && isDone) dot.textContent = "✓";
      else if (dot) dot.textContent = "";
      if (isDone) doneCount++;
    });
    var fill = document.querySelector(".progress-bar-fill");
    if (fill) fill.style.width = Math.round((doneCount / items.length) * 100) + "%";
  }
  renderProgress();
  if (completeBtn) {
    var key = completeBtn.getAttribute("data-complete-key");
    var syncBtn = function () {
      var isDone = localStorage.getItem("groku-done:" + key) === "1";
      completeBtn.textContent = isDone ? completeBtn.getAttribute("data-done-label") : completeBtn.getAttribute("data-todo-label");
    };
    syncBtn();
    completeBtn.addEventListener("click", function () {
      var cur = localStorage.getItem("groku-done:" + key) === "1";
      localStorage.setItem("groku-done:" + key, cur ? "0" : "1");
      syncBtn();
      renderProgress();
    });
  }

  // 9. Catalog search and filters
  var searchInput = document.getElementById("catalog-search");
  var cards = document.querySelectorAll(".card[data-slug]");
  if (cards.length) {
    var activeArea = "all";
    var activeType = "all";
    var countEl = document.getElementById("catalog-count");
    var countSuffix = countEl ? countEl.getAttribute("data-suffix") || "" : "";
    var emptyEl = document.getElementById("catalog-empty");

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
})();
