(function () {
  function registerAppointmentCustomerPicker() {
    if (!window.Alpine || window.__beautyosBookingAutocompleteRegistered) return;
    window.__beautyosBookingAutocompleteRegistered = true;

    Alpine.data("appointmentCustomerPicker", (config) => ({
      searchUrl: config.searchUrl || "",
      customerId: config.customerId ? String(config.customerId) : "",
      query: config.initialQuery || "",
      mode: config.initialMode || "new",
      fullName: config.fullName || [config.firstName, config.lastName].filter(Boolean).join(" "),
      firstName: config.firstName || "",
      lastName: config.lastName || "",
      newPhone: config.newPhone || "",
      selectedName: config.selectedName || "",
      selectedPhone: config.selectedPhone || "",
      duplicateMatch: null,
      results: [],
      visibleLimit: 3,
      open: false,
      activeIndex: -1,
      loading: false,
      hasMore: false,
      nextOffset: 0,
      searchError: false,
      debounceTimer: null,
      searchGeneration: 0,
      duplicateGeneration: 0,
      canCreateCustomer: Boolean(config.canCreateCustomer),
      searchOnly: Boolean(config.searchOnly),

      destroy() {clearTimeout(this.debounceTimer);this.searchGeneration++;this.duplicateGeneration++;},

      init() {
        const initial = config.initialMode || "new";
        if (this.customerId) {
          this.mode = "selected";
        } else if (this.searchOnly) {
          this.mode = "search";
        } else {
          this.mode = initial;
        }
        if (!this.selectedName && this.query.includes("·")) {
          const parts = this.query.split("·");
          this.selectedName = (parts[0] || "").trim();
          this.selectedPhone = (parts[1] || "").trim();
        }
        this.syncHiddenCustomer();
        this.$watch("customerId", () => this.syncHiddenCustomer());
        // Invalidate an in-flight duplicate lookup immediately on typing,
        // rather than waiting for the next blur/lookup to finish.
        this.$watch("newPhone", () => {
          this.duplicateGeneration += 1;
          this.duplicateMatch = null;
        });
        const form = this.$root.closest("form");
        if (form && !form.dataset.apptCustomerSubmitHook) {
          form.dataset.apptCustomerSubmitHook = "1";
          form.addEventListener("submit", () => this.prepareSubmit());
        }
      },

      hasNewCustomerInput() {
        return [this.fullName, this.newPhone].some((v) => (v || "").trim());
      },

      prepareSubmit() {
        this.syncHiddenCustomer();
        // Flush hidden values synchronously, before the browser serializes the form.
        const root = this.$root;
        const mode = root.querySelector('input[name="new_customer_mode"]');
        const query = root.querySelector('input[name="customer_search"]');
        if (mode) mode.value = this.isNewCustomerSubmit() ? "on" : "";
        if (query) query.value = this.mode === "new" ? "" : this.query;
      },

      syncHiddenCustomer() {
        const el = this.$refs.customerHidden;
        if (el) el.value = this.customerId || "";
      },

      openSearch() {
        this.searchGeneration += 1;
        this.duplicateGeneration += 1;
        this.customerId = "";
        this.syncHiddenCustomer();
        this.mode = "search";
        this.open = false;
        this.results = [];
        this.duplicateMatch = null;
        this.query = "";
        this.$nextTick(() => {
          const el = this.$refs.searchInput;
          if (el) el.focus();
        });
      },

      changeCustomer() {
        this.searchGeneration += 1;
        this.duplicateGeneration += 1;
        this.customerId = "";
        this.syncHiddenCustomer();
        this.selectedName = "";
        this.selectedPhone = "";
        this.query = "";
        this.duplicateMatch = null;
        if (this.searchOnly) {
          this.mode = "search";
        } else {
          this.mode = "search";
        }
        this.$nextTick(() => this.$refs.searchInput?.focus());
      },

      openNew() {
        const q = this.mode === "search" ? this.query.trim() : "";
        if (/^[+\d۰-۹٠-٩\s()-]+$/.test(q)) this.newPhone = q;
        else if (q) {this.fullName=q;}
        clearTimeout(this.debounceTimer); this.loading=false;
        this.searchGeneration++; this.duplicateGeneration++; this.open=false; this.customerId=""; this.query=""; this.duplicateMatch=null; this.mode="new";
        this.$nextTick(()=>this.$refs.fullName?.focus());
      },

      onInput() {
        this.customerId = "";
        this.duplicateGeneration += 1;
        if (this.debounceTimer) clearTimeout(this.debounceTimer);
        this.searchGeneration += 1;
        const q = this.query.trim();
        if (!q) {this.closeSearch();this.results=[];return;}
        this.open = true;
        this.results = [];
        this.hasMore = false;
        this.loading = true;
        this.debounceTimer = setTimeout(() => this.runSearch(q), 300);
      },

      async fetchResults(q, offset=0) {
        if (!this.searchUrl) return {results:[]};
        try {
          const url = new URL(this.searchUrl, window.location.origin);
          url.searchParams.set("q", q);
          url.searchParams.set("offset", offset);
          const res = await fetch(url, {
            headers: { Accept: "application/json" },
            credentials: "same-origin",
          });
          if (!res.ok) throw new Error("search");
          return await res.json();
        } catch (_e) {
          return {results:[],error:true};
        }
      },

      async runSearch(q, append=false) {
        if (!q.trim()) {this.closeSearch();this.results=[];return;}
        const generation = ++this.searchGeneration;
        this.loading = true;
        const data = await this.fetchResults(q, append ? this.nextOffset : 0);
        if (generation !== this.searchGeneration || this.mode !== "search" || this.query.trim() !== q) return;
        this.loading = false;
        const rows = data.results || [];
        if (!append) this.visibleLimit = 3;
        this.results = append ? this.results.concat(rows) : rows;
        this.nextOffset = data.next_offset || 0;
        this.hasMore = Boolean(data.has_more) && rows.length > 0;
        this.searchError = Boolean(data.error);
        this.open = true;
        this.activeIndex = -1;
      },

      showMore() {
        if (this.results.length > this.visibleLimit) this.visibleLimit += 3;
        else if (this.hasMore) { this.visibleLimit += 3; this.loadMore(); }
      },

      loadMore() { if(!this.loading && this.hasMore) this.runSearch(this.query.trim(),true); },

      selectCustomer(item) {
        this.searchGeneration += 1;
        this.duplicateGeneration += 1;
        if (this.debounceTimer) clearTimeout(this.debounceTimer);
        this.customerId = String(item.id);
        this.syncHiddenCustomer();
        this.selectedName = item.full_name;
        this.selectedPhone = item.phone_display;
        this.query = `${item.full_name} · ${item.phone_display}`;
        this.mode = "selected";
        this.open = false;
        this.results = [];
        this.duplicateMatch = null;
        this.syncSelectedDom();
      },

      syncSelectedDom() {
        const panel = this.$root.querySelector('[data-panel="selected"]');
        if (!panel) return;
        const nameEl = panel.querySelector(".appt-customer-picker__selected-name:not(.sr-only)");
        const phoneEl = panel.querySelector(".appt-customer-picker__selected-phone:not(.sr-only)");
        if (nameEl) nameEl.textContent = this.selectedName;
        if (phoneEl) phoneEl.textContent = this.selectedPhone;
      },

      async checkPhoneDuplicate() {
        this.duplicateMatch = null;
        const generation = ++this.duplicateGeneration;
        const phone = (this.newPhone || "").trim();
        if (phone.length < 8) return;
        const {results:rows=[]} = await this.fetchResults(phone);
        if (generation !== this.duplicateGeneration || this.mode !== "new" || (this.newPhone || "").trim() !== phone) return;
        const norm = (v) => String(v || "").replace(/[۰-۹]/g,d=>"۰۱۲۳۴۵۶۷۸۹".indexOf(d)).replace(/[٠-٩]/g,d=>"٠١٢٣٤٥٦٧٨٩".indexOf(d)).replace(/\D/g, "");
        const target = norm(phone);
        // Compare complete national numbers only. A short/incomplete query must
        // never match an unrelated customer's phone suffix.
        const exact = rows.find((r) => {
          const candidate = norm(r.phone_display);
          if (!candidate || !target) return false;
          if (candidate === target) return true;
          return candidate.length >= 10 && target.length >= 10 &&
            candidate.slice(-10) === target.slice(-10);
        });
        if (exact) this.duplicateMatch = exact;
      },

      useDuplicateMatch() {
        if (!this.duplicateMatch) return;
        this.selectCustomer(this.duplicateMatch);
      },

      isNewCustomerSubmit() {
        if (!this.canCreateCustomer || this.customerId) {
          return false;
        }
        return this.mode === "new";
      },

      onKeydown(event) {
        if (this.mode !== "search" || !this.open) return;
        if(event.key==="Escape"){event.stopPropagation();this.closeSearch();return;}
        if (!this.results.length) return;
        if (event.key === "ArrowDown") {
          event.preventDefault();
          this.activeIndex = Math.min(this.activeIndex + 1, Math.min(this.visibleLimit, this.results.length) - 1);
        } else if (event.key === "ArrowUp") {
          event.preventDefault();
          this.activeIndex = Math.max(this.activeIndex - 1, 0);
        } else if (event.key === "Enter" && this.activeIndex >= 0) {
          event.preventDefault();
          this.selectCustomer(this.results[this.activeIndex]);
        } else if (event.key === "Escape") {
          event.stopPropagation();
          this.open = false;
        }
      },

      closeSearch() {
        clearTimeout(this.debounceTimer);
        this.searchGeneration++;
        this.open = false;
        this.loading = false;
        this.activeIndex = -1;
      },

      onFocusSearch() {
        const q = this.query.trim();
        if (!this.customerId && q && this.mode === "search") {this.open=true;this.runSearch(q);}
      },

      onBlurList() {
        window.setTimeout(() => {
          this.open = false;
        }, 150);
      },
    }));
  }

  if (window.Alpine) {
    registerAppointmentCustomerPicker();
  } else {
    document.addEventListener("alpine:init", registerAppointmentCustomerPicker);
  }
})();
