"use strict";
(() => {
  // sdk/web/src/dom.ts
  var SECRET = /pass(word|code|phrase)|\bpin\b(?! ?code)|\botp\b|cvv|cvc|card ?number|secret|api ?key|token/i;
  var spoken = (t) => /\b(mobile|phone)\b/i.test(t) ? t.replace(/card ?number/gi, "") : t;
  var CONTROLS = "input, select, textarea, button, [role=combobox], [role=textbox], [role=listbox]";
  var WIDGET_ATTR = "data-airhail-widget";
  function clean(text2, max = 80) {
    return (text2 || "").replace(/\s+/g, " ").trim().slice(0, max);
  }
  function styleOf(el) {
    return (el.ownerDocument.defaultView || window).getComputedStyle(el);
  }
  function skipped(el, style = styleOf(el)) {
    return style.display === "none" || el.hasAttribute("inert") || el.hasAttribute(WIDGET_ATTR) || el.hasAttribute("data-pg-ignore") || el.getAttribute("aria-hidden") === "true";
  }
  function hasSize(el) {
    const r = el.getBoundingClientRect();
    return r.width > 0 || r.height > 0;
  }
  function parentOf(el) {
    if (el.assignedSlot) return el.assignedSlot;
    if (el.parentElement) return el.parentElement;
    const root = el.getRootNode();
    if (root.host) return root.host;
    try {
      return el.ownerDocument.defaultView?.frameElement || null;
    } catch {
      return null;
    }
  }
  function visible(el) {
    if (!el.isConnected || !hasSize(el) || styleOf(el).visibility !== "visible") return false;
    for (let e = el; e; e = parentOf(e)) if (skipped(e)) return false;
    return true;
  }
  function openDialog() {
    return findAll("dialog, [role=dialog], [role=alertdialog]").filter((d) => {
      let modal = d.getAttribute("aria-modal") === "true" || d.getAttribute("role") === "alertdialog";
      try {
        modal = modal || d.matches("dialog:modal");
      } catch {
      }
      return modal && visible(d);
    }).pop() || overlay();
  }
  function overlay() {
    const corner = document.elementsFromPoint?.(3, 3).find((e) => !e.closest(`[${WIDGET_ATTR}]`));
    for (let e = corner; e && e !== document.body; e = e.parentElement) {
      const style = styleOf(e);
      if (style.position !== "fixed") continue;
      const r = e.getBoundingClientRect();
      const alpha = Number(/^rgba\(.*,\s*([\d.]+)\)$/.exec(style.backgroundColor)?.[1] ?? 0);
      if (r.width >= innerWidth * 0.95 && r.height >= innerHeight * 0.95 && alpha > 0.05 && alpha < 1 && e.querySelector("button, [role=button]") && visible(e)) return e;
    }
    return void 0;
  }
  function disabled(el) {
    return el.matches(":disabled") || el.getAttribute("aria-disabled") === "true";
  }
  function childrenOf(el) {
    if (el.tagName === "IFRAME" || el.tagName === "FRAME") {
      try {
        const body = el.contentDocument?.body;
        return body ? [body] : [];
      } catch {
        return [];
      }
    }
    if (el.shadowRoot) return Array.from(el.shadowRoot.childNodes);
    if (el.tagName === "SLOT") {
      const given = el.assignedNodes();
      if (given.length) return given;
    }
    return Array.from(el.childNodes);
  }
  function findAll(selector, root = document.body) {
    const out = [];
    const visit = (el) => {
      if (el.matches(selector)) out.push(el);
      for (const c of childrenOf(el)) if (c.nodeType === 1) visit(c);
    };
    visit(root);
    return out;
  }
  function textOf(el, max = 80, controls = false) {
    const parts = [];
    let length = 0;
    const visit = (node) => {
      if (length > max) return;
      if (node.nodeType === 3) {
        const t = (node.textContent || "").trim();
        if (t) {
          parts.push(t);
          length += t.length + 1;
        }
        return;
      }
      if (node.nodeType !== 1) return;
      const e = node;
      if (/^(SCRIPT|STYLE|TEMPLATE|NOSCRIPT)$/.test(e.tagName) || e.hasAttribute("data-pg-private")) return;
      if (e !== el && !controls && e.matches(CONTROLS)) return;
      const st = styleOf(e);
      if (skipped(e, st) || st.visibility !== "visible") return;
      childrenOf(e).forEach(visit);
    };
    visit(el);
    return clean(parts.join(" "), max);
  }
  function nearby(el) {
    for (let e = el, up = 0; e && up < 3; e = e.parentElement, up++) {
      const prev = e.previousSibling?.nodeType === 3 && clean(e.previousSibling.textContent) ? clean(e.previousSibling.textContent) : e.previousElementSibling && !e.previousElementSibling.matches(CONTROLS + ", h1, h2, h3, h4, h5, h6") && !e.previousElementSibling.querySelector(CONTROLS) ? textOf(e.previousElementSibling, 60) : "";
      if (prev && prev.length < 60) return prev.replace(/[\s:*]+$/, "");
      if (/^(TR|FORM|FIELDSET|MAIN|BODY)$/.test(e.tagName)) break;
    }
    return "";
  }
  function labelOf(el, column = "") {
    const he = el;
    const aria = clean(he.getAttribute("aria-label"));
    if (aria) return aria;
    const root = he.getRootNode();
    const by = he.getAttribute("aria-labelledby");
    if (by) {
      const t = clean(by.split(/\s+/).map((id2) => root.getElementById?.(id2)?.textContent || "").join(" "));
      if (t) return t;
    }
    if (he.labels?.length) {
      const t = clean(Array.from(he.labels).map((l) => textOf(l)).join(" ")).replace(/[\s:*]+$/, "");
      if (t) return t;
    }
    if (he.type === "radio" || he.type === "checkbox") {
      const next = he.nextSibling?.nodeType === 3 && clean(he.nextSibling.textContent) || (he.nextElementSibling && !he.nextElementSibling.matches(CONTROLS) ? textOf(he.nextElementSibling, 60) : "");
      if (next) return next;
    }
    const field = /^(INPUT|SELECT|TEXTAREA)$/.test(he.tagName) || he.isContentEditable || he.getAttribute("role") === "combobox";
    if (!field) {
      const t = textOf(he, 80, true);
      if (t) return t;
    }
    if (/^(submit|button|reset)$/.test(he.type || "") && he.tagName === "INPUT") {
      return clean(he.value) || (he.type === "reset" ? "Reset" : "Submit");
    }
    const hint = clean(he.placeholder);
    const named = new RegExp("\\p{L}{3}", "u").test(hint) && !/^(e\.?g|dd|mm|yyyy|select|choose)\b/i.test(hint);
    return clean(column) || (named ? hint : "") || (field ? nearby(he) : "") || hint || clean(he.title) || clean(he.querySelector?.("img[alt]")?.getAttribute("alt")) || clean(he.querySelector?.("svg title")?.textContent) || (field ? clean(he.name || he.id) : "");
  }
  function isSecretName(name) {
    return SECRET.test(name);
  }
  function isSecret(el, label = labelOf(el)) {
    const he = el;
    const auto = he.getAttribute("autocomplete") || "";
    return he.type === "password" || /cc-|current-password|one-time-code/.test(auto) || !["none", "", void 0].includes(styleOf(he).webkitTextSecurity) || [label, he.name, he.id, he.placeholder].some((t) => typeof t === "string" && SECRET.test(spoken(t)));
  }
  var COUNTER = "airhail:refs";
  var counter = 0;
  try {
    counter = Number(sessionStorage.getItem(COUNTER)) || 0;
  } catch {
  }
  var names = /* @__PURE__ */ new WeakMap();
  var elements = /* @__PURE__ */ new Map();
  function refFor(el, prefix) {
    let r = names.get(el);
    if (!r) {
      r = `${prefix}${++counter}`;
      names.set(el, r);
      elements.set(r, new WeakRef(el));
      if (elements.size > 5e3) {
        for (const [k, w] of elements) if (!w.deref()?.isConnected) elements.delete(k);
      }
    }
    return r;
  }
  function saveRefs() {
    try {
      sessionStorage.setItem(COUNTER, String(counter));
    } catch {
    }
  }
  function byRef(ref) {
    const el = elements.get(ref)?.deref();
    return el && visible(el) ? el : null;
  }
  function busy() {
    return Array.from(document.querySelectorAll("[aria-busy=true], [role=progressbar]:not([aria-valuenow])")).some(visible);
  }
  function settle(quietMs = 120, maxMs = 4e3, near) {
    return new Promise((resolve) => {
      let timer = window.setTimeout(done, quietMs);
      const stop = window.setTimeout(finish, maxMs);
      const obs = new MutationObserver(() => {
        clearTimeout(timer);
        timer = window.setTimeout(done, quietMs);
      });
      const what = { childList: true, subtree: true, attributes: true, characterData: true };
      obs.observe(document.body, what);
      const root = near?.getRootNode();
      if (root && root !== document) obs.observe(root, what);
      function done() {
        if (busy()) {
          timer = window.setTimeout(done, quietMs);
          return;
        }
        finish();
      }
      function finish() {
        obs.disconnect();
        clearTimeout(timer);
        clearTimeout(stop);
        resolve();
      }
    });
  }
  function flash(el, ms = 450) {
    el.scrollIntoView({ block: "nearest", inline: "nearest" });
    const r = el.getBoundingClientRect();
    let { left, top } = r;
    for (let w = el.ownerDocument.defaultView; w && w !== window; w = w.parent) {
      const f = w.frameElement?.getBoundingClientRect();
      if (!f) break;
      left += f.left;
      top += f.top;
    }
    const box = document.createElement("div");
    box.setAttribute(WIDGET_ATTR, "");
    Object.assign(box.style, {
      position: "fixed",
      left: `${left - 3}px`,
      top: `${top - 3}px`,
      width: `${r.width + 6}px`,
      height: `${r.height + 6}px`,
      border: "3px solid #f59e0b",
      borderRadius: "6px",
      pointerEvents: "none",
      zIndex: "2147483646",
      transition: "opacity .2s"
    });
    const modal = openDialog();
    (modal || document.body).appendChild(box);
    if (modal && box.showPopover) {
      box.popover = "manual";
      Object.assign(box.style, { margin: "0", padding: "0", background: "transparent", overflow: "visible" });
      box.showPopover();
    }
    return new Promise((resolve) => setTimeout(() => {
      box.style.opacity = "0";
      setTimeout(() => box.remove(), 200);
      resolve();
    }, ms));
  }

  // sdk/web/src/read.ts
  var MAX = { fields: 80, buttons: 120, tables: 5, rows: 30, columns: 12, text: 1500 };
  var BUTTON_ROLES = /* @__PURE__ */ new Set(["button", "tab", "menuitem", "menuitemcheckbox", "menuitemradio", "option", "link"]);
  var HARMLESS = /\b(search|find|filters?|apply|go|show|view|refresh|next|previous|reset|clear)\b/i;
  var SIDE = "nav, aside, header, footer, [role=navigation], [role=banner], [role=contentinfo], [role=complementary]";
  function onlyLooks(el) {
    const form = el.form;
    if (!form) return true;
    const method = (el.getAttribute("formmethod") || form.getAttribute("method") || "").toLowerCase();
    if (method === "post") return false;
    return method === "get" || !!form.closest("[role=search], search") || HARMLESS.test(labelOf(el));
  }
  function radiosOf(el) {
    if (el.getAttribute("role") === "radiogroup") return findAll("[role=radio], input[type=radio]", el);
    const r = el;
    if (!r.name) return [r];
    return Array.from((r.form || r.getRootNode()).querySelectorAll("input[type=radio]")).filter((x) => x.name === r.name && x.form === r.form);
  }
  function isOn(el) {
    return el.checked ?? el.getAttribute("aria-checked") === "true";
  }
  function readContext(screen) {
    const fields = [];
    const buttons = [];
    const tables = [];
    const text2 = [];
    const seenRadios = /* @__PURE__ */ new Set();
    let textLength = 0;
    const dialog = openDialog();
    const hasMain = !!document.querySelector("main, [role=main]");
    let heading = "";
    function addField(el, type2, p) {
      const he = el;
      let label = labelOf(el, p.column);
      let value;
      let options;
      if (type2 === "radio") {
        const all = radiosOf(el);
        all.forEach((r) => seenRadios.add(r));
        options = all.map((r) => labelOf(r));
        const on = all.find(isOn);
        value = on ? labelOf(on) : "";
        label = el.getAttribute("role") === "radiogroup" ? labelOf(el) : p.group || nearby(all[0] || el) || clean(he.name);
      } else if (type2 === "checkbox" || type2 === "switch") value = isOn(el) ? "on" : "off";
      else if (el.tagName === "SELECT") {
        const s = el;
        options = Array.from(s.options).map((o) => clean(o.text, 60)).slice(0, 40);
        value = clean(Array.from(s.selectedOptions).map((o) => o.text).join(", "), 120);
      } else if (type2 === "choice" && he.value === void 0) value = textOf(el, 120, true);
      else if (he.isContentEditable) value = clean(el.textContent, 120);
      else {
        value = clean(he.value, 120);
        if (he.list) options = Array.from(he.list.options).map((o) => clean(o.value || o.text, 60)).slice(0, 40);
      }
      const secret = isSecret(el, label);
      fields.push({
        ref: refFor(el, "f"),
        label,
        type: secret ? "password" : type2,
        main: p.main,
        ...secret || p.hidden ? {} : { value, options },
        ...p.group && p.group !== label ? { group: p.group } : {},
        ...p.row && !p.hidden ? { row: p.row, at: p.at } : {}
      });
    }
    function addButton(el, kind, p) {
      const label = kind === "row" ? p.row || "" : labelOf(el);
      if (!label || disabled(el)) return;
      const on = ["selected", "pressed", "checked", "expanded"].filter((s) => el.getAttribute(`aria-${s}`) === "true").join(" ") || (el.getAttribute("aria-current") && el.getAttribute("aria-current") !== "false" ? "current" : "");
      const submits = el.type === "submit" && !onlyLooks(el);
      buttons.push({
        ref: refFor(el, "b"),
        label,
        main: p.main,
        ...kind !== "button" ? { kind } : {},
        ...on ? { state: on } : {},
        ...submits ? { changes: true } : {},
        ...p.row && !p.hidden ? { row: p.row, at: p.at } : {}
      });
    }
    function addTable(el, p) {
      const native = el.tagName === "TABLE";
      const role = el.getAttribute("role");
      if (role === "presentation" || role === "none") return;
      const mine = (e) => e.closest("table, [role=table], [role=grid], [role=treegrid]") === el;
      const rows = (native ? Array.from(el.rows) : Array.from(el.querySelectorAll("[role=row]"))).filter((r) => mine(r) && hasSize(r) && !skipped(r));
      const cellsOf = (r) => native ? Array.from(r.cells) : Array.from(r.querySelectorAll("[role=cell], [role=gridcell], [role=columnheader], [role=rowheader]")).filter(mine);
      const isHead = (r) => {
        const c = cellsOf(r);
        return c.length > 0 && c.every((x) => x.matches("th:not([scope=row]), [role=columnheader]") || !textOf(x, 5, true)) && c.some((x) => x.matches("th, [role=columnheader]"));
      };
      const head = rows.find(isHead);
      if (!head) return;
      const columns = cellsOf(head).map((c) => textOf(c, 40, true));
      const body = rows.filter((r) => r !== head && !isHead(r) && cellsOf(r).length > 0);
      const index = tables.length;
      const where = /* @__PURE__ */ new Map();
      const cell = (c, i) => {
        if (c.hasAttribute("data-pg-private") || isSecretName(columns[i] || "")) return "(private)";
        const input = c.querySelector("input:not([type=hidden]), select, textarea");
        if (!input) return textOf(c, 60, false);
        if (isSecret(input, columns[i])) return "(private)";
        return /checkbox|radio/.test(input.type) ? input.checked ? "on" : "" : input.tagName === "SELECT" ? clean(input.selectedOptions[0]?.text, 60) : clean(input.value, 60);
      };
      body.slice(0, MAX.rows).forEach((r, i) => where.set(r, i));
      body.slice(MAX.rows).forEach((r) => unlisted.add(r));
      if (p.hidden || index >= MAX.tables) return { rows: /* @__PURE__ */ new Map(), columns, index };
      tables.push({
        title: clean(labelText(el)) || heading,
        columns: columns.slice(0, MAX.columns),
        rows: body.slice(0, MAX.rows).map((r) => cellsOf(r).slice(0, MAX.columns).map(cell)),
        total: Math.max(body.length, Number(el.getAttribute("aria-rowcount")) || 0)
      });
      return { rows: where, columns, index };
    }
    function visit(node, p) {
      if (node.nodeType === 3) {
        const t = clean(node.textContent, 400);
        if (t && !p.hidden && !p.inTable && (p.main || dialog) && textLength < MAX.text) {
          text2.push(t);
          textLength += t.length + 1;
        }
        return;
      }
      if (node.nodeType !== 1) return;
      const el = node;
      const tag = el.tagName;
      if (/^(SCRIPT|STYLE|TEMPLATE|NOSCRIPT|SVG|HEAD|OPTION|DATALIST)$/i.test(tag)) return;
      const st = styleOf(el);
      if (skipped(el, st)) return;
      const role = (el.getAttribute("role") || "").split(" ")[0];
      const type2 = (el.type || "").toLowerCase();
      const shown = st.visibility === "visible" && hasSize(el);
      const pointer = st.cursor === "pointer";
      p = { ...p, pointer };
      if (el.hasAttribute("data-pg-private")) p.hidden = true;
      if (el.matches("main, [role=main]")) p.main = true;
      else if (el.matches(SIDE) && !(hasMain && p.main)) p.main = false;
      if (/^H[1-6]$/.test(tag) || role === "heading") heading = textOf(el, 80);
      if (tag === "FIELDSET" || role === "group" || role === "radiogroup") {
        p.group = labelText(el) || (tag === "FIELDSET" ? clean(el.querySelector("legend")?.textContent, 60) : "") || p.group;
      }
      if (p.inTable && !rowPlace.has(el) && (tag === "TR" || role === "row") && unlisted.has(el)) return;
      const spot = rowPlace.get(el);
      if (spot) {
        p.row = spot.label;
        p.at = spot.at;
        p.columns = spot.columns;
      } else if ((tag === "LI" || tag === "ARTICLE" || role === "listitem" || role === "article") && !p.at && p.main) {
        const head = Array.from(el.querySelectorAll("h1,h2,h3,h4,h5,h6")).find((h) => h.getBoundingClientRect().width > 2);
        p.row = clean(head?.textContent || textOf(el, 60), 60) || p.row;
      }
      if (p.columns && (/^T[DH]$/.test(tag) || /^(cell|gridcell|rowheader)$/.test(role))) {
        const i = Array.from(el.parentElement?.children || []).indexOf(el);
        p.column = p.columns[i] || "";
        if (isSecretName(p.column)) p.hidden = true;
      }
      if (tag === "TABLE" || /^(table|grid|treegrid)$/.test(role)) {
        const t = shown ? addTable(el, p) : void 0;
        if (t) {
          p.inTable = true;
          t.rows.forEach((i, r) => rowPlace.set(r, {
            at: [t.index, i],
            columns: t.columns,
            label: clean((tables[t.index]?.rows[i] || []).filter((c) => c && c !== "(private)").slice(0, 3).join(" "), 60)
          }));
        }
      }
      if (shown || (type2 === "checkbox" || type2 === "radio")) {
        const input = tag === "INPUT" && !/^(hidden|submit|button|reset|image|file)$/.test(type2);
        const nested = role === "combobox" && el.querySelector("input");
        if (role === "radiogroup" || type2 === "radio" && tag === "INPUT" || role === "radio") {
          if (!disabled(el) && !seenRadios.has(el) && role !== "radio") addField(el, "radio", p);
          if (role === "radiogroup") radiosOf(el).forEach((r) => seenRadios.add(r));
          return;
        }
        const kind = role === "switch" ? "switch" : role === "checkbox" || input && type2 === "checkbox" ? "checkbox" : tag === "SELECT" ? "select" : role === "combobox" && !nested || tag === "INPUT" && el.parentElement?.closest("[role=combobox]") || role !== "tab" && el.getAttribute("aria-haspopup") === "listbox" ? "choice" : tag === "TEXTAREA" ? "textarea" : input ? type2 || "text" : el.isContentEditable && !el.parentElement?.isContentEditable ? "textarea" : "";
        if (kind) {
          if (!disabled(el)) {
            if (el.readOnly && kind !== "choice") addButton(el, "button", p);
            else addField(el, kind, p);
          }
          return;
        }
      }
      if (shown) {
        const native = tag === "BUTTON" || tag === "SUMMARY" || tag === "INPUT" && /^(submit|button|reset|image)$/.test(type2);
        const link = tag === "A" && !!el.getAttribute("href");
        if (native || BUTTON_ROLES.has(role) || link) {
          const isLink = link && (!role || role === "link");
          const a = el;
          if (!isLink || (p.main || dialog) && a.origin === location.origin) {
            addButton(el, isLink ? "link" : role && role !== "button" ? role.replace(/(checkbox|radio)$/, "") : "button", p);
            if (isLink && !p.inTable && !p.hidden) text2.push(labelOf(el));
          }
          return;
        }
        const parentPointer = wasPointer.get(el.parentElement);
        if ((pointer && !parentPointer || el.hasAttribute("onclick")) && !/^(LABEL|BODY|HTML|IFRAME)$/.test(tag)) {
          const inner = el.querySelector("a[href], button, input, select, textarea, [role=button]");
          if (tag === "TR" || role === "row") addButton(el, "row", p);
          else if (!inner && textOf(el, 121, true).length <= 120) {
            addButton(el, "button", p);
            return;
          }
        }
        wasPointer.set(el, pointer);
      }
      childrenOf(el).forEach((c) => visit(c, p));
    }
    const rowPlace = /* @__PURE__ */ new Map();
    const unlisted = /* @__PURE__ */ new Set();
    const wasPointer = /* @__PURE__ */ new Map();
    const start2 = { main: !hasMain, hidden: false, inTable: false, pointer: false, heading: "" };
    if (dialog) {
      visit(dialog, { ...start2, main: true });
      findAll("[role=listbox], [role=menu]").filter((e) => !dialog.contains(e) && visible(e)).forEach((e) => visit(e, { ...start2, main: true }));
    } else visit(document.body, start2);
    const mainFirst = (all, max) => [...all.filter((x) => x.main), ...all.filter((x) => !x.main)].slice(0, max).map(({ main, ...x }) => x);
    const ctx = {
      screen,
      title: clean(findAll("h1").filter(visible).map((h) => textOf(h, 120))[0] || document.title, 120),
      url: location.pathname + location.search + location.hash
    };
    if (dialog) ctx.dialog = labelText(dialog) || clean(dialog.querySelector("h1,h2,h3")?.textContent) || "dialog";
    if (fields.length) ctx.fields = mainFirst(fields, MAX.fields);
    if (buttons.length) ctx.buttons = mainFirst(buttons, MAX.buttons);
    if (tables.length) ctx.tables = tables;
    ctx.text = clean(text2.join(" "), MAX.text);
    return ctx;
  }
  function labelText(el) {
    const by = el.getAttribute("aria-labelledby");
    const root = el.getRootNode();
    return clean(el.getAttribute("aria-label") || (by ? by.split(/\s+/).map((id2) => root.getElementById?.(id2)?.textContent || "").join(" ") : "") || el.caption?.textContent);
  }

  // sdk/web/src/act.ts
  var wait = (ms) => new Promise((r) => setTimeout(r, ms));
  var same = (s) => clean(s, 200).toLowerCase();
  function press(el) {
    if (disabled(el)) throw new Error(`"${labelOf(el)}" is switched off right now`);
    const view = el.ownerDocument.defaultView || window;
    const r = el.getBoundingClientRect();
    const at = {
      bubbles: true,
      cancelable: true,
      composed: true,
      view,
      button: 0,
      clientX: r.left + r.width / 2,
      clientY: r.top + r.height / 2
    };
    const pointer = { ...at, pointerId: 1, pointerType: "mouse", isPrimary: true };
    const V = view;
    el.dispatchEvent(new V.PointerEvent("pointerdown", { ...pointer, buttons: 1 }));
    if (el.dispatchEvent(new V.MouseEvent("mousedown", { ...at, buttons: 1, detail: 1 }))) el.focus?.();
    el.dispatchEvent(new V.PointerEvent("pointerup", pointer));
    el.dispatchEvent(new V.MouseEvent("mouseup", { ...at, detail: 1 }));
    el.click();
  }
  function key(el, name) {
    const V = el.ownerDocument.defaultView || window;
    const o = { key: name, code: name, keyCode: name === "Enter" ? 13 : 27, bubbles: true, cancelable: true, composed: true };
    const go2 = el.dispatchEvent(new V.KeyboardEvent("keydown", o));
    el.dispatchEvent(new V.KeyboardEvent("keyup", o));
    return go2;
  }
  function changed(el) {
    el.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }
  function type(el, value) {
    const V = el.ownerDocument.defaultView || window;
    const proto = el.tagName === "TEXTAREA" ? V.HTMLTextAreaElement.prototype : V.HTMLInputElement.prototype;
    el.focus();
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value);
  }
  function pick(all, name, want) {
    const w = same(want);
    if (!w) return void 0;
    for (const test of [(n) => n === w, (n) => n.startsWith(w), (n) => n.includes(w)]) {
      const hits = all.filter((x) => test(same(name(x))));
      if (hits.length === 1) return hits[0];
      if (hits.length > 1) return new Set(hits.map((h) => same(name(h)))).size === 1 ? hits[0] : void 0;
    }
    return void 0;
  }
  function noChoice(want, names2) {
    const some = names2.filter(Boolean).slice(0, 15).join(", ");
    return new Error(`no single choice "${want}"` + (some ? `; there are: ${some}` : ""));
  }
  var seenOptions = /* @__PURE__ */ new WeakMap();
  function openOptions(el) {
    const holder = el.closest("[role=combobox]") || el;
    const id2 = [el, holder].map((e) => e.getAttribute("aria-controls") || e.getAttribute("aria-owns")).find(Boolean);
    const own = id2 ? el.getRootNode().getElementById?.(id2) || document.getElementById(id2) : null;
    const lists = own ? [own] : findAll("[role=listbox]").filter(visible);
    return lists.flatMap((l) => findAll("[role=option]", l)).filter((o) => visible(o) && !disabled(o));
  }
  function noteOptions(el) {
    if (el.tagName === "INPUT" || el.getAttribute("aria-expanded") !== "true") return false;
    const names2 = openOptions(el).map((o) => labelOf(o)).filter(Boolean);
    if (names2.length) seenOptions.set(el, names2);
    return names2.length > 0;
  }
  async function choose(el, want) {
    const input = el.tagName === "INPUT" && !el.readOnly ? el : null;
    const before = input?.value;
    const options = () => openOptions(el);
    if (el.getAttribute("aria-expanded") !== "true") press(el);
    if (input) {
      type(input, want);
      input.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
    }
    let found;
    for (let i = 0; i < 30 && !found; i++) {
      await wait(100);
      found = pick(options(), (o) => labelOf(o), want);
      if (!found && !input && i > 5 && options().length) break;
    }
    noteOptions(el);
    if (!found && input && !options().length) {
      changed(input);
      return;
    }
    if (!found) {
      const names2 = options().map((o) => labelOf(o));
      if (input) {
        type(input, before || "");
        changed(input);
      }
      key(el, "Escape");
      throw noChoice(want, names2);
    }
    press(found);
  }
  async function fill(el, value, enter = false) {
    if (isSecret(el)) throw new Error("this field is for a password or other secret");
    if (disabled(el)) throw new Error("this field is switched off right now");
    const he = el;
    const role = el.getAttribute("role");
    if (el.tagName === "SELECT") {
      const s = el;
      const all = Array.from(s.options).filter((o) => !o.disabled);
      const opt = all.find((o) => same(o.value) === same(value)) || pick(all, (o) => o.text, value);
      if (!opt) throw noChoice(value, all.map((o) => o.text));
      if (s.multiple) opt.selected = true;
      else s.value = opt.value;
      changed(el);
    } else if (he.type === "radio" || role === "radiogroup") {
      const all = radiosOf(el);
      const r = pick(all, (x) => labelOf(x), value);
      if (!r) throw noChoice(value, all.map((x) => labelOf(x)));
      if (!isOn(r)) press(r);
    } else if (he.type === "checkbox" || role === "checkbox" || role === "switch") {
      if (isOn(el) !== /^(true|yes|on|1|checked)$/i.test(value.trim())) press(el);
    } else if ((role === "combobox" || el.getAttribute("aria-haspopup") === "listbox" || el.parentElement?.closest("[role=combobox]")) && !(enter && el.tagName === "INPUT" && (he.type === "search" || /search/i.test(labelOf(el))))) {
      await choose(el, value);
    } else if (el.isContentEditable) {
      el.focus();
      const doc = el.ownerDocument;
      doc.getSelection()?.selectAllChildren(el);
      if (!doc.execCommand("insertText", false, value)) {
        el.textContent = value;
        changed(el);
      }
    } else {
      const before = he.value;
      type(he, value);
      if (value && !he.value) {
        type(he, before);
        const shape = {
          date: "YYYY-MM-DD",
          month: "YYYY-MM",
          time: "HH:MM",
          week: "YYYY-Www",
          "datetime-local": "YYYY-MM-DDTHH:MM",
          number: "digits only"
        };
        throw new Error(`"${value}" doesn't fit this field; use ${shape[he.type] || "another format"}`);
      }
      changed(el);
    }
    if (!enter) return;
    const form = he.form;
    if (form && !onlyLooks(form.querySelector("[type=submit], button:not([type])") || he)) {
      throw new Error("filled in, but this form changes something: press its button instead");
    }
    await settle(60, 1e3, el);
    if (key(el, "Enter") && form) form.requestSubmit();
  }
  var DISMISS = /^(×|✕|✖|x|close( (dialog|popup|window|modal|banner|this))?|dismiss)$/i;
  var DECLINE = /^(no,? thanks|not now|maybe later|skip( for now)?|cancel|got it)$/i;
  async function closeDialog() {
    const d = openDialog();
    if (!d) throw new Error("there's no popup open");
    const buttons = findAll("button, [role=button], a, input[type=button]", d).filter((b) => visible(b) && !disabled(b));
    const named = (words2) => buttons.find((b) => words2.test(labelOf(b).trim()));
    const way = named(DISMISS) || named(DECLINE);
    if (way) press(way);
    else if (d.tagName === "DIALOG") {
      if (d.dispatchEvent(new Event("cancel", { cancelable: true }))) d.close();
    } else key(d, "Escape");
    await settle(200, 2e3);
    if (openDialog() === d) throw new Error("it didn't close; it may need you to choose something");
  }
  var REGIONS = {
    table: "table, [role=table], [role=grid]",
    list: "ul, ol, [role=list], [role=listbox]",
    sidebar: "aside, nav, [role=complementary], [role=navigation]",
    menu: "nav, [role=menu], [role=navigation]"
  };
  function scrolls(el, sideways) {
    const style = (el.ownerDocument.defaultView || window).getComputedStyle(el);
    return /auto|scroll|overlay/.test(sideways ? style.overflowX : style.overflowY) && (sideways ? el.scrollWidth - el.clientWidth : el.scrollHeight - el.clientHeight) > 8;
  }
  function scroller(within, sideways) {
    const page = document.scrollingElement;
    const room = sideways ? page.scrollWidth - innerWidth : page.scrollHeight - innerHeight;
    if (!within && room > 8 && !/hidden|clip/.test(getComputedStyle(document.body).overflow)) return page;
    const area = (e) => e.clientWidth * e.clientHeight;
    const best = findAll("*", within || document.body).filter((e) => scrolls(e, sideways) && visible(e)).sort((a, b) => area(b) - area(a))[0];
    if (best) return best;
    for (let e = within?.parentElement; e; e = e.parentElement) if (scrolls(e, sideways)) return e;
    return within && room > 8 ? page : void 0;
  }
  function place(target) {
    const want = same(target).replace(/^the | (section|part|area)$/g, "");
    const d = openDialog();
    const root = d || document.body;
    if (REGIONS[want]) return findAll(REGIONS[want], root).filter(visible)[0];
    const titled = findAll("h1, h2, h3, h4, h5, h6, legend, caption, [role=heading], section[aria-label], [role=region][aria-label], th, label, button, a", root).filter(visible);
    return pick(titled, (e) => clean(e.getAttribute("aria-label") || e.textContent, 80), want);
  }
  async function scroll(to, target, little = false) {
    const named = target ? place(target) : void 0;
    if (target && !named) throw new Error(`I can't see "${target}" on this screen`);
    if (!to) {
      if (!named) throw new Error("scroll where?");
      named.scrollIntoView({ block: "start", behavior: "instant" });
      await settle(150, 1500);
      return;
    }
    const sideways = to === "left" || to === "right";
    const box = scroller(named || openDialog(), sideways);
    if (!box) throw new Error("there's nothing more to scroll here");
    const size = sideways ? box.clientWidth : Math.min(box.clientHeight, innerHeight);
    const step = size * (little ? 0.35 : 0.8);
    const before = sideways ? box.scrollLeft : box.scrollTop;
    const goal = to === "top" ? 0 : to === "bottom" ? box.scrollHeight : before + (to === "up" || to === "left" ? -step : step);
    box.scrollTo({ [sideways ? "left" : "top"]: goal, behavior: "instant" });
    if (Math.abs((sideways ? box.scrollLeft : box.scrollTop) - before) < 2) {
      throw new Error(`it's already at the ${to === "down" || to === "bottom" ? "bottom" : to === "up" ? "top" : to + " end"}`);
    }
    await settle(150, 2500);
  }

  // sdk/web/src/undo.ts
  var Undo = class {
    /** The starting point is kept by the client, so it survives the page loading again. */
    constructor(keep, recall, navigate) {
      this.keep = keep;
      this.recall = recall;
      this.navigate = navigate;
      this.steps = [];
    }
    begin() {
      this.steps = [];
      this.keep(JSON.stringify({ href: location.href, length: history.length }));
    }
    from() {
      try {
        return JSON.parse(this.recall() || "");
      } catch {
        return void 0;
      }
    }
    /** Something was done that can't be taken back. */
    never() {
      const from = this.from();
      if (from) this.keep(JSON.stringify({ ...from, final: true }));
    }
    /** How to take one change back, such as an action's own `undo`. */
    add(step) {
      this.steps.push(step);
    }
    /** Call before a field is filled in. */
    field(el, enter) {
      const input = el;
      if (el instanceof HTMLInputElement && input.type === "checkbox") {
        const was = input.checked;
        this.add(() => {
          if (input.isConnected && input.checked !== was) input.click();
        });
      } else if (el instanceof HTMLInputElement && !["radio", "password", "file"].includes(input.type) || el instanceof HTMLTextAreaElement || el instanceof HTMLSelectElement) {
        const was = input.value;
        this.add(() => input.isConnected ? fill(el, was, enter) : void 0);
      } else this.never();
    }
    /** After the command: what would take it back, or nothing. */
    finish() {
      const from = this.from(), steps = this.steps.splice(0);
      this.keep();
      if (!from || from.final || !steps.length && location.href === from.href) return void 0;
      return async () => {
        for (const step of steps.reverse()) await step();
        if (location.href === from.href) return;
        const back = history.length - from.length;
        const url = new URL(from.href);
        if (back > 0) history.go(-back);
        else if (this.navigate) this.navigate(url.pathname + url.search + url.hash);
        else location.assign(from.href);
      };
    }
  };

  // sdk/web/src/config.ts
  var TIMEOUT = 2e4;
  var SECRET2 = /pass(word|code|phrase)|(^|[_-])(pin|otp)$|[a-z](Pin|Otp)$|cvv|cvc|card[_-]?number|secret|api[_-]?key|token/;
  var MAX_ITEMS = 50;
  async function fetchConfig(url) {
    const at = new URL(url, location.href);
    if (at.origin !== location.origin) throw new Error(`the config must come from this site, not ${at.origin}`);
    const r = await fetch(at.href, { credentials: "same-origin" });
    if (!r.ok) throw new Error(`${at.pathname}: HTTP ${r.status}`);
    return await r.json();
  }
  function dig(data, path) {
    if (!path) return data;
    return path.split(".").reduce((d, k) => d !== null && typeof d === "object" && Object.prototype.hasOwnProperty.call(d, k) ? d[k] : void 0, data);
  }
  function template(text2, data) {
    return text2.replace(/\{([\w.\-]+)\}/g, (_, path) => {
      const v = dig(data, path);
      return v === void 0 || v === null ? "" : typeof v === "number" ? v.toLocaleString() : typeof v === "object" ? "" : String(v);
    });
  }
  function headerValue(text2) {
    let missing = false;
    const out = text2.replace(/\{(meta|cookie|localStorage|sessionStorage):([^}]+)\}/g, (_, from, name) => {
      let v;
      if (from === "meta") v = document.querySelector(`meta[name="${CSS.escape(name)}"]`)?.getAttribute("content");
      else if (from === "cookie") {
        const c = document.cookie.split("; ").find((x) => x.startsWith(name + "="));
        v = c && decodeURIComponent(c.slice(name.length + 1));
      } else v = (from === "localStorage" ? localStorage : sessionStorage).getItem(name);
      if (!v) missing = true;
      return v || "";
    });
    return missing ? void 0 : out;
  }
  var spec = (p) => typeof p === "string" ? { type: p } : p;
  function paramsFor(params, path = "") {
    return Object.fromEntries(Object.entries(params || {}).map(([name, p]) => {
      const { as, in: _, send: __, values, ...s } = spec(p);
      const required = s.required || holes(path).includes(name) || !!as && holes(path).includes(as);
      return [name, {
        ...s,
        ...values && !s.enum ? { type: "enum", enum: Object.keys(values) } : {},
        ...required ? { required: true } : {}
      }];
    }));
  }
  function holes(path) {
    return Array.from(path.matchAll(/\{([\w.\-]+)\}/g), (m) => m[1]);
  }
  function place2(path, params, specs = {}) {
    const rest = [];
    const inPath = {};
    for (const [name, given] of Object.entries(params)) {
      if (given === void 0 || given === null || given === "") continue;
      const s = specs[name] === void 0 ? void 0 : spec(specs[name]);
      if (!s) throw new Error(`unknown value "${name}"`);
      const key2 = s.as || name;
      const code = Object.keys(s.values || {}).find((k) => k.toLowerCase() === String(given).toLowerCase());
      const value = code !== void 0 ? s.values[code] : s.send === "number" ? Number(given) : given;
      if (s.send === "number" && !Number.isFinite(value)) throw new Error(`"${given}" isn't a number (${name})`);
      if (holes(path).includes(key2) || holes(path).includes(name)) inPath[holes(path).includes(key2) ? key2 : name] = String(value);
      else rest.push([key2, value, s.in]);
    }
    const filled = path.replace(/\{([\w.\-]+)\}/g, (_, name) => {
      const v = inPath[name];
      if (v === void 0) throw new Error(`"${name}" is needed`);
      if (/^\.{0,2}$/.test(v)) throw new Error(`"${v}" can't be a ${name}`);
      return encodeURIComponent(v);
    });
    return { path: filled, rest };
  }
  function setDeep(body, key2, value) {
    const parts = key2.split(".");
    if (parts.some((p) => p === "__proto__" || p === "constructor" || p === "prototype")) return;
    const last = parts.pop();
    let at = body;
    for (const p of parts) at = at[p] ??= {};
    at[last] = value;
  }
  function withoutSecrets(data, depth = 0) {
    if (depth > 6 || data === null || typeof data !== "object") return data;
    if (Array.isArray(data)) return data.map((d) => withoutSecrets(d, depth + 1));
    return Object.fromEntries(Object.entries(data).filter(([k]) => !SECRET2.test(k) && !SECRET2.test(k.toLowerCase())).map(([k, v]) => [k, withoutSecrets(v, depth + 1)]));
  }
  async function problem(r) {
    const known = {
      401: "you're not signed in",
      403: "you're not allowed to do that",
      404: "it wasn't found",
      429: "too many requests; try again in a moment"
    };
    let detail = "";
    try {
      const d = await r.json();
      const m = [d.message, d.detail, d.error?.message, d.error, d.title].find((x) => typeof x === "string");
      detail = String(m || "").slice(0, 200);
    } catch {
    }
    return known[r.status] || detail || `the app answered with error ${r.status}`;
  }
  var isRead = (r) => (r.method || "GET") === "GET" || r.readOnly === true;
  function applyConfig(cfg, pg, has, opts) {
    const api = cfg.api || {};
    const base = new URL((api.base || "/").replace(/\/?$/, "/"), location.href);
    async function call(req, params, specs) {
      const method = req.method || "GET";
      const { path, rest } = place2(req.path, params, specs);
      const url = new URL(path.replace(/^\/+/, ""), base);
      if (url.origin !== base.origin || !url.pathname.startsWith(base.pathname)) throw new Error("that address is outside the app's API");
      const body = {};
      let hasBody = method !== "GET" && method !== "DELETE";
      for (const [key2, value, where] of rest) {
        if (where === "query" || where !== "body" && !hasBody) url.searchParams.set(key2, String(value));
        else {
          setDeep(body, key2, value);
          hasBody = true;
        }
      }
      const headers = { Accept: "application/json", ...hasBody ? { "Content-Type": "application/json" } : {} };
      for (const [k, v] of Object.entries(api.headers || {})) {
        const h = headerValue(v);
        if (h !== void 0) headers[k] = h;
      }
      Object.assign(headers, await opts.headers?.());
      const stop = new AbortController();
      const timer = setTimeout(() => stop.abort(), TIMEOUT);
      try {
        const r = await fetch(url.href, {
          method,
          headers,
          signal: stop.signal,
          credentials: api.credentials || "same-origin",
          ...hasBody ? { body: JSON.stringify(body) } : {}
        });
        if (!r.ok) throw new Error(await problem(r));
        const text2 = await r.text();
        if (!text2) return {};
        try {
          return withoutSecrets(JSON.parse(text2));
        } catch {
          throw new Error("the app didn't answer with data");
        }
      } catch (e) {
        if (e?.name === "AbortError") throw new Error("the app took too long to answer");
        throw e instanceof TypeError ? new Error("the app couldn't be reached") : e;
      } finally {
        clearTimeout(timer);
      }
    }
    function result(data, x) {
      const part = dig(data, x.pick);
      const list = Array.isArray(part);
      const shown = list ? { count: part.length, items: part } : part;
      const small = list && part.length > MAX_ITEMS ? { count: part.length, first: part.slice(0, MAX_ITEMS) } : part;
      if (!x.say) return small ?? {};
      const say = template(x.say, list || part === null || typeof part !== "object" ? { value: part, ...list ? shown : {} } : part);
      return { say, data: small };
    }
    const each = (all, kind, fn) => {
      for (const [id2, x] of Object.entries(all || {})) {
        if (has(kind, id2)) continue;
        try {
          fn(id2, x);
        } catch (e) {
          console.error(`AirHail: ${kind} "${id2}" in the config was left out:`, e);
        }
      }
    };
    const needs = (x, what) => {
      if (!x) throw new Error(`it has no ${what}`);
    };
    each(cfg.screens, "screens", (id2, s) => {
      needs(s.path, "path");
      const shape = s.path.split("?")[0];
      const pattern = new RegExp("^" + shape.split(/\{[\w.\-]+\}/).map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("[^/?#]+") + "/?$");
      pg.screen(id2, {
        title: s.title || id2,
        group: s.group,
        description: s.description,
        keywords: s.keywords,
        params: paramsFor(s.params, s.path),
        isActive: () => pattern.test(shape.startsWith("#") ? location.hash.split("?")[0] : location.pathname),
        path: holes(shape).length ? void 0 : s.path,
        open: (given) => {
          const { path, rest } = place2(s.path, given, s.params);
          const query = new URLSearchParams(rest.map(([k, v]) => [k, String(v)])).toString();
          const to = path + (query ? (path.includes("?") ? "&" : "?") + query : "");
          const url = new URL(to, location.href);
          if (url.origin !== location.origin) throw new Error("that screen is on another site");
          if (opts.navigate) return opts.navigate(to);
          if (to.startsWith("#")) location.hash = to;
          else if (cfg.routing === "history") {
            history.pushState({}, "", to);
            window.dispatchEvent(new PopStateEvent("popstate", { state: {} }));
          } else location.assign(url.href);
        }
      });
    });
    each(cfg.search, "search", (type2, s) => {
      needs(s.request?.path, "request.path");
      needs(s.title, "title");
      if (!isRead(s.request)) throw new Error("a search may only read; set readOnly if this POST does");
      const param = s.param || holes(s.request.path)[0] || "q";
      pg.search(type2, {
        description: s.description,
        keywords: s.keywords,
        handler: async (text2) => {
          const items = dig(await call(s.request, { [param]: text2 }, { [param]: "string" }), s.items);
          if (!Array.isArray(items)) throw new Error(`the search didn't return a list; check "items" in the config`);
          return items.slice(0, 20).map((it) => ({
            title: template(s.title, it),
            subtitle: s.subtitle && template(s.subtitle, it),
            screen: s.screen,
            params: Object.fromEntries(Object.entries(s.params || {}).map(([k, v]) => {
              const whole = /^\{([\w.\-]+)\}$/.exec(v);
              return [k, whole ? dig(it, whole[1]) : template(v, it)];
            }))
          }));
        }
      });
    });
    each(cfg.queries, "queries", (id2, q) => {
      needs(q.request?.path, "request.path");
      if (!isRead(q.request)) throw new Error("a question may only read; set readOnly if this POST does");
      pg.query(id2, {
        title: q.title || id2,
        description: q.description,
        keywords: q.keywords,
        params: paramsFor(q.params, q.request.path),
        handler: async (p) => result(await call(q.request, p, q.params), q)
      });
    });
    each(cfg.actions, "actions", (id2, a) => {
      needs(a.request?.path, "request.path");
      pg.action(id2, {
        title: a.title || id2,
        description: a.description,
        keywords: a.keywords,
        params: paramsFor(a.params, a.request.path),
        risk: a.risk === "blocked" ? "blocked" : isRead(a.request) ? a.risk || "safe" : "confirm",
        // whatever the file says
        handler: async (p) => result(await call(a.request, p, a.params), a)
      });
    });
    each(cfg.tasks, "tasks", (id2, t) => {
      needs(t.request?.path, "request.path");
      pg.task(id2, {
        title: t.title || id2,
        description: t.description,
        keywords: t.keywords,
        params: paramsFor(t.params, t.request.path),
        risk: t.risk === "blocked" ? "blocked" : isRead(t.request) ? t.risk || "safe" : "confirm",
        handler: async (p, ctx) => {
          ctx.progress("Working...");
          const data = await call(t.request, p, t.params);
          const url = t.url && new URL(template(t.url, data), location.href);
          return {
            say: t.say ? template(t.say, dig(data, t.pick)) : void 0,
            ...url && /^https?:$/.test(url.protocol) ? { url: url.href } : {}
          };
        }
      });
    });
  }

  // sdk/web/src/audio.ts
  var WORKLET = `
class PgCapture extends AudioWorkletProcessor {
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) this.port.postMessage(ch.slice(0));
    return true;
  }
}
registerProcessor("pg-capture", PgCapture);
`;
  var MicStopped = class extends Error {
    constructor() {
      super(...arguments);
      this.name = "MicStopped";
    }
  };
  var Mic = class {
    /** `worklet`: address of the capture script, where pages may not run one made on the spot. */
    constructor(onChunk, worklet) {
      this.onChunk = onChunk;
      this.worklet = worklet;
      this.buffer = [];
      this.stops = 0;
      this.pos = 0;
      // resampling position
      this.muted = false;
      // e.g. while our own reply is being spoken
      this.level = 0;
    }
    get running() {
      return !!this.stream;
    }
    async start() {
      const stops = this.stops;
      while (this.opening) await this.opening.catch(() => {
      });
      if (stops !== this.stops) throw new MicStopped();
      if (this.stream) return;
      this.opening = this.open(stops).finally(() => {
        this.opening = void 0;
      });
      return this.opening;
    }
    /** `stops`: how often stop() was called before. Once more, and this recording isn't wanted. */
    async open(stops) {
      const load = async (ctx2) => {
        const url = this.worklet || URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
        try {
          await ctx2.audioWorklet.addModule(url);
        } finally {
          if (!this.worklet) URL.revokeObjectURL(url);
        }
        return ctx2;
      };
      let ctx = new AudioContext({ sampleRate: 16e3 });
      let stream, src;
      try {
        await load(ctx);
        stream = await navigator.mediaDevices.getUserMedia({ audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1
        } });
        try {
          src = ctx.createMediaStreamSource(stream);
        } catch {
          ctx.close().catch(() => {
          });
          ctx = await load(new AudioContext());
          src = ctx.createMediaStreamSource(stream);
        }
        if (ctx.state === "suspended") {
          await Promise.race([ctx.resume(), new Promise((r) => setTimeout(r, 1e3))]);
          if (ctx.state !== "running") {
            const c = ctx, go2 = () => {
              if (c.state !== "closed") c.resume().catch(() => {
              });
            };
            for (const e of ["pointerdown", "keydown"]) window.addEventListener(e, go2, { once: true });
          }
        }
        if (stops !== this.stops) throw new MicStopped();
      } catch (e) {
        stream?.getTracks().forEach((t) => t.stop());
        ctx.close().catch(() => {
        });
        throw e;
      }
      this.ctx = ctx;
      this.stream = stream;
      this.node = new AudioWorkletNode(this.ctx, "pg-capture");
      const ratio = this.ctx.sampleRate / 16e3;
      this.node.port.onmessage = (e) => {
        const input = e.data;
        let peak = 0;
        while (this.pos + ratio <= input.length) {
          const a = Math.floor(this.pos), b = Math.floor(this.pos + ratio);
          let sum = 0;
          for (let i = a; i < b; i++) sum += input[i];
          const v = sum / Math.max(1, b - a);
          peak = Math.max(peak, Math.abs(v));
          this.buffer.push(v);
          this.pos += ratio;
        }
        this.pos -= input.length;
        this.level = Math.min(1, peak * 4);
        if (this.buffer.length >= 1600) {
          const pcm = new Int16Array(this.buffer.length);
          for (let i = 0; i < pcm.length; i++) {
            const s = this.muted ? 0 : Math.max(-1, Math.min(1, this.buffer[i]));
            pcm[i] = s < 0 ? s * 32768 : s * 32767;
          }
          this.buffer = [];
          this.onChunk(pcm.buffer);
        }
      };
      src.connect(this.node);
    }
    stop() {
      this.stops++;
      this.node?.disconnect();
      this.stream?.getTracks().forEach((t) => t.stop());
      this.ctx?.close().catch(() => {
      });
      this.stream = void 0;
      this.ctx = void 0;
      this.node = void 0;
      this.buffer = [];
      this.pos = 0;
      this.level = 0;
    }
  };
  var Voice = class {
    constructor(lang) {
      this.lang = lang;
    }
    get available() {
      return typeof speechSynthesis !== "undefined";
    }
    get speaking() {
      return this.available && (speechSynthesis.speaking || speechSynthesis.pending);
    }
    say(text2, rate = 1.05) {
      if (!this.available || !text2) return Promise.resolve();
      return new Promise((resolve) => {
        const u = new SpeechSynthesisUtterance(text2.slice(0, 300));
        if (this.lang) u.lang = this.lang;
        u.rate = rate;
        u.onend = u.onerror = () => resolve();
        speechSynthesis.cancel();
        speechSynthesis.speak(u);
        setTimeout(resolve, 15e3);
      });
    }
    stop() {
      if (this.available) speechSynthesis.cancel();
    }
  };
  function browserRecognizer(lang, onPartial) {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) return Promise.reject(new Error("this browser has no speech recognition"));
    return new Promise((resolve, reject) => {
      const rec = new SR();
      rec.lang = lang || navigator.language || "en-US";
      rec.interimResults = true;
      rec.maxAlternatives = 1;
      let final = "";
      rec.onresult = (e) => {
        let interim = "";
        for (let i = e.resultIndex; i < e.results.length; i++) {
          if (e.results[i].isFinal) final += e.results[i][0].transcript;
          else interim += e.results[i][0].transcript;
        }
        onPartial((final + interim).trim());
      };
      rec.onerror = (e) => e.error === "no-speech" ? resolve("") : reject(new Error(e.error));
      rec.onend = () => resolve(final.trim());
      rec.start();
    });
  }

  // sdk/web/src/discover.ts
  var DEFAULT_SELECTOR = "nav a[href], aside a[href], [role=navigation] a[href], [data-pg-nav] a[href], [role=menubar] a[href], [role=menu] a[href], [role=tablist] a[href]";
  function text(el) {
    return (el?.textContent || "").replace(/\s+/g, " ").trim();
  }
  function slug(s) {
    const words2 = s.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim().split(" ").filter(Boolean);
    const id2 = words2.map((w, i) => i ? w[0].toUpperCase() + w.slice(1) : w).join("");
    return /^[a-z]/.test(id2) ? id2 : "screen" + id2;
  }
  function groupOf(link, root) {
    let el = link.parentElement;
    while (el && el !== root && el !== document.body) {
      const label = el.getAttribute("data-pg-group") || el.getAttribute("aria-label");
      if (label) return label.trim();
      const head = Array.from(el.children).find((c) => c !== link && !c.contains(link) && /^(SPAN|STRONG|B|H\d|SUMMARY|BUTTON|P|DIV)$/.test(c.tagName) && text(c).length > 0 && text(c).length < 40);
      if (head && el.querySelector("a") !== null && el.tagName !== "NAV") return text(head);
      el = el.parentElement;
    }
    return "";
  }
  function discoverScreens(selector) {
    const out = [];
    const seen = /* @__PURE__ */ new Set();
    document.querySelectorAll(selector || DEFAULT_SELECTOR).forEach((a) => {
      if (a.closest("[data-pg-ignore],[data-airhail-widget]")) return;
      const href = a.getAttribute("href") || "";
      if (!href || href === "#" || href.startsWith("javascript:") || href.startsWith("mailto:")) return;
      if (a.origin && a.origin !== location.origin) return;
      const title = (textOf(a, 80) || text(a) || a.getAttribute("aria-label") || a.title || "").replace(/\b\d+\+? (new|unread) ([a-z]+ )?(notifications?|messages?|invitations?|updates?)\b|\(\d+\+?\)|^\d+\+? (?=\D)|(?<=\D) \d+\+?$/gi, "").replace(/\s+/g, " ").trim();
      if (!title || title.length > 60) return;
      const root = a.closest("nav, aside, [role=navigation], [data-pg-nav]");
      const group = groupOf(a, root);
      let id2 = a.dataset.pgScreen || slug(group && !title.toLowerCase().includes(group.toLowerCase()) ? `${group} ${title}` : title);
      while (seen.has(id2)) id2 += "2";
      seen.add(id2);
      const keywords = (a.dataset.pgKeywords || "").split(",").map((k) => k.trim()).filter(Boolean);
      out.push({ id: id2, title, group, keywords, href, link: a });
    });
    return out;
  }

  // sdk/web/src/learn.ts
  var TYPES = /^(select|choice|radio|checkbox|search|text|date|number)$/;
  var LOOK = /\b(search|find|filters?|show|go)\b/i;
  var CHANGING = /\b(add|save|create|submit|update|send|post|delete|remove|book|approve|reject|assign|pay|invite|upload|import)\b/i;
  var NOT_A_FILTER = /\b(actions?|assign|move|change|set|bulk|export|sort|order by|per page|page size|rows|language|theme|write|notes?|comments?|message|reply|new)\b/i;
  var EMPTY = /^(|-+|any( .*)?|all( .*)?|none|select.*|choose.*|everything|everyone)$/i;
  var MAX_OPTIONS = 30;
  function pathKey(href) {
    const u = new URL(href, location.href);
    const path = u.pathname.replace(/\/(index\.\w+)?$/, "") || "/";
    return /^#!?\//.test(u.hash) ? path + u.hash.split("?")[0].replace(/\/$/, "") : path;
  }
  function id(label) {
    const words2 = label.toLowerCase().replace(/\b(show|only|include|by|a|an|the)\b/g, " ").replace(/[^a-z0-9]+/g, " ").trim().split(" ").filter(Boolean);
    const s = words2.map((w, i) => i ? w[0].toUpperCase() + w.slice(1) : w).join("");
    return /^[a-z]/.test(s) ? s.slice(0, 40) : "";
  }
  function buttonsNear(el, table) {
    for (let box = el.parentElement; box && !(table && box.contains(table)); box = box.parentElement) {
      const all = Array.from(box.querySelectorAll("button, input[type=submit], input[type=button], [role=button]")).filter((b) => b !== el && !b.contains(el) && b.getAttribute("aria-haspopup") !== "listbox");
      if (all.length) return all;
    }
    return [];
  }
  function findFilters(ctx = readContext()) {
    const found = [];
    let button;
    if (ctx.dialog) return { found };
    const table = Array.from(document.querySelectorAll("table, [role=table], [role=grid]")).find((t) => t.querySelector("th, [role=columnheader]"));
    const columns = new Set((ctx.tables || []).flatMap((t) => t.columns).map((c) => c.toLowerCase()).filter(Boolean));
    const cells = new Set((ctx.tables || []).flatMap((t) => t.rows.flat()).map((c) => c.toLowerCase()));
    for (const f of ctx.fields || []) {
      const el = byRef(f.ref);
      if (!el || el.ownerDocument !== document || f.at || !TYPES.test(f.type) || f.value === void 0 || !f.label) continue;
      if (el.closest("nav, aside, header, footer, [role=navigation], [role=banner]") || NOT_A_FILTER.test(f.label)) continue;
      const options = f.options?.length ? f.options : seenOptions.get(el);
      if (options?.some((o) => CHANGING.test(o))) continue;
      const form = el.form;
      let near;
      if (form) {
        near = Array.from(form.querySelectorAll("button:not([type=button]):not([type=reset]), input[type=submit]"));
        const method = (form.getAttribute("method") || "").toLowerCase();
        if (method === "post" || near.some((b) => CHANGING.test(labelOf(b)))) continue;
        if (method !== "get" && !form.closest("[role=search], search") && !near.some((b) => LOOK.test(labelOf(b)))) continue;
        near = near.slice(0, 1);
      } else {
        if (!table || !(el.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING)) continue;
        near = buttonsNear(el, table);
        if (near.some((b) => CHANGING.test(labelOf(b)))) continue;
        near = near.filter((b) => LOOK.test(labelOf(b)));
        const known = columns.has(f.label.toLowerCase()) || !!options?.some((o) => EMPTY.test(o) || cells.has(o.toLowerCase()));
        if (/^(select|choice|radio)$/.test(f.type) ? !known : f.type === "checkbox" ? !/\b(only|show|include)\b/i.test(f.label) : f.type !== "search" && (!!f.value || !(known || LOOK.test(f.label) || f.type === "date"))) continue;
      }
      button = button || near[0];
      found.push({ el, value: f.value, filter: describe(f.label, f.type, options) });
    }
    const ends = (re) => found.filter((x) => x.filter.type === "date" && re.test(x.filter.label));
    const from = ends(/\b(from|start|since|after)\b/i);
    const to = ends(/\b(to|end|until|till)\b/i).filter((x) => !from.includes(x));
    const pair = from.length === 1 && to.length === 1;
    if (pair) {
      from[0].filter.param = "from";
      to[0].filter.param = "to";
    }
    for (const x of found) {
      if (x.filter.type === "date" && !(pair && (x === from[0] || x === to[0])) && /\b(from|start|since|after|to|end|until|till|by|before)\b/i.test(x.filter.label)) x.filter.match = "model";
    }
    const used = /* @__PURE__ */ new Set();
    found.forEach((x, i) => {
      let p = x.filter.param || `filter${i + 1}`;
      while (used.has(p)) p += "2";
      used.add(p);
      x.filter.param = p;
    });
    return { found, button };
  }
  function describe(label, field, options) {
    const f = { param: id(label), label, field, type: "string" };
    const values = (options || []).filter((o) => !EMPTY.test(o) && o.length <= 40);
    if (values.length && values.length <= MAX_OPTIONS && field !== "checkbox") {
      f.type = "enum";
      f.enum = values;
    } else if (/^(select|choice|radio)$/.test(field)) f.match = "model";
    else if (field === "checkbox") {
      f.type = "boolean";
      if (/\b(hide|exclude|without|not)\b/i.test(label)) f.match = "model";
    } else if (field === "date" || field === "number") f.type = field;
    else if (field === "search" || LOOK.test(label)) f.match = "search";
    return f;
  }
  function paramsOf(s) {
    return Object.fromEntries(s.filters.map((f) => [f.param, {
      type: f.type,
      ...f.enum ? { enum: f.enum } : {},
      ...f.match ? { match: f.match } : {},
      description: f.match === "search" ? `${f.label} (free text search)` : f.label
    }]));
  }
  function merge(old, now) {
    if (!old) return now;
    return { ...now, filters: now.filters.map((f) => {
      const was = old.filters.find((o) => o.label === f.label && o.field === f.field);
      return was?.enum && !f.enum ? { ...f, type: "enum", enum: was.enum, match: void 0 } : f;
    }) };
  }
  var same2 = (a, b) => a.trim().toLowerCase() === b.trim().toLowerCase();
  async function applyFilters(screen, params, initial) {
    const wanted = Object.entries(params).map(([k, v]) => {
      const f = screen.filters.find((x) => x.param === k);
      if (!f) throw new Error(`this screen has no filter "${k}"`);
      return { f, value: typeof v === "boolean" ? v ? "on" : "off" : String(v ?? "") };
    });
    const { found, button } = findFilters();
    for (const w of wanted) {
      if (!found.some((x) => x.filter.label === w.f.label)) throw new Error(`the filter "${w.f.label}" isn't there any more`);
    }
    let last;
    for (const x of found) {
      const given = wanted.find((w) => w.f.label === x.filter.label);
      const target = given ? given.value : initial.get(x.filter.label);
      if (target === void 0 || same2(target, x.value)) continue;
      if (!x.el.isConnected) throw new Error(`the filter "${x.filter.label}" changed while it was being set`);
      await fill(x.el, target);
      await settle(60, 1500, x.el);
      last = x.el;
    }
    if (!last) return;
    if (button?.isConnected) press(button);
    else if (last.form) last.form.requestSubmit();
  }
  function learnScreen(path, title) {
    const { found } = findFilters();
    return {
      values: new Map(found.map((x) => [x.filter.label, x.value])),
      screen: found.length ? { path, title: clean(title), filters: found.map((x) => x.filter) } : void 0
    };
  }

  // sdk/web/src/ui.ts
  var MIC = `<svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor"><path d="M12 14a3 3 0 0 0 3-3V5a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-3.08A7 7 0 0 0 19 11h-2z"/></svg>`;
  var CSS2 = (accent) => `
:host { all: initial; }
* { box-sizing: border-box; font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
.wrap { position: fixed; bottom: 20px; z-index: 2147483647; display: flex; flex-direction: column; gap: 10px; }
.wrap.right { right: 20px; align-items: flex-end; } .wrap.left { left: 20px; align-items: flex-start; }
.fab { width: 56px; height: 56px; border-radius: 50%; border: none; cursor: pointer; color: #fff;
  background: ${accent}; box-shadow: 0 6px 20px rgba(0,0,0,.25); display: grid; place-items: center;
  position: relative; transition: transform .15s, background .2s; }
.fab:hover { transform: scale(1.06); }
.fab .ring { position: absolute; inset: -6px; border-radius: 50%; border: 3px solid transparent; transition: border-color .1s, inset .08s; pointer-events: none; }
.fab.listening { background: #dc2626; } .fab.listening .ring { border-color: rgba(220,38,38,.45); }
.fab.standby { background: #7c3aed; } .fab.thinking { background: #2563eb; }
.fab.thinking::after { content: ""; position: absolute; inset: -4px; border-radius: 50%; border: 3px solid transparent; border-top-color: #93c5fd; animation: spin .8s linear infinite; }
.fab.offline { background: #6b7280; }
@keyframes spin { to { transform: rotate(360deg); } }
.panel { width: 380px; max-width: calc(100vw - 40px); background: #fff; color: #111827; border-radius: 14px;
  box-shadow: 0 12px 40px rgba(0,0,0,.22); overflow: hidden; display: none; border: 1px solid #e5e7eb; }
.panel.open { display: block; }
.head { display: flex; align-items: center; justify-content: space-between; padding: 10px 14px; background: #f9fafb; border-bottom: 1px solid #eef0f3; font-size: 13px; }
.head b { font-size: 14px; } .head select { font-size: 12px; border: 1px solid #d1d5db; border-radius: 6px; padding: 2px 4px; background: #fff; }
.status { padding: 8px 14px; font-size: 13px; color: #4b5563; min-height: 34px; display: flex; gap: 8px; align-items: center; }
.dot { width: 8px; height: 8px; border-radius: 50%; background: #9ca3af; flex: none; }
.dot.listening { background: #dc2626; animation: pulse 1s infinite; } .dot.thinking { background: #2563eb; animation: pulse .7s infinite; }
.dot.standby { background: #7c3aed; } .dot.idle { background: #10b981; } .dot.offline { background: #6b7280; }
@keyframes pulse { 50% { opacity: .3; } }
.wake { display: flex; gap: 8px; align-items: center; padding: 0 14px 8px; font-size: 12px; color: #4b5563; } .wake[hidden] { display: none; }
.wake input { flex: 1; min-width: 0; font-size: 13px; border: 1px solid #d1d5db; border-radius: 6px; padding: 4px 8px; }
.log { max-height: 220px; overflow-y: auto; padding: 0 14px; font-size: 13px; }
.msg { margin: 6px 0; line-height: 1.35; } .msg.you { color: #374151; } .msg.you::before { content: "You: "; color: #9ca3af; }
.msg.bot { color: #111827; } .msg.bot::before { content: "\u2192 "; color: ${accent}; font-weight: 700; } .msg.bad { color: #b91c1c; }
.msg .meta { color: #9ca3af; font-size: 11px; margin-left: 4px; }
.tools { display: flex; gap: 6px; align-items: center; }
.tool { font-size: 12px; border: 1px solid #d1d5db; border-radius: 6px; background: #fff; color: #374151; padding: 2px 8px; cursor: pointer; }
.tool:hover { border-color: ${accent}; color: ${accent}; }
.after { margin: -2px 0 6px 16px; display: flex; gap: 10px; }
.after button { border: none; background: none; padding: 0; font-size: 11px; color: #6b7280; text-decoration: underline; cursor: pointer; }
.after button:disabled { text-decoration: none; cursor: default; }
.box.results .list { max-height: 190px; overflow-y: auto; }
.examples { padding: 4px 14px 8px; display: flex; flex-wrap: wrap; gap: 6px; }
.chip { font-size: 12px; border: 1px solid #e5e7eb; background: #f9fafb; border-radius: 999px; padding: 4px 10px; cursor: pointer; color: #374151; }
.chip:hover { border-color: ${accent}; color: ${accent}; }
.box { margin: 8px 14px; padding: 10px; border-radius: 10px; background: #fffbeb; border: 1px solid #fde68a; font-size: 13px; }
.box.results { background: #f8fafc; border-color: #e2e8f0; }
.box .q { margin-bottom: 8px; font-weight: 600; }
.box button { margin-right: 6px; margin-top: 4px; }
.btn { border: none; border-radius: 8px; padding: 6px 12px; font-size: 13px; cursor: pointer; background: ${accent}; color: #fff; }
.btn.ghost { background: #e5e7eb; color: #111827; }
.item { display: block; width: 100%; text-align: left; border: 1px solid #e5e7eb; background: #fff; border-radius: 8px; padding: 6px 8px; margin: 4px 0; cursor: pointer; font-size: 13px; }
.item:hover { border-color: ${accent}; } .item small { color: #6b7280; display: block; }
.row { display: flex; gap: 6px; padding: 10px 14px 12px; border-top: 1px solid #eef0f3; }
.row input { flex: 1; border: 1px solid #d1d5db; border-radius: 8px; padding: 8px 10px; font-size: 14px; outline: none; }
.row input:focus { border-color: ${accent}; box-shadow: 0 0 0 3px rgba(37,99,235,.12); }
.row .mic { width: 38px; padding: 0; display: grid; place-items: center; }
.row .mic.on { background: #dc2626; }
.tasks { padding: 0 14px 6px; font-size: 12px; }
.task { display: flex; justify-content: space-between; gap: 8px; padding: 6px 8px; border-radius: 8px; background: #f0f9ff; margin: 4px 0; border: 1px solid #e0f2fe; }
.task.done { background: #f0fdf4; border-color: #dcfce7; } .task.failed { background: #fef2f2; border-color: #fee2e2; }
.task a { color: ${accent}; }
.toasts { display: flex; flex-direction: column; gap: 6px; align-items: inherit; }
.toast { background: #111827; color: #fff; font-size: 13px; padding: 8px 12px; border-radius: 10px; max-width: 340px; box-shadow: 0 6px 20px rgba(0,0,0,.2); }
.toast a { color: #93c5fd; }
.group { font-size: 11px; color: #6b7280; text-transform: uppercase; letter-spacing: .04em; margin: 6px 0 2px; }
.set { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin: 6px 0; }
.set select, .key { font-size: 12px; border: 1px solid #d1d5db; border-radius: 6px; background: #fff; color: #111827; padding: 3px 8px; }
.key { cursor: pointer; min-width: 110px; } .note { font-size: 12px; color: #b91c1c; min-height: 15px; }
.settings button.off { margin: 0; padding: 3px 8px; }
.hint { font-size: 11px; color: #9ca3af; padding: 0 14px 8px; }
`;
  var keyName = (spec2) => spec2.split("+").map((k) => k.length === 1 ? k.toUpperCase() : k[0].toUpperCase() + k.slice(1)).join("+");
  var SPEEDS = [[0.8, "Slow"], [1.05, "Normal"], [1.3, "Fast"], [1.6, "Very fast"]];
  var STATUS = {
    connecting: "Connecting...",
    idle: "Ready",
    listening: "Listening...",
    standby: "Waiting for your wake word",
    thinking: "Working...",
    offline: "Offline - retrying"
  };
  var Widget = class {
    constructor(opts, on) {
      this.opts = opts;
      this.on = on;
      this.$ = (sel) => this.root.querySelector(sel);
      this.due = 0;
      this.watch = new MutationObserver(() => {
        this.due ||= window.setTimeout(() => {
          this.due = 0;
          this.rehome();
        }, 60);
      });
      this.greeted = false;
      /** True while a new shortcut is being pressed, so the old ones keep quiet. */
      this.recording = false;
      this.host = document.createElement("div");
      this.host.setAttribute(WIDGET_ATTR, "panel");
      this.root = this.host.attachShadow({ mode: opts.guarded ? "closed" : "open" });
      const side = opts.position === "bottom-left" ? "left" : "right";
      this.root.innerHTML = `<style>${CSS2(opts.accent)}</style>
      <div class="wrap ${side}">
        <div class="toasts"></div>
        <div class="panel" role="dialog" aria-label="Voice commands">
          <div class="head"><b></b>
            <span class="tools"><button class="tool past" title="Earlier commands">History</button>
            <button class="tool help" title="What can I say?" aria-label="What can I say?">?</button>
            <button class="tool gear" title="Settings" aria-label="Settings">&#9881;</button>
            <select class="mode" aria-label="Listening mode" ${opts.voice ? "" : "hidden"}>
              <option value="push">Push to talk</option>
              <option value="after-task">Hands-free</option>
              <option value="continuous">Keep listening (no wake word)</option>
              ${opts.always ? '<option value="always">Wake word, always listening</option>' : ""}
            </select></span></div>
          <div class="status"><span class="dot"></span><span class="text">Connecting...</span></div>
          <label class="wake" hidden>Wake words <input type="text" maxlength="200" placeholder="Hey Acme"></label>
          <div class="log" aria-live="polite"></div>
          <div class="examples"></div>
          <div class="slot"></div>
          <div class="tasks"></div>
          <div class="row">
            <input type="text" placeholder="Ask or tell me what to open..." aria-label="Command">
            <button class="btn send" title="Run">Go</button>
            <button class="btn mic" title="Speak" ${opts.voice ? "" : "hidden"}>${MIC}</button>
          </div>
          <div class="hint"></div>
        </div>
        <button class="fab" title="Voice commands" aria-label="Voice commands">${MIC}<span class="ring"></span></button>
      </div>`;
      this.$(".head b").textContent = opts.appName;
      this.$(".mode").value = opts.mode;
      this.$(".hint").textContent = opts.shortcutHint;
      const wake = this.$(".wake input");
      this.setWake(opts.wake || "");
      this.setMode(opts.mode);
      wake.onchange = () => this.on.wake(wake.value);
      wake.addEventListener("keydown", (e) => {
        e.stopPropagation();
        if (e.key === "Enter") wake.blur();
      });
      const ex = this.$(".examples");
      for (const e of opts.examples.slice(0, 4)) {
        const c = document.createElement("button");
        c.className = "chip";
        c.textContent = e;
        c.onclick = () => this.on.submit(e);
        ex.appendChild(c);
      }
      this.$(".help").onclick = () => this.on.help();
      this.$(".past").onclick = () => this.showPast();
      this.$(".gear").onclick = () => this.showSettings();
      const input = this.$(".row input");
      let back = -1;
      const send = () => {
        const t = input.value.trim();
        if (t) {
          input.value = "";
          this.on.submit(t);
        }
      };
      input.addEventListener("keydown", (e) => {
        e.stopPropagation();
        if (e.key === "Enter") {
          back = -1;
          send();
        }
        if (e.key === "ArrowUp" || e.key === "ArrowDown") {
          const past = this.on.history();
          back = Math.max(-1, Math.min(past.length - 1, back + (e.key === "ArrowUp" ? 1 : -1)));
          input.value = back < 0 ? "" : past[back];
          e.preventDefault();
        }
        if (e.key === "Escape") {
          e.preventDefault();
          this.close();
        }
      });
      this.$(".send").onclick = send;
      this.$(".row .mic").onclick = () => this.on.mic();
      this.$(".fab").onclick = () => {
        if (opts.voice) this.on.mic();
        this.open();
      };
      this.$(".fab").addEventListener("contextmenu", (e) => {
        e.preventDefault();
        this.toggle();
      });
      this.$(".mode").onchange = (e) => this.on.mode(e.target.value);
      for (const type2 of ["click", "pointerdown", "pointerup", "mousedown", "mouseup", "focusin", "focusout"]) {
        this.host.addEventListener(type2, (e) => e.stopPropagation());
      }
      if (typeof this.host.showPopover === "function") {
        this.host.popover = "manual";
        this.host.style.cssText = "position:fixed;inset:auto;width:0;height:0;margin:0;padding:0;border:0;background:transparent;overflow:visible";
      }
      this.rehome();
      this.watch.observe(document.documentElement, {
        childList: true,
        subtree: true,
        attributes: true,
        attributeFilter: ["open", "aria-modal", "role", "style", "class", "hidden", "aria-hidden", "inert"]
      });
    }
    /** A popup that blocks the page must not block the panel: while one is open, live inside it. */
    rehome() {
      this.host.removeAttribute("inert");
      this.host.removeAttribute("aria-hidden");
      const home = openDialog() || document.body;
      if (this.host.parentElement === home) return;
      const typing = this.root.activeElement;
      home.appendChild(this.host);
      if (this.host.popover) this.host.showPopover();
      typing?.focus();
    }
    open() {
      this.$(".panel").classList.add("open");
      if (!this.greeted) {
        this.greeted = true;
        if (this.on.firstTime()) this.tour();
      }
    }
    tour(step = 0) {
      if (this.confirming) return;
      const steps = [
        ["New here?", `Press the microphone or type what you need, such as "open" and a screen's name.`],
        ["You stay in control", 'Anything that changes data asks you first. Afterwards you may see Undo, and "That was wrong" tells us a reply missed. Esc stops.'],
        ["Make it yours", "The gear button turns spoken replies on or off, sets their speed and changes the shortcuts. The ? button shows what you can say on each screen."]
      ];
      const last = step === steps.length - 1;
      const box = document.createElement("div");
      box.className = "box results tour";
      box.innerHTML = `<div class="q"></div><div class="body"></div>
      <button class="btn ${last ? "show" : "next"}">${last ? "What can I say?" : "Next"}</button>
      <button class="btn ghost shut">Got it</button>`;
      box.querySelector(".q").textContent = `${steps[step][0]} (${step + 1} of ${steps.length})`;
      box.querySelector(".body").textContent = steps[step][1];
      box.querySelector(".btn").onclick = () => last ? this.on.help() : this.tour(step + 1);
      box.querySelector(".shut").onclick = () => this.slot(null);
      this.slot(box);
    }
    setHint(text2) {
      this.$(".hint").textContent = text2;
    }
    showSettings() {
      if (this.confirming) return;
      const now = this.on.settings();
      const box = document.createElement("div");
      box.className = "box results settings";
      box.innerHTML = `<div class="q">Settings</div>
      <label class="set">Read replies aloud <input type="checkbox" class="aloud"></label>
      <label class="set">Speaking speed <select class="rate"></select></label>
      <div class="keys"></div><div class="note" role="status"></div>
      <button class="btn ghost reset">Reset shortcuts</button><button class="btn ghost shut">Close</button>`;
      const aloud = box.querySelector(".aloud");
      aloud.checked = now.aloud;
      aloud.onchange = () => this.on.change({ aloud: aloud.checked });
      const rate = box.querySelector(".rate");
      for (const [value, label] of SPEEDS) rate.add(new Option(label, String(value), false, value === now.rate));
      rate.onchange = () => this.on.change({ rate: Number(rate.value) });
      const note = box.querySelector(".note");
      const keys = box.querySelector(".keys");
      for (const [name, label] of [["panel", "Open the panel"], ["talk", "Talk"]]) {
        if (now[name] === false) continue;
        const row = document.createElement("div");
        row.className = "set";
        row.innerHTML = `<span></span><span><button class="key key-${name}"></button> <button class="btn ghost off">Off</button></span>`;
        row.querySelector("span").textContent = label;
        const key2 = row.querySelector(".key");
        key2.setAttribute("aria-label", `Change the shortcut: ${label}`);
        const show = () => {
          const spec2 = this.on.settings()[name];
          key2.textContent = spec2 ? keyName(spec2) : "Off";
        };
        const stop = () => {
          this.recording = false;
          show();
        };
        key2.onclick = () => {
          this.recording = true;
          note.textContent = "";
          key2.textContent = "Press the keys...";
        };
        key2.onblur = stop;
        key2.addEventListener("keyup", (e) => e.preventDefault());
        key2.addEventListener("keydown", (e) => {
          if (!this.recording) return;
          e.preventDefault();
          e.stopPropagation();
          if (["Control", "Shift", "Alt", "Meta"].includes(e.key)) return;
          if (e.key === "Escape") return stop();
          const k = e.code === "Space" ? "space" : e.key.toLowerCase();
          const spec2 = [e.ctrlKey && "ctrl", e.altKey && "alt", e.shiftKey && "shift", e.metaKey && "meta", k].filter(Boolean).join("+");
          const other = this.on.settings()[name === "panel" ? "talk" : "panel"];
          if (k === "+" || !(e.ctrlKey || e.altKey || e.metaKey || /^f\d+$/.test(k))) {
            note.textContent = "Use Ctrl or Alt with another key, or a function key.";
            return;
          }
          if (spec2 === other) {
            note.textContent = "That shortcut is already used.";
            return;
          }
          this.on.change({ [name]: spec2 });
          note.textContent = "";
          stop();
        });
        row.querySelector(".off").onclick = () => {
          this.on.change({ [name]: "" });
          show();
        };
        keys.appendChild(row);
        show();
      }
      const reset = box.querySelector(".reset");
      reset.hidden = !keys.children.length;
      reset.onclick = () => {
        this.on.resetKeys();
        this.showSettings();
      };
      box.querySelector(".shut").onclick = () => {
        this.recording = false;
        this.slot(null);
      };
      this.slot(box);
    }
    close() {
      this.$(".panel").classList.remove("open");
    }
    toggle() {
      this.isOpen ? this.close() : this.open();
    }
    get isOpen() {
      return this.$(".panel").classList.contains("open");
    }
    /** Open, and the person is typing in it. */
    get inUse() {
      return this.isOpen && this.root.activeElement === this.$(".row input");
    }
    focusInput() {
      this.open();
      this.$(".row input").focus();
    }
    setMode(m) {
      this.$(".mode").value = m;
      this.$(".wake").hidden = m !== "always" || this.opts.wake === void 0;
    }
    setWake(words2) {
      this.$(".wake input").value = words2;
    }
    setState(state, detail) {
      const fab = this.$(".fab");
      fab.className = "fab " + state;
      this.$(".dot").className = "dot " + state;
      this.$(".status .text").textContent = detail || STATUS[state];
      this.$(".row .mic").classList.toggle("on", state === "listening");
    }
    setLevel(level) {
      const ring = this.$(".fab .ring");
      ring.style.inset = `${-6 - Math.round(level * 10)}px`;
    }
    setStatus(text2) {
      this.$(".status .text").textContent = text2;
    }
    addMsg(cls, text2, meta) {
      const log = this.$(".log");
      const d = document.createElement("div");
      d.className = "msg " + cls;
      d.textContent = text2;
      if (meta) {
        const m = document.createElement("span");
        m.className = "meta";
        m.textContent = meta;
        d.appendChild(m);
      }
      log.appendChild(d);
      while (log.children.length > 12) log.firstElementChild?.remove();
      log.scrollTop = log.scrollHeight;
      this.$(".examples").style.display = "none";
    }
    addUser(text2) {
      this.addMsg("you", text2);
    }
    addReply(text2, ok = true, meta, then) {
      this.addMsg(ok ? "bot" : "bot bad", text2, meta);
      if (!then?.undo && !then?.wrong) return;
      const row = document.createElement("div");
      row.className = "after";
      const button = (cls, label, click) => {
        const b = document.createElement("button");
        b.className = cls;
        b.textContent = label;
        b.onclick = () => click(b);
        row.appendChild(b);
      };
      const { undo, wrong } = then;
      if (undo) button("undo", "Undo", (b) => {
        b.remove();
        undo();
      });
      if (wrong) button("wrong", "That was wrong", (b) => {
        b.disabled = true;
        b.textContent = "Noted, thank you";
        wrong();
      });
      const log = this.$(".log");
      log.appendChild(row);
      log.scrollTop = log.scrollHeight;
    }
    /** Only the last command can be undone. */
    dropUndo() {
      this.root.querySelectorAll(".after .undo").forEach((b) => b.remove());
    }
    showList(title, empty, items) {
      if (this.confirming) return;
      this.open();
      const box = document.createElement("div");
      box.className = "box results";
      box.innerHTML = `<div class="q"></div><div class="list"></div><button class="btn ghost shut">Close</button>`;
      box.querySelector(".q").textContent = items.length ? title : empty;
      const list = box.querySelector(".list");
      let group = "";
      for (const it of items) {
        if (it.group && it.group !== group) {
          const head = document.createElement("div");
          head.className = "group";
          head.textContent = group = it.group;
          list.appendChild(head);
        }
        const b = document.createElement("button");
        b.className = "item";
        b.textContent = it.label;
        b.onclick = () => {
          this.slot(null);
          it.click();
        };
        list.appendChild(b);
      }
      box.querySelector(".shut").onclick = () => this.slot(null);
      this.slot(box);
    }
    /** `run`: complete as it is. Otherwise it goes into the box, to be finished. */
    showHelp(items) {
      this.showList("You can say, or type:", "Ask for any screen by its name.", items.map((it) => ({ label: it.label, group: it.group, click: () => it.run ? this.on.submit(it.text) : this.suggest(it.text, false) })));
    }
    showPast() {
      this.showList(
        "Asked in this tab:",
        "Nothing asked in this tab yet.",
        this.on.history().map((t) => ({ label: t, click: () => this.on.submit(t) }))
      );
    }
    slot(el) {
      this.recording = false;
      const s = this.$(".slot");
      s.innerHTML = "";
      if (el) s.appendChild(el);
    }
    confirm(question2) {
      this.open();
      const box = document.createElement("div");
      box.className = "box";
      box.innerHTML = `<div class="q"></div><button class="btn yes">Yes, do it</button><button class="btn ghost no">No</button>`;
      box.querySelector(".q").textContent = question2;
      this.slot(box);
      return new Promise((resolve) => {
        this.confirmResolve = (yes) => {
          this.confirmResolve = void 0;
          this.slot(null);
          resolve(yes);
        };
        box.querySelector(".yes").onclick = () => this.confirmResolve?.(true);
        box.querySelector(".no").onclick = () => this.confirmResolve?.(false);
      });
    }
    get confirming() {
      return !!this.confirmResolve;
    }
    answerConfirm(yes) {
      this.confirmResolve?.(yes);
    }
    showResults(title, items) {
      this.open();
      const box = document.createElement("div");
      box.className = "box results";
      const q = document.createElement("div");
      q.className = "q";
      q.textContent = title;
      box.appendChild(q);
      for (const it of items.slice(0, 8)) {
        const b = document.createElement("button");
        b.className = "item";
        b.textContent = it.title;
        if (it.subtitle) {
          const s = document.createElement("small");
          s.textContent = it.subtitle;
          b.appendChild(s);
        }
        b.onclick = () => {
          this.slot(null);
          this.on.pick(it);
        };
        box.appendChild(b);
      }
      this.slot(box);
    }
    /** Put text in the box, for the person to correct. */
    suggest(text2, all = true) {
      this.focusInput();
      const box = this.$(".row input");
      box.value = text2;
      if (all) box.select();
    }
    clearSlot() {
      this.slot(null);
    }
    taskStart(id2, title) {
      const d = document.createElement("div");
      d.className = "task";
      d.dataset.id = id2;
      d.innerHTML = `<span class="t"></span><span class="s">Working...</span>`;
      d.querySelector(".t").textContent = title;
      this.$(".tasks").prepend(d);
    }
    taskProgress(id2, text2) {
      const s = this.root.querySelector(`.task[data-id="${id2}"] .s`);
      if (s) s.textContent = text2;
    }
    taskDone(id2, ok, result, error) {
      const d = this.root.querySelector(`.task[data-id="${id2}"]`);
      if (!d) return;
      d.classList.add(ok ? "done" : "failed");
      const s = d.querySelector(".s");
      s.textContent = ok ? "Ready" : `Failed: ${error || ""}`;
      if (ok && result && result.url) {
        const a = document.createElement("a");
        a.href = result.url;
        a.textContent = "Open";
        if (result.filename) a.download = result.filename;
        s.textContent = "";
        s.appendChild(a);
      }
    }
    toast(text2, link) {
      const t = document.createElement("div");
      t.className = "toast";
      t.textContent = text2 + " ";
      if (link) {
        const a = document.createElement("a");
        a.href = link.url;
        a.textContent = "Open";
        if (link.filename) a.download = link.filename;
        t.appendChild(a);
      }
      this.$(".toasts").appendChild(t);
      setTimeout(() => t.remove(), 7e3);
    }
    destroy() {
      this.watch.disconnect();
      clearTimeout(this.due);
      this.host.remove();
    }
  };

  // sdk/web/src/client.ts
  var VERSION = "0.2.0";
  var ID = /^[A-Za-z][\w.\-]*$/;
  function checkId(kind, id2) {
    if (!ID.test(id2)) throw new Error(`AirHail: ${kind} id "${id2}" must start with a letter`);
  }
  function words(id2) {
    return id2.replace(/([a-z0-9])([A-Z])/g, "$1 $2").replace(/[_\-.]+/g, " ").toLowerCase();
  }
  function describe2(params, names2 = {}) {
    return Object.entries(params || {}).filter(([, v]) => v !== void 0 && v !== "").map(([k, v]) => {
      const name = Object.prototype.hasOwnProperty.call(names2, k) && typeof names2[k] === "string" && names2[k];
      return name ? `${words(k).replace(/ (id|number|no|code)$/, "")} "${name}" (${v})` : `${words(k)} ${v}`;
    }).join(", ");
  }
  function question(title, params, names2) {
    const what = describe2(params, names2);
    return what ? `${title}: ${what}?` : `${title}?`;
  }
  function parseKeys(spec2) {
    if (!spec2) return null;
    const parts = spec2.toLowerCase().split("+").map((p) => p.trim());
    const key2 = parts.pop() || "";
    return (e) => e.ctrlKey === parts.includes("ctrl") && e.shiftKey === parts.includes("shift") && e.altKey === parts.includes("alt") && e.metaKey === parts.includes("meta") && (e.key.toLowerCase() === key2 || e.code.toLowerCase() === key2 || key2 === "space" && e.code === "Space");
  }
  var AirHailClient = class {
    constructor(opts) {
      this.opts = opts;
      this.undoer = new Undo(
        (v) => this.keep("undo", v),
        () => this.recall("undo"),
        (href) => this.opts.navigate ? this.opts.navigate(href) : location.assign(href)
      );
      this.version = VERSION;
      this.screens = /* @__PURE__ */ new Map();
      this.searches = /* @__PURE__ */ new Map();
      this.queries = /* @__PURE__ */ new Map();
      this.actions = /* @__PURE__ */ new Map();
      this.tasks = /* @__PURE__ */ new Map();
      this.found = [];
      this.retry = 0;
      this.closed = false;
      this.listeners = /* @__PURE__ */ new Map();
      this.waiting = [];
      this.streaming = false;
      this.fromVoice = false;
      this.autoListen = false;
      this.cancelled = false;
      this.taskCount = 0;
      this.ready = false;
      this.leaving = false;
      // is this page being replaced by another?
      this.pageId = Math.random().toString(36).slice(2);
      this.learnedAt = "";
      this.initial = /* @__PURE__ */ new Map();
      this.warned = /* @__PURE__ */ new Set();
      this.names = [];
      // to hear them right
      this.spoken = false;
      // anything said or shown on this page yet?
      this.configured = Promise.resolve();
      this.held = document.hidden;
      // "always" mode: another tab listens, not this one
      this.claims = 0;
      this.state = "connecting";
      // The next page picks up where this one stops, so tell the server at once.
      this.onLeaving = () => {
        this.leaving = true;
      };
      this.onGone = () => {
        saveRefs();
        this.send({ type: "leaving" });
        this.ws?.close();
      };
      /** The person moved to another screen, or opened a dropdown whose choices we don't know. */
      this.onClick = (e) => {
        const drop = e.composedPath()[0]?.closest?.("[role=combobox], [aria-haspopup=listbox]");
        window.setTimeout(() => {
          if (this.closed || !(drop && noteOptions(drop)) && pathKey(location.href) === this.learnedAt) return;
          settle().then(() => this.learnHere());
        }, 300);
      };
      /** What can be said, in the panel: first what fits the screen that is showing. */
      this.routines = [];
      this.onLook = () => {
        if (!this.staysOn() || !this.ready) return;
        if (document.hidden) {
          if (!this.opts.host && !navigator.locks) this.pause();
        } else if (this.held) this.claim();
      };
      this.onKey = (e) => {
        if (!e.isTrusted) return;
        if (this.widget?.recording) return;
        const keys = this.settings();
        const panel = parseKeys(keys.panel);
        const talk = parseKeys(keys.talk);
        if (panel?.(e)) {
          e.preventDefault();
          this.widget?.inUse ? this.widget.close() : this.widget?.focusInput();
        } else if (talk?.(e)) {
          e.preventDefault();
          this.widget?.open();
          this.toggleListening();
        } else if (e.key === "Escape" && (this.streaming || this.state === "thinking" || this.widget?.confirming)) {
          this.cancel();
        }
      };
      if (!opts.server || !opts.key) throw new Error("AirHail.init needs { server, key }");
      this.mode = this.recall("mode") || opts.listen || "push";
      this.voice = new Voice(opts.lang);
      const onChunk = (pcm) => {
        if (this.streaming && this.ws?.readyState === WebSocket.OPEN) this.ws.send(pcm);
        this.widget?.setLevel(this.mic.level);
      };
      this.mic = opts.host ? opts.host.microphone(onChunk) : new Mic(onChunk);
      if (opts.config) this.configured = this.configure(opts.config);
      if (opts.vocabulary) this.loadNames();
      const ui = opts.ui === void 0 ? true : opts.ui;
      if (ui) {
        const cfg = typeof ui === "object" ? ui : {};
        const start2 = () => {
          if (this.closed) return;
          this.widget = new Widget({
            appName: this.opts.app?.name || document.title || "Voice",
            position: cfg.position || "bottom-right",
            accent: cfg.accent || "#2563eb",
            examples: this.opts.examples || [],
            mode: this.mode,
            voice: true,
            shortcutHint: this.hint(),
            guarded: !!opts.host,
            always: true,
            wake: opts.wakeWordFixed ? void 0 : this.wakeWords().join(", ")
          }, {
            submit: (t) => this.run(t).catch(() => {
            }),
            mic: () => this.toggleListening(),
            mode: (m) => this.setMode(m),
            wake: (t) => this.setWakeWords(t.split(",")),
            help: () => this.showHelp(),
            history: () => this.history(),
            settings: () => this.settings(),
            change: (patch) => this.change(patch),
            resetKeys: () => this.change({ panel: void 0, talk: void 0 }),
            firstTime: () => {
              if (this.recall("seen", true)) return false;
              return this.keep("seen", "1", true);
            },
            pick: (item) => this.openResult(item)
          });
          this.widget.setState(this.state);
        };
        this.configured.then(() => {
          document.body ? start2() : document.addEventListener("DOMContentLoaded", start2);
        });
      }
      window.addEventListener("keydown", this.onKey, true);
      window.addEventListener("focus", this.onLook);
      document.addEventListener("visibilitychange", this.onLook);
      window.addEventListener("beforeunload", this.onLeaving);
      if (opts.learn !== false) document.addEventListener("click", this.onClick, true);
      window.addEventListener("pagehide", this.onGone);
      this.connect();
    }
    /** Fill in what the file describes; the page's own registrations and options win. */
    async configure(source) {
      try {
        const cfg = typeof source === "string" ? await fetchConfig(source) : source;
        if ((cfg.version ?? 1) !== 1) throw new Error(`version ${cfg.version} needs a newer SDK`);
        this.opts = {
          ...this.opts,
          app: this.opts.app || cfg.app,
          examples: this.opts.examples || cfg.examples,
          wakeWord: this.opts.wakeWord || cfg.wakeWord,
          filters: this.opts.filters || cfg.filters
        };
        const maps = {
          screens: this.screens,
          search: this.searches,
          queries: this.queries,
          actions: this.actions,
          tasks: this.tasks
        };
        applyConfig(cfg, this, (kind, id2) => maps[kind].has(id2), this.opts);
      } catch (e) {
        console.error("AirHail: the config could not be used:", e?.message || e);
        this.emit("error", `config: ${e?.message || e}`);
      }
    }
    // -- filters found on screens nobody described ------------------------------
    known() {
      const out = {};
      if (this.opts.learn !== false) {
        try {
          const saved = JSON.parse(this.recall("learned", true) || "[]");
          for (const s of Array.isArray(saved) ? saved : []) if (s?.path && Array.isArray(s.filters)) out[s.path] = s;
        } catch {
        }
      }
      for (const s of this.opts.filters || []) out[pathKey(s.path)] = s;
      return out;
    }
    /** The filters learned so far. Check them, then pass them to `init({ filters })`. */
    learned() {
      return Object.values(this.known());
    }
    /** Forget the learned filters of one screen (by path), or of all. */
    forget(path) {
      const rest = path === void 0 ? [] : this.learned().filter((s) => s.path !== path);
      this.keep("learned", JSON.stringify(rest), true);
      this.resync();
    }
    foundHere() {
      const here = pathKey(location.href);
      return this.found.find((f) => pathKey(f.href) === here);
    }
    learnHere() {
      const f = this.foundHere();
      const here = pathKey(location.href);
      if (!f || busy()) return;
      this.learnedAt = here;
      const { screen, values } = learnScreen(here, f.title);
      if (!this.initial.has(here)) this.initial.set(here, /* @__PURE__ */ new Map());
      const first = this.initial.get(here);
      values.forEach((v, label) => {
        if (!first.has(label)) first.set(label, v);
      });
      if (!screen || this.opts.learn === false || this.opts.filters?.some((s) => pathKey(s.path) === here)) return;
      const all = this.known();
      const next = merge(all[here], screen);
      if (JSON.stringify(all[here]) === JSON.stringify(next)) return;
      delete all[here];
      const mine = [...Object.values(all).filter((s) => !this.opts.filters?.includes(s)), next].slice(-100);
      if (!this.keep("learned", JSON.stringify(mine), true)) return;
      this.resync();
    }
    /** Open a discovered screen with these filters. The page may be replaced on the way, so
     *  what is still to do is kept for the next one. */
    async filterFound(f) {
      const s = this.known()[f.path];
      if (!s) return "its filters are not known";
      if (pathKey(location.href) !== f.path) {
        this.keep("pending");
        return "another screen opened";
      }
      try {
        if (!this.initial.has(f.path)) this.learnHere();
        await applyFilters(s, f.params, this.initial.get(f.path) || /* @__PURE__ */ new Map());
        return void 0;
      } catch (e) {
        this.keep("pending");
        if (!this.opts.filters?.includes(s)) this.forget(s.path);
        return String(e?.message || e);
      }
    }
    pending() {
      try {
        const p = JSON.parse(this.recall("pending") || "null");
        if (p && p.until > Date.now() && p.tries < 4) return p;
      } catch {
      }
      this.keep("pending");
      return void 0;
    }
    /** What AirHail sees on this screen: useful to check how well a page can be read. */
    look() {
      return readContext(this.activeScreen() || this.foundHere()?.id);
    }
    /** The screen after something was done on it. If a new page is on its way, wait for it:
     *  this one's fields and buttons are about to go. */
    async after(near) {
      await settle(120, 4e3, near);
      for (let i = 0; this.leaving && i < 100; i++) await new Promise((r) => setTimeout(r, 100));
      this.leaving = false;
      this.learnHere();
      return { ok: true, data: { context: this.look() } };
    }
    // -- registration (chainable) ---------------------------------------------
    screen(id2, o) {
      checkId("screen", id2);
      this.screens.set(id2, o);
      this.resync();
      return this;
    }
    search(type2, o) {
      checkId("search", type2);
      this.searches.set(type2, o);
      this.resync();
      return this;
    }
    query(id2, o) {
      checkId("query", id2);
      this.queries.set(id2, o);
      this.resync();
      return this;
    }
    action(id2, o) {
      checkId("action", id2);
      this.actions.set(id2, o);
      this.resync();
      return this;
    }
    task(id2, o) {
      checkId("task", id2);
      this.tasks.set(id2, o);
      this.resync();
      return this;
    }
    /** Take back a registration, for a component that went away. */
    unregister(kind, id2) {
      const maps = {
        screen: this.screens,
        search: this.searches,
        query: this.queries,
        action: this.actions,
        task: this.tasks
      };
      if (maps[kind].delete(id2)) this.resync();
    }
    /** Tell AirHail which registered screen is showing (if it can't tell from the URL). */
    setScreen(id2) {
      this.current = id2;
    }
    /** Read the menus again (after the app changed them). */
    refresh() {
      this.resync();
    }
    on(event, fn) {
      if (!this.listeners.has(event)) this.listeners.set(event, /* @__PURE__ */ new Set());
      this.listeners.get(event).add(fn);
      return () => this.listeners.get(event)?.delete(fn);
    }
    emit(event, data) {
      this.listeners.get(event)?.forEach((fn) => {
        try {
          fn(data);
        } catch (e) {
          console.error(e);
        }
      });
    }
    /** Fetch the app's names again, for example after customers were added. */
    async loadNames() {
      const from = this.opts.vocabulary;
      try {
        const list = typeof from === "function" ? await from() : from || [];
        this.names = list.filter((n) => typeof n === "string" && n).slice(0, 500);
        if (this.ready) this.resync();
      } catch (e) {
        console.error("AirHail: vocabulary failed", e);
      }
    }
    manifest() {
      const params = (p) => {
        const out = {};
        for (const [k, v] of Object.entries(p || {})) out[k] = typeof v === "string" ? { type: v } : v;
        return out;
      };
      const pick2 = (o) => ({
        title: o.title,
        description: o.description,
        keywords: o.keywords,
        params: params(o.params)
      });
      const screens = [];
      const titles = /* @__PURE__ */ new Set();
      for (const [id2, s] of this.screens) {
        screens.push({ id: id2, group: s.group, ...pick2(s) });
        titles.add(`${(s.group || "").toLowerCase()}|${s.title.toLowerCase()}`);
        titles.add(`|${s.title.toLowerCase()}`);
      }
      if (this.opts.discover !== false) {
        const sel = typeof this.opts.discover === "object" ? this.opts.discover.selector : void 0;
        const paths = new Set([...this.screens.values()].map((s) => (s.path || "").split("?")[0]).filter(Boolean));
        this.found = discoverScreens(sel).filter((f) => !this.screens.has(f.id) && !paths.has(f.href.split("?")[0]) && !titles.has(`${f.group.toLowerCase()}|${f.title.toLowerCase()}`) && !(f.group === "" && titles.has(`|${f.title.toLowerCase()}`)));
        const known = this.known();
        for (const f of this.found) {
          const s = known[pathKey(f.href)];
          screens.push({
            id: f.id,
            title: f.title,
            group: f.group,
            keywords: f.keywords,
            auto: true,
            ...s ? { params: paramsOf(s) } : {}
          });
        }
      }
      return {
        app: this.opts.app || { name: document.title },
        screens,
        vocabulary: this.names,
        search: [...this.searches].map(([type2, s]) => ({ type: type2, description: s.description, keywords: s.keywords })),
        queries: [...this.queries].map(([id2, q]) => ({ id: id2, ...pick2(q) })),
        actions: [...this.actions].map(([id2, a]) => ({ id: id2, ...pick2(a), risk: a.risk })),
        tasks: [...this.tasks].map(([id2, t]) => ({ id: id2, ...pick2(t), risk: t.risk }))
      };
    }
    // -- kept for this browser tab, so a page load doesn't end the conversation --
    slot(name) {
      return `airhail:${this.opts.key}:${this.opts.user || ""}:${name}`;
    }
    /** `lasting`: for the next visits too, not only this tab. */
    recall(name, lasting = false) {
      if (this.opts.host) return this.opts.host.recall(name, lasting);
      try {
        return (lasting ? localStorage : sessionStorage).getItem(this.slot(name)) || void 0;
      } catch {
        return void 0;
      }
    }
    keep(name, value, lasting = false) {
      if (this.opts.host) {
        this.opts.host.keep(name, value, lasting);
        return true;
      }
      try {
        const store = lasting ? localStorage : sessionStorage;
        if (value) store.setItem(this.slot(name), value);
        else store.removeItem(this.slot(name));
        return true;
      } catch {
        return false;
      }
    }
    // -- connection -------------------------------------------------------------
    connect() {
      if (this.closed) return;
      const url = this.opts.server.replace(/\/$/, "").replace(/^http/, "ws") + `/v1/session?key=${encodeURIComponent(this.opts.key)}`;
      const ws = this.opts.host ? this.opts.host.connect() : new WebSocket(url);
      ws.binaryType = "arraybuffer";
      this.ws = ws;
      ws.onopen = () => {
        this.hello();
      };
      ws.onmessage = (e) => {
        if (typeof e.data === "string") this.handle(JSON.parse(e.data));
      };
      ws.onclose = (e) => {
        if (this.ws !== ws) return;
        this.ready = false;
        this.streaming = false;
        clearTimeout(this.renewTimer);
        this.mic.stop();
        this.waiting.splice(0).forEach((f) => f({ ok: false, say: "The connection was lost." }));
        if (e.code === 4401) {
          this.setState("offline", "This page isn't allowed to use the voice server (check the key)");
          return;
        }
        if (e.code === 1009) {
          console.error("AirHail: a message was too big for the voice server. Describe fewer screens, or raise AIRHAIL_MAX_MESSAGE_KB there.");
        }
        this.token = void 0;
        this.setState("offline", e.code === 4403 ? "Couldn't sign in to the voice server" : e.code === 4429 ? "Too much at once - trying again shortly" : void 0);
        if (e.code === 4429) this.retry = Math.max(this.retry, 4);
        const delay = [500, 1e3, 2e3, 5e3, 1e4][Math.min(this.retry++, 4)];
        setTimeout(() => this.connect(), delay);
      };
    }
    async hello() {
      const ws = this.ws;
      await this.configured;
      if (this.ws !== ws || ws?.readyState !== WebSocket.OPEN) return;
      if (document.readyState === "loading") {
        await new Promise((r) => document.addEventListener("DOMContentLoaded", r, { once: true }));
        if (this.ws !== ws || ws?.readyState !== WebSocket.OPEN) return;
      }
      if (this.opts.getToken && !this.token) {
        try {
          this.token = await this.opts.getToken();
        } catch (e) {
          console.error("AirHail: getToken failed", e);
        }
        if (this.ws !== ws || ws?.readyState !== WebSocket.OPEN) return;
        if (!this.token) return ws.close();
      }
      const today = /* @__PURE__ */ new Date();
      const local = new Date(today.getTime() - today.getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
      this.send({
        type: "hello",
        manifest: this.manifest(),
        today: local,
        locale: navigator.language,
        resume: this.recall("resume"),
        token: this.token,
        page: this.pageId,
        asks: !!this.widget,
        wake: this.wakeWords()
      });
    }
    resync() {
      clearTimeout(this.resyncTimer);
      this.resyncTimer = window.setTimeout(() => {
        if (this.ws?.readyState === WebSocket.OPEN) this.hello();
      }, 30);
    }
    send(msg) {
      if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(msg));
    }
    setState(s, detail) {
      this.state = s;
      this.widget?.setState(s, detail);
      this.emit("state", s);
    }
    // -- commands ---------------------------------------------------------------
    /** Run a typed (or otherwise obtained) command. */
    run(text2) {
      this.fromVoice = false;
      return this.command(text2);
    }
    command(text2, voice = false) {
      if (this.ws?.readyState !== WebSocket.OPEN) {
        return Promise.resolve({ ok: false, say: "Not connected to the voice server." });
      }
      if (!this.ready) return Promise.resolve({ ok: false, say: "Still connecting. Try again in a second." });
      this.cancelled = false;
      this.spoken = true;
      this.begin(text2);
      this.widget?.addUser(text2);
      this.widget?.clearSlot();
      const go2 = () => this.send({ type: "text", text: text2, voice, context: this.look() });
      if (busy()) settle(60, 2e3).then(go2);
      else go2();
      return new Promise((resolve) => this.waiting.push(resolve));
    }
    begin(text2) {
      this.undoer.begin();
      this.widget?.dropUndo();
      const past = this.history().filter((t) => t !== text2);
      this.keep("history", JSON.stringify([text2, ...past].slice(0, 20)));
    }
    /** What was asked in this tab, newest first. */
    history() {
      try {
        return JSON.parse(this.recall("history") || "[]");
      } catch {
        return [];
      }
    }
    showHelp() {
      const m = this.manifest();
      const title = (x) => String(x.title || x.id);
      const items = [];
      let group = "On this screen";
      const put = (label, text2, run2 = true) => items.push({ label, text: text2, run: run2, group });
      const add = (label, text2, params) => put(label, text2, !Object.keys(params || {}).length);
      const id2 = this.activeScreen() || this.foundHere()?.id;
      const here = m.screens.find((s) => s.id === id2);
      const filters = Object.entries(here?.params || {}).slice(0, 4);
      for (const [name, spec2] of filters) {
        const what = title(here);
        if (spec2.type === "enum") {
          for (const v of (spec2.enum || []).slice(0, 3)) put(`${what}: ${v}`, `show ${v} ${what}`);
        } else if (spec2.type === "date") put(`${what} this month`, `show ${what} this month`);
        else if (spec2.type !== "boolean") put(`${what} for a ${words(name)}`, `show ${what} for `, false);
      }
      if (!filters.length) {
        const typed = (this.look().fields || []).filter((f) => f.label && !f.row && !["password", "checkbox", "switch", "file"].includes(f.type));
        for (const f of typed.slice(0, 3)) put(`Set ${f.label}`, `set ${f.label} to `, false);
      }
      if (openDialog()) put("Close this pop-up", "close the popup");
      if (document.documentElement.scrollHeight > innerHeight + 40) put("Scroll down", "scroll down");
      group = "Your commands";
      for (const phrase of this.routines) {
        const at = phrase.indexOf("{");
        put(phrase, at < 0 ? phrase : phrase.slice(0, at), at < 0);
      }
      group = "Anywhere in this app";
      for (const x of m.queries.slice(0, 4)) add(title(x), title(x), x.params);
      for (const x of m.actions.filter((a) => a.risk !== "blocked").slice(0, 4)) add(title(x), title(x), x.params);
      for (const x of m.tasks.slice(0, 3)) add(title(x), title(x), x.params);
      for (const x of m.search.slice(0, 3)) put(`Find a ${x.type}`, `find ${x.type} `, false);
      for (const x of m.screens.filter((s) => s !== here).slice(0, 12)) add(`Open ${title(x)}`, `open ${title(x)}`);
      this.widget?.showHelp(items);
    }
    // -- what each person chooses -------------------------------------------------
    chosen() {
      try {
        return JSON.parse(this.recall("settings", true) || "{}") || {};
      } catch {
        return {};
      }
    }
    settings() {
      const mine = this.chosen();
      const keys = (name, usual) => {
        const app = this.opts.shortcuts?.[name];
        return app === false ? false : mine[name] ?? app ?? usual;
      };
      return {
        aloud: mine.aloud ?? this.opts.speak !== false,
        rate: typeof mine.rate === "number" && mine.rate >= 0.5 && mine.rate <= 2 ? mine.rate : 1.05,
        panel: keys("panel", "ctrl+k"),
        talk: keys("talk", "ctrl+shift+space")
      };
    }
    change(patch) {
      this.keep("settings", JSON.stringify({ ...this.chosen(), ...patch }), true);
      if (patch.aloud === false) this.voice.stop();
      this.widget?.setHint(this.hint());
    }
    hint() {
      const { panel, talk } = this.settings();
      return [panel && `${keyName(panel)} to type`, talk && `${keyName(talk)} to talk`, "Esc to stop"].filter(Boolean).join(" \xB7 ");
    }
    async speak(text2) {
      const { aloud, rate } = this.settings();
      if (aloud) await this.voice.say(text2, rate);
    }
    /** Tell the dashboard that this reply wasn't what was meant. */
    wrong(ref) {
      this.send({ type: "wrong", ref });
    }
    async undoLast(undo) {
      if (this.state === "thinking" || !await this.ask("Undo the last command?")) return;
      try {
        await undo();
        this.widget?.addReply("Undone.");
      } catch (e) {
        console.error("AirHail: undo failed", e);
        this.widget?.addReply("Couldn't undo that. Please check the screen.", false);
      }
    }
    /** Open the panel, ready to type. */
    open() {
      this.widget?.focusInput();
    }
    /** Stop whatever is happening: listening, working, a question on screen. */
    cancel() {
      this.cancelled = true;
      this.send({ type: "cancel" });
      this.stopMic();
      this.voice.stop();
      if (this.widget?.confirming) this.widget.answerConfirm(false);
      this.setState("idle", "Stopped");
      if (this.staysOn()) this.startWake();
    }
    /** The microphone stays on between commands. */
    staysOn() {
      return this.mode === "always" || this.mode === "continuous";
    }
    setMode(m) {
      this.mode = m;
      this.keep("mode", m);
      this.widget?.setMode(m);
      this.stopMic();
      this.release?.();
      if (this.staysOn()) this.claim();
      else this.setState("idle", m === "after-task" ? "Hands-free: I listen again after each command" : "Press the mic to talk");
    }
    /** What starts a command in "always" mode: chosen here, or by the app. */
    wakeWords() {
      const own = this.opts.wakeWordFixed ? void 0 : this.recall("wake", true);
      return own ? own.split(",") : this.opts.wakeWord || (this.opts.app?.name ? [this.opts.app.name] : []);
    }
    /** The person's own wake words, kept in this browser. None: back to the app's. */
    setWakeWords(words2) {
      const own = words2.map((w) => w.replace(/[^\p{L}\p{M}\p{N}' ]/gu, " ").replace(/\s+/g, " ").trim()).filter(Boolean).slice(0, 5);
      this.keep("wake", own.join(",") || void 0, true);
      this.widget?.setWake(this.wakeWords().join(", "));
      if (this.ready) this.hello();
      if (this.staysOn() && this.state !== "thinking") {
        this.stopMic();
        this.claim();
      }
    }
    // -- voice ------------------------------------------------------------------
    toggleListening() {
      if (this.streaming && this.state === "listening") {
        this.send({ type: "audio_end" });
        return;
      }
      this.listen(false);
    }
    async listen(auto, purpose = "command") {
      this.autoListen = auto;
      if (this.opts.stt === "browser") {
        this.setState("listening");
        try {
          const text2 = await browserRecognizer(this.opts.lang, (t) => this.widget?.setStatus(`"${t}"...`));
          if (purpose === "answer") return this.onAnswer(text2, yesNo(text2));
          if (!text2) return this.afterSilence();
          this.fromVoice = true;
          this.command(text2).catch(() => {
          });
        } catch (e) {
          this.setState("idle", `Speech: ${e.message}`);
        }
        return;
      }
      this.widget?.setStatus("Starting the microphone...");
      try {
        await this.mic.start();
      } catch (e) {
        if (e?.name === "MicStopped") return;
        this.setState("idle", "Microphone blocked - allow it in the browser to talk");
        this.widget?.toast(this.opts.host && e?.message || "Allow the microphone for this site to use voice. You can still type.");
        return;
      }
      this.mic.muted = false;
      this.streaming = true;
      this.send({ type: "audio_start", context: readContext(this.activeScreen()), purpose });
    }
    /** The server isn't sure what it heard. Better one question than the wrong thing done. */
    async onUnsure(text2) {
      this.stopMic();
      this.fromVoice = true;
      this.cancelled = false;
      const yes = await this.ask(`Did you say "${text2.replace(/[\s.,?!]+$/, "")}"?`);
      if (this.cancelled) return;
      if (yes) {
        this.command(text2, true).catch(() => {
        });
        return;
      }
      this.send({ type: "misheard" });
      if (this.mode === "after-task") {
        this.listen(true);
        return;
      }
      if (this.staysOn()) this.startWake();
      else this.setState("idle", "Press the mic and say it again, or correct it here");
      this.widget?.suggest(text2);
    }
    /**
     * Only one tab listens for the wake word, or a command would be done in each of them: the one
     * looked at last. It goes on when the person looks at something else.
     */
    claim() {
      this.held = false;
      const locks = navigator.locks, mine = ++this.claims;
      if (!this.opts.host && locks) {
        locks.request("airhail-listening", { steal: true }, () => new Promise((done) => {
          this.release = done;
        })).catch(() => {
          if (mine === this.claims) this.pause();
        });
      }
      this.startWake();
    }
    /** Another tab listens now. This one takes over again when the person looks at it. */
    pause() {
      if (!this.staysOn()) {
        if (this.state === "listening") this.cancel();
        return;
      }
      this.held = true;
      this.stopMic();
      if (this.state !== "thinking") this.setState("idle", "Listening in another tab. Click here to use this one");
    }
    startWake() {
      if (this.held || !this.ready || this.closed) return;
      this.mic.start().then(() => {
        if (this.held || !this.staysOn()) return this.stopMic();
        this.mic.muted = false;
        this.streaming = true;
        const wake = this.mode === "always";
        this.send({ type: "audio_start", wake, continuous: !wake, context: readContext(this.activeScreen()) });
      }).catch((e) => {
        if (e?.name === "MicStopped") return;
        this.held = true;
        this.setState("idle", this.opts.host && e?.message || "Microphone blocked - allow it to use always-listening");
      });
    }
    stopMic() {
      this.streaming = false;
      this.mic.stop();
    }
    afterSilence() {
      if (this.staysOn()) return this.startWake();
      this.stopMic();
      this.setState("idle", this.autoListen ? "Stopped listening - press the mic to talk again" : "Didn't hear anything - try again");
    }
    onAnswer(text2, yes) {
      if (!this.widget?.confirming) return;
      if (yes === null) {
        this.widget.setStatus(`Heard "${text2}" - say yes or no, or use the buttons`);
        this.listen(false, "answer");
        return;
      }
      this.widget.answerConfirm(yes);
    }
    // -- messages from the server -----------------------------------------------
    handle(m) {
      switch (m.type) {
        case "ready":
          this.routines = (m.routines || []).map(String);
          this.keep("resume", m.resume);
          this.retry = 0;
          for (const w of m.warnings || []) {
            if (!this.warned.has(w)) {
              this.warned.add(w);
              console.warn(`AirHail: ${w}`);
            }
          }
          clearTimeout(this.renewTimer);
          if (m.expires_in !== void 0 && this.opts.getToken) {
            this.renewTimer = window.setTimeout(
              () => {
                this.token = void 0;
                this.hello();
              },
              Math.max(5, m.expires_in * 0.8) * 1e3
            );
          }
          if (this.ready) break;
          this.ready = true;
          if (m.resumed && !this.spoken) {
            for (const h of m.history || []) {
              this.widget?.addUser(h.text);
              this.widget?.addReply(h.say);
            }
          }
          this.spoken = true;
          this.emit("ready", m);
          if (m.running) {
            this.fromVoice = !!m.running.voice;
            this.widget?.addUser(m.running.text);
            this.setState("thinking");
            break;
          }
          settle().then(() => {
            if (!this.closed) this.learnHere();
          });
          this.setState("idle", m.stt ? void 0 : "Ready (type your commands)");
          if (this.staysOn()) {
            if (!this.held || !document.hidden) this.claim();
          } else if (this.mode === "after-task") {
            if (this.opts.host && m.stt && !document.hidden) this.listen(true);
            else this.setState("idle", "Hands-free: press the mic once to start");
          }
          break;
        case "listening":
          this.setState(m.wake ? "standby" : "listening", m.answer ? "Say yes or no" : m.wake ? `Say "${this.wakeWords()[0]}", then what you need` : this.mode === "continuous" ? 'Listening. Say "stop listening" to end' : void 0);
          break;
        case "level":
          break;
        case "partial":
          this.widget?.setStatus(`"${m.text}" ...`);
          this.emit("partial", m.text);
          break;
        case "heard":
          if (this.mode !== "always") this.stopMic();
          if (m.wake_only) {
            this.listen(true);
            break;
          }
          this.fromVoice = true;
          this.cancelled = false;
          this.begin(m.text);
          this.widget?.addUser(m.text);
          this.widget?.clearSlot();
          this.emit("heard", m.text);
          break;
        case "unsure":
          this.onUnsure(m.text);
          break;
        case "no_speech":
          this.afterSilence();
          break;
        case "ignored":
          break;
        case "answer":
          this.stopMic();
          this.onAnswer(m.text, m.yes);
          break;
        case "thinking":
          this.setState("thinking");
          break;
        case "call":
          this.emit("call", m);
          this.execute(m).then((r) => this.send({ type: "result", id: m.id, ...r }));
          break;
        case "say":
          this.widget?.setStatus(m.text);
          this.emit("say", m.text);
          break;
        case "done":
          this.finish(m);
          break;
        case "error":
          this.widget?.setStatus(m.message);
          this.emit("error", m.message);
          if (m.code === "speech_busy" || m.code === "speech_failed") {
            this.stopMic();
            this.setState("idle", m.message);
            if (this.staysOn()) window.setTimeout(() => {
              if (this.ready && this.staysOn() && !this.streaming) this.startWake();
            }, 5e3);
            break;
          }
          if (m.code === "no_wake") {
            this.setMode("push");
            this.setState("idle", m.message);
            break;
          }
          if (/busy/.test(m.message)) break;
          if (this.state === "listening") this.afterSilence();
          break;
      }
    }
    async finish(o) {
      const t = o.timing || {};
      const meta = o.path === "fast" ? `instant \xB7 ${Math.round(t.server_ms ?? t.total_ms ?? 0)} ms` : o.path === "memory" ? `remembered \xB7 ${Math.round(t.server_ms ?? t.total_ms ?? 0)} ms` : o.path === "model" ? `${((t.server_ms ?? 0) / 1e3).toFixed(1)} s` : void 0;
      const undo = this.undoer.finish();
      const ref = o.ref;
      this.widget?.addReply(o.say, o.ok, meta, {
        undo: undo && (() => this.undoLast(undo)),
        wrong: ref ? () => this.wrong(ref) : void 0
      });
      if (o.help) this.showHelp();
      this.waiting.shift()?.(o);
      this.emit("done", o);
      const wasVoice = this.fromVoice;
      if (this.staysOn()) this.mic.muted = true;
      this.setState("idle", o.ok ? "Done" : "Couldn't do that");
      if (wasVoice) await this.speak(o.say);
      this.mic.muted = false;
      if (o.stop_listening) {
        this.setMode("push");
        return;
      }
      if (this.state !== "idle") return;
      if (wasVoice && !this.cancelled && (this.mode === "after-task" || this.mode === "always" && this.opts.followUp)) {
        this.listen(true);
      } else if (this.staysOn()) this.startWake();
    }
    // -- running calls inside the app -------------------------------------------
    activeScreen() {
      for (const [id2, s] of this.screens) {
        try {
          if (s.isActive?.()) return id2;
        } catch {
        }
        if (s.path) {
          const base = s.path.split("?")[0];
          const here = base.startsWith("#") ? location.hash.split("?")[0] : location.pathname;
          if (here === base) return id2;
        }
      }
      return this.current;
    }
    async ask(question2) {
      if (!this.widget) return window.confirm(question2);
      const answer = this.widget.confirm(question2);
      if (this.fromVoice) {
        await this.speak(question2);
        if (this.widget.confirming) this.listen(false, "answer");
      }
      return answer;
    }
    async navigate(id2, params) {
      const s = this.screens.get(id2);
      if (s) {
        await s.open(params || {});
        this.current = id2;
      } else {
        const f = this.found.find((x) => x.id === id2);
        if (!f) return { ok: false, error: `unknown screen ${id2}` };
        const path = pathKey(f.href);
        const filters = Object.keys(params || {}).length > 0;
        this.keep("pending", filters ? JSON.stringify({ path, params, tries: 0, until: Date.now() + 2e4 }) : void 0);
        if (f.link.isConnected) f.link.click();
        else if (this.opts.navigate) this.opts.navigate(f.href);
        else if (f.href.startsWith("#")) location.hash = f.href;
        else location.assign(f.href);
        this.current = id2;
      }
      let r = await this.after();
      const found = !s && this.found.find((x) => x.id === id2);
      if (found && this.known()[pathKey(found.href)]) {
        const problem2 = await this.filterFound({ path: pathKey(found.href), params: params || {} });
        if (problem2 && Object.keys(params || {}).length) {
          return { ok: false, error: problem2, data: { context: this.look() } };
        }
        r = await this.after();
        this.keep("pending");
      }
      r.data.context.screen = id2;
      return r;
    }
    async openResult(item) {
      if (item.screen) {
        const r = await this.navigate(item.screen, item.params || {});
        this.widget?.addReply(r.ok ? `Opened ${item.title}.` : `Couldn't open ${item.title}.`, r.ok);
      }
    }
    async execute(call) {
      const { tool, args = {}, confirm, names: names2 } = call;
      try {
        const done = await this.opts.host?.run?.(call, (q) => this.ask(q));
        if (done) {
          const { used } = done;
          if (used?.length) this.send({ type: "used", used });
          delete done.used;
          if (tool !== "navigate" && tool !== "look") this.undoer.never();
          const context = (await this.after()).data.context;
          return { ...done, data: { context, ...done.ok || done.declined ? {} : { problem: done.error } } };
        }
        switch (tool) {
          case "navigate":
            return await this.navigate(args.screen, args.params || {});
          case "search": {
            const s = this.searches.get(args.type);
            if (!s) return { ok: false, error: `unknown search ${args.type}` };
            const items = await s.handler(String(args.query || "")) || [];
            return { ok: true, data: items.slice(0, 20) };
          }
          case "query": {
            const q = this.queries.get(args.name);
            if (!q) return { ok: false, error: `unknown query ${args.name}` };
            return { ok: true, data: await q.handler(args.params || {}) };
          }
          case "action": {
            const a = this.actions.get(args.name);
            if (!a) return { ok: false, error: `unknown action ${args.name}` };
            if (a.risk === "blocked") return { ok: false, error: "blocked: this is never run by voice" };
            if ((confirm || a.risk === "confirm") && !await this.ask(question(a.title, args.params, names2))) {
              return { ok: false, declined: true, error: "the user said no" };
            }
            const result = await a.handler(args.params || {});
            if (a.undo) this.undoer.add(() => a.undo(args.params || {}, result));
            else this.undoer.never();
            const r = await this.after();
            return { ok: true, data: { result, context: r.data.context } };
          }
          case "task": {
            const t = this.tasks.get(args.name);
            if (!t) return { ok: false, error: `unknown task ${args.name}` };
            if (t.risk === "blocked") return { ok: false, error: "blocked: this is never run by voice" };
            if ((confirm || t.risk === "confirm") && !await this.ask(question(t.title, args.params, names2))) {
              return { ok: false, declined: true, error: "the user said no" };
            }
            this.undoer.never();
            this.startTask(t, args.params || {});
            return { ok: true, data: { started: true } };
          }
          case "look": {
            const r = await this.after();
            const p = this.pending();
            if (!p) return r;
            this.keep("pending", JSON.stringify({ ...p, tries: p.tries + 1 }));
            const problem2 = await this.filterFound(p);
            const done2 = await this.after();
            this.keep("pending");
            return problem2 ? { ...done2, data: { ...done2.data, problem: problem2 } } : done2;
          }
          case "fill": {
            const el = byRef(args.ref);
            if (!el) return { ok: false, error: `field ${args.ref} is gone`, data: { context: this.look() } };
            if (confirm && !await this.ask(`Set "${labelOf(el)}" to "${args.value}"?`)) {
              return { ok: false, declined: true, error: "the user said no" };
            }
            await flash(el, 300);
            this.undoer.field(el, !!args.enter);
            try {
              await fill(el, String(args.value ?? ""), !!args.enter);
            } catch (e) {
              return { ok: false, error: String(e?.message || e), data: { context: this.look() } };
            }
            return await this.after(el);
          }
          case "click": {
            const el = byRef(args.ref);
            if (!el) return { ok: false, error: `button ${args.ref} is gone`, data: { context: this.look() } };
            if (confirm && !await this.ask(`Press "${labelOf(el)}"${args.row ? ` for ${args.row}` : ""}?`)) {
              return { ok: false, declined: true, error: "the user said no" };
            }
            if (!visible(el)) return { ok: false, error: "it went away before it could be pressed" };
            await flash(el, 300);
            this.undoer.never();
            press(el);
            return await this.after(el);
          }
          case "scroll":
            await scroll(args.to, args.target, args.amount === "little");
            return await this.after();
          case "close":
            await closeDialog();
            return await this.after();
          case "show_results":
            this.widget?.showResults(args.title || "Pick one", args.items || []);
            return { ok: true };
          default:
            return { ok: false, error: `unknown tool ${tool}` };
        }
      } catch (e) {
        return { ok: false, error: String(e?.message || e) };
      }
    }
    startTask(t, params) {
      const id2 = `t${++this.taskCount}`;
      const title = `${t.title}${Object.keys(params).length ? ": " + describe2(params) : ""}`;
      this.widget?.taskStart(id2, title);
      this.emit("task-start", { id: id2, title });
      Promise.resolve().then(() => t.handler(params, { progress: (text2) => this.widget?.taskProgress(id2, text2) })).then((result) => {
        const r = result || {};
        this.widget?.taskDone(id2, true, r);
        const say = r.say || `${t.title} is ready.`;
        this.widget?.toast(say, r.url ? { url: r.url, filename: r.filename } : void 0);
        if (!this.voice.speaking) this.speak(say);
        this.emit("task-done", { id: id2, ok: true, result: r });
      }).catch((e) => {
        this.widget?.taskDone(id2, false, void 0, String(e?.message || e));
        this.widget?.toast(`${t.title} failed: ${e?.message || e}`);
        this.emit("task-done", { id: id2, ok: false, error: String(e?.message || e) });
      });
    }
    /** Disconnect, forget the conversation and remove the widget. Call this on sign-out. */
    destroy() {
      this.closed = true;
      clearTimeout(this.renewTimer);
      window.removeEventListener("beforeunload", this.onLeaving);
      window.removeEventListener("pagehide", this.onGone);
      document.removeEventListener("click", this.onClick, true);
      this.keep("resume");
      this.keep("mode");
      this.keep("history");
      this.keep("undo");
      window.removeEventListener("keydown", this.onKey, true);
      window.removeEventListener("focus", this.onLook);
      document.removeEventListener("visibilitychange", this.onLook);
      this.release?.();
      this.stopMic();
      this.voice.stop();
      this.ws?.close();
      this.widget?.destroy();
    }
  };
  function yesNo(text2) {
    const w = new Set(text2.normalize("NFC").toLowerCase().match(/[\p{L}\p{M}']+/gu) || []);
    if (["no", "nope", "cancel", "stop", "don't", "nahi", "nahin", "mat", "wait", "\u0928\u0939\u0940\u0902", "\u0928\u0939\u0940", "\u092E\u0924", "\u0930\u0941\u0915\u094B"].some((x) => w.has(x))) return false;
    if (["yes", "yeah", "yep", "sure", "ok", "okay", "confirm", "haan", "go", "\u0939\u093E\u0901", "\u0939\u093E\u0902", "\u091C\u0940", "\u0920\u0940\u0915"].some((x) => w.has(x))) return true;
    return null;
  }

  // connectors/extension/src/capture.ts
  var ROLES = { BUTTON: "button", A: "link", SELECT: "combobox", TEXTAREA: "textbox" };
  var KIND = {
    select: "choice",
    choice: "choice",
    radio: "radio",
    checkbox: "checkbox",
    switch: "checkbox",
    search: "search",
    text: "text",
    textarea: "textarea",
    number: "number",
    date: "date",
    email: "email",
    tel: "tel"
  };
  function roleOf(el) {
    const explicit = el.getAttribute("role");
    if (explicit) return explicit;
    if (el.tagName === "INPUT") {
      const t = el.type;
      return t === "checkbox" ? "checkbox" : t === "radio" ? "radio" : t === "search" ? "searchbox" : t === "number" ? "spinbutton" : "textbox";
    }
    return ROLES[el.tagName] || "";
  }
  function locators(el, label) {
    const out = [];
    const role = roleOf(el);
    if (role) out.push({ by: "role", role, name: label });
    if (label) out.push({ by: "label", value: label });
    for (const attr of ["data-testid", "data-test", "name", "aria-label", "placeholder", "id"]) {
      const v = el.getAttribute(attr);
      if (v) out.push({ by: "attr", attr, value: clean(v, 80) });
    }
    return out;
  }
  function plainUrl() {
    const q = [...new URLSearchParams(location.search).keys()].map((k) => `${encodeURIComponent(k)}=`).join("&");
    return location.pathname + (q ? "?" + q : "") + (/^#!?\//.test(location.hash) ? location.hash.split("?")[0] : "");
  }
  function leadsToData(el) {
    const href = el.getAttribute("href");
    return !!href && /\/(in|u|user|users|profile|people|members?|company|posts?|status)\/[^/?#]|\d{4,}/i.test(href);
  }
  function observe() {
    if (!document.body) return void 0;
    const ctx = readContext();
    if (ctx.dialog) return void 0;
    const elements2 = [];
    for (const f of ctx.fields || []) {
      const el = byRef(f.ref);
      if (!el || f.at || f.row || !f.label || isSecret(el, f.label)) continue;
      elements2.push({
        kind: "field",
        label: f.label,
        type: KIND[f.type] || "other",
        options: f.options,
        role: roleOf(el),
        required: el.hasAttribute("required") || el.getAttribute("aria-required") === "true",
        locators: locators(el, f.label)
      });
    }
    const cards = /* @__PURE__ */ new Map();
    for (const b of ctx.buttons || []) if (b.row && !b.at) cards.set(b.label, (cards.get(b.label) || /* @__PURE__ */ new Set()).add(b.row));
    const taken = /* @__PURE__ */ new Set();
    for (const b of ctx.buttons || []) {
      const el = byRef(b.ref);
      if (!el || b.at || !b.label || taken.has(b.label) || leadsToData(el)) continue;
      if (b.row && b.row !== b.label && (b.kind === "link" || cards.get(b.label).size < 2)) continue;
      taken.add(b.label);
      elements2.push({ kind: "button", label: b.label, role: roleOf(el), locators: locators(el, b.label) });
    }
    const here = pathKey(location.href);
    const screens = discoverScreens(`${DEFAULT_SELECTOR}, header a[href]`);
    const menu = screens.find((s) => {
      try {
        return pathKey(new URL(s.href, location.href).href) === here;
      } catch {
        return false;
      }
    });
    const leads = screens.filter((s) => s !== menu).slice(0, 40).map((s) => {
      const u = new URL(s.href, location.href);
      return { url: u.pathname + (/^#!?\//.test(u.hash) ? u.hash.split("?")[0] : ""), title: s.title, group: s.group };
    });
    const title = menu?.title || clean(ctx.title || document.title, 80);
    const tables = (ctx.tables || []).map((t) => ({ columns: t.columns }));
    return {
      v: 1,
      host: location.hostname,
      url: plainUrl(),
      title,
      kind: tables.length ? "list" : (ctx.fields || []).length > 3 ? "form" : "other",
      nav_path: menu ? [menu.group, menu.title].filter(Boolean) : title ? [title] : [],
      elements: elements2,
      tables,
      menu: leads
    };
  }
  function fingerprint(o) {
    const parts = [
      o.url.split("?")[0],
      ...o.elements.map((e) => `${e.kind}|${e.label}|${e.type || ""}`).sort(),
      ...o.tables.flatMap((t) => t.columns),
      ...(o.menu || []).map((m) => m.title)
    ];
    let h = 5381;
    for (const c of parts.join("\n")) h = (h << 5) + h + c.charCodeAt(0) | 0;
    return String(h >>> 0);
  }

  // connectors/extension/src/execute.ts
  var RISKY = /log-?out|sign-?out|delete|remove|destroy|cancel|approve|reject|pay|checkout|unsubscribe/i;
  var norm = (s) => s.toLowerCase().replace(/[^\p{L}\p{M}\p{N}]+/gu, " ").trim();
  function routeOf(href) {
    const u = new URL(href, location.href);
    const segment = (s) => /^\d+$|^[0-9a-f]{8,}$|^[0-9a-f-]{36}$/i.test(s) || s.length >= 10 && /\d/.test(s) && /[a-z]/i.test(s) ? "{id}" : s;
    const path = (p) => "/" + p.split("/").filter(Boolean).map(segment).join("/");
    return path(u.pathname) + (/^#!?\//.test(u.hash) ? "#" + path(u.hash.replace(/^#!?/, "").split("?")[0]) : "");
  }
  function find(item, kind, used) {
    const pool = (readContext()[kind] || []).filter((x) => !x.at && !x.row).map((x) => ({ el: byRef(x.ref), label: String(x.label || "") })).filter((x) => x.el && visible(x.el) && !isSecret(x.el, x.label));
    const named = (x) => norm(x.label) === norm(item.label);
    for (const locator of item.locators) {
      const hits = pool.filter((x) => locator.by === "role" ? roleOf(x.el) === locator.role && named(x) : locator.by === "attr" ? x.el.getAttribute(locator.attr) === locator.value : norm(x.label) === norm(locator.value || ""));
      const ok = hits.length === 1 && (kind === "fields" || named(hits[0]));
      used.push({ element: item.element, locator, ok });
      if (ok) {
        used.push({ element: item.element, found: true });
        return hits[0];
      }
    }
    const same3 = pool.filter(named);
    if (!same3.length && (readContext()[kind] || []).some((x) => x.row && named(x))) return void 0;
    used.push({ element: item.element, [same3.length === 1 ? "found" : "missing"]: true });
    return same3.length === 1 ? same3[0] : void 0;
  }
  function go(target) {
    const link = Array.from(document.querySelectorAll("a[href]")).find((a) => {
      try {
        return new URL(a.href).origin === location.origin && routeOf(a.href) === target.route && visible(a);
      } catch {
        return false;
      }
    });
    if (link) {
      link.click();
      return true;
    }
    const r = target.route;
    if (!r.startsWith("/") || r.startsWith("//") || r.includes("{id}") || RISKY.test(r)) return false;
    location.assign(new URL(r, location.origin).href);
    return true;
  }
  function runner(host) {
    const keep = (job) => host.keep("job", job ? JSON.stringify(job) : void 0, false);
    async function carryOn(job, ask) {
      const { target } = job;
      const used = [];
      const fail = (error) => {
        keep();
        return { ok: false, error, used };
      };
      if (routeOf(location.href) !== target.route) {
        if (++job.moves > 2) return fail(`"${target.title}" didn't open`);
        keep(job);
        const lost = () => used.push({ screen: target.title, missing: true });
        if (!go(target)) {
          lost();
          return fail(`I can't find the way to "${target.title}" from here`);
        }
        for (let i = 0; i < 100 && routeOf(location.href) !== target.route; i++) await new Promise((r) => setTimeout(r, 100));
        if (routeOf(location.href) !== target.route) {
          lost();
          return fail(`"${target.title}" didn't open`);
        }
      }
      used.push({ screen: target.title, found: true });
      keep();
      await settle(150, 4e3);
      const wanted = Object.entries(job.params);
      if (wanted.length) {
        const filters = [], values = {};
        for (const [param, value] of wanted) {
          const item = target.fields?.[param];
          const found = item && find(item, "fields", used);
          if (!found) return fail(`I couldn't find "${item?.label || param}" on this screen`);
          const current = findFilters().found.find((x) => x.el === found.el)?.filter;
          if (!current) return fail(`"${found.label}" isn't a filter; it has to be filled in on the screen`);
          filters.push({ ...current, param });
          values[param] = value;
        }
        try {
          await applyFilters({ path: pathKey(location.href), title: target.title, filters }, values, /* @__PURE__ */ new Map());
        } catch (e) {
          return fail(String(e?.message || e));
        }
      }
      if (job.press && target.button) {
        let found = find(target.button, "buttons", used);
        if (!found) return fail(`I couldn't find the "${target.button.label}" button`);
        if (job.confirm || target.risk !== "safe") {
          if (!await ask(`Press "${found.label}"?`)) return { ok: false, declined: true, error: "the user said no", used };
          found = find(target.button, "buttons", []);
          if (!found) return fail("it went away before it could be pressed");
        }
        await flash(found.el, 300);
        press(found.el);
      }
      return { ok: true, used };
    }
    return async (call, ask) => {
      if (call.tool === "look") {
        let job;
        try {
          job = JSON.parse(host.recall("job", false) || "null") || void 0;
        } catch {
        }
        if (!job || job.until < Date.now()) {
          keep();
          return void 0;
        }
        return carryOn(job, ask);
      }
      keep();
      if (!call.target) return void 0;
      return carryOn({
        target: call.target,
        params: call.args?.params || {},
        press: call.tool === "action",
        confirm: !!call.confirm,
        until: Date.now() + 15e4,
        moves: 0
      }, ask);
    };
  }

  // connectors/extension/src/guide.ts
  var CSS3 = `:host{all:initial}
div{position:fixed;left:16px;bottom:16px;z-index:2147483646;width:260px;max-height:45vh;overflow:auto;box-sizing:border-box;
  padding:12px 14px;border-radius:12px;border:1px solid #cbd5e1;background:#fff;color:#1f2937;font:13px/1.45 system-ui,sans-serif;
  box-shadow:0 8px 28px rgba(0,0,0,.18)}
p{margin:0 0 8px}ul{margin:0 0 8px;padding-left:18px}
button{font:inherit;padding:5px 12px;border-radius:8px;border:1px solid #cbd5e1;background:#fff;color:inherit;cursor:pointer}`;
  function guide(keep, kept, done) {
    let seen = [];
    try {
      seen = JSON.parse(kept || "").seen || [];
    } catch {
    }
    const host = document.createElement("airhail-guide");
    host.setAttribute(WIDGET_ATTR, "guide");
    const root = host.attachShadow({ mode: "open" });
    const style = document.createElement("style");
    style.textContent = CSS3;
    const box = document.createElement("div");
    box.setAttribute("role", "status");
    root.append(style, box);
    document.body.append(host);
    const save = () => keep(JSON.stringify({ seen }));
    const remove = () => host.remove();
    const line = (tag, text2) => Object.assign(document.createElement(tag), { textContent: text2 });
    function draw() {
      const left = discoverScreens().filter((s) => {
        try {
          return !seen.includes(pathKey(new URL(s.href, location.href).href));
        } catch {
          return false;
        }
      });
      const list = document.createElement("ul");
      list.append(...left.slice(0, 8).map((s) => line("li", s.title)));
      const close = line("button", "Done");
      close.onclick = () => {
        keep("");
        remove();
        done();
      };
      box.replaceChildren(
        line("p", `AirHail is learning this app. Screens opened: ${seen.length}.`),
        line("p", left.length ? `Open these from the menu when you can${left.length > 8 ? ` (and ${left.length - 8} more)` : ""}:` : "Every screen in the menu has been opened. Open any others you use."),
        list,
        close
      );
    }
    save();
    draw();
    return {
      /** The screen on show has been looked at. */
      saw() {
        const here = pathKey(location.href);
        if (!seen.includes(here)) {
          seen.push(here);
          save();
        }
        draw();
      },
      remove
    };
  }

  // connectors/extension/src/shared.ts
  function toBase64(data) {
    let s = "";
    for (const b of new Uint8Array(data)) s += String.fromCharCode(b);
    return btoa(s);
  }
  function fromBase64(text2) {
    return Uint8Array.from(atob(text2), (c) => c.charCodeAt(0)).buffer;
  }

  // connectors/extension/src/content.ts
  var PANEL = `[${WIDGET_ATTR}="panel"]`;
  var Line = class {
    constructor(post) {
      this.post = post;
      this.readyState = WebSocket.CONNECTING;
      this.binaryType = "arraybuffer";
    }
    send(d) {
      if (this.readyState !== WebSocket.OPEN) return;
      this.post(typeof d === "string" ? { t: "text", d } : { t: "sound", d: toBase64(d) });
    }
    close() {
      if (this.readyState >= WebSocket.CLOSING) return;
      this.post({ t: "close" });
      this.ended(1e3);
    }
    opened() {
      this.readyState = WebSocket.OPEN;
      this.onopen?.();
    }
    ended(code, reason = "") {
      if (this.readyState === WebSocket.CLOSED) return;
      this.readyState = WebSocket.CLOSED;
      this.onclose?.({ code, reason });
    }
  };
  var RemoteMic = class {
    constructor(post, onChunk, lost) {
      this.post = post;
      this.onChunk = onChunk;
      this.lost = lost;
      this.muted = false;
      this.level = 0;
      this.on = false;
    }
    start() {
      if (this.on) return Promise.resolve();
      this.starting?.fail(new Error("Started again"));
      return new Promise((ok, fail) => {
        this.starting = { ok, fail };
        this.post({ t: "mic", on: true });
      });
    }
    stop() {
      if (this.on || this.starting) this.post({ t: "mic", on: false });
      this.starting?.fail(new Error("Stopped"));
      this.starting = void 0;
      this.on = false;
      this.level = 0;
    }
    answered(ok, why) {
      const s = this.starting, was = this.on;
      this.starting = void 0;
      this.on = ok && !!s;
      if (s) ok ? s.ok() : s.fail(new Error(why));
      else if (!ok && was) this.lost();
    }
    /** The worker is gone; the client connects again and carries on. */
    cut() {
      this.starting?.fail(new Error("Try again"));
      this.starting = void 0;
      this.on = false;
    }
    heard(pcm) {
      if (!this.on) return;
      const v = new Int16Array(pcm);
      if (this.muted) v.fill(0);
      let peak = 0;
      for (const x of v) peak = Math.max(peak, Math.abs(x));
      this.level = Math.min(1, peak / 32767 * 4);
      this.onChunk(pcm);
    }
  };
  function start() {
    let port, line, mic, pg;
    let over = false, ping = 0;
    let tab = {}, lasting = {};
    const post = (m) => {
      try {
        port?.postMessage(m);
      } catch {
      }
    };
    const theirs = () => Array.from(document.querySelectorAll(PANEL)).some((e) => e !== own);
    let own;
    const watch = new MutationObserver(() => {
      if (pg && theirs()) stop("The site has its own AirHail");
    });
    function stop(state) {
      if (over) return;
      if (state) post({ t: "state", d: state });
      over = true;
      clearInterval(ping);
      watch.disconnect();
      stopLearning();
      guiding?.remove();
      guiding = void 0;
      document.removeEventListener("visibilitychange", onHide);
      pg?.destroy();
      pg = void 0;
      running = false;
      port?.disconnect();
      port = void 0;
    }
    function dial() {
      try {
        port = chrome.runtime.connect({ name: "page" });
      } catch {
        return stop();
      }
      const mine = port;
      port.onMessage.addListener((m) => {
        if (mine === port) got(m);
      });
      port.onDisconnect.addListener(() => {
        void chrome.runtime?.lastError;
        if (mine !== port) return;
        port = void 0;
        if (over) return;
        if (!chrome.runtime?.id) return stop();
        mic?.cut();
        line?.ended(1006);
      });
    }
    const host = {
      run: (call, ask) => runner(host)(call, ask),
      connect: () => {
        if (!port) dial();
        line = new Line(post);
        post({ t: "open" });
        return line;
      },
      microphone: (onChunk) => mic = new RemoteMic(post, onChunk, () => pg?.pause()),
      recall: (name, long) => (long ? lasting : tab)[name],
      keep: (name, value, long) => {
        const kept = long ? lasting : tab;
        if (value) kept[name] = value;
        else delete kept[name];
        if (name === "mode" || name === "wake") {
          if (value) post({ t: "pref", name, d: value });
          return;
        }
        post({ t: "keep", name, d: value, lasting: long });
      }
    };
    function got(m) {
      switch (m.t) {
        case "setup":
          if (pg || over) return;
          if (theirs()) {
            post({ t: "state", d: "The site has its own AirHail" });
            stop();
            return;
          }
          ({ tab, lasting } = m);
          tab.mode = m.mode;
          delete lasting.wake;
          pg = new AirHailClient({
            server: "extension",
            key: "extension",
            host,
            speak: m.speak,
            listen: m.mode,
            wakeWord: String(m.wake).split(",").map((w) => w.trim()),
            followUp: m.followUp,
            app: { name: document.title.slice(0, 80) || location.hostname, description: `the website ${location.hostname}` },
            shortcuts: { panel: "alt+k", talk: "alt+l" }
          });
          setTimeout(() => {
            own = document.querySelector(PANEL) || void 0;
            watch.observe(document.body, { childList: true });
          }, 0);
          pg.on("state", (s) => post({ t: "state", d: s }));
          if (m.learn) startLearning();
          if (m.learn && tab.guide) startGuide();
          return;
        case "opened":
          return line?.opened();
        case "text":
          return line?.onmessage?.({ data: m.d });
        case "closed":
          return line?.ended(m.code, m.reason);
        case "mic":
          return mic?.answered(m.ok, m.why || "The microphone isn't available");
        case "sound":
          return mic?.heard(fromBase64(m.d));
        case "show":
          return pg?.open();
        case "guide":
          startLearning();
          return startGuide();
        case "learn":
          return m.on ? startLearning() : stopLearning();
        case "off":
          return stop();
        case "restart":
          stop();
          return void setTimeout(run, 100);
      }
    }
    let learning, later = 0;
    const sent = /* @__PURE__ */ new Set();
    let guiding;
    function startGuide() {
      if (guiding) return;
      guiding = guide((value) => host.keep("guide", value || void 0, false), tab.guide, () => {
        guiding = void 0;
      });
      soon();
    }
    function look() {
      if (over || document.hidden || theirs()) return;
      const o = observe();
      if (!o) return;
      guiding?.saw();
      if (!o.elements.length && !o.menu.length) return;
      const f = fingerprint(o);
      if (sent.has(f)) return;
      sent.add(f);
      post({ t: "learn", d: o });
    }
    let since = 0;
    const soon = () => {
      const now = Date.now();
      since ||= now;
      clearTimeout(later);
      later = window.setTimeout(() => {
        since = 0;
        look();
      }, Math.max(0, Math.min(1500, since + 6e3 - now)));
    };
    function startLearning() {
      if (learning) return;
      learning = new MutationObserver(soon);
      learning.observe(document.body, { childList: true, subtree: true });
      window.addEventListener("popstate", soon);
      window.addEventListener("hashchange", soon);
      soon();
    }
    function stopLearning() {
      learning?.disconnect();
      learning = void 0;
      clearTimeout(later);
      since = 0;
      window.removeEventListener("popstate", soon);
      window.removeEventListener("hashchange", soon);
    }
    const onHide = () => {
      if (document.hidden && (pg?.state === "listening" || pg?.state === "standby")) pg.pause();
    };
    document.addEventListener("visibilitychange", onHide);
    ping = window.setInterval(() => post({ t: "ping" }), 2e4);
    dial();
  }
  var running = false;
  function run() {
    if (running) return;
    running = true;
    start();
  }
  var g = globalThis;
  if (g.__airhailRun) g.__airhailRun();
  else {
    g.__airhailRun = run;
    run();
  }
})();
