(function () {
  "use strict";
  let loading = false;
  let printing = false;
  function status(dialog, message) {
    const el = dialog.querySelector("[data-receipt-status]");
    el.hidden = false;
    el.textContent = message;
  }
  function show(dialog, remote, trigger) {
    dialog.showModal();
    if (window.beautyosInitIcons) window.beautyosInitIcons();
    if (remote) dialog.addEventListener("close", () => {
      dialog.remove();
      trigger.focus();
    }, {once: true});
  }
  async function open(trigger) {
    const existing = document.querySelector("[data-receipt-dialog]");
    if (existing) {
      if (!existing.open) show(existing, false, trigger);
      return;
    }
    if (!trigger.href || loading) return;
    loading = true;
    trigger.setAttribute("aria-busy", "true");
    try {
      const url = new URL(trigger.href);
      if (url.origin !== location.origin) throw Error();
      url.searchParams.set("receipt_modal", "1");
      const response = await fetch(url, {credentials: "same-origin", cache: "no-store"});
      if (!response.ok || response.redirected) throw Error();
      const doc = new DOMParser().parseFromString(await response.text(), "text/html");
      const source = doc.querySelector("dialog[data-receipt-dialog]");
      if (!source) throw Error();
      const dialog = document.importNode(source, true);
      document.body.append(dialog);
      show(dialog, true, trigger);
    } catch (_) {
      // Explicit recovery, without silently refreshing or leaving the desk.
      const message = document.createElement("span");
      message.setAttribute("role", "alert");
      message.textContent = "دریافت فیش ناموفق بود؛ دوباره تلاش کنید.";
      trigger.after(message);
      setTimeout(() => message.remove(), 5000);
    } finally {
      loading = false;
      trigger.removeAttribute("aria-busy");
    }
  }
  async function share(dialog, channel) {
    const link = dialog.dataset.shareUrl;
    const encoded = encodeURIComponent(link);
    if (channel === "whatsapp") {
      window.open("https://wa.me/?text=" + encoded, "_blank", "noopener,noreferrer"); return;
    }
    if (channel === "telegram") {
      window.open("https://t.me/share/url?url=" + encoded, "_blank", "noopener,noreferrer"); return;
    }
    if (channel === "sms") {
      location.href = "sms:?body=" + encoded; return;
    }
    if (channel !== "copy" && navigator.share) {
      try {
        await navigator.share({title: "فیش خدمات", url: link});
        return;
      } catch (error) {
        if (error.name === "AbortError") return;
      }
    }
    try {
      await navigator.clipboard.writeText(link);
      status(dialog, channel === "copy" ? "لینک فیش کپی شد." : "لینک فیش کپی شد؛ آن را در پیام‌رسان انتخابی جای‌گذاری کنید.");
    } catch (_) {
      const field = dialog.querySelector("[data-receipt-copy]");
      field.hidden = false;
      field.value = link;
      field.focus();
      field.select();
      status(dialog, "لینک فیش را دستی کپی کنید.");
    }
  }
  function print(dialog, button) {
    if (printing) return;
    printing = true;
    button.disabled = true;
    const frame = document.createElement("iframe");
    frame.className = "receipt-print-frame";
    frame.title = "چاپ فیش";
    frame.setAttribute("aria-hidden", "true");
    frame.tabIndex = -1;
    let released = false;
    const release = () => {
      if (released) return;
      released = true;
      clearTimeout(timeout);
      frame.remove();
      printing = false;
      button.disabled = false;
      if (dialog.open) button.focus({preventScroll: true});
    };
    const timeout = setTimeout(() => { status(dialog, "دریافت نسخه چاپ ناموفق بود."); release(); }, 15000);
    frame.addEventListener("load", () => {
      try {
        if (!frame.contentDocument?.body?.hasAttribute("data-thermal-print")) throw Error();
        clearTimeout(timeout);
        frame.contentWindow.addEventListener("afterprint", release, {once: true});
        frame.contentWindow.focus();
        frame.contentWindow.print();
        // Some browsers omit afterprint; allow another print once the dialog returns.
        setTimeout(release, 60000);
      } catch (_) {
        status(dialog, "چاپ فیش ناموفق بود؛ دوباره تلاش کنید.");
        release();
      }
    }, {once: true});
    frame.src = dialog.dataset.printUrl;
    document.body.append(frame);
  }
  document.addEventListener("click", event => {
    const trigger = event.target.closest("[data-receipt-open]");
    if (trigger && !event.defaultPrevented && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
      event.preventDefault();
      open(trigger);
      return;
    }
    const dialog = event.target.closest("[data-receipt-dialog]");
    if (!dialog) return;
    if (event.target.closest("[data-receipt-close]")) dialog.close();
    const shareButton = event.target.closest("[data-receipt-share]");
    if (shareButton) share(dialog, shareButton.dataset.receiptShare);
    const printButton = event.target.closest("[data-receipt-print]");
    if (printButton) print(dialog, printButton);
  });
})();
