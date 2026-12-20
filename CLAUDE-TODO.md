# CLAUDE-TODO

Work that's planned, waiting on something, or decided against, with what's needed to pick it up again. Read
this at the start of a session (CLAUDE.md points here); update it when an item moves, and delete items once
they're released. Newest decisions win: date each status line.

## Waiting

### Option 1: UTA provides tariffs, UBA tracks usage and bills, one shared engine
**Status (2026-12-19):** decided (maintainer 2026-12-19: "Option 1 was what I originally asked for"); the split is in
both repos' CLAUDE.md. Stage 1 released (UTE v0.1.0b1), stage 2 released (UTA v2.0.0b7). **Stage 3 in v0.1.0b8**
(2026-12-19, with UTE v0.2.0b1's `counters`): decided (maintainer 2026-12-19) the pure counting moves to the engine,
UBA has its own gas and water settings (pre-filled from UTA's), bills and readings go to UBA only (UTA's block and step
positions follow its own meter until stage 5), one release for both. **Stage 3's rest** (2026-12-19, for v0.1.0b9 with
UTE v0.3.0b1 and UTA v2.0.0b9's pin): the backfill of a gas or water meter sensor from the recorder (rule in the engine,
`counter.backfill`), the Water Bill's statistics rewritten when *Water bill includes* changes (`water_statistics.py`,
written here), the heating value zone as a list of names. Stages, each its own release(s), in this order:
1. **The engine's repo and package**: Utility Tariff Engine (repo `Roving-Ronin/Utility-Tariff-Engine`, created by the
   maintainer 2026-12-19 with its MIT licence; PyPI `utility-tariff-engine`, published by trusted publishing from its
   release workflow: the maintainer sets up the PyPI side). Moves from UTA's `engine/`: `model`, `validate`, `resolver`, `meter`, `demand`, `gas`,
   `water`, `billing`, `loads`, `plan_types`, `forecast` (what pricing and price sensors need). Stays in UTA (the library's
   own): `importers/`, `library_paths`, `postcodes`, `plan_ids`, `plan_names`, and the schema unless the engine's
   `validate` needs it. Published so both integrations install it (`requirements` in manifest.json, pinned).
2. **UTA uses the package** in place of its `engine/`: no change in behaviour, its tests unchanged.
3. **UBA counts gas and water itself** (meter sensors, readings by hand, bills entered, bill periods), priced with the
   engine on the plan in use from UTA's plan entries; the Gas and Water pages and devices from UBA's own figures.
4. **UBA compares plans**: every UTA plan entry (electricity and gas) priced on UBA's counts, including with and without
   solar and the battery; which is cheapest and what switching saves, this bill and the last.
5. **UTA drops what has moved**: usage counting (except the tier, block and demand position its prices need), cost and
   bill totals, Cheapest Plan, bill estimates, enter_gas_bill / enter_water_bill / read_water_bill, meter readings; with
   migrations (bills and readings entered into UTA carried to UBA) and the contract list shrunk on both sides.
