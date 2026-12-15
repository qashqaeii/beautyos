(function(){
"use strict";
const dialog=document.getElementById("retail-sale-dialog"),form=document.getElementById("retail-sale-form");
if(!dialog||!form)return;
const stock=JSON.parse(document.getElementById("retail-stock-data").textContent);
const fmt=new Intl.NumberFormat("fa-IR",{maximumFractionDigits:2});
const item=form.elements.namedItem('item'),qty=form.elements.namedItem('quantity'),price=form.elements.namedItem('unit_price');
if(!item||!qty||!price)return;
function normalize(value){return String(value||"").replace(/[۰-۹٠-٩]/g,c=>String(c.charCodeAt(0)-(c.charCodeAt(0)>=1776?1776:1632))).replace(/[٬,\s]/g,"").replace(/٫/g,".");}
function update(){
 const s=stock[item.value],q=Number(normalize(qty.value)),p=Number(normalize(price.value));
 document.getElementById("retail-stock").textContent=s?"موجودی: "+fmt.format(Number(s.quantity))+" "+s.unit:"موجودی پس از انتخاب محصول نمایش داده می‌شود.";
 const valid=Number.isFinite(q)&&Number.isFinite(p)&&q>0&&p>0;
 document.getElementById("retail-total").textContent=valid?fmt.format(Math.round(q*p))+" تومان":"۰ تومان";
 const over=!!s&&q>Number(s.quantity);
 document.getElementById("retail-warning").textContent=over?"مقدار فروش بیشتر از موجودی است.":"";
 qty.setCustomValidity(over?"مقدار فروش بیشتر از موجودی است.":"");
}
document.querySelectorAll("[data-retail-open]").forEach(el=>el.addEventListener("click",()=>{dialog.showModal();update();}));
dialog.querySelectorAll("[data-retail-close]").forEach(el=>el.addEventListener("click",()=>dialog.close()));
item.addEventListener("change",()=>{ const s=stock[item.value]; const display=price.closest("[data-toman-amount]")?.querySelector("input[type=text]"); if(display){display.value=s&&Number(s.sale_price)>0?s.sale_price:"";display.dispatchEvent(new Event("input",{bubbles:true}));}else{price.value=s&&Number(s.sale_price)>0?s.sale_price:"";} requestAnimationFrame(update); });
form.addEventListener("input",()=>requestAnimationFrame(update));form.addEventListener("change",update);
dialog.querySelectorAll("[data-filter-select]").forEach(input=>{
 const select=document.getElementById(input.dataset.filterSelect);if(!select)return;
 const options=Array.from(select.options).map(o=>o.cloneNode(true));
 input.addEventListener("input",()=>{const selected=select.value,needle=normalize(input.value).toLowerCase();select.replaceChildren(...options.filter(o=>!o.value||o.value===selected||normalize(o.textContent).toLowerCase().includes(needle)).map(o=>o.cloneNode(true)));select.value=selected;});
});
if(dialog.hasAttribute("data-open-on-load"))dialog.showModal();
update();
})();
/* Live GET filters: retain the sale dialog and its unsaved form state. */
(() => {
  const root=document.querySelector(".retail-workspace");
  const form=root?.querySelector(".retail-live-filter");
  if(!form)return;
  const feedback=root.querySelector("[data-retail-feedback]");
  const query=form.elements.namedItem("q");
  let timer,controller;
  function status(message){feedback.textContent=message;feedback.hidden=!message;}
  async function load(url,push=false){
    clearTimeout(timer);controller?.abort();
    const active=new AbortController();controller=active;
    status("در حال دریافت نتایج…");
    root.setAttribute("aria-busy","true");
    try{
      const res=await fetch(url,{credentials:"same-origin",cache:"no-store",signal:active.signal});
      if(!res.ok||res.redirected)throw Error("fetch");
      const doc=new DOMParser().parseFromString(await res.text(),"text/html");
      const results=doc.querySelector("[data-retail-results]"),kpis=doc.querySelector(".retail-kpis");
      if(active.signal.aborted||!root.isConnected)return;
      if(!results||!kpis)throw Error("response");
      root.querySelector("[data-retail-results]").replaceWith(document.importNode(results,true));
      root.querySelector(".retail-kpis").replaceWith(document.importNode(kpis,true));
      if(push)history.pushState(history.state,"",url);else history.replaceState(history.state,"",url);
      window.lucide?.createIcons();window.beautyosInitIcons?.();
      status("");
    }catch(e){if(!active.signal.aborted)status("دریافت نتایج ناموفق بود؛ دوباره تلاش کنید.");}
    finally{if(controller===active){controller=null;root.removeAttribute("aria-busy");}}
  }
  function submit(immediate=false,push=false){
    clearTimeout(timer);controller?.abort();
    const url=new URL(form.action,location.href);
    url.search=new URLSearchParams(new FormData(form)).toString();
    if(immediate)load(url,push);else timer=setTimeout(()=>load(url),300);
  }
  query.addEventListener("input",e=>{if(!e.isComposing)submit();});
  query.addEventListener("compositionend",()=>submit());
  form.addEventListener("submit",e=>{e.preventDefault();submit(true,true);});
  form.elements.namedItem("range").addEventListener("change",()=>submit(true,true));
  form.querySelector("[data-retail-clear-query]").addEventListener("click",()=>{query.value="";query.focus();submit(true);});
  form.querySelector("[data-retail-reset]").addEventListener("click",()=>{query.value="";form.elements.namedItem("range").value="all";submit(true,true);});
  root.addEventListener("click",e=>{
    const a=e.target.closest("[data-retail-results] footer nav a");
    if(!a||e.defaultPrevented||e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;
    e.preventDefault();load(new URL(a.href),true);
  });
  window.addEventListener("popstate",()=>{if(root.isConnected&&location.pathname===new URL(form.action).pathname)location.reload();});
})();
