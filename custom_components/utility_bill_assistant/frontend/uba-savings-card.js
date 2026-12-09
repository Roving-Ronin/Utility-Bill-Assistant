// Utility Bill Assistant: what your solar and battery saved, over a period you pick.
//   type: custom:uba-savings-card
//   period: month        # today, week (7 days), month, year (12 months) or lifetime
//   title: My solar      # optional
//
// After Home Energy Advisor's "What your installation earned" card (consultingtedds/ha-home-energy-advisor,
// frontend/hea-installation-card.js, MIT licence, Copyright (c) 2026 Tedds Consulting): the parts, a total and a
// note, each figure marked as a gain or a loss. Written for Utility Bill Assistant's own sensors. The page is built
// with text nodes only: nothing from a sensor is ever read as HTML.
const ENTITIES_WS = "utility_bill_assistant/entities";
const PERIODS = [
  ["today", "Today"],
  ["week", "7 days"],
  ["month", "This month"],
  ["year", "12 months"],
  ["lifetime", "Lifetime"],
];
const PARTS = [
  ["saving_solar", "Solar saved"],
  ["saving_battery", "Battery saved"],
];
const TOTAL = ["saving_total", "Total saved"];
const FEED_IN = ["export_earned", "Feed-in paid to you"];
// today, month and lifetime have a sensor each; 7 days and 12 months add up the lifetime sensor's statistics
const FROM_STATE = { today: "today", month: "month", lifetime: "lifetime" };

function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

class UbaSavingsCard extends HTMLElement {
  static getStubConfig() {
    return { period: "month" };
  }

  setConfig(config) {
    const periods = PERIODS.map(([p]) => p);
    if (config.period && !periods.includes(config.period)) {
      throw new Error(`period must be one of ${periods.join(", ")}`);
    }
    this._config = config;
    this._period = config.period || "month";
    this._figures = null;
    this._render();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._load();
    else if (this._entities && FROM_STATE[this._period]) this._fromStates();
  }

  getCardSize() {
    return 4;
  }

  getGridOptions() {
    return { columns: 6, min_columns: 4, rows: "auto" };
  }

  async _load() {
    try {
      this._entities = await this._hass.callWS({ type: ENTITIES_WS });
      this._error = null;
    } catch (err) {
      this._error = "Utility Bill Assistant isn't set up yet.";
      this._render();
      return;
    }
    await this._refresh();
  }

  async _refresh() {
    if (FROM_STATE[this._period]) {
      this._fromStates();
      return;
    }
    const request = (this._request = (this._request || 0) + 1);
    const now = new Date();
    const start = new Date(now);
    if (this._period === "week") {
      start.setDate(start.getDate() - 7);
    } else {
      start.setFullYear(start.getFullYear() - 1, start.getMonth() + 1, 1);
      start.setHours(0, 0, 0, 0);
    }
    const keys = [...PARTS, TOTAL, FEED_IN].map(([k]) => k);
    const ids = keys.map((k) => this._entities[`${k}_lifetime`]).filter(Boolean);
    try {
      const stats = await this._hass.callWS({
        type: "recorder/statistics_during_period",
        start_time: start.toISOString(),
        end_time: now.toISOString(),
        statistic_ids: ids,
        period: this._period === "week" ? "day" : "month",
        types: ["change"],
      });
      if (request !== this._request) return;
      this._figures = {};
      for (const key of keys) {
        const rows = stats[this._entities[`${key}_lifetime`]] || [];
        this._figures[key] = rows.length ? rows.reduce((sum, r) => sum + (r.change || 0), 0) : null;
      }
      this._note = `Since ${start.toLocaleDateString()}`;
    } catch (err) {
      if (request !== this._request) return;
      this._figures = null;
      this._error = "Couldn't read the statistics.";
    }
    this._render();
  }