**Stage 4 design (draft 2026-12-20, for the maintainer's approval before any code):**
- **Engine** (UTE, a minor version; UTA and UBA pin it together): `compare.PlanMeter`, one plan's meters: an engine
  `Ledger` per stream (import, export, each controlled load) and a `DemandMeter` per demand charge, fed with interval
  kWh (`Ledger.replay` takes `(start, end, kWh)` already); `bill(first, last)` = usage + controlled loads - export +
  supply for the days + each metered load's fee + demand (`charge_between`), and `complete` (counted from the first day);
  `to_dict` / `load`. Gas: `GasPricing` over the gas counter's days (already in `counters`). This is UTA's
  `TariffRuntime.bill_estimate` arithmetic, UTA's code: **relicensed MIT by the maintainer (2026-12-20: "Yes relicense
  UTA code as MIT")** to move here, as the counters did.
- **UBA** (`comparison.py`): one `PlanMeter` per Utility Tariff Assistant electricity plan entry (its pinned plan,
  `options.plan`: a new contract read for electricity, read already for gas and water), fed in `Runtime._count` from the
  same 5-minute and hourly statistics the bills come from; **three ways for every plan** (maintainer 2026-12-20): as
  metered, without the battery, without solar or battery (the scenario intervals `engine/savings.py` already makes). Gas: each gas plan entry priced
  over the gas counter's days. Water: none (one utility per home). Kept in the Store; a plan added or removed, or a
  settings change, recounts from the last bill's start (statistics allow it).
- **Entities**: `sensor.uba_electricity_cheapest_plan` (state: the plan's title; attributes `plans` [title, this bill,
  last bill, complete, each scenario], `saving_this_bill`, `actual`: UBA's own bill) and the same for gas; **and a bill
  estimate sensor per plan** (this bill, `state_class: total`, `last_reset` the bill's start, and the last bill), so each
  plan can be graphed over time (maintainer 2026-12-20: UTA's per-plan sensors can't stand in, as they go at stage 5).
  Unique IDs from UBA's entry and the UTA plan entry's id (`{entry_id}_plan_{plan_entry_id}_bill_estimate_total`),
  removed when the plan entry goes. Ways to Save's cheaper-plan tip reads UBA's own.
- **The comparison card** moves from UTA (`uta-plan-comparison-card`, relicensed MIT with the rest, 2026-12-20) as
  `uba-plan-comparison-card` on the dashboard's Plan view.
- **Controlled loads**: UBA has no control-load meters (Controlled loads below, waiting on a user who has one). Until
  then a plan's controlled-load rates are left out of its bill, with `complete` false and a note when the plan has them
  and UTA's Active Tariff has a control-load sensor set.
- **Contract**: adds electricity plan entries' `options.plan`; drops `active_tariff_cheapest_plan` and
  `{entry_id}_bill_estimate_*` at stage 5 (both lists, linked PRs).
- **Decided** (maintainer 2026-12-20): UTA's code relicensed MIT; a bill estimate sensor per plan as well as Cheapest
  Plan; every plan priced three ways.
- **With the same engine release**: a gas bill's usage in MJ as printed (`GasCounter.enter_bill(..., billed_mj=)`: m³ =
  MJ / (heating value x correction factor)), for bills that print MJ but no reads; Add a bill's gas form gets the field.
Open:
`holidays` (the engine needs it; UTA caps it below 0.110 for Home Assistant's python-dateutil pin: the cap moves to the
engine).

### Deleting a gas or water device (maintainer 2026-12-19)
**Status (2026-12-20):** built for v0.1.0b11 (both ways, as below; tests for each). Remove this item once released. Home Assistant offers no Delete on UBA's devices, so the only way to drop gas or water
is to delete the whole integration (losing the electricity count, bills and payments). Decided (maintainer
2026-12-19): **both ways**, and the user chooses what happens to the data:
- **The device page's Delete** (`async_remove_config_entry_device` in `__init__.py`, True for the Gas and Water devices
  only: `{entry_id}_gas` / `_water`; never Electricity, which is the entry itself). Home Assistant's own dialog can't
  ask anything, so it **keeps** the bills and payments (the safe default: maintainer, "Kept, user can delete from HA
  statistics if needed").
- **Configure → Remove gas or water** (an options menu step): pick the utility, then **keep** its bills and payments or
  **delete** them too.
Either way: that utility's settings go (`gas_*` / `water_*`, `gas_plan` / `water_plan`; the entry reloads and its
counting stops), its store (`{DOMAIN}.{entry_id}.gas` / `.water`) is deleted (choosing a plan again starts fresh, not
re-seeded from UTA: only a missing store seeds), its device and entities go. Kept bills and payments stay in the
entry's Store but don't bring the device back (`utilities_shown` shows a utility with anything entered today: add a
`removed` set to the Store, cleared when that utility's plan is chosen again, which brings its bills back with it).
The removed sensors' recorded history stays in Home Assistant's statistics; the user deletes it there (Developer tools
> Statistics) if wanted: say so in the README. Tests: each way, keep and delete; entities, options and store gone,
electricity untouched; kept bills back when the plan is chosen again.

### First beta
**Status (2026-12-15):** v0.1.0b1 released (PR #1), v0.1.0b2 (2026-12-12), v0.1.0b3 with the Water page (2026-12-15). Waiting on the maintainer testing it on his install: the figures
against his Sigenergy meters and Utility Tariff Assistant plans, the dashboard at phone and laptop width (both themes),
AI bill reading on a real bill. Unrelated, found while setting this repo up: EMS-Events-Card's issue validator still
has BatteryLedger's headings in two jobs ("BatteryLedger Version", "Battery"): fix it there.

### Repo setup
**Status (2026-12-10):** workflows, templates, skeleton integration (config flow only), docs and brand icons in place (2026-12-15: the maintainer's logo, `images/brand/logo-source.jpg`; `scripts/build_brand.py <jpg> <out>` makes the transparent PNGs: badge = icon, text lightened for dark_logo).
- **Repo description and topics:** set by the maintainer in About (HACS validator needs both).
- **Google Drive backup:** the workflow is copied from UTA; keep it **disabled** (Actions → Backup to Google
  Drive → Disable) until its three secrets (`GDRIVE_CLIENT_ID`, `GDRIVE_CLIENT_SECRET`, `GDRIVE_REFRESH_TOKEN`)
  are added, or it fails on every push.
- Repo settings: Discussions on (the issue forms link there); labels `bug`, `enhancement`, `question` exist by
  default.

### Utility Tariff Assistant (the other repo)
**Status (2026-12-12):** what UBA reads from UTA is listed in CLAUDE.md ("the contract"), and UTA's CLAUDE.md has the
same list, with a rule to change UBA alongside any change to it. Gas (UTA v1.4.0) and water (v1.5.0-v1.5.2) are in
UTA ("Gas and water" below). Both lists have the water lines (this repo's #6, UTA #197, 2026-12-12). UTA's controlled-load prices and totals exist already:
reading them is UBA's own work ("Controlled loads" below). Findings for UTA go in an issue there, linked here.
- **Next scheduled meter read** (2026-12-12): read; `Runtime.cycle` takes the day after UTA's `billing_next_read` as a
  start (v0.1.0b2). Both contract lists say so.

## Planned

### Dashboard: Utility Tariffs copy (maintainer 2026-12-15)
**Status (2026-12-15):** built as is in v0.1.0b4 to look at: `dashboard_bill.yaml` is Utility Tariffs' bill dashboard
card for card, on UBA's and UTA's entities, with no new sensors, attributes or colours (only `AUD` added to its
currency symbols). The card mapping (Ready / Add attribute / From UTA / New data, 40 cards) is in the maintainer's doc
"UBA dashboard: Utility Tariffs copy, card mapping". **Waiting on the maintainer** to view it, then decide: what to
add (attributes from the ledger, UTA's next price change and history, hour-by-hour data), what to delete, and the
colours. Then Utility Costs' panel, mapped the same way. The old pages (Savings with the savings card and paybacks,
Bills entered) are out of the dashboard for now: the savings card and the bills still work, and come back as the
copy is filled in.


### Bill dashboard (first feature)
**Status (2026-12-10):** agreed with the maintainer; design not started.
- **Design for every utility from the start** (maintainer 2026-12-10): UTA will add gas plans, then water, so
  bills, price sources and entities are keyed by utility (`electricity`, `gas`, `water`), with electricity the
  only one built first. Nothing electricity-only (kWh, feed-in, demand) goes into the shared bill model.
- Price source: UTA by default (its grid price sensors and the active plan), or any price sensors.
- This bill so far, its estimate, the last bill; the parts (usage by period, supply charges, demand, feed-in).
- Look at ha-utility-tariffs / ha-utility-costs (MIT) for what to adapt, with credit.

### Solar and battery savings and payback
**Status (2026-12-10):** first version built (maintainer: "tracking savings, ROI and comparing energy plans for what
if / total saved / saving vs if I had no solar or battery", the part of HEA wanted). Own engine (no code copied):
bill three ways, savings, payback per installation, hourly backfill + 5-minute live. Next, after the maintainer
tests it on a live Home Assistant:
- What-if on several plans at once (today one "without" plan; UTA already ranks plans on actual usage).
- Dashboard (2026-12-10: built, strategy with standard cards). The savings card (after HEA's installation card) is
  built and was checked in a browser with sample states, both themes. Check both on a real Home Assistant at phone
  and laptop width. Next candidates from HEA: plan comparison (what-if on several plans), self-sufficiency.
- Tier-aware pricing would need UTA's plan file (read, not its code).

### From Utility Costs and Utility Tariffs: what's left (maintainer 2026-12-10: "all except the HEA ones")
**Status (2026-12-10):** built: bill periods, This bill (estimate, last bill), Plan (UTA's plans), Efficiency,
Best time, Tariff history, Save money, Year forecast, bills entered vs meters, instalments with reminders, CSV
export, notifications, CSV import, bill and instalment forms in the options menu. Not yet:
- AI bill reading is built (`read_bill`: a Media item to HA's `ai_task.generate_data`, structure in
  `invoices.BILL_STRUCTURE`). Test it with real bills from AU retailers (period vs issue date, credits, GST) and
  tune `BILL_INSTRUCTIONS`.
- Investments: Utility Costs' heat pump simulation (moving gas heating to heat pumps by outdoor temperature
  and SCOP, before they're installed) isn't done; built investments count measured kWh only.
- **Gas and water** bills: UTA has both now ("Gas and water" below).
- **Printable bill summary** (Utility Tariffs' HTML summary): This bill's markdown covers the figures.
- Save money's rules are a first set: check them against real households and add (e.g. a controlled load window).

### Installations from BatteryLedger
**Asked (maintainer 2026-12-12), not started.** When BatteryLedger (`Roving-Ronin/BatteryLedger`, domain
`battery_ledger`, **GPL-3.0**: read its config entries at runtime only, never its code) is installed, fill the
"Your installations" step's battery fields from it. Checked against BatteryLedger v0.4.5 (entry version 1.8):
- Each entry's `data.groups` (a list, one per battery group: `spec`, `units`, `install_date` ISO, `cost` optional per
  group; entries before 1.4 had one `cost` for the setup, moved onto the first group by its migration).
- `battery_installed` = the earliest group's `install_date`; `battery_cost` = the groups' costs added up, only when
  every group has one (else leave it empty: a part sum would understate payback). Several BatteryLedger entries
  (two systems): add them all, or ask; decide when building.
- `battery_saved_before`: BatteryLedger's ROI (`data.roi`, entry 1.8+, `before`: savings before its figures start)
  only means the same thing in `mode` `battery` and from the same start, so don't fill it without checking with the
  maintainer. `roi.other_costs` (installation mode) isn't solar's cost alone: leave solar's fields to the user.
- As the UTA suggestions: suggested at setup and filled in Settings only where empty, never overwriting; the step's
  `{found}`-style line says it came from BatteryLedger; cope with it missing, an older entry, or no cost.
- A contract like UTA's: what UBA reads from BatteryLedger listed in both repos' CLAUDE.md (a PR in each), so a
  rename there is seen here.
- **Parked (maintainer 2026-12-12): "installed together"**: a tick box on Your installations for solar and battery
  installed at the same time, with one date, one total cost and one saved-before figure. Only the total payback can be
  worked out then (no honest split of one cost): solar and battery payback show no figure and their gauges drop off;
  savings, from the meters, are unchanged. `payback("total")` already adds the costs, takes the earliest date and adds
  saved-before, so a combined cost feeds it as is; new optional options (absent = separate as now), no migration.
  It fits BatteryLedger's installation ROI mode (the groups' costs + `other_costs` = the whole system), which this item
  could then fill.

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
**Status (2026-12-15):** supply charge done (PR #2, released in v0.1.0b2): setup and Settings suggest UTA's
`supply_charges_lifetime` (house + each control load's fee, made only with control loads) before
`supply_charge_lifetime`, then the daily rate `supply_charge_rate` (UTA PR #164). Energy not done: UBA has no
control-load meters, so their kWh are priced at the grid import price (if the meter feeding grid in counts them) or
missed. **Waits on a user with a control load asking** (the maintainer has none, so it can't be tested on his
install). Design agreed with the maintainer (2026-12-10):
- A control load is billed on its own register or its own billing meter and is never netted against export: every
  kWh is charged at the control-load rate however much solar is being exported at the time. So **no solar or
  battery saving** on it, and it cancels out of the "without solar or battery" saving (same kWh, same cost).
- Control-load energy sensors (setup; known systems where they're exposed) and their prices from UTA's Active Tariff
  (`active_tariff_controlled_load_<slot>_price`, UTA's `…_controlled_load_<slot>_cost_*` totals to check against).
- Its own line in the bill. Where the grid-in sensor (a CT at the incomer) includes the control load, subtract it
  from grid in and the home's use, or Home Assistant credits solar with feeding it and the bill won't match.
- Hot water moved onto the general circuit (timer or diverter) isn't a control load: ordinary home use, already
  counted. Midday "solar soak" control-load windows are a cheaper rate, still billed.
- Electricity only: control loads stay out of the shared bill model (gas and water have none).

### Gas and water
**Status (2026-12-12):** both are in UTA: gas in v1.4.0 (PRs #186-#188), water in v1.5.0 (PR #194) and v1.5.1 (#196,
water bill includes). Each is its own device on Active Tariff ("Gas Tariff", "Water Tariff") with its own plan entries
and bill periods. **Gas page and the Utilities line (2026-12-18, not released):** a Gas page from the Gas Tariff's
entities (`dashboard._gas_view`: the gas bill so far = gas used + supply charge, from `import_cost_total`'s
`last_reset`; today; plan and cheapest plan; prices a MJ, a m³ and the supply a day; gas used and the bill each day /
month), and setup's prices step names the utilities (`sources.utilities_found`: electricity here, gas and water from
UTA or "not set up in Utility Tariff Assistant"); both contract lists updated (UTA's in its own PR). **Per-utility
setup in UBA** (choose electricity, gas, water; each from UTA, or your own meter and a flat price without it; UBA's
estimate, bills entered and instalments per utility): parked (maintainer 2026-12-15: "later if needed"). **Water view, first part (2026-12-12, PR #9, released in v0.1.0b3):** a Water view
from the Water Tariff's entities (`dashboard._water_view`, `sources.uta_water_entity`): the bill so far, today, plan,
what's in it (water used, each fixed charge from `fixed_charges_total` `charges`), price a kL, fixed charges a day,
water used and the bill each day / month; the entities it reads are marked read on both contract lists (UTA's in its
own PR). Next for water: UBA's own estimate for the bill period (`water_billing_*`, incl. `_next_read`), last water bill,
water bills entered through UTA's `enter_water_bill` / `read_water_bill`. Gas the same way after.
**Payments and gas and water devices (2026-12-19, v0.1.0b7):** instalments became **payments** (maintainer
2026-12-19: "instalment" is only one kind; `add_payment` / `payment_made` / `remove_payment`, kind bill / instalment /
regular / direct_debit, the Next Payment sensor with its registry entry moved, the Store's `instalments` read as
payments). Bills and payments carry a `utility`; Gas and Water devices (Last Bill Entered, Next Payment, tiles on the
Gas and Water pages) when UTA prices them, linked to UTA's devices (`via_device`; on both contract lists). **Gas and
water bills passed on to UTA (2026-12-19, v0.1.0b7; maintainer: "do the not dones"):** with their figures they go
to UTA's `enter_gas_bill` / `enter_water_bill` (one entry instead of two) and are checked against the response's `bill`
(UTA's statistics over a bill's dates weren't usable: its lifetime totals jump when a bill reprices its days). UTA's
`enter_gas_bill` returns the amounts from UTA v2.0.0b6. `read_bill` reads the gas and water figures, which also covers UTA
having no `read_gas_bill`.
- **Done** (UBA #4, and the water case 2026-12-12): gas and water plan entries share electricity's unique ID
  patterns (`data.kind: plan`; `{entry_id}_import_price` is per MJ or per kL), so `sources.uta_plans` keeps only
  `entry.options["plan"].get("fuel")` electricity (absent = electricity). UTA's own `plan_entries` is electricity only.
- **Take UTA's bill figures, don't price gas or water in UBA**: gas blocks and water steps are priced over the bill's
  days (blocks x days; water's yearly steps from 1 July), with heat values, correction factors, meter sizes and
  sewerage that UBA would have to copy (GPL). UBA's gas and water views show UTA's totals and add what's UBA's own:
  the estimate, last bill, bills entered against the meter, instalments.
- **No savings or what-if** for gas or water: solar and batteries don't touch them, and water has no plan comparison
  (one utility per home). Gas plan comparison exists in UTA (`active_gas_tariff_cheapest_plan`).
- A gas or water view is a new view (CLAUDE.md, Dashboard), keyed by utility as the bill model is.

What UBA can read (by unique ID; on UBA's contract list):
- Gas Tariff: `active_gas_tariff_import_price_mj` / `_import_price_m3`, `active_gas_tariff_usage_mj` (MJ) / `_usage_m3`,
  `active_gas_tariff_import_cost_*`, `active_gas_tariff_supply_charge_*`, `active_gas_tariff_supply_charge_rate`,
  `active_gas_tariff_cheapest_plan`; select `active_gas_tariff_active_plan`. Gas plan entries: `{entry_id}_import_price`
  (per MJ), `_import_price_m3`, `_supply_charge`, `_bill_estimate_total` / `_last_bill`.
- Gas options: `gas_sensor`, `gas_active_entry`, `gas_heating_value`, `gas_correction`, `gas_heating_zone` (Victoria:
  AEMO's daily heating value for days no entered bill covers), `gas_billing_*` incl. `gas_billing_next_read`. Entered
  bills are UTA's `enter_gas_bill` action (v1.5.1 reads the meter from the recorder); UBA's gas bill entry would call it
  rather than keep its own.
- Water bills: UTA's `enter_water_bill` (v1.5.2: period with kL or meter reads, `next_read`; prices the bill and starts
  the next water bill period) and `read_water_bill` (AI Task, figures only). UBA's water bill entry would call them, as
  for gas.
- Water Tariff: `active_water_tariff_import_price` (per kL), `_usage` (m³), `_fixed_charges_rate` (per day),
  `_usage_cost_*`, `_fixed_charges_*`, `_bill_*` (today / total / lifetime: usage + the fixed charges
  `water_bill_includes` names, `usage` / `access` / `sewerage` / `all`; UTA rewrites the `bill_*` statistics when that
  changes, so read them as recorded). Select `active_water_tariff_active_plan`. Water plan entries:
  `{entry_id}_import_price`, `_fixed_charges`.
- Water options: `water_sensor`, `water_active_entry`, `water_meter_mm`, `water_sewered`, `water_skip`,
  `water_figures`, `water_fixed_billing` (daily / quarterly), `water_bill_includes`, `water_billing_*` incl.
  `water_billing_next_read` (reads by default). Water is GST-free; charges a council puts on its rates notice aren't
  in UTA's plans (water bill only).
