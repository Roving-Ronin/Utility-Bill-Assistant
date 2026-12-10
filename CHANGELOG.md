# Changelog

Every release opens with a **TL;DR**: a handful of short bullets, rewritten as a whole
whenever an entry is added. Entries are direct: symptom, cause, fix, with the issue link and
credit where there is one.

## v0.1.0b1 (2026-12-10)

### TL;DR
- First beta: what your solar and battery save, against the bill you'd have without them on the plan you'd be on.
- Your bill three ways, this bill and its estimate, the last bill, the year's forecast, and payback for solar, the
  battery and anything else (an EV, a heat pump).
- Bills from your retailer (typed in, imported from CSV or read by AI) checked against your meters; instalments.
- A dashboard built for you, a savings card, and setup that finds your sensors and Energy Tariff Assistant's prices.

### What's in it
- **Savings**: the home's use (grid in + solar + battery out - grid out - battery in) priced three ways from what
  Home Assistant recorded: actual, without the battery (spare solar exported up to your export limit, the rest
  curtailed), and without solar or battery on the plan you'd be on (an Energy Tariff Assistant plan, other price
  sensors, or your current plan). Solar, battery and total savings, and the feed-in you were paid, for today, this
  bill, the last bill, this month, this year and since counting began.
- **History**: counts back hour by hour from the earliest install date (or a year), then every 5 minutes. A change
  of settings, or the Recalculate action, counts it all again.
- **Bills**: bill periods follow Energy Tariff Assistant's billing settings (or a bill day); Bill Estimate, Year
  Forecast, Average Cost per kWh (with where the energy came from and what's always on), Best Time to run a load,
  Ways to Save.
- **Your retailer's bills**: a form in the options, an action, a CSV import, or AI reading a photo or PDF; each is
  checked against your meters for exactly its days, with a notification when it's 10 % or more off. Instalments with
  a reminder 3 days before; a CSV export of every day.
- **Payback**: solar, battery, both, and investments that replace something (an EV for petrol, a heat pump for gas),
  with the projected paid-off date.
- **Setup** fills itself in: prices and supply charge from Energy Tariff Assistant, energy sensors from the Energy
  dashboard, else from the systems it knows (Sigenergy, sigenergy2mqtt, Energy Manager, Tesla Powerwall, Fronius,
  Sungrow, Huawei with or without an EMMA, Solarman/Deye, FoxESS, AlphaESS, GoodWe), and the grid export limit
  (fixed, or a dynamic CSIP-AUS limit from Sigenergy, sigenergy2mqtt, Energy Manager, Sungrow, Huawei, Deye, FoxESS
  or GoodWe).
- **Dashboard** (Community dashboards > Utility Bill Assistant): Savings, This bill, Plan, Efficiency, Best time,
  Tariff history, Save money and Bills pages, standard cards plus the savings card (also in the card picker).

### Known limits
- Not yet tried on many homes: figures, the dashboard and AI bill reading need checking on real installs.
- History older than about 10 days is hourly (backfilled hours slightly favour solar). Tiered rates, feed-in caps
  and demand charges are priced at the rates your actual usage got.
- Electricity only: gas and water follow Energy Tariff Assistant's gas and water plans.
