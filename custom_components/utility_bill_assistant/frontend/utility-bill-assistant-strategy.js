// Lovelace dashboard strategy for Utility Bill Assistant.
// Add it from Settings > Dashboards > Add dashboard > Community dashboards, or make a dashboard whose whole
// configuration is:
//   strategy:
//     type: custom:utility-bill-assistant
// The integration builds the cards (all standard ones) from this install's entities.
//
// Adapted from macuistin/ha-utility-tariffs (frontend/utility-tariffs-strategy.js, MIT licence,
// Copyright (c) 2026 macuistin).
const WS_TYPE = "utility_bill_assistant/dashboard";
const NAME = "utility-bill-assistant";
const NOT_READY = ["unknown_command", "not_found"];
const DOCS = "https://github.com/Roving-Ronin/Utility-Bill-Assistant#readme";

// Home Assistant waits 5 seconds for the element and never asks again. When the script arrives later, the page
// shows an error card naming it: this finds that card and asks the dashboard to build again.
const TIMEOUT_TEXT = /Timeout waiting for strategy element ll-strategy-(dashboard-)?utility-bill-assistant/i;
const CHECK_AFTER_MS = [0, 1000, 3000, 6000, 12000];
const MAX_REBUILDS = 2;
const MAX_NODES = 60000;

class UtilityBillAssistantStrategy extends HTMLElement {
  static noEditor = true;
  static retryEveryMs = 2000;
  static retryForMs = 60000;

  static recoverIfTimedOut(root, rebuild) {
    const pending = [root];
    let seen = 0;
    while (pending.length && seen < MAX_NODES) {
      const node = pending.pop();
      seen += 1;
      if (!node) continue;
      if (node.nodeType === 3 && TIMEOUT_TEXT.test(node.nodeValue || "")) {
        rebuild();
        return true;
      }
      if (node.shadowRoot) pending.push(node.shadowRoot);
      for (const child of Array.from(node.childNodes || [])) pending.push(child);
    }
    return false;
  }

  static getCreateSuggestions(_hass) {
    return { title: "Utility Bill Assistant", icon: "mdi:piggy-bank" };
  }

  // Just after Home Assistant starts, the command may not exist yet: ask again for a minute.
  static async generate(_config, hass) {
    const started = Date.now();
    for (;;) {
      try {
        return await hass.callWS({ type: WS_TYPE });
      } catch (err) {
        if (err && NOT_READY.includes(err.code) && Date.now() - started < this.retryForMs) {
          await new Promise((resolve) => setTimeout(resolve, this.retryEveryMs));
          continue;
        }
        const reason = (err && (err.message || err.code)) || "unknown error";
        const content =
          `Utility Bill Assistant couldn't build the dashboard: ${reason}. Check that the integration is set up ` +
          `under Settings > Devices & services. [Read more](${DOCS})`;
        return { views: [{ title: "Utility Bill Assistant", cards: [{ type: "markdown", content }] }] };
      }
    }
  }
}

// Home Assistant swaps window.customElements for a registry that starts empty, and asks it once, for 5 seconds:
// each name is defined in the current registry now and every 100 ms for 30 seconds.
const ELEMENT_NAMES = ["ll-strategy-dashboard-utility-bill-assistant", "ll-strategy-utility-bill-assistant"];

function defineMissingElements() {
  for (const name of ELEMENT_NAMES) {
    try {
      if (!customElements.get(name)) customElements.define(name, class extends UtilityBillAssistantStrategy {});
    } catch (err) {
      console.error(`Utility Bill Assistant: couldn't define ${name}`, err);
    }
  }
}

defineMissingElements();
if (typeof setInterval === "function") {
  const until = Date.now() + 30000;
  const timer = setInterval(() => {
    defineMissingElements();
    if (Date.now() >= until) clearInterval(timer);
  }, 100);
}

window.customStrategies = window.customStrategies || [];
if (!window.customStrategies.some((entry) => entry.type === NAME)) {
  window.customStrategies.push({
    type: NAME,
    strategyType: "dashboard",
    name: "Utility Bill Assistant",
    description: "What solar and the battery saved, the bill three ways, and payback.",
    documentationURL: DOCS,
  });
}

if (typeof document !== "undefined" && typeof window.setTimeout === "function") {
  const rebuild = () => window.dispatchEvent(new CustomEvent("connection-status", { detail: "connected" }));
  let rebuilds = 0;
  for (const delay of CHECK_AFTER_MS) {
    window.setTimeout(() => {
      if (rebuilds < MAX_REBUILDS && UtilityBillAssistantStrategy.recoverIfTimedOut(document, rebuild)) {
        rebuilds += 1;
      }
    }, delay);
  }
}
