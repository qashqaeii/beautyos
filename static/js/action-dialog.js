(function(){"use strict";
function initCommissionRule(d){
 const f=d.querySelector("[data-rule-form]");if(!f||f.dataset.ready)return;f.dataset.ready="1";
 const map=JSON.parse(d.querySelector("#commission-staff-services").textContent),prices=JSON.parse(d.querySelector("#commission-service-prices").textContent);
 const percent=f.elements.percent, fixedGroup=f.querySelector("[data-rule-fixed]"), percentGroup=f.querySelector("[data-rule-percent]");
 const fixed=f.elements.fixed_amount_toman, staff=f.elements.staff, service=f.elements.service;
 const fmt=new Intl.NumberFormat("fa-IR");
 function digits(s){return String(s||"").replace(/[۰-۹٠-٩]/g,c=>String(c.charCodeAt(0)-(c.charCodeAt(0)>=1776?1776:1632))).replace(/[,٬]/g,"").replace(/٫/g,".");}
 const fixedInputs=[...fixedGroup.querySelectorAll("input")];
 const fixedDisplay=fixedInputs.find(x=>x.type==="text")||fixed;
 if(digits(fixedDisplay?.value||fixed?.value)!==""&&digits(percent.value)==="")f.elements.calculation_type.value="fixed";
 function services(){const allowed=map[staff.value]||[];for(const option of service.options){option.disabled=!!staff.value&&!!option.value&&!allowed.includes(option.value);option.hidden=option.disabled;}if(service.selectedOptions[0]?.disabled)service.value="";}
 function sync(){const isFixed=f.elements.calculation_type.value==="fixed";percentGroup.hidden=isFixed;fixedGroup.hidden=!isFixed;percent.disabled=isFixed;percent.required=!isFixed;for(const input of fixedInputs)input.disabled=!isFixed;if(fixedDisplay)fixedDisplay.required=isFixed;
 const raw=digits(isFixed?(fixedDisplay?.value||fixed?.value):percent.value);const amount=Number(raw),base=Number(prices[service.value]??1000000);const valid=raw!==""&&Number.isFinite(amount)&&amount>=0&&(isFixed?Number.isSafeInteger(amount):amount<=100);
 const share=valid?(isFixed?amount:Math.floor(base*amount/100)):0;
 d.querySelector("[data-rule-basis]").textContent=(service.value?"پیش‌نمایش با قیمت فعلی خدمت: ":"پیش‌نمایش نمونه: ")+fmt.format(base)+" تومان";
 d.querySelector("[data-rule-share]").textContent=valid?fmt.format(share)+" تومان":"—";
 d.querySelector("[data-rule-salon]").textContent=valid?fmt.format(base-share)+" تومان":"—";
 d.querySelector("[data-rule-bar]").style.width=(valid&&base>0?Math.max(0,Math.min(100,share/base*100)):0)+"%";
 d.querySelector("[data-rule-warning]").textContent=valid&&share>base?"سهم متخصص از مبلغ نمونه بیشتر است.":"مبلغ واقعی بر اساس قیمت ثبت‌شده خدمت محاسبه می‌شود.";
 }
 staff.addEventListener("change",()=>{services();sync();});f.addEventListener("input",sync);f.addEventListener("change",sync);f.addEventListener("click",e=>{const p=e.target.closest("[data-rule-preset]");if(p){percent.value=p.dataset.rulePreset;sync();}});
 services();sync();
}
function initPortfolioEditor(d){
 if(d.dataset.previewReady)return;d.dataset.previewReady="1";
 const primary=d.querySelector('input[name="image"]'),batch=d.querySelector('input[name="additional_images"]'),preview=d.querySelector('[data-pf-preview]'),container=d.querySelector('[data-pf-batch-previews]');
 if(!primary||!batch||!preview||!container)return;
 const original=preview.getAttribute("src");let urls=[];
 function cleanup(){urls.forEach(u=>URL.revokeObjectURL(u));urls=[];}
 function url(file){const u=URL.createObjectURL(file);urls.push(u);return u;}
 function assign(input,files){const dt=new DataTransfer();files.forEach(f=>dt.items.add(f));input.files=dt.files;}
 function button(label,shape,action,disabled=false){const b=document.createElement("button");b.type="button";b.title=label;b.setAttribute("aria-label",label);b.disabled=disabled;b.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+shape+'</svg>';b.addEventListener("click",action);return b;}
 function render(){cleanup();container.replaceChildren();const files=Array.from(batch.files||[]),main=primary.files[0];if(main){preview.src=url(main);preview.hidden=false;}else if(original){preview.src=original;preview.hidden=false;}else{preview.removeAttribute("src");preview.hidden=true;}
 clear.hidden=!main;
 if(files.length>12){container.textContent="حداکثر ۱۲ تصویر انتخاب کنید.";return;}
 files.forEach((file,i)=>{const figure=document.createElement("figure"),img=document.createElement("img"),caption=document.createElement("figcaption"),controls=document.createElement("div");img.src=url(file);img.alt=file.name;caption.textContent=file.name;controls.className="pf-preview-controls";
 function move(j){const next=files.slice();[next[i],next[j]]=[next[j],next[i]];assign(batch,next);render();}
 controls.append(button("انتقال به قبل",'<path d="m9 18 6-6-6-6"/>',()=>move(i-1),i===0),button("انتقال به بعد",'<path d="m15 18-6-6 6-6"/>',()=>move(i+1),i===files.length-1),button("انتخاب به‌عنوان تصویر اصلی",'<path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.9Z"/>',()=>{const next=files.slice();if(main)next[i]=main;else next.splice(i,1);assign(primary,[file]);assign(batch,next);render();}),button("حذف تصویر",'<path d="M18 6 6 18M6 6l12 12"/>',()=>{assign(batch,files.filter((_,j)=>j!==i));render();}));figure.append(img,caption,controls);container.append(figure);});}
 const clear=document.createElement("button");clear.type="button";clear.className="btn-secondary pf-primary-clear";clear.textContent="لغو انتخاب تصویر اصلی";clear.addEventListener("click",()=>{primary.value="";render();});primary.closest(".pf-upload-zone").after(clear);
 primary.addEventListener("change",render);batch.addEventListener("change",render);d.addEventListener("close",cleanup,{once:true});render();
}
function bindSavedPortfolioActions(d){
 if(!d.matches(".pf-editor"))return;
 let busy=false;
 d.addEventListener("submit",async e=>{
  const form=e.target;if(!form.id.startsWith("pf-saved-")||e.defaultPrevented)return;
  e.preventDefault();if(busy)return;busy=true;
  const button=e.submitter,data=new FormData(form);if(button?.name)data.append(button.name,button.value);
  const controls=[...d.querySelectorAll(".pf-preview-controls button")],states=controls.map(b=>b.disabled);controls.forEach(b=>b.disabled=true);
  try{
   const response=await fetch(form.action,{method:"POST",body:data,credentials:"same-origin"});
   if(!response.ok||!response.redirected)throw Error();
   const doc=new DOMParser().parseFromString(await response.text(),"text/html");
   const source=doc.querySelector("dialog.pf-editor");
   if(!source){location.assign(response.url);return;}
   const section=d.querySelector("[data-pf-saved-section]"),replacement=source.querySelector("[data-pf-saved-section]");
   if(section&&replacement)section.replaceWith(document.importNode(replacement,true));else if(section)section.remove();
   d.querySelectorAll('form[id^="pf-saved-"]').forEach(f=>f.remove());
   source.querySelectorAll('form[id^="pf-saved-"]').forEach(f=>d.append(document.importNode(f,true)));
   if(window.beautyosInitIcons)window.beautyosInitIcons();
  }catch(err){let msg=d.querySelector("[data-pf-action-error]");if(!msg){msg=document.createElement("p");msg.dataset.pfActionError="";msg.setAttribute("role","alert");d.querySelector(".pf-editor-body").prepend(msg);}msg.textContent="نتیجه عملیات مشخص نیست؛ پیش از تلاش مجدد وضعیت گالری را بررسی کنید.";}
  finally{busy=false;controls.forEach((b,i)=>b.disabled=states[i]);}
 });
}
function setup(d,remote){if(!d||d.open)return;d.addEventListener("click",e=>{const close=e.target.closest("[data-bo-close]");if(close&&remote){e.preventDefault();d.close();}});d.addEventListener("cancel",e=>{if(!remote){const a=d.querySelector("[data-bo-close]");if(a){e.preventDefault();location.assign(a.href);}}});if(remote)d.addEventListener("close",()=>d.remove(),{once:true});d.showModal();if(d.matches(".bo-commission-rule"))initCommissionRule(d);if(d.matches(".pf-editor")){initPortfolioEditor(d);bindSavedPortfolioActions(d);}if(window.beautyosInitIcons)window.beautyosInitIcons();}
function init(){document.querySelectorAll("dialog[data-bo-auto-dialog]").forEach(d=>setup(d,false));}
if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",init,{once:true});else init();
const routes=/\/(?:support\/new|commissions\/rules\/(?:new|\d+\/(?:edit|duplicate))|packages\/(?:new|sell|\d+(?:\/edit)?)|portfolio\/(?:new|\d+\/edit)|staff\/\d+\/time-off|finance\/(?:product-sales\/\d+\/return|payments\/\d+\/refund))\/$/;
// Package forms stay in the remote dialog on validation errors.
function bindPackageSubmit(d,url){
 if(!/^\/(?:packages\/(?:new|sell|\d+\/edit)|portfolio\/(?:new|\d+\/edit))\/$/.test(url.pathname))return;
 let submitting=false;
 d.addEventListener("submit",async e=>{
  const form=e.target;if(!(form instanceof HTMLFormElement)||e.defaultPrevented||form.id.startsWith("pf-saved-"))return;
  e.preventDefault();if(submitting)return;submitting=true;
  const button=e.submitter;const data=new FormData(form);
  if(button?.name)data.append(button.name,button.value);
  if(button)button.disabled=true;
  d.setAttribute("aria-busy","true");
  try{
   const response=await fetch(form.action,{method:"POST",body:data,credentials:"same-origin"});
   if(response.redirected){location.reload();return;}
   if(!response.ok&&response.status!==422&&response.status!==400)throw Error();
   const doc=new DOMParser().parseFromString(await response.text(),"text/html");
   const source=doc.querySelector("dialog[data-bo-remote-dialog]");if(!source)throw Error();
   if(!d.open)return;
   if(d.matches(".pf-editor")){
    d.querySelectorAll("[data-pf-server-errors]").forEach(n=>n.remove());
    const errors=document.createElement("div");errors.dataset.pfServerErrors="";errors.className="pf-full pf-form-errors";errors.setAttribute("role","alert");
    source.querySelectorAll(".errorlist").forEach(list=>{const field=list.closest(".pf-field");const label=field?.querySelector("label")?.textContent.trim();if(label){const heading=document.createElement("strong");heading.textContent=label;errors.append(heading);}errors.append(document.importNode(list,true));});
    if(!errors.children.length)errors.textContent="ثبت انجام نشد؛ اطلاعات فرم را بررسی کنید.";
    d.querySelector(".pf-editor-body").prepend(errors);errors.scrollIntoView({block:"nearest"});return;
   }
   const next=document.importNode(source,true);
   next.removeAttribute("data-bo-auto-dialog");
   next.querySelectorAll("script:not([type='application/json'])").forEach(s=>s.remove());
   next.querySelectorAll("form:not([action])").forEach(f=>f.action=url.href);
   d.close();document.body.append(next);bindPackageSubmit(next,url);setup(next,true);
  }catch(err){
   if(d.open){let error=d.querySelector("[data-package-submit-error]");if(!error){error=document.createElement("p");error.dataset.packageSubmitError="";error.setAttribute("role","alert");d.querySelector(".bo-action-body,.pf-editor-body")?.prepend(error);}error.textContent="نتیجه ثبت مشخص نیست. پیش از تلاش مجدد، وضعیت را بررسی کنید.";}
  }finally{submitting=false;d.removeAttribute("aria-busy");if(button)button.disabled=false;}
 });
}
let busy=false;document.addEventListener("click",async e=>{const a=e.target.closest("a[href]");if(!a||e.defaultPrevented||e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey||a.target||a.hasAttribute("download")||a.closest("dialog"))return;const url=new URL(a.href,location.href);if(url.origin!==location.origin||!routes.test(url.pathname))return;e.preventDefault();if(busy)return;busy=true;try{const response=await fetch(url.href,{credentials:"same-origin"});if(!response.ok||response.redirected)throw Error();const doc=new DOMParser().parseFromString(await response.text(),"text/html");const source=doc.querySelector("dialog[data-bo-remote-dialog]");if(!source)throw Error();const d=document.importNode(source,true);d.removeAttribute("data-bo-auto-dialog");d.querySelectorAll("script:not([type=\"application/json\"])").forEach(s=>s.remove());d.querySelectorAll("form:not([action])").forEach(f=>f.action=url.href);document.body.append(d);bindPackageSubmit(d,url);setup(d,true);}catch(err){location.assign(url.href);}finally{busy=false;}});
})();