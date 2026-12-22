/* Opt-in partial navigation. Uncertified pages retain native navigation. */
(() => {
  "use strict";
  const routes = new Set(["/app/reception-leads/","/app/reception-operations/","/waitlist/","/retention/","/app/","/reception/","/app/specialists/","/appointments/"]);
  const specialistRoutes = new Set(["/appointments/","/app/my-workspace/","/app/my-workspace/appointments/","/app/my-workspace/customers/","/app/my-workspace/services/","/app/my-workspace/hours/","/app/my-workspace/tasks/","/app/my-workspace/finance/","/app/my-workspace/performance/","/app/my-workspace/services/requests/","/app/my-workspace/requests/"]);
  const managementRoutes = new Set(["/app/management/","/app/management/specialist-requests/","/staff/","/customers/","/services/","/finance/","/expenses/","/commissions/","/inventory/","/loyalty/","/members/","/settings/","/portfolio/","/app/reception-operations/","/app/reception-leads/","/app/specialists/","/app/","/reception/","/appointments/"]);
  const managementPath = path => managementRoutes.has(path) || /^\/(?:staff|customers)\/\d+\/$/.test(path);
  const managementRole = node => ["owner","manager"].includes(node?.dataset.boNavigationContext?.split(":").pop());
  const safeInline = node => node.hasAttribute("data-bo-booking-init") || node.hasAttribute("data-bo-page-init") ||
    /^\s*(?:document|window)\.addEventListener\(/.test(node.textContent) &&
    /window\.lucide\) window\.lucide\.createIcons\(\)/.test(node.textContent) &&
    !node.textContent.replace(/(?:document|window)\.addEventListener\("(?:DOMContentLoaded|alpine:initialized|beautyos-modal-opened)",\s*function\s*\(\)\s*\{\s*if\s*\(window\.lucide\)\s*window\.lucide\.createIcons\(\);\s*\}\);/g,"").trim();
  const shell = () => document.querySelector(".maison-app[data-bo-navigation-context]");
  const eligible = u => u.origin === location.origin && (shell()?.classList.contains("specialist-shell") ? specialistRoutes.has(u.pathname) : (routes.has(u.pathname) || (managementRole(shell()) && managementPath(u.pathname)))) && !u.hash;
  const scriptNames = new Set(["reception-leads.js","reception-operations.js","waitlist-editorial.js","waitlist-time-picker.js","retention-editorial.js","receptionist-workspace.js","reception-dashboard-v4.js","appointment-customer-picker.js","time24-input.js","appointment-deposit-preview.js","loyalty-overview.js","overview-stat-anim.js"]);
  const pageScripts = doc => [...doc.head.querySelectorAll("script[src]")].filter(n=>scriptNames.has(new URL(n.src,location.href).pathname.split("/").pop()));
  const loaded = new Set(pageScripts(document).map(n=>n.src));
  let pending = null;
  let currentUrl=location.href;
  if(eligible(new URL(location.href)))history.replaceState({...history.state,boPartial:true},"",location.href);
  const hasOverlay = () => !!document.querySelector("dialog[open],.maison-app--sheet-open,[data-salon-onboarding]") ||
    document.documentElement.classList.contains("app-modal-open") ||
    [...document.querySelectorAll(".luna-modal-root")].some(node =>
      !node.hasAttribute("x-cloak") && node.getClientRects().length > 0 &&
      getComputedStyle(node).visibility !== "hidden");
  function loadScript(src) {
    return new Promise((resolve,reject)=>{
      const node=document.createElement("script");node.src=src;node.async=false;
      node.onload=()=>{loaded.add(src);resolve();};node.onerror=reject;document.head.append(node);
    });
  }
  async function navigate(url,push=true) {
    if(pending) { pending.abort(); }
    if (window.beautyosCanLeavePage && !window.beautyosCanLeavePage()) return;
    const controller=new AbortController();pending=controller;
    const old=shell();
    old?.setAttribute("aria-busy","true");
    try {
      const response=await fetch(url.href,{credentials:"same-origin",cache:"no-store",signal:controller.signal,headers:{"Accept":"text/html"}});
      if(!response.ok || response.redirected || !response.headers.get("content-type")?.includes("text/html")) throw Error("native");
      const doc=new DOMParser().parseFromString(await response.text(),"text/html");
      const next=doc.querySelector(".maison-app[data-bo-navigation-context]");
      if(!old || !next || next.dataset.boNavigationContext!==old.dataset.boNavigationContext || !(next.classList.contains("rh-receptionist") || (managementRole(old) && managementRole(next) && managementPath(url.pathname)) || (next.classList.contains("specialist-shell") && old.classList.contains("specialist-shell") && specialistRoutes.has(url.pathname) && specialistRoutes.has(new URL(currentUrl).pathname))) ||
          next.querySelector("[data-salon-onboarding],#sc-history,#sr-dialog[data-sr-auto],#st-dialog") || next.querySelector('dialog[data-ld-auto],dialog[data-wl-auto],dialog[data-ro-auto],dialog[data-rt-auto]') ||
          [...next.querySelectorAll('script:not([type="application/json"])')].some(s=>!safeInline(s))) throw Error("native");
      // For finance range changes the shell and global navigation stay mounted.
      if (url.pathname === "/finance/" && new URL(currentUrl).pathname === "/finance/" &&
          (url.searchParams.get("tab") || "income") === (new URL(currentUrl).searchParams.get("tab") || "income")) {
        const current = old.querySelector(".finance-page");
        const incoming = next.querySelector(".finance-page");
        if (current && incoming) {
          if(controller.signal.aborted)return;
          const content = document.importNode(incoming,true);
          content.querySelectorAll('script:not([type="application/json"])').forEach(n=>n.remove());
          current.replaceWith(content);
          if(push)history.pushState({boPartial:true},"",url.href);
          currentUrl=url.href;
          document.title=doc.title;
          window.htmx?.process(content);
          document.dispatchEvent(new Event("beautyos:page-ready"));
          await new Promise(resolve=>requestAnimationFrame(resolve));
          window.lucide?.createIcons();
          window.beautyosInitIcons?.();
          document.body.dispatchEvent(new CustomEvent("htmx:afterSwap",{bubbles:true,detail:{target:content}}));
          return;
        }
      }
      // Keep global assets and swap only the page-specific styles in their original head order.
      const oldLinks=[...document.head.querySelectorAll('link[rel="stylesheet"]')];
      const newLinks=[...doc.head.querySelectorAll('link[rel="stylesheet"]')];
      const abs=n=>new URL(n.getAttribute("href"),location.origin).href;
      const commonOld=oldLinks.map(abs).filter(x=>newLinks.some(n=>abs(n)===x));
      const commonNew=newLinks.map(abs).filter(x=>oldLinks.some(n=>abs(n)===x));
      if(commonOld.join("|")!==commonNew.join("|"))throw Error("native");
      const added=[];
      for(let i=0;i<newLinks.length;i++){
        const spec=newLinks[i];if(oldLinks.some(n=>abs(n)===abs(spec)))continue;
        const node=document.importNode(spec,true);
        const following=newLinks.slice(i+1).map(abs).find(x=>oldLinks.some(n=>abs(n)===x));
        added.push(new Promise((resolve,reject)=>{node.onload=resolve;node.onerror=reject;}));
        document.head.insertBefore(node,oldLinks.find(n=>abs(n)===following)||null);
      }
      await Promise.all(added);
      if(controller.signal.aborted)return;
      window.beautyosPageScope?.abort();
      window.beautyosPageScope=new AbortController();
      oldLinks.filter(n=>!newLinks.some(s=>abs(s)===abs(n))).forEach(n=>n.remove());
      const imported=document.importNode(next,true);
      // Alpine owns initialization and destruction via its mutation observer.
      const pageInitializers=[...imported.querySelectorAll("script[data-bo-page-init]")].map(n=>n.textContent);
      imported.querySelectorAll('script:not([type="application/json"])').forEach(n=>n.remove());
      // Register booking Alpine components before inserting the new page.
      for(const n of pageScripts(doc)){
        const src=new URL(n.getAttribute("src"),location.origin).href;
        if(/(?:appointment-customer-picker|appointment-deposit-preview|time24-input)\.js/.test(src)&&!loaded.has(src))await loadScript(src);
      }
      window.beautyosCanLeavePage = null;
      old.replaceWith(imported);
      if(push)history.pushState({boPartial:true},"",url.href);
      currentUrl=url.href;
      document.title=doc.title;
      const headers=doc.body.getAttribute("hx-headers");
      if(headers)document.body.setAttribute("hx-headers",headers);
      document.querySelectorAll(".maison-toast-stack").forEach(n=>n.remove());
      const toast=doc.querySelector(".maison-toast-stack");
      if(toast)document.body.append(document.importNode(toast,true));
      window.htmx?.process(imported);
      for (const code of pageInitializers) { const node=document.createElement("script"); node.textContent=code; document.body.append(node); node.remove(); }
      for(const n of pageScripts(doc)){
        const src=new URL(n.getAttribute("src"),location.origin).href;
        if(!loaded.has(src))await loadScript(src);
      }
      document.dispatchEvent(new Event("beautyos:page-ready"));
      await new Promise(resolve=>requestAnimationFrame(resolve));
      window.initTime24Fields?.(document);
      if (url.searchParams.get("book")==="1") window.dispatchEvent(new CustomEvent("beautyos-modal-opened"));
      window.lucide?.createIcons();
      window.beautyosInitIcons?.();
      document.body.dispatchEvent(new CustomEvent("htmx:afterSwap",{bubbles:true,detail:{target:imported}}));
      document.querySelector("#workspace-content")?.scrollTo(0,0);
      window.scrollTo(0,0);
      document.querySelector("#workspace-content")?.focus({preventScroll:true});
      imported.removeAttribute("aria-busy");
    } catch(err) {
      if(!controller.signal.aborted) {
        if(url.pathname === "/finance/" && new URL(currentUrl).pathname === "/finance/" &&
          (url.searchParams.get("tab") || "income") === (new URL(currentUrl).searchParams.get("tab") || "income")) {
          const area=shell()?.querySelector(".finance-page__range-bar");
          if(area){let msg=area.querySelector("[data-finance-range-error]");if(!msg){msg=document.createElement("span");msg.dataset.financeRangeError="";msg.setAttribute("role","alert");area.append(msg);}msg.textContent="دریافت گزارش ناموفق بود؛ دوباره تلاش کنید.";}
          if(!push)history.replaceState({boPartial:true},"",currentUrl);
        } else location.assign(url.href);
      }
    } finally {
      if(pending===controller){pending=null;old?.removeAttribute("aria-busy");}
    }
  }
  // Read-only analytics period filters: replace the report body, not the app shell.
  // This is deliberately scoped; forms, authentication and payment flows keep their own handlers.
  let insightsRequest=null;
  document.addEventListener("click",async event=>{
    if(event.defaultPrevented||event.button!==0||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
    const link=event.target.closest(".solo-insights .bi-period-link[href]");
    if(!link||link.target||link.hasAttribute("download")||hasOverlay())return;
    const url=new URL(link.href,location.href);
    if(url.origin!==location.origin||url.pathname!==location.pathname||url.pathname!=="/app/business-insights/")return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if(url.href===location.href)return;
    insightsRequest?.abort();
    const controller=new AbortController();insightsRequest=controller;
    const current=document.querySelector(".solo-insights");
    if(!current)return;
    current.setAttribute("aria-busy","true");
    try{
      const response=await fetch(url.href,{credentials:"same-origin",cache:"no-store",signal:controller.signal,headers:{"Accept":"text/html"}});
      if(!response.ok||response.redirected||!response.headers.get("content-type")?.includes("text/html"))throw Error("insights-fetch");
      const doc=new DOMParser().parseFromString(await response.text(),"text/html");
      const next=doc.querySelector(".solo-insights");
      if(!next||controller.signal.aborted)return;
      const replacement=document.importNode(next,true);
      current.replaceWith(replacement);
      if(location.href===url.href)history.replaceState({...history.state,boPartial:true},"",url.href);
      else history.pushState({...history.state,boPartial:true},"",url.href);
      currentUrl=url.href;
      document.title=doc.title;
      window.htmx?.process(replacement);
      document.dispatchEvent(new Event("beautyos:page-ready"));
      window.lucide?.createIcons();
      window.beautyosInitIcons?.();
      document.body.dispatchEvent(new CustomEvent("htmx:afterSwap",{bubbles:true,detail:{target:replacement}}));
    }catch(error){
      if(!controller.signal.aborted){
        let message=current.querySelector("[data-insights-range-error]");
        if(!message){message=document.createElement("p");message.dataset.insightsRangeError="";message.setAttribute("role","alert");current.querySelector(".bi-filter-bar")?.append(message);}
        message.textContent="گزارش به‌روزرسانی نشد؛ دوباره تلاش کنید.";
      }
    }finally{
      if(insightsRequest===controller){insightsRequest=null;document.querySelector(".solo-insights")?.removeAttribute("aria-busy");}
    }
  },true);
  // Trend filters update their own card only: no shell replacement or document reload.
  let trendRequest=null;
  document.addEventListener("click",async event=>{
    if(event.defaultPrevented||event.button!==0||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
    const link=event.target.closest("[data-bo-trend-range] a[href]");
    if(!link)return;
    const url=new URL(link.href,location.href);
    if(url.origin!==location.origin||url.pathname!==location.pathname)return;
    event.preventDefault();
    event.stopImmediatePropagation();
    const card=link.closest(".overview-revenue");
    if(!card)return;
    if(url.href===location.href)return;
    trendRequest?.abort();
    const controller=new AbortController();trendRequest=controller;
    const nav=link.closest("[data-bo-trend-range]");
    nav?.setAttribute("aria-busy","true");
    try{
      const response=await fetch(url.href,{credentials:"same-origin",cache:"no-store",signal:controller.signal,headers:{"Accept":"text/html"}});
      if(!response.ok||response.redirected||!response.headers.get("content-type")?.includes("text/html"))throw Error("trend-fetch");
      const doc=new DOMParser().parseFromString(await response.text(),"text/html");
      const next=doc.querySelector(".overview-revenue");
      if(!next)throw Error("trend-card-missing");
      if(controller.signal.aborted)return;
      const replacement=document.importNode(next,true);
      card.replaceWith(replacement);
      history.replaceState({...history.state,boPartial:true},"",url.href);
      currentUrl=url.href;
      window.lucide?.createIcons();
      window.beautyosInitIcons?.();
      document.dispatchEvent(new CustomEvent("beautyos:trend-updated",{detail:{days:Number(url.searchParams.get("trend"))||7}}));
    }catch(err){
      if(!controller.signal.aborted){
        const note=document.createElement("p");note.setAttribute("role","alert");note.className="overview-chart-note";
        note.textContent="به‌روزرسانی نمودار انجام نشد؛ دوباره تلاش کنید.";
        card.querySelector("[data-trend-error]")?.remove();
        note.dataset.trendError="";
        card.append(note);
      }
    }finally{if(trendRequest===controller){trendRequest=null;nav?.removeAttribute("aria-busy");}}
  },true);
  const urlForSolo = href => new URL(href,location.href).pathname === "/app/" && new URL(location.href).pathname === "/app/";
  document.addEventListener("click",event=>{
    if(event.defaultPrevented||event.button!==0||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
    const a=event.target.closest("a[href]");
    if(!a||a.target||a.hasAttribute("download")||a.hasAttribute("data-ld-open")||a.hasAttribute("data-ro-open")||a.hasAttribute("data-wl-open")||a.hasAttribute("data-rt-open"))return;
    const soloDayLink = !!a.closest(".solo-week-strip,.solo-agenda-navigation") && urlForSolo(a.href);
    const managementLink = managementRole(shell()) && !!a.closest(".management-hub-links,#workspace-sidebar-nav,.maison-mobile-bar,.customer-detail-page,.staff-profile-page");
    const workspaceLink = !!a.closest(".receptionist-workspace");
    const specialistLink = shell()?.classList.contains("specialist-shell") && !!a.closest("#workspace-sidebar-nav,.maison-mobile-bar,.ss-section-tabs,.sw-board");
    const dialog = a.closest("dialog");
    const url=new URL(a.href,location.href);
    const bookingLink = url.searchParams.get("book")==="1" && eligible(url) && (url.pathname===new URL(location.href).pathname || ["/app/","/app/specialists/","/appointments/","/reception/"].includes(url.pathname) || /^\/(?:staff|customers)\/\d+\/$/.test(url.pathname));
    if(dialog && !bookingLink && (!workspaceLink || !dialog.classList.contains("rw-dialog")))return;
    if(!soloDayLink && !managementLink && !bookingLink && !workspaceLink && !specialistLink && !a.closest("#workspace-sidebar-nav,.maison-mobile-bar,.ld-filter,.rt-tabs,.rt-kpis,.rt-toolbar,.rt-pagination,.rp-pagination,.ro-tabs,.wl-tabs,.ld-kpis,.sp-kpis,.sp-switch,.sp-filter-form,.sp-empty,.appt-month-card,.editorial-calendar-today,.reception-week,.rc-filter,.finance-page__range-bar"))return;
    if(!eligible(new URL(location.href))||!eligible(url) )return;
    // Opening the booking dialog on the current workspace must not navigate or reload.
    // Keep the query parameter for deep links, but use the already-mounted Alpine modal.
    if(bookingLink && url.pathname===location.pathname && !url.searchParams.has("staff")) {
      const host=document.querySelector(".solo-booking-modal-host[x-data]");
      if(host && window.Alpine) {
        event.preventDefault();
        const state=window.Alpine.$data(host);
        if(state) {
          state.bookOpen=true;
          if(url.href!==location.href)history.replaceState({...history.state,boPartial:true},"",url.href);
          window.dispatchEvent(new CustomEvent("beautyos-modal-opened"));
          return;
        }
      }
    }
    if(url.href===location.href && a.closest(".appt-month-card,.editorial-calendar-today")){event.preventDefault();return;}
    if(url.href===location.href){if(soloDayLink || specialistLink || a.closest(".finance-page__range-bar"))event.preventDefault();return;}
    const presetBooking = bookingLink || (workspaceLink && url.pathname === "/app/" && url.searchParams.get("book") === "1");
    if(["new","open","edit","create","modal","kind","detail"].some(k=>url.searchParams.has(k)) || (url.searchParams.has("book") && !presetBooking))return;
    if(hasOverlay() && !dialog)return;
    if(dialog && !dialog.open)return;
    event.preventDefault();
    if(dialog)dialog.close();
    navigate(url);
  });
  document.addEventListener("submit",event=>{
    const form=event.target;
    if(event.defaultPrevented||!(form instanceof HTMLFormElement)||(form.getAttribute("method")||"get").toLowerCase()!=="get"||form.getAttribute("target")||form.closest("dialog")||hasOverlay())return;
    if(!form.matches(".ld-filter,.rt-toolbar form,.ro-toolbar form,.wl-toolbar form,.sp-filter-form,.sp-sheet-form,.rc-filter,.reception-desk-header__picker-form,.finance-page__day-picker,.solo-agenda-navigation form"))return;
    const url=new URL(form.getAttribute("action")||location.href,location.href);
    if(!eligible(new URL(location.href))||!eligible(url))return;
    url.search=new URLSearchParams(new FormData(form)).toString();
    event.preventDefault();navigate(url);
  });
  document.addEventListener("beautyos:trend-updated",()=>{currentUrl=location.href;});
  window.addEventListener("popstate",event=>{
    if(event.state?.boTrend && document.querySelector(".dashboard-overview .overview-revenue")){currentUrl=location.href;return;}
    const url=new URL(location.href);
    if(url.href===currentUrl)return;
    if(url.hash && url.pathname===new URL(currentUrl).pathname && url.search===new URL(currentUrl).search)return;
    if(url.pathname==="/app/business-insights/" && new URL(currentUrl).pathname===url.pathname && shell() && !hasOverlay()){
      const link=document.querySelector(`.solo-insights .bi-period-link[href="?period=${CSS.escape(url.searchParams.get("period")||"")}"]`);
      if(link){link.click();return;}
    }
    if(!event.state?.boPartial||!eligible(url)||!shell()||hasOverlay()){location.reload();return;}
    navigate(url,false);
  });
})();
