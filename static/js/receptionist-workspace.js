(() => {
  "use strict";
  const root = document.querySelector(".receptionist-workspace");
  if (!root) return;
  const input = root.querySelector("#reception-customer-q");
  const results = root.querySelector("#rw-customer-results");
  const searchStatus = root.querySelector("#rw-search-status");
  const refreshStatus = root.querySelector("#rw-refresh-status");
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
    input.form.addEventListener("submit", event => {
      event.preventDefault();
      clearTimeout(timer);
      search();
    });
  }
  async function refresh() {
    if (refreshing || document.hidden || !navigator.onLine) return;
    if (document.querySelector('[aria-modal="true"]:not([hidden])') || document.documentElement.classList.contains("app-modal-open")) return;
    refreshing = true;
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
        refreshStatus.textContent = "روز کاری یا سالن تغییر کرده است؛ صفحه را دوباره باز کنید.";
        return;
      }
      for (const old of root.querySelectorAll("[data-rw-live]")) {
        const fresh = Array.from(incoming.querySelectorAll("[data-rw-live]")).find(el => el.dataset.rwLive === old.dataset.rwLive);
        if (fresh && !old.contains(document.activeElement) && !old.querySelector("form")) old.replaceWith(document.importNode(fresh, true));
      }
      icons();
      refreshStatus.textContent = "اطلاعات عملیاتی به‌روز شد.";
    } catch {
      refreshStatus.textContent = "به‌روزرسانی ناموفق بود؛ اطلاعات قبلی حفظ شده است.";
    } finally {
      clearTimeout(timeout);
      refreshing = false;
    }
  }
  let interval = setInterval(refresh, 60000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  window.addEventListener("pagehide", () => { clearInterval(interval); clearTimeout(timer); ++generation; if (searchController) searchController.abort(); });
  window.addEventListener("pageshow", event => { if (event.persisted) { clearInterval(interval); interval = setInterval(refresh, 60000); refresh(); } });
})();
