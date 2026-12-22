// Utility Bill Assistant: a second row of tabs under the dashboard's own (Electricity, Gas, Water), across the top of
// each of a utility's pages, the page shown highlighted.
//   type: custom:uba-tabs-card
//   tabs:
//     - path: bill        # a view's path in this dashboard
//       label: Overview
//
// Moving between them is Home Assistant's own navigation (the URL, then "location-changed"), so the back button and
// links work as for any view. Built with text nodes only.
function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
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

class UbaTabsCard extends HTMLElement {
  constructor() {
    super();
    this._moved = () => this._render();
  }

  setConfig(config) {
    if (!config || !Array.isArray(config.tabs) || !config.tabs.length) throw new Error("tabs is required");
    this._config = config;
    this._render();
  }

  set hass(_hass) {}

  connectedCallback() {
    window.addEventListener("location-changed", this._moved);
    window.addEventListener("popstate", this._moved);
    this._render();
  }

  disconnectedCallback() {
    window.removeEventListener("location-changed", this._moved);
    window.removeEventListener("popstate", this._moved);
  }

  getCardSize() {
    return 1;
  }

  getGridOptions() {
    return { columns: "full", rows: "auto" };
  }

  _where() {
    // /<dashboard>/<view>: the dashboard and the view shown
    const parts = window.location.pathname.split("/").filter(Boolean);
    return { base: `/${parts[0] || ""}`, view: parts[1] || "" };
  }

  _go(path) {
    const { base, view } = this._where();
    if (path === view) return;
    window.history.pushState(null, "", `${base}/${path}`);
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
  }

  _render() {
    if (!this._config) return;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    const { view } = this._where();
    const tabs = this._config.tabs.map((t, i) => {
      const on = t.path === view || (!view && i === 0);
      return h("button", { class: on ? "on" : "", role: "tab", "aria-selected": on ? "true" : "false",
        onclick: () => this._go(t.path) }, t.label);
    });
    this.shadowRoot.replaceChildren(h("style", {}, STYLE), h("nav", { role: "tablist" }, tabs));
  }
}

const STYLE = `
  nav { display: flex; gap: 4px; overflow-x: auto; scrollbar-width: none; padding: 2px 0 6px;
    border-bottom: 1px solid var(--divider-color, #ddd); }
  nav::-webkit-scrollbar { display: none; }
  button { font: inherit; font-size: 0.95em; white-space: nowrap; cursor: pointer; padding: 6px 14px;
    border: none; border-radius: 18px; background: none; color: var(--secondary-text-color); }
  button:hover { background: var(--secondary-background-color, rgba(127, 127, 127, 0.12)); }
  button.on { background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); font-weight: 500; }
`;

if (!customElements.get("uba-tabs-card")) customElements.define("uba-tabs-card", UbaTabsCard);
window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "uba-tabs-card")) {
  window.customCards.push({
    type: "uba-tabs-card",
    name: "Utility Bill Assistant: page tabs",
    description: "A row of tabs between a utility's pages.",
    preview: false,
  });
}
