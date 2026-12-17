/* Dedicated, reload-free revenue trend filter for the overview. */
(() => {
  "use strict";
  if (window.__boTrendController) return;
  window.__boTrendController = true;
  let active = null;
  const card = () => document.querySelector(".dashboard-overview .overview-revenue");
  async function update(url, push = true) {
    const previous = card();
    if (!previous) return;
    active?.abort();
    const controller = new AbortController();
    active = controller;
    previous.setAttribute("aria-busy", "true");
    try {
      const response = await fetch(url.href, {credentials:"same-origin",cache:"no-store",signal:controller.signal,headers:{"Accept":"text/html"}});
      if (!response.ok || response.redirected || !(response.headers.get("content-type") || "").includes("text/html")) throw new Error("Invalid response");
      const parsed = new DOMParser().parseFromString(await response.text(), "text/html");
      const incoming = parsed.querySelector(".dashboard-overview .overview-revenue");
      if (!incoming) throw new Error("Missing chart");
      if (controller.signal.aborted) return;
      previous.replaceWith(document.importNode(incoming, true));
      if (push) history.pushState({...history.state,boPartial:true,boTrend:true},"",url.href);
      window.lucide?.createIcons?.();
      window.beautyosInitIcons?.();
      document.dispatchEvent(new CustomEvent("beautyos:trend-updated",{detail:{days:Number(url.searchParams.get("trend"))||7}}));
    } catch(error) {
      if (controller.signal.aborted) return;
      let message = previous.querySelector("[data-trend-error]");
      if (!message) {message=document.createElement("p");message.dataset.trendError="";message.setAttribute("role","alert");previous.append(message);}
      message.textContent="دریافت نمودار ناموفق بود؛ دوباره تلاش کنید.";
    } finally {
      if (active === controller) {active=null;card()?.removeAttribute("aria-busy");}
    }
  }
  document.addEventListener("click",event=>{
    if (event.defaultPrevented || event.button!==0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const link=event.target.closest?.(".dashboard-overview .overview-revenue [data-bo-trend-range] a[href]");
    if (!link || link.target || link.hasAttribute("download")) return;
    const url=new URL(link.href,location.href);
    if (url.origin!==location.origin || url.pathname!==location.pathname) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (url.href!==location.href) update(url);
  },true);
  window.addEventListener("popstate",event=>{
    if (!event.state?.boTrend || !card() || location.pathname!=="/app/") return;
    update(new URL(location.href),false);
  });
})();
