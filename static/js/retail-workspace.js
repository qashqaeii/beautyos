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