(() => {
  function init() {
    if (!window.beautyosPageScope) window.beautyosPageScope = new AbortController();
    const signal = window.beautyosPageScope.signal;
    const page = document.querySelector(".wl-page");
    if (!page) return;
    const open = id => {
      const dialog = document.getElementById(id);
      if (dialog instanceof HTMLDialogElement && !dialog.open) dialog.showModal();
    };
    document.addEventListener("click", event => {
      const target = event.target.closest("[data-wl-open],[data-wl-close],.wl-header a[href='?new=1']");
      if (target?.matches(".wl-header a")) {event.preventDefault();open("wl-new");}
      else if (target?.hasAttribute("data-wl-open")) open(target.dataset.wlOpen);
      else if (target?.hasAttribute("data-wl-close")) target.closest("dialog")?.close();
    }, {signal});
    page.querySelectorAll("dialog").forEach(dialog => {
      dialog.addEventListener("cancel", event => {
        if (window.__beautyosJalaliCalendarOpen) event.preventDefault();
      });
      dialog.addEventListener("click", event => {
        if (event.target !== dialog) return;
        const rect = dialog.getBoundingClientRect();
        if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
      });
    });
    const auto = page.querySelector("dialog[data-wl-auto]");
    if (auto) open(auto.id);
    if (window.lucide) window.lucide.createIcons();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, {once:true});
  else init();
  document.addEventListener("beautyos:page-ready", init);
})();
