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

### Energy Tariff Assistant (the other repo)
**Status (2026-12-10):** what UBA reads from ETA is listed in CLAUDE.md ("the contract"), and ETA's CLAUDE.md has the
same list, with a rule to change UBA alongside any change to it. Waiting on ETA: **gas plans, then water** ("Gas,
then water" below; ETA's to-do has the matching item). ETA's controlled-load prices and totals exist already:
reading them is UBA's own work ("Controlled loads" below). Findings for ETA go in an issue there, linked here.
- **Next scheduled meter read** (ETA PR #186, 2026-12-11): Active Tariff's options gain `billing_next_read` (and
  `gas_billing_next_read`): a date some bills print ("Next Scheduled Meter Read Date"); ETA's `BillingCycle` takes the
  day after it as a bill start, so the period rolls by itself. It isn't written into `billing_starts`. UBA builds its
  bill periods from ETA's options (`Runtime.cycle`), so it must read `billing_next_read` too, as a start the day
  after, or UBA's bills and ETA's will differ around a read. It's on both contract lists as available, not read yet
  (2026-12-11): mark it read when `Runtime.cycle` takes it.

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
**Status (2026-12-10):** supply charge done (not released): setup and Settings suggest ETA's
`supply_charges_lifetime` (house + each control load's fee, made only with control loads) before
`supply_charge_lifetime`, then the daily rate `supply_charge_rate` (ETA PR #164). Energy not done: UBA has no
control-load meters, so their kWh are priced at the grid import price (if the meter feeding grid in counts them) or
missed. Needs:
- Control-load energy sensors (setup; known systems where they're exposed) and their prices from ETA's Active Tariff
  (`active_tariff_controlled_load_<slot>_price`, ETA's `…_controlled_load_<slot>_cost_*` totals to check against).
- Kept apart in the bill (its own line) and in savings: solar or a battery doesn't usually feed a control load, so
  what it saves is nothing unless the load runs off solar (check with the maintainer before deciding).
- Electricity only: control loads stay out of the shared bill model (gas and water have none).

### Gas, then water
**Status (2026-12-11):** gas is in ETA (PRs #186-#188, released in ETA v1.4.0): a **Gas Tariff** device on Active
Tariff and gas plan entries.
- **Done 2026-12-11** (`sources.eta_plans` keeps electricity only; contract in CLAUDE.md): **gas plan entries share
  electricity's unique ID patterns.** A gas plan entry is
  `data.kind: plan` like an electricity one, and its `{entry_id}_import_price` is **per MJ**. Wherever UBA finds ETA
  plan entries (`sources.py`: plan entries' `{entry_id}_import_price` / `_supply_charge`), skip gas ones, or a gas
  price could be offered as an electricity price per kWh. Tell them apart by the pinned plan's fuel:
  `entry.options["plan"].get("fuel") == "gas"` (absent = electricity). ETA's own `plan_entries` is electricity only.
  Add the fuel check to the contract in both CLAUDE.md files.

What UBA can read for gas (by unique ID; on both contract lists since 2026-12-11 as **available, not read yet**: move
them to read when UBA's gas view uses them):
- Gas Tariff: `active_gas_tariff_import_price_mj` / `_import_price_m3`, `active_gas_tariff_usage_mj` (energy, MJ) /
  `_usage_m3`, `active_gas_tariff_import_cost_today` / `_total` / `_lifetime`, `active_gas_tariff_supply_charge_*`,
  `active_gas_tariff_supply_charge_rate`, `active_gas_tariff_cheapest_plan`; select `active_gas_tariff_active_plan`.
- Each gas plan entry: `{entry_id}_import_price` (per MJ, unlike electricity's per kWh), `_import_price_m3`,
  `_supply_charge`, `_bill_estimate_total` / `_last_bill`.
- Options: `gas_sensor`, `gas_active_entry`, `gas_heating_value`, `gas_correction`, `gas_heating_zone` (Victoria: an
  AEMO heating value zone whose daily figures fill days no entered bill covers), `gas_billing_*` (gas's own bill
  periods, as `billing_*`, incl. `gas_billing_next_read`). Entered bills (dates, heat value, correction, reads) are
  ETA's `enter_gas_bill` action; UBA's bill entry for gas would call it rather than keep its own (as for
  electricity's `start_bill_period`).
Gas bills are priced over the bill's days (blocks x days), so UBA should take ETA's bill figures rather than price
gas itself. Water: still to come in ETA.
