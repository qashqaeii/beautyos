(() => {
  function init() {
    const page = document.querySelector(".ro-page");
    if (!page) return;
    const open = id => {
      const dialog = document.getElementById(id);
      if (dialog instanceof HTMLDialogElement && !dialog.open) dialog.showModal();
    };
    document.addEventListener("click", event => {
      const target = event.target.closest("[data-ro-open],[data-ro-close]");
      if (target?.hasAttribute("data-ro-open")) {
        event.preventDefault();
        open(target.dataset.roOpen);
      } else if (target?.hasAttribute("data-ro-close")) {
        target.closest("dialog")?.close();
      }
    });
    page.querySelectorAll("dialog").forEach(dialog => {
      dialog.addEventListener("cancel", event => {
        if (window.__beautyosJalaliCalendarOpen) event.preventDefault();
      });
    });
    const auto = page.querySelector("dialog[data-ro-auto]");
    if (auto) open(auto.id);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, {once:true});
  else init();
})();
