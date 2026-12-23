/* Keep calendar action dialogs usable across full-page and HTMX navigation. */
(() => {
  if (window.__beautyosUnifiedAgenda) return;
  window.__beautyosUnifiedAgenda = true;
  const triggers = new WeakMap();
  function openDialog(dialog, trigger) {
    if (!dialog || typeof dialog.showModal !== "function") return false;
    if (dialog.open && dialog.matches(":modal")) return true;
    if (dialog.open) dialog.removeAttribute("open");
    triggers.set(dialog, trigger);
    dialog.showModal();
    return true;
  }
  function init() {
    document.querySelectorAll("dialog.ua-dialog[data-ua-autoopen]").forEach(dialog => {
      const trigger = document.querySelector('[data-ua-dialog-open="' + dialog.id + '"]');
      if (openDialog(dialog, trigger)) dialog.removeAttribute("data-ua-autoopen");
    });
  }
  document.addEventListener("click", event => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (!(event.target instanceof Element)) return;
    const trigger = event.target.closest("[data-ua-dialog-open]");
    if (trigger && openDialog(document.getElementById(trigger.dataset.uaDialogOpen), trigger)) {
      event.preventDefault();
      event.stopImmediatePropagation();
      return;
    }
    const close = event.target.closest("[data-ua-dialog-close]");
    const dialog = close && close.closest("dialog.ua-dialog");
    if (dialog && typeof dialog.close === "function" && dialog.matches(":modal")) {
      event.preventDefault();
      event.stopImmediatePropagation();
      dialog.close();
    }
  }, true);
  document.addEventListener("close", event => {
    const trigger = triggers.get(event.target);
    if (trigger && trigger.isConnected && !event.target.open) trigger.focus({preventScroll:true});
  }, true);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, {once:true});
  else init();
  document.addEventListener("htmx:afterSwap", init);
  document.addEventListener("htmx:historyRestore", init);
})();
