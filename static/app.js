(() => {
  const root = document.body.dataset.root || "./";
  const rootPath = new URL(root, location.href).pathname;

  // ---- theme
  const themeOrder = ["light", "dark"];
  function toggleTheme() {
    const current = document.documentElement.dataset.theme ||
      (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    const next = themeOrder[(themeOrder.indexOf(current) + 1) % 2];
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("theme", next); } catch (e) { /* ignore */ }
  }

  // ---- search modal
  const modalElement = document.querySelector(".search-modal");
  const inputElement = modalElement.querySelector("input");
  const resultsElement = modalElement.querySelector(".search-results");
  const filtersElement = modalElement.querySelector(".search-filters");
  let pagefind = null;
  let pagefindLoading = null;
  let typeFilter = "";
  let selected = -1;
  let shown = 0;
  let lastQuery = "";
  let lastResults = [];

  // One shared load, so keystrokes typed while the index loads all wait for
  // the same fully configured module.
  function loadPagefind() {
    if (pagefind) return Promise.resolve(pagefind);
    pagefindLoading ??= (async () => {
      // import() in a classic script resolves relative specifiers against the
      // script URL, not the page, so make the path absolute from the page.
      const module = await import(new URL(root + "pagefind/pagefind.js", location.href).href);
      await module.options({ baseUrl: rootPath, excerptLength: 26 });
      await module.init();
      pagefind = module;
      return module;
    })().catch((e) => {
      pagefindLoading = null;
      resultsElement.innerHTML = '<p class="hint">Поисковый индекс недоступен. Он собирается при публикации сайта (pagefind).</p>';
      throw e;
    });
    return pagefindLoading;
  }

  function renderFilters() {
    const options = [["", "Все"], ["статья", "Статьи"], ["листинг", "Листинги"]];
    filtersElement.innerHTML = options
      .map(([value, label]) => `<button class="chip${value === typeFilter ? " on" : ""}" data-type="${value}">${label}</button>`)
      .join("");
  }

  function openSearch(initial) {
    modalElement.hidden = false;
    document.body.style.overflow = "hidden";
    renderFilters();
    if (typeof initial === "string") inputElement.value = initial;
    inputElement.focus();
    inputElement.select();
    if (!inputElement.value) resultsElement.innerHTML = '<p class="hint">Введите слово: название микросхемы, команду, фамилию автора… Поиск идёт и по листингам.</p>';
    else runSearch();
    loadPagefind().catch(() => {});
  }

  function closeSearch() {
    modalElement.hidden = true;
    document.body.style.overflow = "";
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  }

  async function runSearch() {
    const q = inputElement.value.trim();
    lastQuery = q;
    lastResults = [];
    if (!q) {
      resultsElement.innerHTML = '<p class="hint">Введите слово для поиска.</p>';
      return;
    }
    const pf = await loadPagefind();
    const options = typeFilter ? { filters: { "Тип": typeFilter } } : {};
    const search = await pf.debouncedSearch(q, options, 180);
    if (search === null || q !== lastQuery) return;
    lastResults = search.results;
    selected = -1;
    if (!lastResults.length) {
      resultsElement.innerHTML = `<p class="hint">По запросу «${escapeHtml(q)}» ничего не найдено.</p>`;
      return;
    }
    await renderResults();
  }

  function resultHtml(d) {
    const type = (d.filters["Тип"] || [""])[0];
    const subs = (d.sub_results || [])
      .filter((s) => s.url !== d.url && s.title !== d.meta.title)
      .slice(0, 2)
      .map((s) => `<div class="r-sub"><b>${escapeHtml(s.title)}</b> — ${s.excerpt}</div>`)
      .join("");
    return `<a class="result" href="${d.url}">
      <div class="r-meta"><span class="r-type">${escapeHtml(type)}</span><span>${escapeHtml(d.meta.issue || "")}</span></div>
      <div class="r-title">${escapeHtml(d.meta.title)}</div>
      <div class="r-ex">${d.excerpt}</div>${subs}</a>`;
  }

  // Results load in pages of 10: the first page on search, the next ones
  // when the sentinel at the bottom of the list scrolls into view.
  const moreObserver = new IntersectionObserver((entries) => {
    if (entries.some((e) => e.isIntersecting)) loadMore();
  }, { root: resultsElement, rootMargin: "0px 0px 200px 0px" });
  let loadingFor = null; // the result list a page is being fetched for

  async function renderResults() {
    moreObserver.disconnect();
    shown = 0;
    resultsElement.innerHTML = `<p class="hint" style="padding:6px 12px;text-align:left">Найдено: ${lastResults.length}</p>`;
    resultsElement.scrollTop = 0;
    await loadMore();
  }

  async function loadMore() {
    const results = lastResults;
    if (loadingFor === results || shown >= results.length) return;
    loadingFor = results;
    try {
      const page = await Promise.all(results.slice(shown, shown + 10).map((r) => r.data()));
      if (results !== lastResults) return; // a newer search replaced the list
      resultsElement.querySelector(".search-sentinel")?.remove();
      resultsElement.insertAdjacentHTML("beforeend", page.map(resultHtml).join(""));
      shown += page.length;
      if (shown < results.length) {
        resultsElement.insertAdjacentHTML("beforeend", '<div class="search-sentinel"></div>');
        moreObserver.observe(resultsElement.querySelector(".search-sentinel"));
      }
    } finally {
      if (loadingFor === results) loadingFor = null;
    }
  }

  function moveSelection(delta) {
    const items = [...resultsElement.querySelectorAll(".result")];
    if (!items.length) return;
    selected = (selected + delta + items.length) % items.length;
    items.forEach((item, i) => item.classList.toggle("sel", i === selected));
    items[selected].scrollIntoView({ block: "nearest" });
  }

  inputElement.addEventListener("input", runSearch);
  inputElement.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); moveSelection(1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); moveSelection(-1); }
    else if (e.key === "Enter") {
      if (!lastResults.length) return; // results for this query are not in yet
      const items = resultsElement.querySelectorAll(".result");
      const target = items[selected >= 0 ? selected : 0];
      if (target) location.href = target.href;
    }
  });
  filtersElement.addEventListener("click", (e) => {
    const button = e.target.closest("[data-type]");
    if (!button) return;
    typeFilter = button.dataset.type;
    renderFilters();
    runSearch();
    inputElement.focus();
  });

  // ---- global actions
  document.addEventListener("click", (e) => {
    const actionElement = e.target.closest("[data-action]");
    if (!actionElement) return;
    const action = actionElement.dataset.action;
    if (action === "search") openSearch();
    else if (action === "close") closeSearch();
    else if (action === "theme") toggleTheme();
    else if (action === "top") scrollTo({ top: 0, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    else if (action === "nav") {
      // Phones get the sidebar as a drawer; wider screens fold the column away.
      if (matchMedia("(max-width: 860px)").matches) document.body.classList.toggle("nav-open");
      else {
        const folded = document.documentElement.classList.toggle("nav-folded");
        try { localStorage.setItem("navFolded", folded ? "1" : "0"); } catch (e) { /* ignore */ }
      }
    }
    else if (action === "wrap") {
      const on = document.documentElement.classList.toggle("wrap-lines");
      try { localStorage.setItem("wrapLines", on ? "1" : "0"); } catch (e) { /* ignore */ }
      updateWrapButton();
    }
    else if (action === "copy") {
      const text = [...document.querySelectorAll(".listing pre")].map((p) => p.innerText).join("\n\n");
      navigator.clipboard.writeText(text).then(() => {
        const label = actionElement.textContent;
        actionElement.textContent = "Скопировано ✓";
        setTimeout(() => { actionElement.textContent = label; }, 1500);
      });
    }
  });

  document.addEventListener("keydown", (e) => {
    const typing = /INPUT|TEXTAREA/.test(document.activeElement.tagName);
    if ((e.key === "/" && !typing) || (e.key.toLowerCase() === "k" && (e.metaKey || e.ctrlKey))) {
      e.preventDefault();
      openSearch();
    } else if (e.key === "Escape") {
      if (!modalElement.hidden) closeSearch();
      document.body.classList.remove("nav-open");
      document.querySelector(".lightbox")?.remove();
    }
  });

  // close the mobile drawer when clicking outside it
  document.addEventListener("click", (e) => {
    if (document.body.classList.contains("nav-open") && !e.target.closest(".sidebar, .nav-toggle")) {
      document.body.classList.remove("nav-open");
    }
  });

  // ---- ?q= opens search
  const params = new URLSearchParams(location.search);
  if (params.get("q")) openSearch(params.get("q"));

  // ---- image lightbox
  document.addEventListener("click", (e) => {
    const imageElement = e.target.closest(".prose img");
    if (!imageElement) return;
    e.preventDefault();
    const boxElement = document.createElement("div");
    boxElement.className = "lightbox";
    boxElement.innerHTML = `<img src="${imageElement.src}" alt="">`;
    boxElement.addEventListener("click", () => boxElement.remove());
    document.body.appendChild(boxElement);
  });

  // ---- line wrap: the choice is remembered across pages (applied in <head>);
  // the button shows only when some listing line is wider than its block
  const wrapElement = document.querySelector('[data-action="wrap"]');
  function updateWrapButton() {
    if (!wrapElement) return;
    const html = document.documentElement;
    const on = html.classList.contains("wrap-lines");
    // measure with wrapping off; nothing is painted in between
    html.classList.remove("wrap-lines");
    const overflows = [...document.querySelectorAll(".listing pre")].some((p) => p.scrollWidth > p.clientWidth + 1);
    html.classList.toggle("wrap-lines", on);
    wrapElement.hidden = !overflows;
    wrapElement.classList.toggle("on", on);
    wrapElement.setAttribute("aria-pressed", String(on));
  }
  if (wrapElement) {
    updateWrapButton();
    let wrapFrame = 0;
    addEventListener("resize", () => {
      cancelAnimationFrame(wrapFrame);
      wrapFrame = requestAnimationFrame(updateWrapButton);
    });
    document.fonts?.ready.then(updateWrapButton); // the mono web font changes line widths
  }

  // ---- back to top, once the reader is a few screens down
  const topElement = document.querySelector(".to-top");
  if (topElement) {
    const toggleTop = () => { topElement.hidden = scrollY < innerHeight * 2; };
    addEventListener("scroll", toggleTop, { passive: true });
    toggleTop();
  }

  // ---- home: year links land below the sticky year bar and filter
  const stickyElement = document.querySelector(".catalog-sticky");
  if (stickyElement) {
    const setSticky = () => document.documentElement.style.setProperty("--sticky-h", stickyElement.offsetHeight + 8 + "px");
    addEventListener("resize", setSticky);
    setSticky();
  }

  // ---- sidebar: keep current item in view
  document.querySelector('.sidebar [aria-current]')?.scrollIntoView({ block: "center" });

  // ---- toc scroll spy
  const tocLinks = [...document.querySelectorAll(".toc a[href^='#']")];
  if (tocLinks.length) {
    const targets = tocLinks.map((a) => document.getElementById(decodeURIComponent(a.hash.slice(1)))).filter(Boolean);
    const spy = () => {
      let current = targets[0];
      for (const t of targets) if (t.getBoundingClientRect().top < 120) current = t;
      tocLinks.forEach((a) => a.classList.toggle("active", decodeURIComponent(a.hash.slice(1)) === current?.id));
    };
    addEventListener("scroll", spy, { passive: true });
    spy();
  }

  // ---- home catalog: filter + sort
  const filterElement = document.getElementById("filter");
  const tableElement = document.getElementById("catalog");
  if (filterElement && tableElement) {
    const catalogElement = tableElement.closest(".catalog");
    const emptyElement = catalogElement.querySelector(".empty");
    const original = [...tableElement.tBodies];
    const rows = original.flatMap((tb) => [...tb.rows].filter((r) => r.dataset.hay));
    let sortKey = "issue";

    const flatBody = document.createElement("tbody");

    function apply() {
      const q = filterElement.value.trim().toLowerCase();
      let visible = 0;
      rows.forEach((r) => {
        const ok = !q || r.dataset.hay.includes(q);
        r.hidden = !ok;
        if (ok) visible++;
      });
      original.forEach((tb) => {
        tb.hidden = sortKey !== "issue" || ![...tb.rows].some((r) => r.dataset.hay && !r.hidden);
      });
      emptyElement.hidden = visible > 0;
    }

    function sort(key) {
      sortKey = key;
      catalogElement.classList.toggle("flat", key !== "issue");
      if (key === "issue") {
        flatBody.remove();
        original.forEach((tb) => {
          [...tb.rows].filter((r) => r.dataset.hay).forEach((r) => tb.appendChild(r));
        });
        original.forEach((tb) => tableElement.appendChild(tb));
      } else {
        const sorted = [...rows].sort((a, b) => a.dataset["sort" + key[0].toUpperCase() + key.slice(1)].localeCompare(b.dataset["sort" + key[0].toUpperCase() + key.slice(1)], "ru"));
        sorted.forEach((r) => flatBody.appendChild(r));
        tableElement.appendChild(flatBody);
      }
      document.querySelectorAll(".sort button").forEach((b) => b.classList.toggle("on", b.dataset.sort === key));
      apply();
    }

    filterElement.addEventListener("input", apply);
    document.querySelector(".sort").addEventListener("click", (e) => {
      const button = e.target.closest("[data-sort]");
      if (button) sort(button.dataset.sort);
    });
  }
})();
