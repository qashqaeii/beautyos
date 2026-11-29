(function(){
"use strict";
function init(){
const form=document.getElementById("cash-close-submit-form"), panel=document.getElementById("cash-live");
if(!form||!panel)return;
const fmt=new Intl.NumberFormat("fa-IR",{maximumFractionDigits:0});
const cash=BigInt(panel.dataset.cash);
function read(name,optional){
 const hidden=form.elements.namedItem(name), display=hidden?.closest("[data-toman-amount]")?.querySelector("input[type=text]");
 let raw=String(display?.value??hidden?.value??"").trim().replace(/[۰-۹٠-٩]/g,c=>String(c.charCodeAt(0)-(c.charCodeAt(0)>=1776?1776:1632))).replace(/[٬,\s]/g,"");
 if(!raw)return optional?0n:null;
 return /^\d+$/.test(raw)?BigInt(raw):null;
}
function put(key,value){panel.querySelector('[data-cash-value="'+key+'"]').textContent=value===null?"—":fmt.format(value);}
function update(){
 const opening=read("opening",false), other=read("other_in",true), out=read("cash_out",true), counted=read("counted",false);
 const expected=opening===null||other===null||out===null?null:opening+cash+other-out;
 const difference=counted===null||expected===null?null:counted-expected;
 put("opening",opening);put("other_in",other);put("cash_out",out);put("expected",expected);put("difference",difference);
 const box=panel.querySelector(".cash-live-difference");
 box.dataset.state=difference===null?"pending":difference===0n?"balanced":difference<0n?"short":"over";
 panel.querySelector("[data-cash-status]").textContent=difference===null?"مبالغ لازم را وارد کنید":difference===0n?"بدون مغایرت":difference<0n?"کسری صندوق":"اضافه موجودی";
}
form.addEventListener("input",()=>requestAnimationFrame(update));form.addEventListener("change",()=>requestAnimationFrame(update));update();requestAnimationFrame(update);window.addEventListener("load",update,{once:true});
}
if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",init,{once:true});else init();
})();