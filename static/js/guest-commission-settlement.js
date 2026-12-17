(() => {
  "use strict";
  if (window.beautyosGuestCommissionReady) return;
  window.beautyosGuestCommissionReady = true;
  document.addEventListener("submit", async event => {
    const form = event.target;
    if (!form.matches("[data-guest-commission-form]")) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (form.dataset.submitting) return;
    const dialog = form.closest("dialog");
    const submit = form.querySelector('[type="submit"]');
    const error = form.querySelector("[data-guest-commission-error]");
    form.dataset.submitting = "1";
    submit.disabled = true;
    error.hidden = true;
    const preventClose = e => e.preventDefault();
    const closeButtons = [...dialog.querySelectorAll("button")].filter(b => b.type === "button" && !b.hasAttribute("data-pay-full"));
    closeButtons.forEach(b => b.disabled = true);
    dialog.addEventListener("cancel", preventClose);
    try {
      const response = await fetch(form.action, {
        method: "POST", credentials: "same-origin", headers: {Accept: "application/json"},
        body: new FormData(form)
      });
      if (!response.headers.get("content-type")?.includes("application/json")) throw Error("پاسخ نامعتبر است؛ دوباره تلاش کنید.");
      const result = await response.json();
      if (!response.ok || !result.ok) throw Error(result.error || "تسویه ثبت نشد.");
      const url = new URL(location.href);
      url.searchParams.set("tab", "commission");
      url.searchParams.delete("commission_history");
      const refresh = await fetch(url, {credentials: "same-origin", cache: "no-store"});
      if (!refresh.ok || refresh.redirected) throw Error("تسویه ثبت شده؛ برای به‌روزرسانی دوباره روی ثبت بزنید.");
      const doc = new DOMParser().parseFromString(await refresh.text(), "text/html");
      const next = doc.querySelector(".guest-finance-hub");
      const current = document.querySelector(".guest-finance-hub");
      if (!next || !current) throw Error("تسویه ثبت شده؛ به‌روزرسانی فهرست ناموفق بود.");
      const content = document.importNode(next, true);
      const feedback = content.querySelector(".guest-finance-feedback");
      feedback.textContent = "تسویه پورسانت ثبت شد و در هزینه‌های سالن قرار گرفت.";
      feedback.hidden = false;
      history.replaceState(history.state, "", url);
      dialog.close();
      current.replaceWith(content);
      window.htmx?.process(content);
      window.lucide?.createIcons();
      content.querySelector('[role="tab"][aria-selected="true"]')?.focus();
    } catch (err) {
      error.textContent = err.message || "ارتباط برقرار نشد؛ دوباره تلاش کنید.";
      error.hidden = false;
    } finally {
      delete form.dataset.submitting;
      submit.disabled = false;
      closeButtons.forEach(b => b.disabled = false);
      dialog.removeEventListener("cancel", preventClose);
    }
  }, true);
})();
