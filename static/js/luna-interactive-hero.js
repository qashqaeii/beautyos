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
  const nav = document.querySelector(".public-nav");
  // Keep the portal in viewport coordinates, but clip its paint and hit area
  // below the live navigation boundary. Never move the physics coordinates.
  function syncNavBoundary(){
    const rect = nav?.getBoundingClientRect();
    const bottom = rect && rect.top < window.innerHeight && rect.bottom > 0
      ? Math.min(window.innerHeight, Math.max(0, rect.bottom)) : 0;
    portal.style.setProperty("--beauty-nav-bottom", Math.ceil(bottom)+"px");
  }
  syncNavBoundary();
  if(nav && "ResizeObserver" in window) new ResizeObserver(syncNavBoundary).observe(nav);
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
  // CSS pixels are not physical metres. This scale gives a convincing 9.81 m/s²
  // equivalent at 150 px/m, with semi-implicit integration in short substeps.
  const GRAVITY=9.81*150, STEP=1/120;
  const profiles={
    lipstick:{w:.23,h:.76,bounce:.27,friction:.40,round:false},
    mascara:{w:.46,h:.75,bounce:.23,friction:.43,round:false},
    brushes:{w:.57,h:.77,bounce:.17,friction:.48,round:false},
    blush:{w:.78,h:.66,bounce:.32,friction:.32,round:true}
  };
  function shape(o){
    const p=profiles[o.el.dataset.item]||profiles.blush;
    const a=(o.angle+o.r)*Math.PI/180;
    const w=o.hw*p.w,h=o.hh*p.h;
    return {x:Math.abs(Math.cos(a))*w+Math.abs(Math.sin(a))*h,
      y:Math.abs(Math.sin(a))*w+Math.abs(Math.cos(a))*h,p};
  }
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
    "h1","h2","h3","h4","h5","h6","p","li","span","strong",
    "a","button","input","select","textarea","summary","img","article",
    '[class*="card"]','[class*="__preview"]',".pub-home-value__item",
    ".luna-hero-feature",".public-faq-item",".luna-hero__badge","[data-beauty-obstacle]"
  ].join(",");
  function collectSurfaces(){
    const root=document.querySelector(".public-site.luna-landing")||document.querySelector(".pub-home");
    const sx=window.scrollX,sy=window.scrollY, result=[];
    if(!root)return result;
    const add=(rect,el)=>{
      if(rect.width<28||rect.height<18)return;
      result.push({left:rect.left+sx,right:rect.right+sx,top:rect.top+sy,el});
    };
    for(const el of root.querySelectorAll(surfaceSelector)){
      if(el.closest("[data-beauty-stage]"))continue;
      const style=getComputedStyle(el);
      if(style.visibility!=="visible"||style.display==="none"||Number(style.opacity)===0||!el.getClientRects().length)continue;
      const closed=el.closest("details:not([open])");
      if(closed && !el.closest("summary") && el!==closed)continue;
      const box=el.matches('button,input,select,textarea,summary,img,article,[class*="card"],[class*="__preview"],.pub-home-value__item,.luna-hero-feature,.public-faq-item,[data-beauty-obstacle]') ||
        (el.matches("a") && (style.display==="inline-flex"||style.display==="flex"||style.display==="inline-block") && el.getBoundingClientRect().height>=36);
      if(box)for(const rect of el.getClientRects())add(rect,el);
      if(parseFloat(style.fontSize)<22)continue;
      // Range rects measure rendered lines rather than the full paragraph width.
      for(const node of el.childNodes){
        if(node.nodeType!==Node.TEXT_NODE||!node.textContent.trim())continue;
        const range=document.createRange();range.selectNodeContents(node);
        for(const rect of range.getClientRects())add(rect,el);
      }
    }
    return result.sort((a,b)=>a.top-b.top);
  }
  function prepareFall(o){
    o.surfaces=collectSurfaces();
    o.support=null;
    o.grounded=false;
  }
  function restAngle(o){
    const a=o.angle+o.r;
    // Long objects tip onto their side; compact objects settle nearly flat.
    return (profiles[o.el.dataset.item]?.round?Math.round(a/180)*180:
      Math.round((a-90)/180)*180+90)-o.angle;
  }
  function advance(o,dt){
    const before=shape(o),oldX=o.x,oldY=o.y;
    o.vy=Math.min(2800,o.vy+GRAVITY*dt);
    o.vx*=Math.exp(-.12*dt);
    o.vr*=Math.exp(-.4*dt);
    o.x+=o.vx*dt;o.y+=o.vy*dt;o.r+=o.vr*dt;
    let bounds=shape(o);
    const v=viewport(),lo=v.sx+bounds.x,hi=Math.max(lo,v.sx+v.w-bounds.x);
    if(o.x<lo||o.x>hi){o.x=clamp(o.x,lo,hi);o.vx*=-.24;o.vr*=.7;}
    if(o.y<bounds.y){o.y=bounds.y;o.vy=Math.abs(o.vy)*.16;}
    const prev=oldY+before.y,next=o.y+bounds.y;
    let hit=null;
    const ground={left:0,right:Infinity,top:pageBottom()-8};
    if(o.vy>=0){
      for(const surface of o.surfaces||[]){
        if(surface.top>next+2)break;
        if(surface.top<prev-2||!surface.el.isConnected)continue;
        const f=clamp((surface.top-prev)/Math.max(next-prev,.001),0,1);
        const x=oldX+(o.x-oldX)*f;
        if(x+bounds.x*.65<=surface.left||x-bounds.x*.65>=surface.right)continue;
        hit=surface;break;
      }
      if(next>=ground.top&&(!hit||hit.top>ground.top))hit=ground;
    }
    // Maintain contact while the object's rotation changes its support radius.
    if(o.grounded&&o.support&&!hit&&o.x>o.support.left&&o.x<o.support.right&&o.vy>=0)hit=o.support;
    if(hit){
      const speed=o.vy;
      o.y=hit.top-bounds.y;
      if(speed>110&&!o.grounded){
        o.vy=-speed*bounds.p.bounce;
        o.vx*=1-bounds.p.friction;
        o.vr=clamp(o.vr*.55+o.vx*.12,-260,260);
        o.grounded=false;o.support=null;
      }else{
        if(!o.grounded||o.support!==hit)o.targetAngle=restAngle(o);
        o.grounded=true;o.support=hit;o.vy=0;
        o.vx*=Math.exp(-8*dt);
        const target=o.targetAngle;
        const delta=target-o.r;
        o.vr+=(delta*65-o.vr*15)*dt;
        // Re-seat after the tipping animation, never penetrate the platform.
        o.y=hit.top-shape(o).y;
        if(Math.abs(o.vx)<3&&Math.abs(o.vr)<3&&Math.abs(delta)<1.2){
          o.r=target;o.y=hit.top-shape(o).y;
          o.vx=o.vy=o.vr=0;o.active=false;
        }
      }
    }else{o.grounded=false;o.support=null;}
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
      o.active=false;o.home=true;o.support=null;o.grounded=false;o.surfaces=[];o.el.classList.remove("is-grabbed");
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
      const steps=Math.max(1,Math.ceil(dt/STEP));
      for(let i=0;i<steps&&o.active;i++)advance(o,dt/steps);
      paint(o);moving ||= o.active;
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
    prepareFall(o);o.vr=clamp(o.vx*.22,-260,260);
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
  window.addEventListener("scroll",()=>{syncNavBoundary();for(const o of items){if(o.id!==null)position(o);else paint(o);}},{passive:true});
  if("ResizeObserver" in window)new ResizeObserver(()=>{for(const o of items){measure(o);paint(o);}}).observe(stage);
  window.addEventListener("resize",()=>{syncNavBoundary();reset();},{passive:true});
  reduced.addEventListener?.("change",reset);
  reset();
})();