  _fromStates() {
    const suffix = FROM_STATE[this._period];
    const figures = {};
    for (const [key] of [...PARTS, TOTAL, FEED_IN]) {
      const state = this._hass.states[this._entities[`${key}_${suffix}`]];
      const value = state ? Number(state.state) : NaN;
      figures[key] = Number.isFinite(value) ? value : null;
    }
    const bill = this._hass.states[this._entities[`bill_actual_${suffix}`]];
    const from = bill && bill.attributes.counting_from;
    const note = suffix === "lifetime" && from ? `Since ${new Date(from).toLocaleDateString()}` : null;
    if (JSON.stringify(figures) === JSON.stringify(this._figures) && note === this._note) return;
    this._figures = figures;
    this._note = note;
    this._render();
  }

  _money(value) {
    if (value === null || value === undefined) return "-";
    const currency = (this._hass && this._hass.config && this._hass.config.currency) || "AUD";
    const locale = (this._hass && this._hass.locale && this._hass.locale.language) || undefined;
    return new Intl.NumberFormat(locale, { style: "currency", currency }).format(value);
  }

  _line(kind, [key, label]) {
    const value = this._figures ? this._figures[key] : null;
    const tone = value > 0.005 ? "gain" : value < -0.005 ? "loss" : "";
    return h("div", { class: kind }, h("span", { class: "label" }, label),
      h("span", { class: `value ${tone}` }, this._money(value)));
  }

  _render() {
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    const root = this.shadowRoot;
    root.replaceChildren();
    root.append(h("style", {}, `
      ha-card { padding: 16px; color: var(--primary-text-color); }
      .title { font-size: 1.2em; font-weight: 500; margin-bottom: 8px; color: var(--primary-text-color); }
      .periods { display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 12px; }
      .periods button { font: inherit; padding: 4px 10px; border-radius: 16px; cursor: pointer;
        border: 1px solid var(--divider-color); background: none; color: var(--primary-text-color); }
      .periods button.on { background: var(--primary-color); color: var(--text-primary-color, #fff);
        border-color: var(--primary-color); }
      .part, .total, .feed { display: flex; justify-content: space-between; align-items: baseline; gap: 12px;
        padding: 2px 0; }
      .label { color: var(--secondary-text-color); }
      .value { color: var(--primary-text-color); white-space: nowrap; }
      .value.gain { color: var(--success-color, #43a047); }
      .value.loss { color: var(--error-color, #db4437); }
      .total { margin-top: 6px; padding-top: 6px; border-top: 1px solid var(--divider-color); font-weight: 500; }
      .total .value { font-size: 1.4em; }
      .feed { margin-top: 8px; font-size: 0.9em; }
      .hint { margin-top: 8px; font-size: 0.85em; color: var(--secondary-text-color); }
    `));
    const card = h("ha-card");
    card.append(h("div", { class: "title" }, (this._config && this._config.title) || "What solar and the battery saved"));
    card.append(h("div", { class: "periods" }, PERIODS.map(([p, label]) =>
      h("button", { class: p === this._period ? "on" : "", onclick: () => this._choose(p) }, label))));
    if (this._error) {
      card.append(h("div", { class: "hint" }, this._error));
    } else {
      card.append(...PARTS.map((part) => this._line("part", part)), this._line("total", TOTAL),
        this._line("feed", FEED_IN));
      card.append(h("div", { class: "hint" },
        "Against the bill without them, on the plan you'd be on. Feed-in is counted in the savings above, not added.",
        this._note ? ` ${this._note}.` : ""));
    }
    root.append(card);
  }

  _choose(period) {
    if (period === this._period) return;
    this._period = period;
    this._figures = null;
    this._render();
    if (this._entities) this._refresh();
  }
}

if (!customElements.get("uba-savings-card")) customElements.define("uba-savings-card", UbaSavingsCard);
window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "uba-savings-card")) {
  window.customCards.push({
    type: "uba-savings-card",
    name: "Utility Bill Assistant: solar and battery savings",
    description: "What solar and the battery saved over today, 7 days, this month, 12 months or since counting began.",
    preview: false,
  });
}
