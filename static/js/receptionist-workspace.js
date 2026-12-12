(() => {
  "use strict";
  function init() {
  const root = document.querySelector(".receptionist-workspace");
  if (!root || root.dataset.rwInitialized) return;
  root.dataset.rwInitialized="1";
  const scope=window.beautyosPageScope ||= new AbortController();
  const signal=scope.signal;
  const input = root.querySelector("#reception-customer-q");
  const results = root.querySelector("#rw-customer-results");
  const searchStatus = root.querySelector("#rw-search-status");
  const refreshStatus = document.querySelector("#rw-refresh-status");
  let timer, searchController, generation = 0, refreshing = false;
  const icons = () => { if (window.lucide) window.lucide.createIcons(); };
  async function search() {
    const id = ++generation;
    if (searchController) searchController.abort();
    const q = input.value.trim();
    if (q.length < 2) {
      results.replaceChildren();
      searchStatus.textContent = q ? "حداقل دو کاراکتر وارد کنید." : "";
      return;
    }
    searchController = new AbortController();
    const url = new URL(results.dataset.url, location.origin);
    url.searchParams.set("customer_q", q);
    searchStatus.textContent = "در حال جستجو…";
    try {
      const response = await fetch(url, { credentials: "same-origin", cache: "no-store", signal: searchController.signal });
      if (!response.ok || response.redirected || response.headers.get("X-Reception-Fragment") !== "customer" || response.headers.get("X-Reception-Salon") !== root.dataset.salon) throw new Error("invalid response");
      const html = await response.text();
      if (id !== generation) return;
      results.innerHTML = html;
      searchStatus.textContent = "نتایج جستجو به‌روز شد.";
      icons();
    } catch (error) {
      if (error.name !== "AbortError" && id === generation) {
        results.replaceChildren();
        searchStatus.textContent = "جستجو ناموفق بود؛ دوباره تلاش کنید.";
      }
    }
  }
  if (input && results && searchStatus) {
    input.addEventListener("input", () => {
      clearTimeout(timer);
      ++generation;
      if (searchController) searchController.abort();
      results.replaceChildren();
      timer = setTimeout(search, 400);
    });
    input.form.addEventListener("click", event => {
      const clear = event.target.closest("a[href$='#customer-lookup']");
      if (!clear) return;
      event.preventDefault();
      clearTimeout(timer);
      input.value = "";
      search();
      input.focus();
    });
    input.form.addEventListener("submit", event => {
      event.preventDefault();
      clearTimeout(timer);
      search();
    });
  }
  const modalVisible = () => document.querySelector("dialog[open]") ||
    document.documentElement.classList.contains("app-modal-open") ||
    Array.from(document.querySelectorAll('[aria-modal="true"]')).some(el => el.getClientRects().length && getComputedStyle(el).visibility !== "hidden");
  const openDialog = id => {
    const dialog = document.getElementById(id);
    if (dialog instanceof HTMLDialogElement && !dialog.open && !modalVisible()) dialog.showModal();
  };
  // Intercept only unprefilled bookings on this workspace. Preset links retain
  // server validation and their normal navigation fallback.
  document.addEventListener("click", event => {
    const link = event.target.closest("a[href]");
    if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || link.target && link.target !== "_self") return;
    const url = new URL(link.href, location.href);
    const host = new URL(root.dataset.refreshUrl, location.href);
    if (url.origin !== host.origin || url.pathname !== host.pathname || url.searchParams.get("book") !== "1") return;
    if ([...url.searchParams.keys()].some(key => !["book", "customer_q"].includes(key))) return;
    if (!root.querySelector("template[x-teleport]") || !document.querySelector(".appointment-booking-modal") || !window.Alpine) return;
    if (modalVisible()) return;
    event.preventDefault();
    window.dispatchEvent(new CustomEvent("beautyos-open-reception-booking"));
  }, {signal});
  document.addEventListener("click", event => {
    const target = event.target.closest("[data-rw-open],[data-rw-close],[data-rw-refresh],[data-rw-switch]");
    if (target?.hasAttribute("data-rw-switch")) {
      target.closest("dialog")?.close();
      openDialog(target.dataset.rwSwitch);
    } else if (target?.hasAttribute("data-rw-open")) openDialog(target.dataset.rwOpen);
    else if (target?.hasAttribute("data-rw-close")) target.closest("dialog")?.close();
    else if (target?.hasAttribute("data-rw-refresh")) refresh();
    else if (event.target instanceof HTMLDialogElement && event.target.classList.contains("rw-dialog")) {
      const rect = event.target.getBoundingClientRect();
      if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) event.target.close();
    }
  }, {signal});
  const checklist = root.querySelector("#rw-checklist-dialog");
  function updateProgress() {
    if (!checklist) return;
    const all = checklist.querySelectorAll('input[name="checked"]');
    const done = checklist.querySelectorAll('input[name="checked"]:checked').length;
    const bar = checklist.querySelector("[data-rw-progress]");
    const label = checklist.querySelector("[data-rw-progress-label]");
    if (bar && label) {
      bar.max = all.length || 1; bar.value = done;
      const fmt = new Intl.NumberFormat("fa-IR");
      label.textContent = fmt.format(done) + " از " + fmt.format(all.length) + " وظیفه انجام شده";
    }
  }
  checklist?.addEventListener("change", updateProgress);
  updateProgress();
  const auto = root.querySelector("dialog[data-rw-auto]");
  if (auto) openDialog(auto.id);
  else if (location.hash === "#reception-checklist") openDialog("rw-checklist-dialog");
  else if (location.hash === "#customer-lookup") openDialog("rw-customer-dialog");

  async function refresh() {
    if (signal.aborted || refreshing || document.hidden || !navigator.onLine) return;
    if (modalVisible()) return;
    refreshing = true;
    const controls = Array.from(document.querySelectorAll("[data-rw-refresh]"));
    controls.forEach(button => { button.disabled = true; button.setAttribute("aria-busy", "true"); });
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const url = new URL(root.dataset.refreshUrl, location.origin);
      url.searchParams.set("rw_refresh", "1");
      const response = await fetch(url, {credentials: "same-origin", cache: "no-store", signal: controller.signal});
      if (!response.ok || response.redirected || response.headers.get("X-Reception-Workspace") !== "1") throw new Error("invalid response");
      const doc = new DOMParser().parseFromString(await response.text(), "text/html");
      const incoming = doc.querySelector(".receptionist-workspace");
      if (!incoming || incoming.dataset.salon !== root.dataset.salon || incoming.dataset.day !== root.dataset.day) {
        if (refreshStatus) refreshStatus.textContent = "روز کاری یا سالن تغییر کرده است؛ صفحه را دوباره باز کنید.";
        return;
      }
      if (signal.aborted || modalVisible()) return;
      for (const old of root.querySelectorAll("[data-rw-live]")) {
        const fresh = Array.from(incoming.querySelectorAll("[data-rw-live]")).find(el => el.dataset.rwLive === old.dataset.rwLive);
        if (fresh && !old.contains(document.activeElement) && (!old.querySelector("form") || old.hasAttribute("data-rw-refresh-safe"))) old.replaceWith(document.importNode(fresh, true));
      }
      icons();
      if (refreshStatus) refreshStatus.textContent = "اطلاعات عملیاتی به‌روز شد.";
    } catch {
      if (refreshStatus) refreshStatus.textContent = "به‌روزرسانی ناموفق بود؛ اطلاعات قبلی حفظ شده است.";
    } finally {
      clearTimeout(timeout);
      refreshing = false;
      controls.forEach(button => { button.disabled = false; button.removeAttribute("aria-busy"); });
    }
  }
  let interval = setInterval(refresh, 60000);
  signal.addEventListener("abort",()=>{clearInterval(interval);clearTimeout(timer);++generation;searchController?.abort();},{once:true});
  // Refresh once on entry, after deferred UI initialization.
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", refresh, { once: true });
  else refresh();
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); }, {signal});
  window.addEventListener("pagehide", () => { clearInterval(interval); clearTimeout(timer); ++generation; if (searchController) searchController.abort(); }, {signal});
  window.addEventListener("pageshow", event => { if (event.persisted) { clearInterval(interval); interval = setInterval(refresh, 60000); refresh(); } }, {signal});
  }
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",init,{once:true});else init();
  document.addEventListener("beautyos:page-ready",init);
})();