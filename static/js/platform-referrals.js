(()=>{document.querySelectorAll("[data-ref-copy]").forEach(b=>b.addEventListener("click",async()=>{const status=document.getElementById("rf-status");try{await navigator.clipboard.writeText(b.dataset.refCopy);status.textContent="لینک معرفی کپی شد."}catch{status.textContent=b.dataset.refCopy}}));document.querySelectorAll("[data-ref-toggle]").forEach(f=>f.addEventListener("submit",e=>{if(!confirm("وضعیت کد معرفی تغییر کند؟"))e.preventDefault()}));const form=document.getElementById("rf-create-form"),search=document.getElementById("rf-salon-search"),select=document.getElementById("id_salon"),status=document.getElementById("rf-search-status"),trigger=document.getElementById("rf-picker-trigger"),panel=document.getElementById("rf-picker-panel"),optionsHost=document.getElementById("rf-picker-options"),picker=document.getElementById("rf-picker");
if(form&&search&&select&&status&&trigger&&panel&&optionsHost&&picker){
 const options=Array.from(select.options).filter(o=>o.value&&!o.disabled);
 const normalize=s=>s.trim().toLowerCase().replace(/ي/g,"ی").replace(/ك/g,"ک");
 const label=document.getElementById("rf-picker-value");
 const sync=()=>{label.textContent=select.value?select.selectedOptions[0].text:"جستجو و انتخاب سالن";};
 const close=(focus=false)=>{panel.hidden=true;trigger.setAttribute("aria-expanded","false");if(focus)trigger.focus();};
 const filter=()=>{const q=normalize(search.value),matches=options.filter(o=>normalize(o.text).includes(q));optionsHost.replaceChildren();for(const o of matches){const b=document.createElement("button");b.type="button";b.textContent=o.text;b.setAttribute("aria-pressed",String(o.value===select.value));b.addEventListener("click",()=>{select.value=o.value;select.dispatchEvent(new Event("change",{bubbles:true}));sync();close(true)});optionsHost.append(b);}status.textContent=matches.length?"":"سالنی مطابق شرایط یافت نشد.";};
 trigger.addEventListener("click",()=>{if(!panel.hidden){close();return;}panel.hidden=false;trigger.setAttribute("aria-expanded","true");search.value="";filter();search.focus();});
 search.addEventListener("input",filter);picker.addEventListener("keydown",e=>{if(e.key==="Escape"&&!panel.hidden){e.preventDefault();e.stopPropagation();close(true);}});
 document.addEventListener("pointerdown",e=>{if(!picker.contains(e.target))close();});
 select.hidden=true;trigger.hidden=false;sync();
 const salonLabel=form.querySelector('label[for="id_salon"]');if(salonLabel){salonLabel.htmlFor=trigger.id;}
}
const reward=document.getElementById("id_reward_toman");
if(form&&reward){const raw=document.createElement("input");raw.type="hidden";raw.name=reward.name;raw.value=reward.value;reward.removeAttribute("name");reward.type="text";reward.inputMode="numeric";reward.autocomplete="off";reward.placeholder="۰";reward.insertAdjacentElement("afterend",raw);
 const normalize=s=>s.replace(/[۰-۹]/g,c=>"۰۱۲۳۴۵۶۷۸۹".indexOf(c)).replace(/[٠-٩]/g,c=>"٠١٢٣٤٥٦٧٨٩".indexOf(c)).replace(/[,٬\s]/g,"");
 const update=()=>{const v=normalize(reward.value);raw.value=v;if(/^\d+$/.test(v)&&v.length<=13)reward.value=v.replace(/\B(?=(\d{3})+(?!\d))/g,"٬");};
 reward.addEventListener("input",update);form.addEventListener("submit",update);update();
}
const body=document.getElementById("rf-modal-body");if(body)requestAnimationFrame(()=>{body.scrollTop=0;const error=body.querySelector(".errorlist:not(:empty)");if(error)error.scrollIntoView({block:"nearest"});});})();