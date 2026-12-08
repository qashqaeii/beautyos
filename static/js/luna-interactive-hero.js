/* Document-wide props: viewport portal, document coordinates, bounded gravity. */
(() => {
  "use strict";
  const stage = document.querySelector("[data-beauty-stage]");
  if (!stage) return;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const portal = document.createElement("div");
  portal.className = "luna-beauty-portal";
  portal.setAttribute("role", "group");
  portal.setAttribute("aria-label", "ابزارهای متحرک زیبایی");
  document.body.append(portal);
  const items = [...stage.querySelectorAll("button[data-item]")].map(el => {
    const anchor = document.createElement("span");
    anchor.className = "luna-beauty-stage__tool luna-beauty-stage__anchor";
    anchor.dataset.item = el.dataset.item;
    anchor.setAttribute("aria-hidden", "true");
    const angle = parseFloat(getComputedStyle(el).getPropertyValue("--angle")) || 0;
    el.before(anchor);
    portal.append(el);
    return {el,anchor,angle,x:0,y:0,vx:0,vy:0,r:0,vr:0,active:false,id:null,home:true};
  });
  let frame=0,last=0;
  const clamp=(v,a,b)=>Math.min(Math.max(v,a),Math.max(a,b));
  const viewport=()=>({w:document.documentElement.clientWidth,h:window.innerHeight,sx:window.scrollX,sy:window.scrollY});
  const pageBottom=()=>Math.max(document.documentElement.scrollHeight,document.body.scrollHeight);
  function measure(o){
    const rect=o.anchor.getBoundingClientRect();
    o.hw=rect.width/2;o.hh=rect.height/2;
    o.el.style.width=rect.width+"px";
    o.el.style.height=rect.height+"px";
    o.homeX=rect.left+o.hw+window.scrollX;
    o.homeY=rect.top+o.hh+window.scrollY;
    if(o.home){o.x=o.homeX;o.y=o.homeY;}
  }
  function paint(o){
    const v=viewport(),x=o.x-v.sx,y=o.y-v.sy;
    const visible=x+o.hw>0&&x-o.hw<v.w&&y+o.hh>0&&y-o.hh<v.h;
    o.el.hidden=!visible&&o.id===null;
    o.el.style.transform="translate3d("+(x-o.hw)+"px,"+(y-o.hh)+"px,0) rotate("+(o.angle+o.r)+"deg)";
  }
  // One-way platforms: actual text line rectangles, visible controls and cards.
  // Read layout on release, not on every animation frame.
  const surfaceSelector = [
    "h1","h2","h3","h4","h5","h6","p","li","span","small","strong","label",
    "a","button","input","select","textarea","summary","img","svg","article",
    '[class*="card"]','[class*="__preview"]',".pub-home-value__item",
    ".luna-hero-feature",".public-faq-item",".luna-hero__badge","[data-beauty-obstacle]"
  ].join(",");
  function collectSurfaces(){
    const root=document.querySelector(".public-site.luna-landing")||document.querySelector(".pub-home");
    const sx=window.scrollX,sy=window.scrollY, result=[];
    if(!root)return result;
    const add=(rect,el)=>{
      if(rect.width<4||rect.height<3)return;
      result.push({left:rect.left+sx,right:rect.right+sx,top:rect.top+sy,el});
    };
    for(const el of root.querySelectorAll(surfaceSelector)){
      if(el.closest("[data-beauty-stage]"))continue;
      const style=getComputedStyle(el);
      if(style.visibility!=="visible"||style.display==="none"||Number(style.opacity)===0||!el.getClientRects().length)continue;
      const closed=el.closest("details:not([open])");
      if(closed && !el.closest("summary") && el!==closed)continue;
      const box=el.matches('a,button,input,select,textarea,summary,img,svg,article,[class*="card"],[class*="__preview"],.pub-home-value__item,.luna-hero-feature,.public-faq-item,.luna-hero__badge,[data-beauty-obstacle]');
      if(box)for(const rect of el.getClientRects())add(rect,el);
      // Range rects measure rendered lines rather than the full paragraph width.
      for(const node of el.childNodes){
        if(node.nodeType!==Node.TEXT_NODE||!node.textContent.trim())continue;
        const range=document.createRange();range.selectNodeContents(node);
        for(const rect of range.getClientRects())add(rect,el);
      }
    }
    return result.sort((a,b)=>a.top-b.top);
  }
  function floor(o){return Math.max(o.hh,pageBottom()-o.hh-8);}
  function prepareFall(o){
    o.surfaces=collectSurfaces();
    o.floor=floor(o);
    o.support=null;
  }
  function collide(o,previousX,previousY){
    if(o.vy<0)return;
    const prev=previousY+o.hh*.78,next=o.y+o.hh*.78;
    const half=o.hw*.72;
    let hit=null;
    for(const surface of o.surfaces||[]){
      if(surface.top>next+1)break;
      if(surface.top<prev-1||!surface.el.isConnected)continue;
      const fraction=clamp((surface.top-prev)/Math.max(next-prev,.001),0,1);
      const x=previousX+(o.x-previousX)*fraction;
      if(x+half<=surface.left||x-half>=surface.right)continue;
      hit=surface;break;
    }
    if(hit){
      o.y=hit.top-o.hh*.78;
      o.vy=Math.abs(o.vy)<75?0:-Math.abs(o.vy)*.23;
      o.vx*=.58;o.vr*=.55;o.support=hit;
    }else{o.support=null;}
  }
  function position(o){
    const v=viewport();
    o.x=clamp(o.cx+v.sx-o.grabX,v.sx+o.hw,v.sx+v.w-o.hw);
    o.y=clamp(o.cy+v.sy-o.grabY,o.hh,pageBottom()-o.hh);
    paint(o);
  }
  function reset(){
    for(const o of items){
      const id=o.id;o.id=null;
      if(id!==null&&o.el.hasPointerCapture(id))o.el.releasePointerCapture(id);
      o.active=false;o.home=true;o.support=null;o.surfaces=[];o.el.classList.remove("is-grabbed");
      o.vx=o.vy=o.r=o.vr=0;measure(o);paint(o);
    }
    cancelAnimationFrame(frame);frame=0;last=0;
  }
  function wake(){if(!frame){last=0;frame=requestAnimationFrame(tick);}}
  function tick(now){
    frame=0;const dt=last?Math.min((now-last)/1000,.032):1/60;last=now;
    let moving=false;
    const held=items.find(o=>o.id!==null);
    if(held){
      const v=viewport(),edge=Math.min(72,v.h*.15);
      const speed=held.cy<edge?-650*(1-clamp(held.cy/edge,0,1)):held.cy>v.h-edge?650*clamp((held.cy-v.h+edge)/edge,0,1):0;
      if(speed&&!reduced.matches)window.scrollBy({top:speed*dt,behavior:"instant"});
    }
    for(const o of items){
      if(o.id!==null){position(o);moving=true;continue;}
      if(!o.active)continue;
      const v=viewport(),minX=v.sx+o.hw,maxX=Math.max(minX,v.sx+v.w-o.hw);
      const previousX=o.x,previousY=o.y;
      o.vy+=1050*dt;o.x+=o.vx*dt;o.y+=o.vy*dt;o.r=clamp(o.r+o.vr*dt,-55,55);
      if(o.x<minX||o.x>maxX){o.x=clamp(o.x,minX,maxX);o.vx*=-.35;}
      if(o.y<o.hh){o.y=o.hh;o.vy=Math.abs(o.vy)*.3;}
      collide(o,previousX,previousY);
      if(o.support&&Math.abs(o.vy)<20&&Math.abs(o.vx)<12&&Math.abs(o.vr)<12){o.active=false;o.vx=o.vy=o.vr=0;}
      if(o.y>=o.floor){o.y=o.floor;o.vy*=-.32;o.vx*=.76;o.vr*=.65;
        if(Math.abs(o.vy)<35&&Math.abs(o.vx)<15&&Math.abs(o.vr)<12){o.active=false;o.vx=o.vy=o.vr=0;}}
      o.vx*=Math.exp(-1.4*dt);o.vr*=Math.exp(-1.7*dt);paint(o);moving ||= o.active;
    }
    if(!held&&!reduced.matches){
      const v=viewport();
      const falling=items.find(o=>o.active&&o.id===null&&o.y-v.sy>v.h-65&&o.vy>0);
      if(falling)window.scrollBy({top:Math.min(900,Math.max(80,falling.vy))*dt,behavior:"instant"});
    }
    if(moving)frame=requestAnimationFrame(tick);else last=0;
  }
  function release(o,e,cancel=false){
    if(o.id!==e.pointerId)return;
    o.id=null;o.el.classList.remove("is-grabbed");
    if(o.el.hasPointerCapture(e.pointerId))o.el.releasePointerCapture(e.pointerId);
    if(cancel||reduced.matches){o.active=false;return;}
    if(performance.now()-o.time>100)o.vx=o.vy=0;
    prepareFall(o);o.vr=clamp(o.vx*.15,-180,180);
    o.active=true;wake();
  }
  for(const o of items){
    o.el.addEventListener("pointerdown",e=>{
      if(o.id!==null||e.button!==0)return;
      measure(o);o.home=false;o.id=e.pointerId;o.active=false;o.vx=o.vy=0;
      o.cx=o.px=e.clientX;o.cy=o.py=e.clientY;
      o.grabX=e.clientX+window.scrollX-o.x;o.grabY=e.clientY+window.scrollY-o.y;
      o.time=performance.now();o.el.setPointerCapture(e.pointerId);
      o.el.classList.add("is-grabbed");e.preventDefault();wake();
    });
    o.el.addEventListener("pointermove",e=>{
      if(o.id!==e.pointerId)return;
      const t=performance.now(),dt=Math.max((t-o.time)/1000,.008);
      o.vx=clamp((e.clientX-o.px)/dt,-850,850);o.vy=clamp((e.clientY-o.py)/dt,-850,850);
      o.cx=o.px=e.clientX;o.cy=o.py=e.clientY;o.time=t;position(o);
    });
    o.el.addEventListener("pointerup",e=>release(o,e));
    o.el.addEventListener("pointercancel",e=>release(o,e,true));
    o.el.addEventListener("lostpointercapture",e=>release(o,e,true));
    o.el.addEventListener("keydown",e=>{
      const d={ArrowLeft:[-18,0],ArrowRight:[18,0],ArrowUp:[0,-18],ArrowDown:[0,18]}[e.key];
      if(d){e.preventDefault();measure(o);o.home=false;o.active=false;
        const v=viewport();o.x=clamp(o.x+d[0],v.sx+o.hw,v.sx+v.w-o.hw);
        o.y=clamp(o.y+d[1],o.hh,pageBottom()-o.hh);paint(o);
      }else if(e.key==="Enter"||e.key===" "){e.preventDefault();if(!reduced.matches){o.home=false;prepareFall(o);o.active=true;o.vx=o.vy=o.vr=0;wake();}}
    });
  }
  stage.querySelector("[data-beauty-reset]").addEventListener("click",reset);
  document.addEventListener("keydown",e=>{if(e.key==="Escape"&&portal.contains(document.activeElement)){reset();stage.querySelector("[data-beauty-reset]").focus({preventScroll:true});}});
  window.addEventListener("scroll",()=>{for(const o of items){if(o.id!==null)position(o);else paint(o);}},{passive:true});
  if("ResizeObserver" in window)new ResizeObserver(()=>{for(const o of items){measure(o);paint(o);}}).observe(stage);
  window.addEventListener("resize",reset,{passive:true});
  reduced.addEventListener?.("change",reset);
  reset();
})();
