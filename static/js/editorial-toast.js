/* Dismissible Django messages; safe across partial navigation and HTMX swaps. */
(() => {
  "use strict";
  const states = new WeakMap();
  function dismiss(toast) {
    const state = states.get(toast);
    if (!state || state.closing) return;
    state.closing = true;
    clearTimeout(state.timer);
    toast.classList.add("bo-toast-leaving");
    const remove = () => {
      const parent = toast.parentElement;
      toast.remove();
      if (parent?.classList.contains("bo-toast-stack") && !parent.children.length) parent.remove();
    };
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) remove();
    else setTimeout(remove, 200);
  }
  function init(toast) {
    if (states.has(toast)) return;
    const level = toast.dataset.toastLevel;
    const duration = level === "error" ? 0 : level === "warning" ? 8000 : 5000;
    const state = {timer:null, remaining:duration, started:0, closing:false, hovered:false, focused:false};
    states.set(toast,state);
    function pause() {
      if (state.timer === null) return;
      clearTimeout(state.timer); state.timer=null;
      state.remaining = Math.max(0,state.remaining-(performance.now()-state.started));
    }
    function resume() {
      if (!duration || state.closing || state.hovered || state.focused || document.hidden || state.timer !== null) return;
      state.started=performance.now();
      state.timer=setTimeout(()=>{state.timer=null;dismiss(toast);},state.remaining);
    }
    state.pause=pause;state.resume=resume;
    toast.addEventListener("pointerenter",event=>{if(event.pointerType==="mouse"){state.hovered=true;pause();}});
    toast.addEventListener("pointerleave",()=>{state.hovered=false;resume();});
    toast.addEventListener("focusin",()=>{state.focused=true;pause();});
    toast.addEventListener("focusout",event=>{if(!toast.contains(event.relatedTarget)){state.focused=false;resume();}});
    toast.querySelector("[data-toast-close]")?.addEventListener("click",()=>dismiss(toast));
    toast.addEventListener("keydown",event=>{if(event.key==="Escape"){event.stopPropagation();dismiss(toast);}});
    resume();
  }
  function scan(root=document) {
    if(root.matches?.("[data-bo-toast]"))init(root);
    root.querySelectorAll?.("[data-bo-toast]").forEach(init);
  }
  function start() {
    scan();
    new MutationObserver(records=>{
      for(const record of records) {
        for(const node of record.removedNodes) {
          if(node.nodeType!==1)continue;
          const removed=[...(node.matches("[data-bo-toast]")?[node]:[]),...node.querySelectorAll("[data-bo-toast]")];
          removed.forEach(toast=>{if(!toast.isConnected){states.get(toast)?.pause();states.delete(toast);}});
        }
        for(const node of record.addedNodes)if(node.nodeType===1)scan(node);
      }
    }).observe(document.body,{childList:true,subtree:true});
    document.addEventListener("beautyos:page-ready",()=>scan());
    document.addEventListener("htmx:afterSwap",()=>scan());
    document.addEventListener("visibilitychange",()=>document.querySelectorAll("[data-bo-toast]").forEach(toast=>{
      const state=states.get(toast);if(document.hidden)state?.pause();else state?.resume();
    }));
  }
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",start,{once:true});else start();
})();
