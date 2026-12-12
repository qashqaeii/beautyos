(() => {
  function init() {
    if (!window.beautyosPageScope) window.beautyosPageScope = new AbortController();
    const signal = window.beautyosPageScope.signal;
    const page = document.querySelector(".rt-page");
    if (!page || page.dataset.rtInitialized) return;
    page.dataset.rtInitialized = "1";
    page.addEventListener("click", event => {
      const target = event.target.closest("[data-rt-open],[data-rt-close]");
      if (target?.hasAttribute("data-rt-open")) {
        const dialog = document.getElementById(target.dataset.rtOpen);
        if (dialog instanceof HTMLDialogElement && !dialog.open) dialog.showModal();
      } else if (target?.hasAttribute("data-rt-close")) target.closest("dialog")?.close();
    });
    const auto = page.querySelector("dialog[data-rt-auto]");
    if (auto instanceof HTMLDialogElement) {
      auto.addEventListener("close", () => {
        const url = new URL(location.href);
        url.searchParams.delete("open");
        history.replaceState(history.state, "", url);
      });
      auto.showModal();
    }
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, {once:true});
  else init();
  document.addEventListener("beautyos:page-ready", init);
})();
