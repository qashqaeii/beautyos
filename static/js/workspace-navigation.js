/* Opt-in partial navigation. Uncertified pages retain native navigation. */
(() => {
  "use strict";
  const routes = new Set(["/app/reception-leads/","/app/reception-operations/","/waitlist/","/retention/","/app/","/reception/","/app/specialists/","/appointments/"]);
  const specialistRoutes = new Set(["/appointments/","/app/my-workspace/","/app/my-workspace/appointments/","/app/my-workspace/customers/","/app/my-workspace/services/","/app/my-workspace/hours/","/app/my-workspace/tasks/","/app/my-workspace/finance/","/app/my-workspace/performance/","/app/my-workspace/services/requests/","/app/my-workspace/requests/"]);
  const shell = () => document.querySelector(".maison-app[data-bo-navigation-context]");
  const eligible = u => u.origin === location.origin && (shell()?.classList.contains("specialist-shell") ? specialistRoutes.has(u.pathname) : routes.has(u.pathname)) && !u.hash;
  const scriptNames = new Set(["reception-leads.js","reception-operations.js","waitlist-editorial.js","waitlist-time-picker.js","retention-editorial.js","receptionist-workspace.js","reception-dashboard-v4.js","appointment-customer-picker.js","time24-input.js","appointment-deposit-preview.js","loyalty-overview.js"]);
  const pageScripts = doc => [...doc.head.querySelectorAll("script[src]")].filter(n=>scriptNames.has(new URL(n.src,location.href).pathname.split("/").pop()));
  const loaded = new Set(pageScripts(document).map(n=>n.src));
  let pending = null;
  let currentUrl=location.href;
  if(eligible(new URL(location.href)))history.replaceState({...history.state,boPartial:true},"",location.href);
  const hasOverlay = () => !!document.querySelector("dialog[open],.maison-app--sheet-open,[data-salon-onboarding]") || document.documentElement.classList.contains("app-modal-open");
  function loadScript(src) {
    return new Promise((resolve,reject)=>{
      const node=document.createElement("script");node.src=src;node.async=false;
      node.onload=()=>{loaded.add(src);resolve();};node.onerror=reject;document.head.append(node);
    });
  }
  async function navigate(url,push=true) {
    if(pending) return;
    const controller=new AbortController();pending=controller;
    const old=shell();
    old?.setAttribute("aria-busy","true");
    try {
      const response=await fetch(url.href,{credentials:"same-origin",cache:"no-store",signal:controller.signal,headers:{"Accept":"text/html"}});
      if(!response.ok || response.redirected || !response.headers.get("content-type")?.includes("text/html")) throw Error("native");
      const doc=new DOMParser().parseFromString(await response.text(),"text/html");
      const next=doc.querySelector(".maison-app[data-bo-navigation-context]");
      if(!old || !next || next.dataset.boNavigationContext!==old.dataset.boNavigationContext || !(next.classList.contains("rh-receptionist") || (next.classList.contains("specialist-shell") && old.classList.contains("specialist-shell") && specialistRoutes.has(url.pathname) && specialistRoutes.has(new URL(currentUrl).pathname))) ||
          next.querySelector("[data-salon-onboarding],#sc-history,#sr-dialog[data-sr-auto],#st-dialog") || next.querySelector('dialog[data-ld-auto],dialog[data-wl-auto],dialog[data-ro-auto],dialog[data-rt-auto]') ||
          [...next.querySelectorAll('script:not([type="application/json"])')].some(s=>!s.hasAttribute("data-bo-booking-init"))) throw Error("native");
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
      imported.querySelectorAll("script[data-bo-booking-init]").forEach(n=>n.remove());
      // Register booking Alpine components before inserting the new page.
      for(const n of pageScripts(doc)){
        const src=new URL(n.getAttribute("src"),location.origin).href;
        if(/(?:appointment-customer-picker|appointment-deposit-preview|time24-input)\.js/.test(src)&&!loaded.has(src))await loadScript(src);
      }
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
      document.dispatchEvent(new Event("beautyos:page-ready"));
      for(const n of pageScripts(doc)){
        const src=new URL(n.getAttribute("src"),location.origin).href;
        if(!loaded.has(src))await loadScript(src);
      }
      window.initTime24Fields?.(document);
      window.lucide?.createIcons();
      window.beautyosInitIcons?.();
      document.body.dispatchEvent(new CustomEvent("htmx:afterSwap",{bubbles:true,detail:{target:imported}}));
      document.querySelector("#workspace-content")?.scrollTo(0,0);
      window.scrollTo(0,0);
      document.querySelector("#workspace-content")?.focus({preventScroll:true});
      imported.removeAttribute("aria-busy");
    } catch(err) {
      if(!controller.signal.aborted)location.assign(url.href);
    } finally {
      if(pending===controller){pending=null;old?.removeAttribute("aria-busy");}
    }
  }
  document.addEventListener("click",event=>{
    if(event.defaultPrevented||event.button!==0||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
    const a=event.target.closest("a[href]");
    if(!a||a.target||a.hasAttribute("download")||a.hasAttribute("data-ld-open")||a.hasAttribute("data-ro-open")||a.hasAttribute("data-wl-open")||a.hasAttribute("data-rt-open"))return;
    const workspaceLink = !!a.closest(".receptionist-workspace");
    const specialistLink = shell()?.classList.contains("specialist-shell") && !!a.closest("#workspace-sidebar-nav,.maison-mobile-bar,.ss-section-tabs,.sw-board");
    const dialog = a.closest("dialog");
    if(dialog && (!workspaceLink || !dialog.classList.contains("rw-dialog")))return;
    if(!workspaceLink && !specialistLink && !a.closest("#workspace-sidebar-nav,.maison-mobile-bar,.ld-filter,.rt-tabs,.rt-kpis,.rt-toolbar,.rt-pagination,.rp-pagination,.ro-tabs,.wl-tabs,.ld-kpis,.sp-kpis,.sp-switch,.sp-filter-form,.sp-empty,.appt-month-card,.editorial-calendar-today,.reception-week,.rc-filter"))return;
    const url=new URL(a.href,location.href);
    if(!eligible(new URL(location.href))||!eligible(url) )return;
    if(url.href===location.href && a.closest(".appt-month-card,.editorial-calendar-today")){event.preventDefault();return;}
    if(url.href===location.href){if(specialistLink)event.preventDefault();return;}
    const presetBooking = workspaceLink && url.pathname === "/app/" && url.searchParams.get("book") === "1";
    if(["new","open","edit","create","modal","kind","detail"].some(k=>url.searchParams.has(k)) || (url.searchParams.has("book") && !presetBooking))return;
    if(hasOverlay() && !dialog)return;
    if(dialog && !dialog.open)return;
    event.preventDefault();
    if(dialog)dialog.close();
    navigate(url);
  });
  document.addEventListener("submit",event=>{
    const form=event.target;
    if(event.defaultPrevented||!(form instanceof HTMLFormElement)||form.method.toLowerCase()!=="get"||form.target||form.closest("dialog")||hasOverlay())return;
    if(!form.matches(".ld-filter,.rt-toolbar form,.ro-toolbar form,.wl-toolbar form,.sp-filter-form,.sp-sheet-form,.rc-filter,.reception-desk-header__picker-form"))return;
    const url=new URL(form.action||location.href,location.href);
    if(!eligible(new URL(location.href))||!eligible(url))return;
    url.search=new URLSearchParams(new FormData(form)).toString();
    event.preventDefault();navigate(url);
  });
  window.addEventListener("popstate",event=>{
    const url=new URL(location.href);
    if(url.href===currentUrl)return;
    if(url.hash && url.pathname===new URL(currentUrl).pathname && url.search===new URL(currentUrl).search)return;
    if(!event.state?.boPartial||!eligible(url)||!shell()||hasOverlay()){location.reload();return;}
    navigate(url,false);
  });
})();
