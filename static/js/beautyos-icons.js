(function () {
  "use strict";
  var aliases = {
    "receipt":"expenses","receipt-text":"expenses","wallet":"payments","wallet-cards":"payments",
    "credit-card":"payments","user-round":"staff","users":"customers","users-round":"customers",
    "scissors":"services","flower-2":"services","store":"salon","building-2":"salon",
    "boxes":"inventory","package":"inventory","gem":"loyalty","crown":"loyalty",
    "user-plus":"members","percent":"commission","sparkles":"specialist",
    "concierge-bell":"reception","briefcase":"management","briefcase-business":"management",
    "settings":"management","layout-dashboard":"overview","images":"portfolio","image":"portfolio",
    "life-buoy":"support","headset":"support","calendar-days":"calendar","calendar":"calendar",
    "calendar-check":"calendar","calendar-clock":"calendar","user-round-check":"staff",
    "banknote":"cash-art","landmark":"bank-art","file-check":"document-art","arrow-left-right":"transfer-art",
    "shield-check":"shield","calendar-check-2":"bookable"
  };
  Object.assign(aliases, {"heart":"heart","inbox":"leads","clipboard-list":"task-art","clipboard-check":"task-art","gift":"inventory"});
  var artwork = {
  "overview": "<rect x=\"2\" y=\"2\" width=\"9\" height=\"9\" rx=\"2\" fill=\"#693C46\"/><rect x=\"13\" y=\"2\" width=\"9\" height=\"9\" rx=\"2\" fill=\"#A56870\"/><rect x=\"2\" y=\"13\" width=\"9\" height=\"9\" rx=\"2\" fill=\"#A56870\"/><rect x=\"13\" y=\"13\" width=\"9\" height=\"9\" rx=\"2\" fill=\"#B98265\"/>",
  "management": "<rect x=\"2\" y=\"7\" width=\"20\" height=\"14\" rx=\"3\" fill=\"#693C46\"/><path d=\"M8 7V4h8v3\" fill=\"none\" stroke=\"#693C46\" stroke-width=\"2.5\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/><rect x=\"2\" y=\"8\" width=\"20\" height=\"6\" rx=\"2\" fill=\"#A56870\"/><rect x=\"10\" y=\"12\" width=\"4\" height=\"4\" rx=\"1\" fill=\"#B98265\"/>",
  "reception": "<path d=\"M4 17v-3a8 8 0 0 1 16 0v3Z\" fill=\"#B98265\"/><circle cx=\"12\" cy=\"5\" r=\"2\" fill=\"#693C46\"/><rect x=\"2\" y=\"18\" width=\"20\" height=\"3\" rx=\"1.5\" fill=\"#693C46\"/><path d=\"M7 13q0-3 3-4\" fill=\"none\" stroke=\"#FFF8F2\" stroke-width=\"1.5\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/>",
  "calendar": "<rect x=\"3\" y=\"5\" width=\"18\" height=\"17\" rx=\"3\" fill=\"#693C46\"/><rect x=\"5\" y=\"10\" width=\"14\" height=\"10\" rx=\"1\" fill=\"#FFF8F2\"/><path d=\"M8 3v5m8-5v5\" fill=\"none\" stroke=\"#B98265\" stroke-width=\"2.5\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/><rect x=\"7\" y=\"12\" width=\"2\" height=\"2\" rx=\"0.4\" fill=\"#A56870\"/><rect x=\"7\" y=\"16\" width=\"2\" height=\"2\" rx=\"0.4\" fill=\"#A56870\"/><rect x=\"11\" y=\"12\" width=\"2\" height=\"2\" rx=\"0.4\" fill=\"#A56870\"/><rect x=\"11\" y=\"16\" width=\"2\" height=\"2\" rx=\"0.4\" fill=\"#A56870\"/><rect x=\"15\" y=\"12\" width=\"2\" height=\"2\" rx=\"0.4\" fill=\"#A56870\"/><rect x=\"15\" y=\"16\" width=\"2\" height=\"2\" rx=\"0.4\" fill=\"#A56870\"/>",
  "staff": "<g transform=\"translate(10 6)\"><circle cx=\"0\" cy=\"0\" r=\"3.2\" fill=\"#693C46\"/><path d=\"M-5 10v-2a5 5 0 0 1 10 0v2Z\" fill=\"#693C46\"/></g><rect x=\"14\" y=\"11\" width=\"8\" height=\"10\" rx=\"2\" fill=\"#A56870\"/><path d=\"M16 15h4m-4 3h3\" fill=\"none\" stroke=\"#FFF8F2\" stroke-width=\"1.4\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/>",
  "customers": "<g transform=\"translate(5 7)\"><circle cx=\"0\" cy=\"0\" r=\"3.2\" fill=\"#A56870\"/><path d=\"M-5 10v-2a5 5 0 0 1 10 0v2Z\" fill=\"#A56870\"/></g><g transform=\"translate(19 7)\"><circle cx=\"0\" cy=\"0\" r=\"3.2\" fill=\"#B98265\"/><path d=\"M-5 10v-2a5 5 0 0 1 10 0v2Z\" fill=\"#B98265\"/></g><g transform=\"translate(12 5)\"><circle cx=\"0\" cy=\"0\" r=\"3.2\" fill=\"#693C46\"/><path d=\"M-5 10v-2a5 5 0 0 1 10 0v2Z\" fill=\"#693C46\"/></g>",
  "members": "<g transform=\"translate(9 6)\"><circle cx=\"0\" cy=\"0\" r=\"3.2\" fill=\"#693C46\"/><path d=\"M-5 10v-2a5 5 0 0 1 10 0v2Z\" fill=\"#693C46\"/></g><circle cx=\"18\" cy=\"16\" r=\"5\" fill=\"#A56870\"/><path d=\"M18 13v6m-3-3h6\" fill=\"none\" stroke=\"#FFF8F2\" stroke-width=\"1.8\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/>",
  "services": "<path d=\"m8 10 12-8M8 14l12 8M9 12l6-6\" fill=\"none\" stroke=\"#693C46\" stroke-width=\"2.6\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/><circle cx=\"6\" cy=\"7\" r=\"4\" fill=\"#693C46\"/><circle cx=\"6\" cy=\"17\" r=\"4\" fill=\"#A56870\"/><circle cx=\"6\" cy=\"7\" r=\"1.7\" fill=\"#FFF8F2\"/><circle cx=\"6\" cy=\"17\" r=\"1.7\" fill=\"#FFF8F2\"/>",
  "salon": "<rect x=\"4\" y=\"10\" width=\"16\" height=\"12\" rx=\"1\" fill=\"#693C46\"/><rect x=\"7\" y=\"14\" width=\"5\" height=\"8\" rx=\"1\" fill=\"#F4DDD4\"/><rect x=\"14\" y=\"14\" width=\"3\" height=\"4\" rx=\"1\" fill=\"#B98265\"/><path d=\"M2 10 5 3h14l3 7Z\" fill=\"#A56870\"/><path d=\"M7 4l-1 5m6-5v5m5-5 1 5\" fill=\"none\" stroke=\"#FFF8F2\" stroke-width=\"1.4\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/>",
  "inventory": "<path d=\"m12 2 10 5-10 5L2 7Z\" fill=\"#B98265\"/><path d=\"M2 8l9 5v9l-9-5Z\" fill=\"#693C46\"/><path d=\"m13 13 9-5v9l-9 5Z\" fill=\"#A56870\"/><path d=\"m7 5 10 5\" fill=\"none\" stroke=\"#FFF8F2\" stroke-width=\"1.5\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/>",
  "loyalty": "<path d=\"m2 7 5 5 5-8 5 8 5-5-3 13H5Z\" fill=\"#B98265\"/><rect x=\"5\" y=\"17\" width=\"14\" height=\"4\" rx=\"1\" fill=\"#693C46\"/><circle cx=\"12\" cy=\"14\" r=\"1.5\" fill=\"#FFF8F2\"/>",
  "commission": "<circle cx=\"6\" cy=\"6\" r=\"3.4\" fill=\"#693C46\"/><circle cx=\"18\" cy=\"18\" r=\"3.4\" fill=\"#A56870\"/><circle cx=\"6\" cy=\"6\" r=\"1.4\" fill=\"#FFF8F2\"/><circle cx=\"18\" cy=\"18\" r=\"1.4\" fill=\"#FFF8F2\"/><path d=\"M5 20 19 4\" fill=\"none\" stroke=\"#693C46\" stroke-width=\"3\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/>",
  "payments": "<rect x=\"2\" y=\"5\" width=\"20\" height=\"16\" rx=\"3\" fill=\"#693C46\"/><rect x=\"2\" y=\"7\" width=\"20\" height=\"4\" rx=\"1\" fill=\"#A56870\"/><rect x=\"5\" y=\"15\" width=\"6\" height=\"2\" rx=\"1\" fill=\"#FFF8F2\"/><rect x=\"16\" y=\"14\" width=\"4\" height=\"4\" rx=\"1\" fill=\"#B98265\"/>",
  "expenses": "<rect x=\"5\" y=\"2\" width=\"14\" height=\"20\" rx=\"2\" fill=\"#693C46\"/><rect x=\"7\" y=\"5\" width=\"10\" height=\"14\" rx=\"1\" fill=\"#FFF8F2\"/><path d=\"M9 8h6m-6 4h6m-6 4h4\" fill=\"none\" stroke=\"#A56870\" stroke-width=\"1.6\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/>",
  "portfolio": "<rect x=\"2\" y=\"4\" width=\"20\" height=\"16\" rx=\"2\" fill=\"#693C46\"/><rect x=\"4\" y=\"6\" width=\"16\" height=\"12\" rx=\"1\" fill=\"#F4DDD4\"/><circle cx=\"15\" cy=\"9\" r=\"2\" fill=\"#B98265\"/><path d=\"m4 18 6-7 4 4 3-2 3 5Z\" fill=\"#A56870\"/>",
  "specialist": "<path d=\"M12 2c-6 0-9 4-9 10v9h18v-9c0-6-3-10-9-10Z\" fill=\"#693C46\"/><path d=\"M7 10q5-1 8-5 0 4 3 5v4q0 5-6 6-5-1-5-6Z\" fill=\"#F4DDD4\"/><path d=\"M9 13h1m4 0h1m-4 4h2\" fill=\"none\" stroke=\"#A56870\" stroke-width=\"1.2\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/>",
  "support": "<path d=\"M3 13v-2a9 9 0 0 1 18 0v5q0 5-7 5\" fill=\"none\" stroke=\"#693C46\" stroke-width=\"2.5\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/><rect x=\"2\" y=\"11\" width=\"5\" height=\"8\" rx=\"2\" fill=\"#A56870\"/><rect x=\"17\" y=\"11\" width=\"5\" height=\"8\" rx=\"2\" fill=\"#A56870\"/><rect x=\"11\" y=\"19\" width=\"5\" height=\"3\" rx=\"1\" fill=\"#B98265\"/>",
  "task-art": "<rect x=\"4\" y=\"4\" width=\"16\" height=\"18\" rx=\"2\" fill=\"#693C46\"/><rect x=\"6\" y=\"7\" width=\"12\" height=\"13\" rx=\"1\" fill=\"#FFF8F2\"/><rect x=\"8\" y=\"2\" width=\"8\" height=\"5\" rx=\"2\" fill=\"#B98265\"/><path d=\"m8 11 1 1 2-2m-3 6 1 1 2-2m2-4h3m-3 5h3\" fill=\"none\" stroke=\"#A56870\" stroke-width=\"1.4\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/>",
  "document-art": "<rect x=\"5\" y=\"2\" width=\"14\" height=\"20\" rx=\"2\" fill=\"#693C46\"/><rect x=\"7\" y=\"5\" width=\"10\" height=\"14\" rx=\"1\" fill=\"#FFF8F2\"/><path d=\"M9 8h6m-6 4h6m-6 4h4\" fill=\"none\" stroke=\"#A56870\" stroke-width=\"1.6\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/>",
  "heart": "<path d=\"M12 21S2 15 2 8a5.5 5.5 0 0 1 10-3 5.5 5.5 0 0 1 10 3c0 7-10 13-10 13Z\" fill=\"#693C46\"/><path d=\"M12 5a5.5 5.5 0 0 1 10 3c0 4-4 8-10 13Z\" fill=\"#A56870\"/><path d=\"m18 2 1 2 2 1-2 1-1 2-1-2-2-1 2-1Z\" fill=\"#B98265\"/>",
  "shield": "<path d=\"M12 2 22 6v7q-1 6-10 9Q3 19 2 13V6Z\" fill=\"#693C46\"/><path d=\"m7 12 3 3 7-7\" fill=\"none\" stroke=\"#F4DDD4\" stroke-width=\"2.5\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/>",
  "bookable": "<rect x=\"3\" y=\"5\" width=\"18\" height=\"17\" rx=\"3\" fill=\"#693C46\"/><rect x=\"5\" y=\"10\" width=\"14\" height=\"10\" rx=\"1\" fill=\"#FFF8F2\"/><path d=\"M8 3v5m8-5v5\" fill=\"none\" stroke=\"#B98265\" stroke-width=\"2.5\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/><rect x=\"7\" y=\"12\" width=\"2\" height=\"2\" rx=\"0.4\" fill=\"#A56870\"/><rect x=\"7\" y=\"16\" width=\"2\" height=\"2\" rx=\"0.4\" fill=\"#A56870\"/><rect x=\"11\" y=\"12\" width=\"2\" height=\"2\" rx=\"0.4\" fill=\"#A56870\"/><rect x=\"11\" y=\"16\" width=\"2\" height=\"2\" rx=\"0.4\" fill=\"#A56870\"/><rect x=\"15\" y=\"12\" width=\"2\" height=\"2\" rx=\"0.4\" fill=\"#A56870\"/><rect x=\"15\" y=\"16\" width=\"2\" height=\"2\" rx=\"0.4\" fill=\"#A56870\"/><circle cx=\"18\" cy=\"18\" r=\"5\" fill=\"#B98265\"/><path d=\"m15 18 2 2 4-4\" fill=\"none\" stroke=\"#FFF8F2\" stroke-width=\"1.8\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/>",
  "cash-art": "<rect x=\"2\" y=\"5\" width=\"20\" height=\"14\" rx=\"2\" fill=\"#693C46\"/><rect x=\"4\" y=\"7\" width=\"16\" height=\"10\" rx=\"1\" fill=\"#F4DDD4\"/><circle cx=\"12\" cy=\"12\" r=\"3\" fill=\"#A56870\"/>",
  "bank-art": "<path d=\"M2 8 12 2 22 8Z\" fill=\"#693C46\"/><rect x=\"5\" y=\"10\" width=\"4\" height=\"9\" rx=\"1\" fill=\"#A56870\"/><rect x=\"10\" y=\"10\" width=\"4\" height=\"9\" rx=\"1\" fill=\"#A56870\"/><rect x=\"15\" y=\"10\" width=\"4\" height=\"9\" rx=\"1\" fill=\"#A56870\"/><rect x=\"2\" y=\"20\" width=\"20\" height=\"2\" rx=\"1\" fill=\"#693C46\"/>",
  "transfer-art": "<path d=\"M3 7h17m-4-4 4 4-4 4M21 17H4m4-4-4 4 4 4\" fill=\"none\" stroke=\"#693C46\" stroke-width=\"2.6\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/>",
  "leads": "<g transform=\"translate(8 7)\"><circle cx=\"0\" cy=\"0\" r=\"3.2\" fill=\"#693C46\"/><path d=\"M-5 10v-2a5 5 0 0 1 10 0v2Z\" fill=\"#693C46\"/></g><rect x=\"12\" y=\"8\" width=\"10\" height=\"9\" rx=\"2\" fill=\"#A56870\"/><path d=\"m14 16 0 4 4-4Z\" fill=\"#A56870\"/><path d=\"M15 11h4m-4 3h3\" fill=\"none\" stroke=\"#FFF8F2\" stroke-width=\"1.2\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/>"
};
  var cache = Object.create(null);
  Object.keys(artwork).forEach(function(key){ cache[key]="data:image/svg+xml;charset=utf-8,"+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'+artwork[key]+'</svg>'); });
  // Exact raster artwork cut from the approved BeautyOS luxury icon sheet.
  // Keep the original vector as a fallback until a local image is decoded.
  var script = document.currentScript;
  var root = script && script.src ? new URL("../images/icons/luxury/", script.src) : null;
  var luxuryNames = ["bookable","calendar","care","commission","customers","document-art","dryer","growth","hair-color","heart","inventory","loyalty","management","mirror","nails","notifications","overview","payments","portfolio","products","reception","salon","services","spa","specialist","staff","support-task","support","task-art","team"];
  var luxuryCache = Object.create(null);
  var luxuryMap = {
    overview:"overview",management:"management",reception:"reception",calendar:"calendar",
    staff:"staff",customers:"customers",members:"team",services:"services",salon:"salon",
    inventory:"inventory",loyalty:"loyalty",commission:"commission",payments:"payments",
    expenses:"document-art",portfolio:"portfolio",specialist:"specialist",support:"support",
    "task-art":"task-art","document-art":"document-art",heart:"heart",bookable:"bookable",
    "cash-art":"payments",leads:"care"
  };
  var repaintQueued = false;
  function queueRepaint() {
    if (repaintQueued) return;
    repaintQueued = true;
    requestAnimationFrame(function(){ repaintQueued = false; paintBrandIcons(); });
  }
  if(root) luxuryNames.forEach(function(key){
    var img = new Image();
    var url = new URL(key+".webp",root);
    url.searchParams.set("v","luxury-approved-1");
    img.onload = function(){ luxuryCache[key] = url.href; queueRepaint(); };
    img.src = url.href;
  });
  function paintBrandIcons() {
    document.querySelectorAll("svg[data-lucide], svg.lucide").forEach(function (svg) {
      // Opt-in regions keep real Lucide paths across initial render, swaps and artwork repaints.
      if (svg.closest('[data-bo-icon-style="line"]')) {
        svg.classList.remove("beautyos-art-icon", "beautyos-luxury-icon");
        svg.style.removeProperty("--beautyos-art");
        svg.setAttribute("stroke-width", "1.6");
        return;
      }
      var name = svg.getAttribute("data-lucide");
      if (!name) {
        var cls = (svg.getAttribute("class") || "").match(/(?:^|\s)lucide-([\w-]+)/);
        name = cls && cls[1];
      }
      var key = aliases[name];
      if (svg.closest(".maison-sidebar-footer__avatar")) return;
      if (svg.closest(".management-hub-emblem") && name === "sparkles") key = "loyalty";
      if (svg.closest(".management-hub-emblem") && name === "briefcase-business") key = "services";
      if (svg.closest(".management-hub-link-icon") && name === "clipboard-check") key = "document-art";
      if (svg.closest(".management-hub-link-icon") && name === "clipboard-list") key = "task-art";
      if (svg.closest(".management-hub-link-icon") && name === "inbox") key = "leads";
      var chosen = luxuryMap[key] || key;
      if (svg.closest(".management-hub-link-icon") && name === "clipboard-list") chosen = "support-task";
      if (svg.closest(".management-hub-emblem") && name === "briefcase-business") chosen = "care";
      if (svg.closest(".management-hub-emblem") && name === "sparkles") chosen = "growth";
      if (name === "bell" || name === "bell-ring") chosen = "notifications";
      var url = luxuryCache[chosen] || cache[key];
      if (!url) return;
      svg.classList.add("beautyos-art-icon");
      svg.classList.toggle("beautyos-luxury-icon", Boolean(luxuryCache[chosen]));
      svg.style.setProperty("--beautyos-art", 'url("' + url + '")');
    });
  }
  function initLucideIcons() {
    var api = window.lucide;
    if (!api || typeof api.createIcons !== "function") {
      return false;
    }
    api.createIcons({
      attrs: {
        "stroke-width": "1.75",
        "aria-hidden": "true",
      },
    });
    paintBrandIcons();
    return true;
  }

  function scheduleInit() {
    if (initLucideIcons()) {
      return;
    }
    var attempts = 0;
    var timer = window.setInterval(function () {
      attempts += 1;
      if (initLucideIcons() || attempts >= 40) {
        window.clearInterval(timer);
      }
    }, 50);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", scheduleInit);
  } else {
    scheduleInit();
  }

  window.addEventListener("load", initLucideIcons);
  document.addEventListener("alpine:initialized", initLucideIcons);
  document.body.addEventListener("htmx:afterSwap", initLucideIcons);
  document.addEventListener("beautyos:icons", initLucideIcons);

  window.beautyosInitIcons = initLucideIcons;

})();