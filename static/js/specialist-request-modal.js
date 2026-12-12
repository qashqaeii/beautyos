(() => {
  "use strict";
  const initialized=new WeakSet();
  function init() {
    const dialog=document.getElementById("sr-dialog");
    if(!dialog || initialized.has(dialog))return;
    initialized.add(dialog);
    const kind=dialog.querySelector('[name="kind"]'), dates=dialog.querySelector("[data-request-dates]"), hint=dialog.querySelector("[data-date-hint]");
    function sync(){
      const visible=["leave","shift"].includes(kind.value);
      dates.hidden=!visible&&!dates.querySelector(".errorlist");hint.hidden=dates.hidden;
      dates.querySelectorAll("input,select,button").forEach(el=>{el.disabled=dates.hidden;});
    }
    kind.addEventListener("change",sync);sync();
    dialog.addEventListener("cancel",event=>{
      if(dialog.querySelector(".jalali-date__popover--portal:not([style*='display: none'])") && window.__beautyosJalaliCalendarOpen){event.preventDefault();return;}
      event.preventDefault();dialog.close();
    });
    dialog.addEventListener("close",()=>{const url=new URL(location.href);if(url.searchParams.has("modal")||url.searchParams.has("kind")){url.searchParams.delete("modal");url.searchParams.delete("kind");history.replaceState(history.state,"",url);}});
    if(dialog.hasAttribute("data-sr-auto")&&!dialog.open)dialog.showModal();
  }
  document.addEventListener("click",event=>{
    if(event.defaultPrevented || event.button!==0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey)return;
    const trigger=event.target.closest("[data-sr-open],[data-sr-close]");
    const dialog=document.getElementById("sr-dialog");
    if(!trigger||!dialog||typeof dialog.showModal!=="function")return;
    event.preventDefault();
    if(trigger.hasAttribute("data-sr-close"))dialog.close();
    else if(!dialog.open){init();dialog.showModal();}
  },true);
  document.addEventListener("beautyos:page-ready",init);
  document.addEventListener("htmx:afterSwap",init);
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",init,{once:true});else init();
})();
