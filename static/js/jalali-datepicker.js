/* BeautyOS — Persian (Jalali) date picker · week starts Saturday */
(function () {
  const PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹";
  const LATIN_DIGITS = "0123456789";
  const toFa = (s) => String(s).replace(/[0-9]/g, (d) => PERSIAN_DIGITS[+d]);
  const toEn = (s) =>
    String(s)
      .replace(/[۰-۹]/g, (d) => LATIN_DIGITS[PERSIAN_DIGITS.indexOf(d)])
      .trim();

  const MONTHS_FA = [
    "فروردین",
    "اردیبهشت",
    "خرداد",
    "تیر",
    "مرداد",
    "شهریور",
    "مهر",
    "آبان",
    "آذر",
    "دی",
    "بهمن",
    "اسفند",
  ];
  const WEEKDAYS_FA = ["ش", "ی", "د", "س", "چ", "پ", "ج"]; /* شنبه … جمعه */

  function jalaliIsLeap(jy) {
    // Match jdatetime's 33-year leap cycle used by the Django backend.
    return [1, 5, 9, 13, 17, 22, 26, 30].includes(((jy % 33) + 33) % 33);
  }

  function jalaliMonthLength(jy, jm) {
    if (jm <= 6) return 31;
    if (jm <= 11) return 30;
    return jalaliIsLeap(jy) ? 30 : 29;
  }

  function gregorianToJalali(gy, gm, gd) {
    const g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334];
    let jy = gy <= 1600 ? 0 : 979;
    gy -= gy <= 1600 ? 621 : 1600;
    const gy2 = gm > 2 ? gy + 1 : gy;
    let days =
      365 * gy +
      Math.floor((gy2 + 3) / 4) -
      Math.floor((gy2 + 99) / 100) +
      Math.floor((gy2 + 399) / 400) -
      80 +
      gd +
      g_d_m[gm - 1];
    jy += 33 * Math.floor(days / 12053);
    days %= 12053;
    jy += 4 * Math.floor(days / 1461);
    days %= 1461;
    if (days > 365) {
      jy += Math.floor((days - 1) / 365);
      days = (days - 1) % 365;
    }
    let jm;
    let jd;
    if (days < 186) {
      jm = 1 + Math.floor(days / 31);
      jd = 1 + (days % 31);
    } else {
      jm = 7 + Math.floor((days - 186) / 30);
      jd = 1 + ((days - 186) % 30);
    }
    return { jy, jm, jd };
  }

  function jalaliToGregorian(jy, jm, jd) {
    jy -= 979;
    let days =
      365 * jy +
      Math.floor(jy / 33) * 8 +
      Math.floor(((jy % 33) + 3) / 4) +
      (jm < 7 ? (jm - 1) * 31 : (jm - 7) * 30 + 186) +
      jd +
      78; // Gregorian epoch offset; inverse of the -80 in gregorianToJalali.
    let gy = 1600 + 400 * Math.floor(days / 146097);
    days %= 146097;
    if (days > 36524) {
      gy += 100 * Math.floor(--days / 36524);
      days %= 36524;
      if (days >= 365) days++;
    }
    gy += 4 * Math.floor(days / 1461);
    days %= 1461;
    if (days > 365) {
      gy += Math.floor((days - 1) / 365);
      days = (days - 1) % 365;
    }
    const gd_m = [0, 31, (gy % 4 === 0 && gy % 100 !== 0) || gy % 400 === 0 ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
    let gm = 0;
    let gd = days + 1;
    for (gm = 1; gm <= 12 && gd > gd_m[gm]; gm++) gd -= gd_m[gm];
    return { gy, gm, gd };
  }

  function isoFromJalali(jy, jm, jd) {
    const { gy, gm, gd } = jalaliToGregorian(jy, jm, jd);
    return `${gy}-${String(gm).padStart(2, "0")}-${String(gd).padStart(2, "0")}`;
  }

  function jalaliFromIso(iso) {
    if (!iso || iso.length < 10) return null;
    const gy = +iso.slice(0, 4);
    const gm = +iso.slice(5, 7);
    const gd = +iso.slice(8, 10);
    return gregorianToJalali(gy, gm, gd);
  }

  function displayFromIso(iso) {
    const j = jalaliFromIso(iso);
    if (!j) return "";
    return toFa(`${j.jy}/${String(j.jm).padStart(2, "0")}/${String(j.jd).padStart(2, "0")}`);
  }

  function parseDisplay(text) {
    const en = toEn(text).replace(/-/g, "/").replace(/\./g, "/");
    const parts = en.split("/").filter(Boolean);
    if (parts.length !== 3) return null;
    const jy = +parts[0];
    const jm = +parts[1];
    const jd = +parts[2];
    if (!jy || jm < 1 || jm > 12 || jd < 1 || jd > jalaliMonthLength(jy, jm)) return null;
    return { jy, jm, jd, iso: isoFromJalali(jy, jm, jd) };
  }

  function extractDateDigits(text) {
    return toEn(text).replace(/\D/g, "").slice(0, 8);
  }

  function formatJalaliDigits(digits) {
    if (!digits) return "";
    if (digits.length <= 4) return toFa(digits);
    if (digits.length <= 6) return toFa(`${digits.slice(0, 4)}/${digits.slice(4)}`);
    return toFa(`${digits.slice(0, 4)}/${digits.slice(4, 6)}/${digits.slice(6)}`);
  }

  function caretAfterJalaliFormat(digitsLen) {
    if (digitsLen <= 4) return digitsLen;
    if (digitsLen <= 6) return digitsLen + 1;
    return digitsLen + 2;
  }

  function isoWeekdaySat0(iso) {
    if (!iso) return null;
    const gy = +iso.slice(0, 4);
    const gm = +iso.slice(5, 7);
    const gd = +iso.slice(8, 10);
    const d = new Date(gy, gm - 1, gd);
    return (d.getDay() + 1) % 7;
  }

  function emitJalaliChange(el, name, iso) {
    el.dispatchEvent(
      new CustomEvent("jalali-change", { bubbles: true, detail: { name, iso: iso || "" } })
    );
  }

  /** Saturday = 0 … Friday = 6 */
  function jalaliWeekday(jy, jm, jd) {
    const { gy, gm, gd } = jalaliToGregorian(jy, jm, jd);
    const d = new Date(gy, gm - 1, gd);
    const js = d.getDay(); /* Sun=0 */
    return (js + 1) % 7;
  }

  function todayIso() {
    const t = new Date();
    return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`;
  }

  function lucideRefreshIn(root) {
    if (window.lucide && typeof window.lucide.createIcons === "function") {
      window.lucide.createIcons({ attrs: { "stroke-width": 1.75 } });
    }
  }

    const POPOVER_EDGE = 8;
  const POPOVER_Z_INDEX = 280;

  function popoverAnchorEl(root, refs) {
    // Resolve the inline date button from its own field, not a nested Alpine
    // scope's calendar ref (the reception page also contains booking fields).
    const inline = root?.querySelector(":scope > .jalali-date__inline-trigger");
    if (inline && inline.getBoundingClientRect().width > 0 && inline.getBoundingClientRect().height > 0) return inline;
    const control = root?.querySelector(".jalali-date__control");
    if (control && control.getBoundingClientRect().width > 0 && control.getBoundingClientRect().height > 0) return control;
    if (refs?.displayInput?.getBoundingClientRect().width > 0) return refs.displayInput;
    const bookingControl = root?.closest(".booking-flat-form, .staff-timeoff-form, .inventory-create-modal, .luna-modal, [role=dialog]") && root.querySelector(".jalali-date__control");
    if (bookingControl) return bookingControl;
    if (refs) {
      if (refs.calendarBtn) return refs.calendarBtn;
      if (refs.anchorTrigger) return refs.anchorTrigger;
      if (refs.displayInput) {
        const control = root.querySelector(".jalali-date__control");
        if (control) return control;
      }
    }
    return (
      root.querySelector(".jalali-date__control") ||
      root.querySelector(".jalali-date__inline-trigger")
    );
  }

  function jalaliPopoverMixin() {
    return {
      birthPicker: false,
      directNavigation: false,
      bindCalendarDays(pop) {
        if (!pop) return;
        const picker = this;
        if (pop.__beautyosDaysHandler) {
          pop.removeEventListener("click", pop.__beautyosDaysHandler, true);
        }
        const handler = (event) => {
          const day = event.target.closest?.("button[data-jalali-day]");
          if (!day || !pop.contains(day) || day.disabled || !picker.open) return;
          const raw = day.dataset.jalaliDay;
          if (!raw) return;
          event.preventDefault();
          event.stopPropagation();
          const [jy, jm, jd] = raw.split("-").map(Number);
          if (!jy || !jm || !jd) return;
          picker.pick({ inMonth: true, disabled: false, jy, jm, jd });
        };
        pop.__beautyosDaysHandler = handler;
        pop.addEventListener("click", handler, true);
      },
      popoverStyle: {},
      popoverPlacement: "below",
      jalaliDismissPointer(event) {
        if (!this.open) return;
        const target = event.target;
        if (!(target instanceof Node)) return;
        if (target.closest && target.closest("[data-jalali-calendar-trigger]")) return;
        const pop = this.$refs.popover;
        if (this.$el.contains(target)) return;
        if ((pop && pop.contains(target)) || target.closest?.(".jalali-date__popover--portal")) return;
        this.closeCalendar();
      },
      _applyPopoverStyle() {
        const pop = this.$refs.popover;
        const style = this.popoverStyle;
        if (!pop || !style || !style.position) return;
        Object.assign(pop.style, style);
        if (this._calendarTrigger?.closest(".reception-desk-header__picker-form") || (this._fieldRoot || this.$el).closest(".guest-hub-modal--visit")) {
          // Explicit physical coordinates override RTL logical inset rules.
          for (const key of ["position", "top", "left", "right", "bottom", "margin", "width", "maxWidth", "maxHeight", "overflowY", "boxSizing", "zIndex"]) {
            if (style[key] != null) pop.style.setProperty(key.replace(/[A-Z]/g, m => "-" + m.toLowerCase()), style[key], "important");
          }
          pop.style.setProperty("inset-inline-start", "auto", "important");
          pop.style.setProperty("inset-inline-end", style.left, "important");
          pop.style.setProperty("inset-block-start", style.top, "important");
          pop.style.setProperty("inset-block-end", "auto", "important");
          // Logical insets depend on direction; physical coordinates win last.
          pop.style.setProperty("left", style.left, "important");
          pop.style.setProperty("right", "auto", "important");
          pop.style.setProperty("transform", "none", "important");
        }
        pop.style.opacity = "1";
        pop.style.visibility = "visible";
      },
      handleEscapeKey(event) {
        if (!this.open) return;
        event.preventDefault();
        event.stopPropagation();
        this.closeCalendar();
      },
      isIsoDisabled(iso) {
        return Boolean(this.maxIso && iso && iso > this.maxIso);
      },
      _bindPopoverFollow() {
        if (this._jalaliFollowBound) return;
        this._jalaliFollowBound = true;
        this._jalaliFollow = (event) => {
          if (!this.open || (event.target instanceof Node && this.$refs.popover?.contains(event.target))) return;
          this.positionPopover();
        };
        window.addEventListener("resize", this._jalaliFollow, { passive: true });
        window.addEventListener("scroll", this._jalaliFollow, { passive: true, capture: true });
      },
      _unbindPopoverFollow() {
        if (!this._jalaliFollowBound || !this._jalaliFollow) return;
        window.removeEventListener("resize", this._jalaliFollow);
        window.removeEventListener("scroll", this._jalaliFollow, true);
        this._jalaliFollowBound = false;
      },
      positionPopover() {
        const anchor = this._calendarTrigger?.isConnected ? this._calendarTrigger : popoverAnchorEl(this._fieldRoot || this.$el, this.$refs);
        if (!anchor) return;
        const r = anchor.getBoundingClientRect();
        if (!r.width || !r.height) return;
        this.positionCompactPopover(r);
      },
      positionCompactPopover(r) {
        const pop = this.$refs.popover;
        if (!pop || !pop.getClientRects().length) return;
        const edge = POPOVER_EDGE;
        const gap = 6;
        // A teleported calendar inside a native dialog uses that dialog's
        // coordinate space, not necessarily the viewport's fixed origin.
        const dialog = pop.closest("dialog");
        if (dialog?.open) {
          const box = dialog.getBoundingClientRect();
          const leftEdge = Math.max(edge, box.left + edge);
          const rightEdge = Math.min(window.innerWidth - edge, box.right - edge);
          const topEdge = Math.max(edge, box.top + edge);
          const bottomEdge = Math.min(window.innerHeight - edge, box.bottom - edge);
          const width = Math.max(1, Math.min(300, rightEdge - leftEdge));
          const available = Math.max(1, bottomEdge - topEdge);
          // Measure the real origin: dialog border, scroll and CSS containing
          // blocks can all affect the mapping from CSS to client coordinates.
          Object.assign(pop.style, {
            position: "absolute", inset: "auto", left: "0px", top: "0px",
            margin: "0px", width: `${width}px`, maxWidth: "none",
            maxHeight: "none", overflowY: "visible", boxSizing: "border-box",
          });
          const origin = pop.getBoundingClientRect();
          const naturalHeight = Math.ceil(origin.height);
          const below = bottomEdge - r.bottom - gap;
          const above = r.top - gap - topEdge;
          // Prefer directly above the icon; only flip if the upper space is
          // too short for a usable calendar and the lower side offers more.
          const useAbove = above >= naturalHeight || above >= Math.min(220, naturalHeight) || above >= below;
          // Anchor to the calendar icon when the chosen side can fit a usable
          // calendar. On very short dialogs, allow overlap within the dialog.
          const sideSpace = useAbove ? above : below;
          const height = Math.min(naturalHeight, sideSpace >= 220 ? sideSpace : available);
          const targetTop = useAbove ? r.top - gap - height : r.bottom + gap;
          const top = Math.max(topEdge, Math.min(targetTop, bottomEdge - height));
          const left = Math.max(leftEdge, Math.min(r.left + (r.width - width) / 2, rightEdge - width));
          this.popoverPlacement = useAbove ? "above" : "below";
          this.popoverStyle = {
            position: "absolute", right: "auto", bottom: "auto", margin: "0px",
            top: `${top - origin.top}px`, left: `${left - origin.left}px`,
            width: `${width}px`, maxWidth: "none", boxSizing: "border-box",
            maxHeight: naturalHeight > height ? `${height}px` : "none",
            overflowY: naturalHeight > height ? "auto" : "visible",
            zIndex: String(POPOVER_Z_INDEX),
          };
          this._applyPopoverStyle();
          return;
        }
        const width = Math.min(window.innerWidth < 640 ? 320 : 300, window.innerWidth - edge * 2);
        const available = Math.max(1, window.innerHeight - edge * 2);
        // Give the actual month's grid room first, instead of clipping it to a fixed estimate.
        Object.assign(pop.style, {position: "fixed", inset: "auto", left: "0px", top: "0px", margin: "0px", width: `${width}px`, maxHeight: "none", overflowY: "visible", boxSizing: "border-box"});
        const naturalHeight = Math.ceil(pop.getBoundingClientRect().height);
        const below = window.innerHeight - r.bottom - gap - edge;
        const above = r.top - gap - edge;
        const bookingModal = (this._fieldRoot || this.$el).closest(".booking-flat-form, .staff-timeoff-form, .inventory-create-modal, .luna-modal, [role=dialog]");
        const receptionHeader = (this._fieldRoot || this.$el).closest(".reception-desk-header__picker-form");
        const useAbove = receptionHeader
          ? below < naturalHeight && above >= naturalHeight
          : Boolean(bookingModal || this.birthPicker) || above >= naturalHeight || (below < naturalHeight && above >= below);
        // If neither side fits, overlap the field instead of clipping the month.
        const height = Math.min(naturalHeight, available);
        const targetTop = useAbove ? r.top - gap - height : r.bottom + gap;
        // Never shrink the calendar just to fit above its anchor; keep all dates visible.
        const top = Math.max(edge, Math.min(targetTop, window.innerHeight - edge - height));
        const anchorLeft = receptionHeader || bookingModal || this.birthPicker ? r.left + (r.width - width) / 2 : r.left;
        const left = Math.max(edge, Math.min(anchorLeft, window.innerWidth - edge - width));
        this.popoverPlacement = useAbove ? "above" : "below";
        this.popoverStyle = {
          position: "fixed", right: "auto", bottom: "auto", margin: "0px", boxSizing: "border-box", top: `${top}px`, left: `${left}px`,
          width: `${width}px`, maxWidth: `calc(100vw - ${edge * 2}px)`,
          // Only exceptionally short viewports need an accessible scrolling fallback.
          maxHeight: naturalHeight > height ? `${height}px` : "none",
          overflowY: naturalHeight > height ? "auto" : "visible",
          zIndex: String((this._fieldRoot || this.$el).closest(".guest-hub-modal--visit") ? 1210 : POPOVER_Z_INDEX),
        };
        this._applyPopoverStyle();
      },
      _finishPopoverPosition() {
        this.positionPopover();
        const pop = this.$refs.popover;
        const anchor = this._calendarTrigger?.isConnected ? this._calendarTrigger : popoverAnchorEl(this._fieldRoot || this.$el, this.$refs);
        if (pop && anchor && !pop.closest("dialog")?.open) {
          const pr = pop.getBoundingClientRect();
          const r = anchor.getBoundingClientRect();
          const gap = 8;
          if (pr.bottom > window.innerHeight - gap) {
            const top = Math.max(gap, r.top - gap - pr.height);
            this.popoverPlacement = "above";
            this.popoverStyle = { ...this.popoverStyle, top: `${top}px` };
          }
          if (pr.top < gap) {
            this.popoverStyle = { ...this.popoverStyle, top: `${gap}px` };
          }
          this._applyPopoverStyle();
        }
        const style = this.popoverStyle || {};
        return Boolean((style.position === "fixed" || style.position === "absolute") && style.top);
      },
      openCalendar(trigger) {
        // Resolve the actual visible field from the click, including teleported edit forms.
        const liveRoot = trigger?.closest?.("[data-jalali-date]");
        if (liveRoot) this._fieldRoot = liveRoot;
        this._calendarTrigger = trigger?.closest?.(".reception-desk-header__picker-form .jalali-date__inline-trigger, dialog [data-jalali-calendar-trigger]") || null;
        if (this.iso) {
          const j = jalaliFromIso(this.iso);
          if (j) {
            this.viewJy = j.jy;
            this.viewJm = j.jm;
          }
        }
        const anchor = this._calendarTrigger || popoverAnchorEl(this._fieldRoot || this.$el, this.$refs);
        if (anchor && !anchor.closest(".reception-desk-header__picker-form, .staff-timeoff-form, .inventory-create-modal, .luna-modal") && typeof anchor.scrollIntoView === "function") {
          try {
            anchor.scrollIntoView({ block: "nearest", inline: "nearest" });
          } catch (_e) {
            /* noop */
          }
        }
        const dialog = anchor?.closest("dialog");
        if (dialog && this._jalaliDialog !== dialog) {
          if (this._jalaliDialog && this._jalaliDialogClose) this._jalaliDialog.removeEventListener("close", this._jalaliDialogClose);
          this._jalaliDialog = dialog;
          this._jalaliDialogClose = () => this.closeCalendar();
          dialog.addEventListener("close", this._jalaliDialogClose);
        }
        if (this.requestTimeField) this.requestClock = this._fieldRoot?.closest("form")?.elements.namedItem(this.requestTimeField)?.value || "";
        this.open = true;
        const finalizeOpen = () => {
          const ready = this._finishPopoverPosition();
          if (!ready) this.positionPopover();
          this._bindPopoverFollow();
          lucideRefreshIn(this.$el);
          const pop = this.$refs.popover;
          if (pop) lucideRefreshIn(pop);
          window.__beautyosJalaliCalendarOpen = true;
          return ready;
        };
        this.$nextTick(() => {
          const pop = this.$refs.popover;
          if (pop) this.bindCalendarDays(pop);
          if (finalizeOpen()) return;
          requestAnimationFrame(() => {
            if (!this.open) return;
            if (finalizeOpen()) return;
            requestAnimationFrame(() => {
              if (!this.open) return;
              finalizeOpen();
            });
          });
        });
      },
      closeCalendar() {
        if (this._jalaliDialog && this._jalaliDialogClose) {
          this._jalaliDialog.removeEventListener("close", this._jalaliDialogClose);
          this._jalaliDialog = null;
          this._jalaliDialogClose = null;
        }
        this.open = false;
        this._unbindPopoverFollow();
        window.__beautyosJalaliCalendarOpen = false;
        const pop = this.$refs.popover;
        if (pop) {
          pop.style.opacity = "";
          pop.style.visibility = "";
        }
      },
      toggleCalendar(trigger) {
        if (this.open) this.closeCalendar();
        else this.openCalendar(trigger);
      },
    };
  }

  function registerJalaliAlpine() {
    Alpine.data("jalaliDateField", (config) => ({
      ...jalaliPopoverMixin(),
      name: config.name,
      iso: config.iso || "",
      display: config.display ? toFa(config.display) : "",
      maxIso: config.maxIso || "",
      birthPicker: Boolean(config.birthPicker),
      requestTimeField: config.requestTimeField || "",
      requestClock: "",
      syncRequestClock() {
        const field = this._fieldRoot?.closest("form")?.elements.namedItem(this.requestTimeField);
        if (field) { field.value = this.requestClock; field.dispatchEvent(new Event("change", {bubbles:true})); }
      },
      directNavigation: true,
      monthsFaList: MONTHS_FA,
      open: false,
      viewJy: 1403,
      viewJm: 1,
      weekdays: WEEKDAYS_FA,
      get maxJalaliYear() {
        if (!this.maxIso) return 1450;
        const j = jalaliFromIso(this.maxIso);
        return j ? j.jy : 1450;
      },
      init() {
        this._fieldRoot = this.$el;
        if (this.iso) {
          const j = jalaliFromIso(this.iso);
          if (j) {
            this.viewJy = j.jy;
            this.viewJm = j.jm;
            this.display = displayFromIso(this.iso);
          }
        } else {
          const j = jalaliFromIso(this.maxIso && this.maxIso < todayIso() ? this.maxIso : todayIso());
          this.viewJy = j.jy;
          this.viewJm = j.jm;
        }
        this.$nextTick(() => lucideRefreshIn(this.$el));
      },
      setIso(iso) {
        const next = iso || "";
        const changed = this.iso !== next;
        this.iso = next;
        const root = this._fieldRoot || this.$el;
        const hidden = root.querySelector("[data-jalali-iso]");
        if (hidden) hidden.value = next;
        if (changed || !next) emitJalaliChange(root, this.name, next);
      },
      applyPickedDate(iso) {
        if (this.isIsoDisabled(iso)) return;
        this.display = displayFromIso(iso);
        const root = this._fieldRoot || this.$el;
        const input = root.querySelector(".jalali-date__display");
        if (input) input.value = this.display;
        this.setIso(iso);
        if (!this.requestTimeField) this.closeCalendar();
      },
      commitOnBlur(event) {
        if (this.open) return;
        if (event.relatedTarget?.closest(".jalali-date__popover--portal")) return;
        this.commitTyped();
      },
      onDisplayPaste(event) {
        event.preventDefault();
        const text = (event.clipboardData || window.clipboardData).getData("text") || "";
        const digits = extractDateDigits(text);
        this.display = formatJalaliDigits(digits);
        this.syncIsoFromDisplay(false);
        const el = this.$refs.displayInput;
        if (el) {
          const pos = this.display.length;
          requestAnimationFrame(() => {
            try {
              el.setSelectionRange(pos, pos);
            } catch (_e) {
              /* noop */
            }
          });
        }
      },
      onDisplayInput(event) {
        const el = event.target;
        const deleting = Boolean(event.inputType && event.inputType.startsWith("delete"));
        const raw = el.value || "";
        const digits = extractDateDigits(raw);
        const formatted = formatJalaliDigits(digits);
        this.display = formatted;
        this.syncIsoFromDisplay(!deleting && digits.length === 8);
        const pos = caretAfterJalaliFormat(digits.length);
        requestAnimationFrame(() => {
          try {
            el.setSelectionRange(pos, pos);
          } catch (_e) {
            /* noop */
          }
        });
      },
      syncIsoFromDisplay(requireFull) {
        const digits = extractDateDigits(this.display);
        if (!digits) {
          this.setIso("");
          return;
        }
        const parsed = parseDisplay(this.display);
        if (parsed) {
          if (this.isIsoDisabled(parsed.iso)) {
            this.setIso("");
            return;
          }
          this.setIso(parsed.iso);
          this.viewJy = parsed.jy;
          this.viewJm = parsed.jm;
          return;
        }
        if (requireFull || digits.length === 8) {
          this.setIso("");
        }
      },
      get yearOptions() {
        // Keep existing typed dates and any configured upper bound available.
        const current = jalaliFromIso(todayIso()).jy;
        const selected = jalaliFromIso(this.iso);
        const max = this.maxIso ? jalaliFromIso(this.maxIso) : null;
        const first = Math.min(1278, selected?.jy ?? current, this.viewJy, max?.jy ?? current);
        const last = max ? max.jy : Math.max(1579, selected?.jy ?? current, this.viewJy);
        return Array.from({length: Math.max(0, last-first+1)}, (_, i) => ({value:first+i,label:toFa(first+i)}));
      },
      get monthOptions() {
        return MONTHS_FA.map((label,i) => ({value:i+1,label,disabled:!this.monthInBounds(this.viewJy,i+1)}));
      },
      monthInBounds(jy,jm) {
        return !this.maxIso || isoFromJalali(jy,jm,1) <= this.maxIso;
      },
      setViewYear(year) {
        if (!Number.isInteger(year) || !this.yearOptions.some(y => y.value === year)) return;
        this.viewJy = year;
        const max = this.maxIso ? jalaliFromIso(this.maxIso) : null;
        if (max && year === max.jy) this.viewJm = Math.min(this.viewJm,max.jm);
      },
      setViewMonth(month) {
        if (Number.isInteger(month) && month >= 1 && month <= 12 && this.monthInBounds(this.viewJy,month)) this.viewJm = month;
      },
      canMoveMonth(delta) {
        const index = this.viewJy * 12 + this.viewJm - 1 + delta;
        const year = Math.floor(index / 12), month = ((index % 12) + 12) % 12 + 1;
        return this.monthInBounds(year,month);
      },
      get monthLabelFa() {
        return `${MONTHS_FA[this.viewJm - 1]} ${toFa(this.viewJy)}`;
      },
      get cells() {
        const len = jalaliMonthLength(this.viewJy, this.viewJm);
        const firstWd = jalaliWeekday(this.viewJy, this.viewJm, 1);
        const cells = [];
        const today = this.birthPicker && this.maxIso ? this.maxIso : todayIso();
        const sel = this.iso;
        for (let i = 0; i < firstWd; i++) {
          cells.push({ inMonth: false, label: "", selected: false, today: false });
        }
        for (let d = 1; d <= len; d++) {
          const iso = isoFromJalali(this.viewJy, this.viewJm, d);
          const disabled = this.isIsoDisabled(iso);
          cells.push({
            inMonth: true,
            jy: this.viewJy,
            jm: this.viewJm,
            jd: d,
            label: toFa(d),
            selected: sel === iso,
            today: today === iso,
            disabled,
          });
        }
        while (cells.length % 7 !== 0) {
          cells.push({ inMonth: false, label: "", selected: false, today: false, disabled: false });
        }
        return cells;
      },
      prevMonth() {
        if (!this.canMoveMonth(-1)) return;
        if (this.viewJm === 1) {
          this.viewJm = 12;
          this.viewJy -= 1;
        } else this.viewJm -= 1;
      },
      nextMonth() {
        if (!this.canMoveMonth(1)) return;
        if (this.viewJm === 12) {
          this.viewJm = 1;
          this.viewJy += 1;
        } else this.viewJm += 1;
      },
      pick(cell) {
        if (!cell.inMonth || cell.disabled) return;
        const iso = isoFromJalali(cell.jy, cell.jm, cell.jd);
        if (this.isIsoDisabled(iso)) return;
        this.applyPickedDate(iso);
      },
      pickToday() {
        const iso = this.birthPicker && this.maxIso ? this.maxIso : todayIso();
        if (this.isIsoDisabled(iso)) return;
        const j = jalaliFromIso(iso);
        if (j) {
          this.viewJy = j.jy;
          this.viewJm = j.jm;
        }
        this.applyPickedDate(iso);
      },
      commitTyped() {
        const digits = extractDateDigits(this.display);
        if (!digits) {
          this.display = "";
          this.setIso("");
          return;
        }
        const parsed = parseDisplay(this.display);
        if (!parsed) {
          this.setIso("");
          return;
        }
        if (this.isIsoDisabled(parsed.iso)) {
          this.setIso("");
          return;
        }
        this.setIso(parsed.iso);
        this.display = toFa(`${parsed.jy}/${String(parsed.jm).padStart(2, "0")}/${String(parsed.jd).padStart(2, "0")}`);
        this.viewJy = parsed.jy;
        this.viewJm = parsed.jm;
      },
    }));

    Alpine.data("jalaliWeekPicker", (initialIso) => ({
      ...jalaliPopoverMixin(),
      directNavigation: true,
      minIso: "1900-01-01",
      maxIso: "2200-12-31",
      iso: initialIso || todayIso(),
      display: displayFromIso(initialIso || todayIso()),
      open: false,
      viewJy: 1403,
      viewJm: 1,
      weekdays: WEEKDAYS_FA,
      _ignoreBlurSubmit: false,
      init() {
        const j = jalaliFromIso(this.iso) || jalaliFromIso(todayIso());
        this.viewJy = j.jy;
        this.viewJm = j.jm;
        this.display = displayFromIso(this.iso);
        this.$nextTick(() => lucideRefreshIn(this.$el));
      },
      get yearOptions() {
        const first = jalaliFromIso(this.minIso).jy;
        const last = jalaliFromIso(this.maxIso).jy;
        return Array.from({ length: last-first+1 }, (_, i) => ({value:first+i,label:toFa(first+i)}));
      },
      get monthOptions() {
        return MONTHS_FA.map((label,i)=>({value:i+1,label,disabled:!this.monthInBounds(this.viewJy,i+1)}));
      },
      monthInBounds(jy,jm) {
        return isoFromJalali(jy,jm,1)<=this.maxIso &&
          isoFromJalali(jy,jm,jalaliMonthLength(jy,jm))>=this.minIso;
      },
      isIsoDisabled(iso) {
        return !iso || iso<this.minIso || iso>this.maxIso;
      },
      setViewYear(year) {
        const first=jalaliFromIso(this.minIso),last=jalaliFromIso(this.maxIso);
        if (!Number.isInteger(year) || year<first.jy || year>last.jy) return;
        this.viewJy=year;
        if (year===first.jy) this.viewJm=Math.max(first.jm,this.viewJm);
        if (year===last.jy) this.viewJm=Math.min(last.jm,this.viewJm);
      },
      setViewMonth(month) {
        if (Number.isInteger(month) && month>=1 && month<=12 && this.monthInBounds(this.viewJy,month)) this.viewJm=month;
      },
      shiftedMonth(delta) {
        const index=this.viewJy*12+this.viewJm-1+delta;
        return {jy:Math.floor(index/12),jm:index%12+1};
      },
      canMoveMonth(delta) {
        const {jy,jm}=this.shiftedMonth(delta);
        return this.monthInBounds(jy,jm);
      },
      moveMonth(delta) {
        if (!this.canMoveMonth(delta)) return;
        const {jy,jm}=this.shiftedMonth(delta);
        this.viewJy=jy;
        this.viewJm=jm;
      },
      get monthLabelFa() {
        return `${MONTHS_FA[this.viewJm - 1]} ${toFa(this.viewJy)}`;
      },
      get cells() {
        const len = jalaliMonthLength(this.viewJy, this.viewJm);
        const firstWd = jalaliWeekday(this.viewJy, this.viewJm, 1);
        const cells = [];
        const today = todayIso();
        for (let i = 0; i < firstWd; i++) cells.push({ inMonth: false, label: "" });
        for (let d = 1; d <= len; d++) {
          const iso = isoFromJalali(this.viewJy, this.viewJm, d);
          cells.push({
            inMonth: true,
            jy: this.viewJy,
            jm: this.viewJm,
            jd: d,
            label: toFa(d),
            selected: this.iso === iso,
            today: today === iso,
            disabled: this.isIsoDisabled(iso),
          });
        }
        while (cells.length % 7 !== 0) cells.push({ inMonth: false, label: "" });
        return cells;
      },
      prevMonth() { this.moveMonth(-1); },
      nextMonth() { this.moveMonth(1); },
      submitWeek() {
        const form = this.$el.closest("form");
        if (!form) return;
        const hidden = form.querySelector('[name="week"]');
        if (hidden) hidden.value = this.iso;
        form.submit();
      },
      onDisplayInput(event) {
        const el = event.target;
        const digits = extractDateDigits(el.value || "");
        const formatted = formatJalaliDigits(digits);
        this.display = formatted;
        const parsed = parseDisplay(formatted);
        if (parsed) this.iso = parsed.iso;
        else if (!digits) this.iso = "";
        const pos = caretAfterJalaliFormat(digits.length);
        requestAnimationFrame(() => {
          try {
            el.setSelectionRange(pos, pos);
          } catch (_e) {
            /* noop */
          }
        });
      },
      onDisplayPaste(event) {
        event.preventDefault();
        const text = (event.clipboardData || window.clipboardData).getData("text") || "";
        const digits = extractDateDigits(text);
        this.display = formatJalaliDigits(digits);
        const parsed = parseDisplay(this.display);
        if (parsed) this.iso = parsed.iso;
        else if (!digits) this.iso = "";
      },
      commitTyped() {
        const digits = extractDateDigits(this.display);
        if (!digits) {
          this.display = "";
          this.iso = "";
          return;
        }
        const parsed = parseDisplay(this.display);
        if (!parsed || this.isIsoDisabled(parsed.iso)) return;
        this.iso = parsed.iso;
        this.display = displayFromIso(this.iso);
        this.submitWeek();
      },
      formatOnBlur() {
        const digits = extractDateDigits(this.display);
        if (!digits) {
          this.display = "";
          this.iso = "";
          return;
        }
        const parsed = parseDisplay(this.display);
        if (parsed) {
          this.iso = parsed.iso;
          this.display = displayFromIso(this.iso);
          this.viewJy = parsed.jy;
          this.viewJm = parsed.jm;
        }
      },
      pick(cell) {
        if (!cell.inMonth || cell.disabled) return;
        this.iso = isoFromJalali(cell.jy, cell.jm, cell.jd);
        this.display = displayFromIso(this.iso);
        this.closeCalendar();
        this.submitWeek();
      },
      pickToday() {
        const iso = todayIso();
        this.iso = iso;
        this.display = displayFromIso(iso);
        const j = jalaliFromIso(iso);
        if (j) {
          this.viewJy = j.jy;
          this.viewJm = j.jm;
        }
        this.closeCalendar();
        this.submitWeek();
      },
    }));

    function isoAddDays(iso, days) {
      const gy = +iso.slice(0, 4);
      const gm = +iso.slice(5, 7);
      const gd = +iso.slice(8, 10);
      const d = new Date(gy, gm - 1, gd);
      d.setDate(d.getDate() + days);
      return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    }

    Alpine.data("staffHoursWeekdaySync", (weekStartIso) => ({
      weekStart: weekStartIso || todayIso(),
      dateHint: "",
      init() {
        this.$el.addEventListener("jalali-change", (e) => {
          if (e.detail.name !== "reference_date") return;
          this.syncFromReferenceIso(e.detail.iso);
        });
        const refHidden = this.$el.querySelector('[name="reference_date"]');
        if (refHidden && refHidden.value) {
          this.syncFromReferenceIso(refHidden.value);
        } else {
          this.applyWeekdaySelect();
        }
        const wd = this.$el.querySelector('[name="weekday"]');
        if (wd) {
          wd.addEventListener("change", () => this.applyWeekdaySelect());
        }
      },
      syncFromReferenceIso(iso) {
        if (!iso) {
          this.dateHint = "";
          return;
        }
        const wd = isoWeekdaySat0(iso);
        const select = this.$el.querySelector('[name="weekday"]');
        if (select !== null && wd !== null) select.value = String(wd);
        const display = this.$el.querySelector(".jalali-date__display");
        this.dateHint = display ? display.value : displayFromIso(iso);
      },
      applyWeekdaySelect() {
        const select = this.$el.querySelector('[name="weekday"]');
        const refHidden = this.$el.querySelector('[name="reference_date"]');
        if (!select || !refHidden) return;
        const wd = parseInt(select.value, 10);
        if (Number.isNaN(wd)) return;
        const iso = isoAddDays(this.weekStart, wd);
        refHidden.value = iso;
        this.dateHint = displayFromIso(iso);
        const root = this.$el.querySelector("[data-jalali-date]");
        if (root && root._x_dataStack && root._x_dataStack[0]) {
          const data = root._x_dataStack[0];
          data.iso = iso;
          data.display = this.dateHint;
        }
        emitJalaliChange(this.$el, "reference_date", iso);
      },
    }));

    Alpine.data("jalaliDaySubmit", (initialIso, serverToday, fieldName = "day", maxIso = "2200-12-31", autoSubmit = true) => ({
      ...jalaliPopoverMixin(),
      directNavigation: true,
      monthsFaList: MONTHS_FA,
      minIso: "1900-01-01",
      maxIso,
      _dayForm: null,
      iso: initialIso || todayIso(),
      display: displayFromIso(initialIso || todayIso()),
      open: false,
      viewJy: 1403,
      viewJm: 1,
      weekdays: WEEKDAYS_FA,
      init() {
        // Capture the original form before the calendar is teleported into body.
        this._dayForm = this.$el.closest("form");
        const j = jalaliFromIso(this.iso) || jalaliFromIso(todayIso());
        this.viewJy = j.jy;
        this.viewJm = j.jm;
        this.display = displayFromIso(this.iso);
        this.$nextTick(() => lucideRefreshIn(this.$el));
      },
      get yearOptions() {
        const first = jalaliFromIso(this.minIso).jy;
        const last = jalaliFromIso(this.maxIso).jy;
        return Array.from({ length: last-first+1 }, (_, i) => ({value:first+i,label:toFa(first+i)}));
      },
      get monthOptions() {
        return MONTHS_FA.map((label,i)=>({value:i+1,label,disabled:!this.monthInBounds(this.viewJy,i+1)}));
      },
      monthInBounds(jy,jm) {
        return isoFromJalali(jy,jm,1)<=this.maxIso &&
          isoFromJalali(jy,jm,jalaliMonthLength(jy,jm))>=this.minIso;
      },
      isIsoDisabled(iso) {
        return !iso || iso<this.minIso || iso>this.maxIso;
      },
      setViewYear(year) {
        const first=jalaliFromIso(this.minIso),last=jalaliFromIso(this.maxIso);
        if (!Number.isInteger(year) || year<first.jy || year>last.jy) return;
        this.viewJy=year;
        if (year===first.jy) this.viewJm=Math.max(first.jm,this.viewJm);
        if (year===last.jy) this.viewJm=Math.min(last.jm,this.viewJm);
      },
      setViewMonth(month) {
        if (Number.isInteger(month) && month>=1 && month<=12 && this.monthInBounds(this.viewJy,month)) this.viewJm=month;
      },
      shiftedMonth(delta) {
        const index=this.viewJy*12+this.viewJm-1+delta;
        return {jy:Math.floor(index/12),jm:index%12+1};
      },
      canMoveMonth(delta) {
        const {jy,jm}=this.shiftedMonth(delta);
        return this.monthInBounds(jy,jm);
      },
      moveMonth(delta) {
        if (!this.canMoveMonth(delta)) return;
        const {jy,jm}=this.shiftedMonth(delta);
        this.viewJy=jy;
        this.viewJm=jm;
      },
      get monthLabelFa() {
        return `${MONTHS_FA[this.viewJm - 1]} ${toFa(this.viewJy)}`;
      },
      get cells() {
        const len = jalaliMonthLength(this.viewJy, this.viewJm);
        const firstWd = jalaliWeekday(this.viewJy, this.viewJm, 1);
        const cells = [];
        const today = serverToday || todayIso();
        for (let i = 0; i < firstWd; i++) cells.push({ inMonth: false, label: "" });
        for (let d = 1; d <= len; d++) {
          const iso = isoFromJalali(this.viewJy, this.viewJm, d);
          cells.push({
            inMonth: true,
            jy: this.viewJy,
            jm: this.viewJm,
            jd: d,
            label: toFa(d),
            selected: this.iso === iso,
            today: today === iso,
            disabled: this.isIsoDisabled(iso),
          });
        }
        while (cells.length % 7 !== 0) cells.push({ inMonth: false, label: "" });
        return cells;
      },
      prevMonth() { this.moveMonth(-1); },
      nextMonth() { this.moveMonth(1); },
      pick(cell) {
        if (!cell.inMonth || cell.disabled) return;
        const iso = isoFromJalali(cell.jy, cell.jm, cell.jd);
        if (this.isIsoDisabled(iso)) return;
        this.iso = iso;
        this.display = displayFromIso(this.iso);
        this.closeCalendar();
        this.submitDayForm();
      },
      pickToday() {
        const iso = serverToday || todayIso();
        if (this.isIsoDisabled(iso)) return;
        this.iso = iso;
        this.display = displayFromIso(iso);
        const j = jalaliFromIso(iso);
        if (j) {
          this.viewJy = j.jy;
          this.viewJm = j.jm;
        }
        this.closeCalendar();
        this.submitDayForm();
      },
      submitDayForm() {
        if (!autoSubmit) return;
        const form = this._dayForm;
        if (!form) return;
        const hidden = form.elements.namedItem ? form.elements.namedItem(fieldName) : form.querySelector('[name="' + fieldName + '"]');
        if (hidden) hidden.value = this.iso;
        if (form.matches(".reception-desk-header__picker-form,.finance-page__day-picker,.retail-live-filter,.commission-filter") && typeof form.requestSubmit === "function") {
          form.requestSubmit();
        } else {
          form.submit();
        }
      },
    }));
  }

  document.addEventListener("alpine:init", registerJalaliAlpine);
})();
