// Utility Bill Assistant: your bills, with their checks, breakdowns, totals and the account's balance; admins can add,
// edit and delete them here.
//   type: custom:uba-bills-card
//   utility: electricity   # optional: the tab it opens on (electricity, gas or water)
//   title: Bills           # optional
//   tabs: false            # optional: no Electricity / Gas / Water tabs (the page chooses)
//
// Everything comes from the websocket command utility_bill_assistant/bills; adding, editing and deleting go through
// utility_bill_assistant/bill/save and /bill/delete, which Home Assistant refuses for anyone but an admin. The page
// is built with text nodes only: nothing from a bill (a note, a plan's name) is ever read as HTML.
const WS_BILLS = "utility_bill_assistant/bills";
const WS_SAVE = "utility_bill_assistant/bill/save";
const WS_DELETE = "utility_bill_assistant/bill/delete";
const NAMES = { electricity: "Electricity", gas: "Gas", water: "Water" };

function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "value") el.value = v;
    else el.setAttribute(k, v);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

class UbaBillsCard extends HTMLElement {
  static getStubConfig() {
    return {};
  }

  setConfig(config) {
    this._config = config || {};
    this._utility = this._config.utility || null;
    this._open = new Set();
    this._render();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._load();
  }

  getCardSize() {
    return 8;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  async _load() {
    try {
      this._data = await this._hass.callWS({ type: WS_BILLS });
      this._error = null;
      const utilities = this._data.utilities || [];
      if (!this._config.utility && !utilities.includes(this._utility)) this._utility = utilities[0] || "electricity";
    } catch (err) {
      this._error = "Utility Bill Assistant isn't set up yet.";
    }
    this._render();
  }

  // ----- formatting -----

  _money(value, credit = false) {
    if (value === null || value === undefined) return "-";
    const currency = (this._data && this._data.currency) || (this._hass && this._hass.config.currency) || "AUD";
    const locale = (this._hass && this._hass.locale && this._hass.locale.language) || undefined;
    const text = new Intl.NumberFormat(locale, { style: "currency", currency }).format(Math.abs(value));
    if (credit) return value < 0 ? `Cr ${text}` : text;
    return value < 0 ? `\u2212${text}` : text;
  }

  _diff(value) {
    if (value === null || value === undefined) return "";
    if (Math.abs(value) < 0.005) return "matches";
    return `bill is ${value > 0 ? "+" : "\u2212"}${this._money(Math.abs(value))}`;
  }

  _date(iso) {
    if (!iso) return "-";
    const locale = (this._hass && this._hass.locale && this._hass.locale.language) || undefined;
    return new Date(`${iso}T00:00:00`).toLocaleDateString(locale, { day: "numeric", month: "short", year: "numeric" });
  }

  _kwh(value) {
    return value === null || value === undefined ? "-" : `${Number(value).toLocaleString(undefined, { maximumFractionDigits: 2 })} kWh`;
  }

  // ----- rendering -----

  _render() {
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    const root = this.shadowRoot;
    root.replaceChildren(h("style", {}, STYLE));
    const card = h("ha-card");
    card.append(h("div", { class: "title" }, this._config.title || "Bills"));
    if (this._error) {
      card.append(h("div", { class: "hint" }, this._error));
    } else if (!this._data) {
      card.append(h("div", { class: "hint" }, "Loading\u2026"));
    } else {
      card.append(this._tabs(), this._summary(), this._forms(), this._list());
    }
    root.append(card);
  }

  _tabs() {
    const utilities = this._data.utilities || [];
    if (this._config.tabs === false || utilities.length < 2) return "";
    return h("div", { class: "tabs" }, utilities.map((u) =>
      h("button", { class: u === this._utility ? "on" : "", onclick: () => this._choose(u) }, NAMES[u] || u)));
  }

  _summary() {
    const out = h("div", { class: "summary" });
    const balance = (this._data.balance || {})[this._utility];
    if (balance) {
      const owing = balance.balance > 0;
      out.append(h("div", { class: "balance" },
        h("span", { class: "label" }, "Account"),
        h("span", { class: `value ${owing ? "loss" : "gain"}` },
          Math.abs(balance.balance) < 0.005 ? "Square" : `${owing ? "Owing" : "In credit"} ${this._money(Math.abs(balance.balance))}`)),
        h("div", { class: "hint" },
          `After the bill to ${this._date(balance.as_of)} (${this._money(balance.after_bill, true)})`,
          balance.payments_since ? `, less ${this._money(balance.payments_since)} paid since.` : "."));
    }
    const totals = (this._data.totals || {})[this._utility];
    if (totals && totals.all.bills) {
      const electricity = this._utility === "electricity";
      const head = ["", "Bills", "Total", "A day", ...(electricity ? ["Bought", "Sold"] : [])];
      const row = (label, t) => h("tr", {},
        h("td", {}, label), h("td", {}, t.bills), h("td", {}, this._money(t.amount, true)),
        h("td", {}, t.per_day === null ? "-" : this._money(t.per_day, true)),
        ...(electricity ? [h("td", {}, this._kwh(t.import_kwh)), h("td", {}, this._kwh(t.export_kwh))] : []));
      out.append(h("table", { class: "totals" },
        h("thead", {}, h("tr", {}, head.map((c) => h("th", {}, c)))),
        h("tbody", {}, Object.entries(totals.years).map(([y, t]) => row(y, t)), row("All", totals.all))));
    }
    if (this._data.admin) {
      out.append(h("div", { class: "actions" },
        h("button", { class: "primary", onclick: () => this._edit(null) }, "Add a bill")));
    }
    return out;
  }

  _list() {
    const bills = (this._data.bills || []).filter((b) => b.utility === this._utility);
    if (!bills.length) return h("div", { class: "hint" }, `No ${(NAMES[this._utility] || "").toLowerCase()} bills entered yet.`);
    return h("div", { class: "bills" }, bills.map((b) => this._bill(b)));
  }

  _bill(bill) {
    const open = this._open.has(bill.id);
    const check = bill.lines_priced !== undefined && bill.lines_priced !== null
      ? `Priced on your plan: ${this._diff(bill.lines_difference)}`
      : bill.counted !== null && bill.counted !== undefined ? `Counted: ${this._diff(bill.difference)}` : "";
    const head = h("button", { class: "bill-head", onclick: () => this._toggle(bill.id) },
      h("span", { class: "when" }, `${this._date(bill.start)} \u2013 ${this._date(bill.end)}`,
        h("span", { class: "days" }, ` \u00b7 ${bill.days} days`)),
      h("span", { class: "check" }, check),
      h("span", { class: `amount ${bill.amount < 0 ? "gain" : ""}` }, this._money(bill.amount, true)));
    const item = h("div", { class: `bill ${open ? "open" : ""}` }, head);
    if (open) item.append(this._detail(bill));
    return item;
  }

  _detail(bill) {
    const out = h("div", { class: "detail" });
    const detail = bill.lines_detail;
    if (detail) {
      out.append(h("div", { class: "section" }, `Priced on ${bill.plan || "your plan"}`));
      out.append(h("table", { class: "lines" },
        h("tbody", {},
          detail.lines.map((l) => h("tr", {},
            h("td", {}, `${l.stream === "import" ? "Bought" : "Sold"}: ${l.name}`),
            h("td", {}, this._kwh(l.kwh)), h("td", { class: "rate" }, l.rate),
            h("td", {}, this._money(l.cost, true)))),
          h("tr", {}, h("td", {}, "Supply charge"), h("td", {}, `${detail.supply.days} days`),
            h("td", { class: "rate" }, `${this._money(detail.supply.rate)}/day`),
            h("td", {}, this._money(detail.supply.cost))),
          h("tr", { class: "sum" }, h("td", {}, "Total"), h("td", {}), h("td", {}),
            h("td", {}, this._money(bill.lines_priced, true))))));
    }
    if (Array.isArray(bill.periods) && bill.periods.length) {
      out.append(h("div", { class: "section" }, "Each line beside what was counted"));
      out.append(h("table", { class: "lines" }, h("tbody", {}, bill.periods.map((r) => h("tr", {},
        h("td", {}, `${r.stream === "import" ? "Bought" : "Sold"}: ${r.name}`),
        h("td", {}, `bill ${this._kwh(r.bill_kwh)}`),
        h("td", {}, r.counted_kwh === null ? "not counted" : `counted ${this._kwh(r.counted_kwh)}`),
        h("td", {}, r.difference_kwh === null ? "" : `${r.difference_kwh >= 0 ? "+" : "\u2212"}${Math.abs(r.difference_kwh)}`))))));
    }
    if (bill.priced_parts) {
      out.append(h("div", { class: "section" }, "Priced on your plan"));
      out.append(h("table", { class: "lines" }, h("tbody", {},
        Object.entries(bill.priced_parts).filter(([, v]) => typeof v === "number").map(([k, v]) =>
          h("tr", {}, h("td", {}, k.replace(/_/g, " ")), h("td", {}, this._money(v)))))));
    }
    const checks = [];
    if (bill.lines_priced !== undefined && bill.lines_priced !== null) {
      checks.push(["The bill's kWh on your plan", bill.lines_priced, bill.lines_difference]);
    }
    if (bill.plan_counted !== undefined && bill.plan_counted !== null) {
      checks.push(["What was counted, on your plan", bill.plan_counted, bill.plan_counted_difference]);
    }
    if (bill.counted !== undefined && bill.counted !== null) {
      checks.push([bill.utility === "electricity" ? "The meters, at the recorded prices" : "Its days on your plan",
        bill.counted, bill.difference]);
    }
    if (checks.length) {
      out.append(h("div", { class: "section" }, "Checks"));
      out.append(h("table", { class: "lines" }, h("tbody", {}, checks.map(([label, value, diff]) => h("tr", {},
        h("td", {}, label), h("td", {}, this._money(value, true)), h("td", {}, this._diff(diff)))))));
      if (bill.complete === false || bill.periods_complete === false) {
        out.append(h("div", { class: "hint" }, "Not every day of this bill was counted."));
      }
    }
    if (bill.opening_balance !== undefined && bill.opening_balance !== null) {
      out.append(h("div", { class: "hint" },
        `Account: ${this._money(bill.opening_balance, true)} before this bill, ${this._money(bill.closing_balance, true)} after.`));
    }
    if (bill.note) out.append(h("div", { class: "hint" }, `Note: ${bill.note}`));
    if (this._data.admin) {
      out.append(h("div", { class: "actions" },
        h("button", { onclick: () => this._edit(bill) }, "Edit"),
        h("button", { class: "danger", onclick: () => this._delete(bill) }, "Delete")));
    }
    return out;
  }

  // ----- the form -----

  _forms() {
    if (!this._form) return "";
    const f = this._form;
    const field = (key, label, type, value, extra = {}) => h("label", {},
      h("span", {}, label),
      h("input", { type, value: value === null || value === undefined ? "" : value, step: type === "number" ? "any" : null,
        oninput: (e) => { f.values[key] = e.target.value; }, ...extra }));
    const boxes = f.fields.map((x) => field(x.key, x.label, "number", f.values[x.key], { min: "0" }));
    return h("div", { class: "form" },
      h("div", { class: "section" }, f.id ? "Edit the bill" : "Add a bill"),
      f.plan ? h("div", { class: "hint" }, `Each line is a period of ${f.plan}: enter the kWh the bill shows for it, and leave out a line the bill doesn't have.`) : "",
      h("div", { class: "grid" },
        field("start", "From", "date", f.values.start),
        field("end", "To", "date", f.values.end),
        field("amount", "Amount (negative for a credit)", "number", f.values.amount),
        field("opening_balance", "Opening balance (negative in credit)", "number", f.values.opening_balance),
        ...boxes,
        field("note", "Note", "text", f.values.note)),
      f.error ? h("div", { class: "error" }, f.error) : "",
      h("div", { class: "actions" },
        h("button", { class: "primary", onclick: () => this._save() }, f.saving ? "Saving\u2026" : "Save"),
        h("button", { onclick: () => { this._form = null; this._render(); } }, "Cancel")));
  }

  _edit(bill) {
    const forms = this._data.forms || {};
    const form = forms[this._utility] || { fields: [] };
    const values = { amount: 0 };
    let fields = form.fields;
    let plan = form.plan || null;
    if (bill) {
      for (const k of ["start", "end", "amount", "opening_balance", "note", "import_kwh", "export_kwh",
        "start_read", "end_read", "heating_value", "correction", "usage_mj", "usage_kl"]) {
        if (bill[k] !== undefined && bill[k] !== null) values[k] = bill[k];
      }
      if (bill.utility === "electricity") {
        fields = bill.form_fields || fields;
        plan = Array.isArray(bill.periods) && bill.periods.length ? bill.plan : null;
        for (const r of bill.periods || []) values[`${r.stream}:${r.period}`] = r.bill_kwh;
      }
    }
    this._form = { id: bill ? bill.id : null, utility: this._utility, plan, fields, values, error: null };
    this._render();
  }

  async _save() {
    const f = this._form;
    const v = f.values;
    const number = (x) => (x === "" || x === null || x === undefined ? undefined : Number(x));
    const bill = { utility: f.utility, start: v.start, end: v.end, amount: number(v.amount), note: v.note || "" };
    if (number(v.opening_balance) !== undefined) bill.opening_balance = number(v.opening_balance);
    const lines = {};
    for (const x of f.fields) {
      const value = number(v[x.key]);
      if (value === undefined) continue;
      if (x.key.includes(":")) lines[x.key] = value;
      else bill[x.key] = value;
    }
    if (Object.keys(lines).length) {
      bill.lines = lines;
      if (f.plan) bill.plan = f.plan;
    }
    if (!bill.start || !bill.end) {
      f.error = "Enter the bill's dates.";
      this._render();
      return;
    }
    f.saving = true;
    this._render();
    try {
      const msg = { type: WS_SAVE, bill };
      if (f.id) msg.bill_id = f.id;
      const saved = await this._hass.callWS(msg);
      this._form = null;
      this._open.add(saved.id);
      await this._load();
    } catch (err) {
      f.saving = false;
      f.error = (err && err.message) || "Couldn't save the bill.";
      this._render();
    }
  }

  async _delete(bill) {
    if (!window.confirm(`Delete the bill for ${this._date(bill.start)} \u2013 ${this._date(bill.end)} (${this._money(bill.amount, true)})? This can't be undone.`)) return;
    try {
      await this._hass.callWS({ type: WS_DELETE, bill_id: bill.id });
      await this._load();
    } catch (err) {
      window.alert((err && err.message) || "Couldn't delete the bill.");
    }
  }

  _toggle(id) {
    if (this._open.has(id)) this._open.delete(id);
    else this._open.add(id);
    this._render();
  }

  _choose(utility) {
    this._utility = utility;
    this._form = null;
    this._render();
  }
}

const STYLE = `
  ha-card { padding: 16px; color: var(--primary-text-color); }
  .title { font-size: 1.2em; font-weight: 500; margin-bottom: 8px; }
  .tabs { display: flex; gap: 4px; margin-bottom: 12px; }
  button { font: inherit; padding: 4px 12px; border-radius: 16px; cursor: pointer;
    border: 1px solid var(--divider-color, #ddd); background: none; color: var(--primary-text-color); }
  .tabs button.on, button.primary { background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff);
    border-color: var(--primary-color, #03a9f4); }
  button.danger { color: var(--error-color, #db4437); border-color: var(--error-color, #db4437); }
  .balance { display: flex; justify-content: space-between; align-items: baseline; font-weight: 500; }
  .balance .value { font-size: 1.4em; }
  .label { color: var(--secondary-text-color); }
  .gain { color: var(--success-color, #43a047); }
  .loss { color: var(--error-color, #db4437); }
  .hint { font-size: 0.85em; color: var(--secondary-text-color); margin: 4px 0; }
  .error { color: var(--error-color, #db4437); margin: 8px 0; }
  table { width: 100%; border-collapse: collapse; font-size: 0.9em; margin: 6px 0; }
  th, td { text-align: right; padding: 3px 6px; white-space: nowrap; }
  th:first-child, td:first-child { text-align: left; white-space: nowrap; }
  th { color: var(--secondary-text-color); font-weight: 500; border-bottom: 1px solid var(--divider-color, #ddd); }
  tr.sum td { border-top: 1px solid var(--divider-color, #ddd); font-weight: 500; }
  td.rate { color: var(--secondary-text-color); white-space: normal; }
  .actions { display: flex; gap: 8px; margin: 8px 0; }
  .bills { margin-top: 8px; border-top: 1px solid var(--divider-color, #ddd); }
  .bill { border-bottom: 1px solid var(--divider-color, #ddd); }
  .bill-head { display: flex; width: 100%; gap: 12px; align-items: baseline; border: none; border-radius: 0;
    padding: 8px 0; text-align: left; }
  .when { flex: 1; }
  .days, .check { color: var(--secondary-text-color); font-size: 0.85em; }
  .amount { font-weight: 500; white-space: nowrap; }
  .detail { padding: 0 0 8px 8px; }
  .section { font-weight: 500; margin-top: 10px; }
  .form { margin: 12px 0; padding: 12px; border: 1px solid var(--divider-color, #ddd); border-radius: 12px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 8px 12px; margin-top: 8px; }
  label { display: flex; flex-direction: column; gap: 2px; font-size: 0.85em; color: var(--secondary-text-color); }
  input { font: inherit; padding: 6px 8px; border-radius: 8px; border: 1px solid var(--divider-color, #ddd);
    background: var(--card-background-color); color: var(--primary-text-color); }
`;

if (!customElements.get("uba-bills-card")) customElements.define("uba-bills-card", UbaBillsCard);
window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "uba-bills-card")) {
  window.customCards.push({
    type: "uba-bills-card",
    name: "Utility Bill Assistant: bills",
    description: "Your bills with their checks, breakdowns, totals and the account's balance; admins can add, edit and delete them.",
    preview: false,
  });
}
