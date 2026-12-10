# CLAUDE-TODO

Work that's planned, waiting on something, or decided against, with what's needed to pick it up again. Read
this at the start of a session (CLAUDE.md points here); update it when an item moves, and delete items once
they're released. Newest decisions win: date each status line.

## Waiting

### First beta
**Status (2026-12-10):** PR #1 (v0.1.0b1) open, merge when green. Then the maintainer tests it on his install: the
figures against his Sigenergy meters and Energy Tariff Assistant plans, the dashboard at phone and laptop width (both
themes), AI bill reading on a real bill. UBA work continues in its own chat from here (this file is the handover).
Unrelated, found while setting this repo up: EMS-Events-Card's issue validator still has BatteryLedger's headings in
two jobs ("BatteryLedger Version", "Battery"): fix it there.

### Repo setup
**Status (2026-12-10):** workflows, templates, skeleton integration (config flow only), docs and brand icons in place (icon sources: `images/brand/*.svg`, rendered with `rsvg-convert`, Inter font).
- **Repo description and topics:** set by the maintainer in About (HACS validator needs both).
- **Google Drive backup:** the workflow is copied from ETA; keep it **disabled** (Actions → Backup to Google
  Drive → Disable) until its three secrets (`GDRIVE_CLIENT_ID`, `GDRIVE_CLIENT_SECRET`, `GDRIVE_REFRESH_TOKEN`)
  are added, or it fails on every push.
- Repo settings: Discussions on (the issue forms link there); labels `bug`, `enhancement`, `question` exist by
  default.

## Planned

### Bill dashboard (first feature)
**Status (2026-12-10):** agreed with the maintainer; design not started.
- **Design for every utility from the start** (maintainer 2026-12-10): ETA will add gas plans, then water, so
  bills, price sources and entities are keyed by utility (`electricity`, `gas`, `water`), with electricity the
  only one built first. Nothing electricity-only (kWh, feed-in, demand) goes into the shared bill model.
- Price source: ETA by default (its grid price sensors and the active plan), or any price sensors.
- This bill so far, its estimate, the last bill; the parts (usage by period, supply charges, demand, feed-in).
- Look at ha-utility-tariffs / ha-utility-costs (MIT) for what to adapt, with credit.

### Solar and battery savings and payback
**Status (2026-12-10):** first version built (maintainer: "tracking savings, ROI and comparing energy plans for what
if / total saved / saving vs if I had no solar or battery", the part of HEA wanted). Own engine (no code copied):
bill three ways, savings, payback per installation, hourly backfill + 5-minute live. Next, after the maintainer
tests it on a live Home Assistant:
- What-if on several plans at once (today one "without" plan; ETA already ranks plans on actual usage).
- Dashboard (2026-12-10: built, strategy with standard cards). The savings card (after HEA's installation card) is
  built and was checked in a browser with sample states, both themes. Check both on a real Home Assistant at phone
  and laptop width. Next candidates from HEA: plan comparison (what-if on several plans), self-sufficiency.
- Tier-aware pricing would need ETA's plan file (read, not its code).

### From Utility Costs and Utility Tariffs: what's left (maintainer 2026-12-10: "all except the HEA ones")
**Status (2026-12-10):** built: bill periods, This bill (estimate, last bill), Plan (ETA's plans), Efficiency,
Best time, Tariff history, Save money, Year forecast, bills entered vs meters, instalments with reminders, CSV
export, notifications, CSV import, bill and instalment forms in the options menu. Not yet:
- AI bill reading is built (`read_bill`: a Media item to HA's `ai_task.generate_data`, structure in
  `invoices.BILL_STRUCTURE`). Test it with real bills from AU retailers (period vs issue date, credits, GST) and
  tune `BILL_INSTRUCTIONS`.
- Investments: Utility Costs' heat pump simulation (moving gas heating to heat pumps by outdoor temperature
  and SCOP, before they're installed) isn't done; built investments count measured kWh only.
- **Gas and water** bills: wait on Energy Tariff Assistant's gas plans, then water.
- **Printable bill summary** (Utility Tariffs' HTML summary): This bill's markdown covers the figures.
- Save money's rules are a first set: check them against real households and add (e.g. a controlled load window).

### More known systems
**Status (2026-12-10):** in `data/known_systems.json` (read from source, each with example IDs in
`tests/test_config_flow.py`): Sigenergy Local Modbus, sigenergy2mqtt, Energy Manager, Tesla Powerwall, Fronius,
Sungrow (mkaiser package), Huawei Solar, Solarman (davidrapan and StephanJoubert), FoxESS Modbus, AlphaESS (solar
and battery only), GoodWe. mySigen adds no energy sensors (nothing to add). Still to read and add, with sources:
- SolarEdge Modbus Multi (WillCodeForCats; energy unique IDs carry serials and meter ids; Site Limit number),
  Enphase Envoy (core; `uid_base` scheme, CT meters for grid), SolaX Modbus (wills106).
- AlphaESS grid: find what eInput / eOutput hold (alphaess API docs) before adding them.
- CSIP-AUS: open-dynamic-export has no HA discovery (user MQTT sensor, documented); look for Tesla Powerwall 3,
  Sigenergy, SolarEdge or Fronius exposing the DNSP's dynamic limit as an entity.

### Controlled loads
**Status (2026-12-10):** supply charge done (PR #2, not released): setup and Settings suggest ETA's
`supply_charges_lifetime` (house + each control load's fee, made only with control loads) before
`supply_charge_lifetime`, then the daily rate `supply_charge_rate` (ETA PR #164). Energy not done: UBA has no
control-load meters, so their kWh are priced at the grid import price (if the meter feeding grid in counts them) or
missed. **Waits on a user with a control load asking** (the maintainer has none, so it can't be tested on his
install). Design agreed with the maintainer (2026-12-10):
- A control load is billed on its own register or its own billing meter and is never netted against export: every
  kWh is charged at the control-load rate however much solar is being exported at the time. So **no solar or
  battery saving** on it, and it cancels out of the "without solar or battery" saving (same kWh, same cost).
- Control-load energy sensors (setup; known systems where they're exposed) and their prices from ETA's Active Tariff
  (`active_tariff_controlled_load_<slot>_price`, ETA's `…_controlled_load_<slot>_cost_*` totals to check against).
- Its own line in the bill. Where the grid-in sensor (a CT at the incomer) includes the control load, subtract it
  from grid in and the home's use, or Home Assistant credits solar with feeding it and the bill won't match.
- Hot water moved onto the general circuit (timer or diverter) isn't a control load: ordinary home use, already
  counted. Midday "solar soak" control-load windows are a cheaper rate, still billed.
- Electricity only: control loads stay out of the shared bill model (gas and water have none).

### Gas, then water
**Status (2026-12-10):** after electricity, and waits on ETA: gas plans from EME, then water charges per
council, are on ETA's to-do (not built yet). Gas is MJ (or m³ x heating value), water kL; both have daily
supply charges and often tiers. UBA adds each once ETA has its plans and price sensors.
