/* Suppress browser history on search controls, including dynamically inserted views.
 * Do not touch login, contact, payment or other ordinary data-entry fields.
 * Application-owned autocomplete (ARIA/listboxes) remains intact.
 */
(() => {
  "use strict";
  const selector = 'input[type="search"],input[name="q"],input[name="query"],input[data-search-input],.bo-search-control input,.suite-search input,form[role="search"] input:not([type="hidden"])';
  function apply(input) {
    if (!(input instanceof HTMLInputElement) || !input.matches(selector) ||
        !["text","search","tel","number","email"].includes(input.type) ||
        input.closest('form:has(input[type="password"])')) return;
    if(input.getAttribute("autocomplete") !== "off") input.setAttribute("autocomplete","off");
    const form=input.form;
    if(form && ((form.getAttribute("method") || "get").toLowerCase()==="get" || form.getAttribute("role")==="search") && form.getAttribute("autocomplete")!=="off") form.setAttribute("autocomplete","off");
  }
  function scan(root) {
    if(root instanceof HTMLInputElement) apply(root);
    root.querySelectorAll?.(selector).forEach(apply);
  }
  scan(document);
  document.addEventListener("focusin", e => apply(e.target), true);
  new MutationObserver(records => {
    for(const record of records) for(const node of record.addedNodes)
      if(node.nodeType===1) scan(node);
  }).observe(document.documentElement,{childList:true,subtree:true});
})();
