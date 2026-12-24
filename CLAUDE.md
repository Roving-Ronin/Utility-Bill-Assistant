# CLAUDE.md

Guidance for Claude Code when working in this repository. This file holds the rules and traps;
the README explains features to users.

**Start of a session: read `CLAUDE-TODO.md`.** It holds planned and waiting work, the design agreed for each,
and what was decided against and why. Update it as items move (dated status lines); remove an item once it's
released.

## Project

Utility Bill Assistant (UBA) is a Home Assistant custom integration (`custom_components/utility_bill_assistant`)
for utility bills: the bill so far and its estimate, where the money went, and solar and battery savings.
Licence: **MIT** (the repo's LICENSE).

**Split with Utility Tariff Assistant**: see the next section. Licences:
- **No UTA code in UBA.** UTA is GPL-3.0 and UBA is MIT: reading UTA's entities, attributes, config entries and
  stores at runtime is fine; copying its source is not. The shared pricing engine (next section) is MIT, so both use
  it: what UBA needs of UTA's maths moves there first (its author relicenses it), as gas and water counting did.
- MIT code from `macuistin/ha-utility-tariffs` and `kakaki/ha-utility-costs` may be adapted, with credit in the
  file and the README. `macuistin/utility-tariff-data` is "All rights reserved": never use it.

## The split between Utility Tariff Assistant and Utility Bill Assistant (decided: Option 1)
**Maintainer 2026-12-19** (what was asked for from the start; this section wins over older notes here or in CLAUDE-TODO):
- **Utility Tariff Assistant (UTA, GPL-3.0) provides the tariffs, nothing more**: the plan library and plan browser,
  plan entries, price sensors with forecasts (for the Energy dashboard, EMHASS, HAEO, Nimbus, or any other integration),
  the plan in use and scheduled plan switches. Someone wanting only prices installs UTA alone.
- **Utility Bill Assistant (UBA, MIT) tracks everything actually used and paid**: counting electricity, gas and water
  (meter sensors, readings by hand, bills entered), bill periods, bill totals and estimates, **plan comparison (which
  plan is cheaper, what switching saves)**, payments, solar and battery savings and paybacks, and the link to
  BatteryLedger.
- **One pricing engine, shared and MIT**: the pure pricing maths (tiers, gas blocks, water steps, demand charges, bill
  periods) moves out of UTA into its own package, used by both integrations, so UBA prices plans exactly as UTA's
  price sensors do: **Utility Tariff Engine** (repo `Roving-Ronin/Utility-Tariff-Engine`, PyPI `utility-tariff-engine`,
  import `utility_tariff_engine`; maintainer 2026-12-19), installed by each integration's `manifest.json` `requirements`.
- **The one exception for UTA**: a price that depends on usage so far (a tier or block reached, a demand peak) needs that
  usage, so UTA keeps the least counting its price sensors need to show the right next price, and no costs, totals,
  bills or comparisons.
- **Where things stand** (2026-12-20): all five stages done. The engine is shared (stage 1, UTE v0.1.0b1), UTA uses
  it (stage 2, UTA v2.0.0b7), UBA counts gas and water itself (stage 3, UBA v0.1.0b8) and compares plans (stage 4, UBA
  v0.1.0b11), and **UTA has dropped what moved** (stage 5, UTA v2.0.0b11): no costs, totals, bill estimates, Cheapest
  Plan, comparison card, bill or reading actions or Meter Reading numbers; it counts only what a price needs (the tier,
  block or step reached). No migration (maintainer 2026-12-20: the only user). **New billing, counting or
  comparison features go in UBA, not UTA.**

## What UBA reads from Utility Tariff Assistant (the contract)
**Renamed** (maintainer 2026-12-15): Energy Tariff Assistant (ETA, domain `energy_tariff_assistant`) became Utility
Tariff Assistant (UTA, domain `utility_tariff_assistant`, repo `Roving-Ronin/Utility-Tariff-Assistant`, releases from
v2.0.0b1). UBA v0.1.0b5 reads the new domain only (no one else had installed either). Unique IDs and options are
unchanged. UTA versions below 2 in these notes are ETA's.
Everything UBA takes from UTA, read at runtime by `sources.py` and `Runtime.cycle` (maintainer 2026-12-10). UTA's
CLAUDE.md keeps the same list ("Read by Utility Bill Assistant"), so a change on either side is seen from the other:
**keep the two lists matching**. Reading anything new from UTA goes on both lists in the same change (a PR in each,
linked). Every read must cope with it missing: UTA not installed, no plan yet, an older UTA.
- **Entities, by unique ID** (`sensor` unless said; domain `utility_tariff_assistant`; never by entity ID):
  - Active Tariff: `active_tariff_import_price`, `active_tariff_export_price`, the supply charge rate
    `active_tariff_supply_charge_rate` (UTA has no supply charge totals since v2.0.0b11, Option 1 stage 5: UBA's
    `UTA_SUPPLY_KEYS` still tries `_supply_charges_lifetime` / `_supply_charge_lifetime` first, for an older UTA);
    `select` `active_tariff_active_plan` (its state: the plan in use's title, for the comparison's "in use").
    Not read since UBA v0.1.0b11 (gone from UTA in v2.0.0b11): `active_tariff_cheapest_plan`, the plan entries'
    `{entry_id}_bill_estimate_total` / `_last_bill`.
  - Each plan entry: `{entry_id}_import_price`, `{entry_id}_supply_charge`.
  - **Gas and water**: none read (UBA counts and prices them itself since v0.1.0b8); UTA keeps only their prices.
- **Devices**: the Active Tariff entry's devices by identifier (domain `utility_tariff_assistant`): `active_tariff`
  (Electricity Tariff), `active_gas_tariff` (Gas Tariff), `active_water_tariff` (Water Tariff). UBA's Electricity, Gas
  and Water devices link to them ("connected via", by device id: `via_device_id`; UBA's `sources.uta_device`, looked up
  among UTA's entries' own devices) when they're there.
- **Actions**: none (UTA has no bill or reading actions since v2.0.0b11).
- **Attributes**: none (checked 2026-12-24: UBA prices past use from the price sensors' statistics, never their
  `forecast` / `forecasts`).
- **Config entries**: `data.kind` (`plan` / `active`), plan entries' titles, `data.slug` (UBA's per-plan entity IDs,
  stage 4) and their **pinned plan** (`options.plan`: every electricity and gas plan priced in UBA for the comparison,
  UBA v0.1.0b11) with its `fuel` (`options.plan.fuel`: gas (UTA v1.4.0) and water (v1.5.0) plan entries share
  electricity's unique ID patterns but price per MJ or kL, so UBA's `sources.uta_plans` keeps electricity only, UBA #4;
  absent = electricity); Active Tariff's options `billing_mode`, `billing_day`, `billing_every`, `billing_anchor`,
  `billing_starts`, `billing_next_read` (UBA's bill periods are UTA's; the next read is a start the day after it, never
  in `billing_starts`: UBA v0.1.0b2). **Gas and water** (UBA v0.1.0b8): a gas or water plan entry's **pinned plan**
  (`options.plan`, the whole plan: UBA prices it with the Utility Tariff Engine, `sources.uta_pinned_plan`) for the
  plan in use the user picks among them (`sources.uta_fuel_plans`); Active Tariff's `gas_*` / `water_*` options
  **pre-fill** UBA's own gas and water settings, once, while they're empty (`gas_active_entry`, `gas_sensor`,
  `gas_heating_value`, `gas_correction`, `gas_heating_zone`, `gas_billing_mode` / `_day` / `_every` / `_anchor`;
  `water_active_entry`, `water_sensor`, `water_meter_mm`, `water_sewered`, `water_skip`, `water_figures`,
  `water_billing_*`; UTA dropped `water_bill_includes` and `water_fixed_billing` in v2.0.0b11, an older entry may still
  hold them), and `gas_billing_starts` / `_next_read`, `water_billing_starts` / `_next_read` seed its bill periods.
- **Stores**: `.storage/utility_tariff_assistant.gas` and `.water` are read **once**, the first time UBA counts that
  utility, to carry over the days counted (`utilities.Tracker._seed_from_uta`). Since UTA v2.0.0b11 they hold only
  `days`, `unit`, `last_reading`, `sensor` (and gas's `zone`, `zone_values`); an older store also has the bills,
  readings and totals UBA v0.1.0b8 carried over. Reading a store without them must keep working.
- **Meanings**: prices in the currency per kWh (GST included), gas per MJ (and per m³), water per kL (GST-free); the
  supply rate per day (water's fixed charges too).
- Cross-repo findings (a bug or a need on the other side): a GitHub issue in that repo, linked from this one's
  CLAUDE-TODO item.

## Module map

| File | Role |
|---|---|
| `engine/savings.py` | **The maths**: `Interval` (one interval's kWh and prices; `home`, `without_battery`), `Day` (a local day's totals, the bill three ways, the savings), `Ledger` (days by ISO date), `payback`. Pure |
| `engine/billing.py` | `BillCycle`: monthly on a day (clamped), every N days from an anchor, meter reads; hand starts win. Pure |
| `invoices.py` | Bills entered (`add_invoice`, `import_csv`, `read_bill` via HA's AI Task, the options forms …; electricity's checked against the ledger for exactly their days, `check`), payments (`add_payment`, `payment_made`, `remove_payment`; kind bill / instalment / regular / direct_debit) and reminders, each per utility (`utility_of`), `export_csv`, notifications. After Utility Costs (MIT, credited) |
| `recorded.py` | Recorder reads (executor): `async_statistics` (change / mean by row start), `async_daily_values` (a rate sensor's value each day from state history), `async_meter_days` (a gas or water meter's use per local day, for the backfill) |
| `runtime.py` | `Settings` (options + Utility Tariff Assistant plan resolved), `Runtime`: Store, pointer, hourly backfill then 5-minute live counting, supply charges, paybacks |
| `data/known_systems.json` | Systems setup recognises when the Energy dashboard doesn't name a sensor, and export limits: platform + unique ID pattern per role, each with its source |
| `sources.py` | Suggestions: Energy dashboard sensors, then known systems (`known_system_matches`), Utility Tariff Assistant entities by unique ID (`active_tariff_import_price` / `_export_price`; supply, best first: `_supply_charges_lifetime` (with control loads), `_supply_charge_lifetime`, `_supply_charge_rate`; `uta_fuel_plans` / `uta_pinned_plan` / `uta_active_options` for gas and water (plans, settings to pre-fill); `utilities_found` for the prices step's Utilities line; each field filled on its own, Settings fill only empty price fields; plan entries `{entry_id}_import_price` / `_supply_charge`, electricity only: `uta_plans` skips gas and water by the pinned plan's `fuel`) |
| `config_flow.py` | Steps `prices` → `energy` → `alternative` (→ `alt_sensors`) → `installations` → `gas` → `water` (→ `water_home`); options walk the same (`_Steps`). Gas and water show only when UTA has a plan for them, pre-filled once from UTA's Active Tariff (`_prefill`) |
| `comparison.py` | **Plan comparison** (stage 4): `Comparison`, every UTA electricity plan entry's pinned plan in the engine's `compare.PlanMeter`, three ways (`metered`, `without_battery`, `without_der`), fed in `Runtime._count` with the bills' intervals; its own pointer (caught up on its own from the last bill's start after the plans change, `Runtime._catch_up_comparison`); `ranking`, `results`; kept in the Store (`comparison`, with its `signature`) |
| `plan_sensors.py` | Comparison sensors: `CheapestPlanSensor` (state: what switching saves this bill; `plans`, `top_plans`, `plan_lines`, `rank`, `actual`, the attributes the Plan page and the card read), `PlanBillSensor` per plan (this bill / last bill, three ways); gas: `GasCheapestPlanSensor`, `GasPlanBillSensor` (each gas plan entry over the gas counter's days, `GasTracker.plan_bills`) |
| `frontend/uba-plan-comparison-card.js` | `custom:uba-plan-comparison-card`: the plans ranked from `sensor.uba_electricity_cheapest_plan`, optionally the two scenarios; from UTA's card, relicensed MIT (2026-12-20); on the Plan page |
| `utilities.py` | **Gas and water counted here** (Option 1 stage 3): `GasTracker` / `WaterTracker` wrap the engine's `GasCounter` / `WaterCounter` with a Store each (`{DOMAIN}.{entry_id}.gas` / `.water`, seeded once from UTA's), the meter sensor, bill periods (`cycle`: the options' schedule + `starts` / `next_read` in the store), the plan in use (a UTA plan entry's pinned plan, `build_resolver` in the executor), a midnight tick; `enter_bill`, `record_reading`, `set_meter`, `totals` |
| `water_statistics.py` | Rewrites the Water Bill sensors' hourly statistics when *Water bill includes* changes (`daily_change`, `shifted`, `async_rewrite_bill_statistics`) |
| `utility_sensors.py`, `number.py` | Gas and water entities: prices, rate, usage (MJ / m³ / kL, total_increasing), Usage Cost / Supply Charge or Fixed Charges / Bill x today / this bill / lifetime; the Meter Reading numbers |
| `entity.py` | `UbaSensor`, every sensor's base: a utility's device (`main_device_info`), linked to UTA's by device id (`via_device_id`: the identifier form is deprecated, and refused when an entity is added again), or one of its groups (`GROUPS`: Bill, Savings, Plans; names `device_name`, `own_name`), child devices of it (`ChildDeviceInfo`, HA 2026.9+); `sensor._remove_unshown` makes the main devices first and removes empty ones |
| `sensor.py` | `FigureSensor` (7 figures x today / bill / last_bill / month / year / lifetime), `PaybackSensor`, `EstimateSensor`, `YearForecastSensor`, `EfficiencySensor` (`average_rate`), `SaveMoneySensor`; per utility shown (`utilities_shown`: electricity, gas and water when set up here or something was entered for them; a device each) `LastInvoiceSensor`, `NextPaymentSensor` |
| `dashboard.py`, `dashboard_bill.yaml` | `build_dashboard`: the electricity pages are `dashboard_bill.yaml`, a copy of Utility Tariffs' bill dashboard (MIT, credited; maintainer 2026-12-15), with `@@uba.<key>@@` / `@@uta.<key>@@` resolved by unique ID (`@@none.<key>@@` = not published yet: a tile becomes "No data yet", a template shows its own "not yet"); loaded in the executor by `async_register_strategy`. Then Gas and Water from UBA's own gas and water entities when they're counted here (`_gas_view`, `_water_view`). `test_every_template_renders` renders every markdown card |
| `bills_ws.py`, `frontend/uba-bills-card.js` | **The Bills card** (v0.1.0b19): websocket `utility_bill_assistant/bills` (every bill's `check` newest first, with `form_fields` for an electricity edit; `totals` by year and all; `balance`: the latest `closing_balance` less payments paid since; `forms` per utility; `admin`), and, `require_admin`, `/bill/save` (`bill_id` for an edit: `invoices.async_update_invoice` keeps the id and place) and `/bill/delete`. Lines come as `lines` {`import:peak`: kWh}, set out by the bill's plan (`bill_data`). The card: tabs per utility, the account, totals, each bill expandable (breakdown from `lines_detail`, the checks), a form for add / edit, delete after `confirm`; DOM from text nodes only (`h()`), non-ASCII as `\u` escapes. On the dashboard's Bills page (a subview; Electricity's "Bills entered" tile) |
| `bill_view.py` | **The This bill page's figures** (v0.1.0b20) on This Bill (`this_bill`: `rows` with a `total` row "at your plan's rates", `lines`, `days` {date, total, lines}, `period_start`, `next_period_start`, `days_in_period`, `days_left`, `days_priced`, `projected_bill`) and Last Bill (`last_bill`: its `days`, `bills` up to `MAX_BILLS` oldest first {period_start/end, total, days_recorded, days_in_period, whole, per_day}, `bills_per_day`). Days and bills are UBA's ledger; lines are the comparison's metered meter for the plan in use (`lines_by_day`: ledger history + today's bucket, supply per day). Unrecorded (`FigureSensor._unrecorded_attributes`) |
| `frontend/uba-tabs-card.js` | **Page tabs** (v0.1.0b22, maintainer 2026-12-23: tabs, not links in cards): `dashboard.with_tabs` puts a strip (`tabs` [{path, label}]) at the top of each of a utility's pages (`ELECTRICITY_TABS`; gas / water: overview + their own `<utility>-bills` page, `_bills_view`) and strips navigate tap actions from every card (`_no_links`). Navigates by pushState + `location-changed`; highlights the view in the URL |
| `frontend/uba-savings-card.js` | `custom:uba-savings-card`: solar / battery / total saved and feed-in earned for today, 7 days, this month, 12 months, lifetime (states for today / month / lifetime; statistics `change` of the lifetime sensors otherwise). Entities from websocket `utility_bill_assistant/entities`. DOM from text nodes only (`h()`). After HEA's installation card (MIT, credited) |
| `strategy.py`, `frontend/utility-bill-assistant-strategy.js` | The dashboard strategy (`custom:utility-bill-assistant`): websocket `utility_bill_assistant/dashboard`, the script served at `/utility_bill_assistant/…` and kept as a Lovelace resource. Adapted from ha-utility-tariffs (MIT, credited in both files) |

## Commands

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
python -m pytest -q                      # tests/ (real in-process Home Assistant, no network)
pip install ruff && ruff check .        # lint incl. security rules (ruff.toml); Tests workflow runs it
pip install zizmor actionlint-py && zizmor . && actionlint   # workflow security + syntax; Security workflow runs both
```

**Minimum Home Assistant** (`hacs.json`): 2026.11.0, as UTA. Workflows run Python 3.14. **Test locally on Python 3.14
too** (`uv venv -p 3.14`): on 3.13 pip installs an older Home Assistant that still allows what CI's refuses
(2026-12-20: `device_registry.async_get_device` passed locally on 2026.2 and failed CI on 2026.10; use
`async_get_device_by_identifier(identifier, entry_id)`).

CI on every push and PR: Tests (Ruff, pytest), Pull Requests (compile, strings = en.json, `engine/` has no HA
imports, manifest), Security (zizmor, actionlint, CodeQL for actions, python and javascript-typescript), hassfest and the HACS validator.

Tests run against a real test Home Assistant (pytest-homeassistant-custom-component), never a `MagicMock` hass.
Tests never touch the network.

## Rules

- **`engine/` never imports Home Assistant** (the Pull Requests workflow checks): bill maths there, pure and
  unit-tested directly.
- **No file I/O on the event loop**: use `hass.async_add_executor_job`.
- `dt_util` for times, never `datetime.now()`. Step through time in UTC; match bill periods on local time.
- Changing what an entry stores = bump `VERSION` in `config_flow.py` + `async_migrate_entry` + a test with an
  old-format entry.
- Entity IDs and unique IDs come from the entry, never from a plan's content. **Renaming one breaks users'
  dashboards and history**: avoid it, or migrate the registry entry.
- **The home is derived**, never read: grid in + solar + discharge - grid out - charge, clamped at 0 (the clamp
  is `meter_mismatch_kwh`). The three scenarios must always add up: total saving = solar + battery saving.
- **Counting follows the statistics**: hourly rows further back than `SHORT_TERM_DAYS`, 5-minute ones after, both
  aligned to UTC (`_floor`). Never read a sensor's state for energy or prices; only daily supply rates come from
  state history. The pointer only moves forward; a settings change (`Settings.signature`, not costs) recounts.
  A new count starts at `Settings.start` (install date, count from, a year back) **moved up to the first day an energy
  sensor's daily statistics show energy** (`Runtime._start_at_first_energy`, `recorded.async_first_energy_day`; v0.1.0b15,
  maintainer 2026-12-20: months of supply-only days made the solar saving negative). Hours with no price are left out
  of the costs (`Day.unpriced`); the export's `note` flags them.
- **Known systems**: a unique ID pattern goes in only with its source (repository and file) read: never guess one.
  Energy roles must be running totals (device class energy, total / total_increasing, Wh-GWh); export limit a
  power (W, kW, MW). Grid roles and the export limit need exactly one match in a system (two Fronius meters: none).
  The Energy dashboard wins; known systems fill only the roles it leaves empty. A role can name a domain
  (`{"unique_id": …, "domain": "sensor"}`) where two share a unique ID (FoxESS), `"text": true` for a text limit (`recorded._kw`: 'Unlimited' = inf, 'Limited to <n>W', 'Zero Power' = 0; Huawei without an EMMA). A role comes from the first part (`roles`, then `also`) that has it. `solar_is_inverter_output`
  (Huawei) ticks `solar_includes_battery`: solar = it + charge - discharge, in `Runtime._count`. Every system gets
  example unique IDs in `test_known_system_patterns_match_real_unique_ids`.
- **Export limit** caps only "without battery" (the actual export is metered). It's read from state history
  (`recorded.async_power_history`, kept ~10 days), then the fixed limit, then its value now.
- Supply: a running-total sensor adds its statistics change per interval; a rate or fixed figure adds once per local
  day (`supply_days`). "Same plan" mirrors the actual supply into the alternative.
- **Dashboard**: standard cards and this integration's own (a test checks the types); entities by unique ID, never hard-coded entity
  IDs; a card for an entity that doesn't exist is left out. A gas or water view is a new view, not more sections.
- **Gas and water** (UBA v0.1.0b8): counted only with a plan chosen (`gas_plan` / `water_plan`, a UTA plan entry id);
  settings are UBA's own options (`gas_*`, `water_*`; changing them reloads the entry, no electricity recount:
  `Settings.signature` doesn't hold them). Their bill periods are their own: the schedule in the options
  (`<utility>_billing_mode` / `_day` / `_every` / `_anchor`, meter reads by default), the starts a bill or the next read
  sets in the store (never the options, so entering a bill doesn't reload). A meter sensor's rise is counted on each
  state change (local day of `last_updated`); without one, readings by hand (`record_meter_reading`, the Meter Reading
  number) and bills with reads are the usage. A bill's reads are definitive (the engine's rule). **Backfill**
  (v0.1.0b9): once per meter sensor (`backfilled` in the store), this bill period and the last from its statistics
  (`recorded.async_meter_days`: hourly `change`, then 5-minute rows past the last hour, in the recorder's unit) through
  the engine's `counter.backfill` (days an entered bill covers keep the bill's, finished periods reopen, lifetime
  untouched); no statistics = nothing replaced. **Water Bill statistics** (v0.1.0b9, `water_statistics.py`, written
  here, not UTA's): the store keeps the make-up the Bill was shown with (`bill_includes`, taken at start); a start with
  another rewrites the `bill_*` sensors' hourly rows from `counter.fixed_by_day`. **Heating value zone**: a drop-down
  of the plan library's Victorian household zones (`utilities.async_heating_zones`, `config_flow.heating_zone_options`),
  `none` = no zone (stored as absent); typed only when the table can't be read. Tests serve the table
  (`conftest.HEATING_ZONES`). **Water's fixed charges add up by the day** here, however the council bills them
  (maintainer 2026-12-20: Goulburn bills a quarter in advance; UBA tracks what's accruing): the engine's `quarterly`
  billing isn't offered, and `water_fixed_billing` is a retired option (`const.RETIRED_OPTIONS`), never pre-filled.
- **Bill periods** come from Utility Tariff Assistant's Active Tariff **options** (`billing_mode`, `billing_day`,
  `billing_every`, `billing_anchor`, `billing_starts`, and the day after `billing_next_read`: read, its code isn't
  used), else `bill_day`. Read each time
  (`Runtime.cycle`), never stored, so changing UTA's billing day moves UBA's periods with no recount.
- **Bills entered and payments** live in the Store beside the ledger and survive a recount (`payments`; the Store's
  `instalments` before v0.1.0b7 loads as payments). Each has a `utility` (absent = electricity). Electricity
  bills are checked against UBA's count; a gas or water bill with its figures is counted here (`invoices._count_bill`:
  its days take its figures, the next bill period starts after it) and checked against what its days come to on the
  plan in use (`priced`, `priced_parts`; `uta_bill` on bills from before v0.1.0b8, when UTA priced them); without the
  figures, or with the utility not set up, it's only kept (`counting` says why). An invoice is only
  "complete" when every one of its days was counted; a notification only for complete ones. A gas or water bill or
  payment needs that utility set up here (or one entered before), so it has a device to show on.
  **Amount**: positive to pay, negative a credit; defaults to 0 (the selector's minimum showed otherwise). Optional
  `opening_balance` (negative in credit) keeps `closing_balance` = opening + amount. **An electricity bill line by line**
  (v0.1.0b17, maintainer 2026-12-21: totals can't check a time-of-use bill): the options form has a kWh box per period
  of the plan in use (`bill_periods.bill_fields` from the pinned plan of the UTA entry `plan_sensors.in_use_title`
  names; the label is the field key, `Bought: Peak (45.331c/kWh)`, since dynamic fields have no translations), stored as
  `periods` (stream -> period id -> name, kWh) with `plan` / `plan_entry`; `check` puts each beside what the comparison's
  metered meter for that plan counted over the bill's days (`counted_by_period`: ledger history + today's bucket;
  `periods_complete`). A tiered period's kWh are its window's (the engine's rule), so the bill's steps are added up.
  Priced on the plan two ways (v0.1.0b18): the lines (`bill_periods.price_lines`, at entry from the pinned plan:
  `lines_priced`, each line rounded to the cent; a capped period's first step up to cap x days for a daily reset)
  and the comparison's meter over the bill's days (`counted_bill`: ledger costs + each day's supply: `plan_counted`).
  Neither needs price statistics, which the meters' own count (`counted`) does.
  No plan in use: the two totals. The action keeps the totals only.
- **Investments** (options `investments`, id fixed at creation; unique ID `…_investment_<id>`): saving a kWh =
  `replaced_per_kwh` - the export price when the interval exported, else the import price (`_count_investments`,
  `Day.extras` id -> [kWh, saving]). Adding or removing one changes the options: a recount.
- **Removing gas or water** (v0.1.0b11, maintainer 2026-12-19): `utilities.async_remove_utility` (the options step
  `remove_utility`: keep or delete its bills and payments; the device page's Delete, `async_remove_config_entry_device`,
  Gas and Water devices only: keeps them). The tracker's store becomes a marker (`{"removed": date}`, `async_forget`:
  nothing more is saved), so setting it up again starts fresh, never re-seeded from UTA; `Runtime.removed` (in the
  Store, cleared once that utility is configured again) keeps kept bills and payments from bringing the device back;
  the options lose every `gas_*` / `water_*` key (the reload drops the device: `sensor._remove_unshown`).
- **Plan comparison** (stage 4, v0.1.0b11; design in CLAUDE-TODO): every UTA electricity plan priced three ways on
  the same intervals the bills come from; a plan added, replaced or removed in UTA (or its bill periods changing:
  `Comparison.current_signature`), or a gas plan added or removed, reloads the entry at the next tick, and the plans are
  priced again from the last bill's start (`compare_only` counting) while the bills carry on. Per-plan sensors:
  unique IDs `{entry_id}_{utility}_plan_{plan_entry_id}_bill_estimate_{total|last_bill}`, entity IDs from the UTA
  entry's slug (`sensor.uba_electricity_<slug less uta_>_bill_estimate_total`); removed with their plan entry.
  Controlled loads aren't metered here yet, so a plan's controlled-load rates aren't in its bill.
- **No load scheduling** (maintainer 2026-12-20): Best Time (the cheapest stretch for one appliance) was removed after
  v0.1.0b9 as outside UBA's job (what was used and paid) and done better by EMHASS, HAEO and Energy Manager.
  `sensor.RETIRED` drops its registry entry, `const.RETIRED_OPTIONS` its settings. Don't bring it back here.
- **Devices and names** (maintainer 2026-12-20: too many sensors on one device page; names reading "Electricity Bill
  Today"): a utility's main device is **Electricity** / **Gas** / **Water** (`entity.device_name`), with child devices
  (`GROUPS`) **Electricity Bill** (the three bills), **Electricity Savings** (savings, paybacks, investments) and
  **Electricity Plans** / **Gas Plans** (the comparison). Sensors use `has_entity_name`: a sensor's `_attr_name` is its
  **full** name, which must start with its device's name (`entity.own_name` takes the rest; a test checks the friendly
  names), so Home Assistant shows device + own name. A group is only a device: entity IDs and unique IDs never follow
  it. A new sensor names its group (`UbaSensor(..., group=)`), none = the main device. Entity IDs may differ from the
  unique ID's key (`object_id`; `sensor.OBJECT_IDS`: `bill_actual` -> `bill`, and `OBJECT_ID_PERIODS`: This Bill's is `sensor.uba_electricity_bill`; moved by `_move_entity_ids` from every earlier default). Easy to
  roll back: the CHANGELOG's v0.1.0b12 says what reinstalling v0.1.0b11 leaves.
- **Names** (maintainer 2026-12-20): keep them as they are; don't shorten them. On their devices: **Electricity Bill
  Today** (the Bill is just its period, no dash), **Electricity Bill Without Battery - Today** ("Without" capitalised only because it starts the sensor's own
  name, "Without Battery - Today", which Home Assistant shows on its own; lower case mid-name elsewhere),
  **Electricity Savings Solar - Today**, **Electricity Savings Payback Solar** / **Payback Battery** / **Payback Solar
  and Battery** / **Payback** *investment*. Entity IDs and unique IDs never follow a rename.
- Wording goes in `strings.json`; copy it to `translations/en.json` (the Pull Requests workflow checks).
- **The Utility Tariff Engine pin** is `requirements_engine.txt` (CI, `requirements_test.txt`) and `manifest.json`'s
  `requirements` (what Home Assistant installs); `test_manifest_and_requirements_pin_the_same_engine` checks they
  match. **Utility Tariff Assistant must pin the same version** (maintainer 2026-12-19: UTA on 0.1.0b1 and UBA on
  0.2.0b1 broke v0.1.0b8's start, Home Assistant loading one copy of the package for both): bump the engine in both
  repos together, and release them together.
- **A gas bill's figures** are kept to Utility Tariff Assistant's limits (maintainer 2026-12-19: "should stop typos but
  allow some leeway"): heating value 30-45 MJ/m³, correction factor 0.8-1.2 (`const.GAS_HEATING_VALUE_RANGE` /
  `GAS_CORRECTION_RANGE`, the engine's `gas.HEATING_VALUE_RANGE` / `CORRECTION_RANGE` since UTE 0.3.0b1), everywhere
  one comes in (the action, forms, settings, CSV, the AI's structure).
- Gas and water usage sensors carry `counter_start_date` (`Tracker.started`, in the store): the first day carried over
  or counted, else the setup day; a new meter sensor starts it again.

## Releases and changelog
- **A PR titled `vX.Y.Z: …` releases `vX.Y.Z` when it's merged** (Auto Release), with its CHANGELOG section as the
  notes. Never put a version at the start of a PR that isn't a release. `[skip release]` in a PR's title, or on a
  line of its own in the description, stops it releasing. **Don't write the marker in a release PR's description**
  at all (say "the skip marker" instead). To release after a skip: Actions → Auto Release → Run workflow.
- Release writes the version into `manifest.json`, attaches `utility_bill_assistant.zip` and commits the version
  back. Don't edit the manifest version by hand.
- `CHANGELOG.md`: every release opens with a `### TL;DR`, rewritten as a whole when entries are added. Head a
  release's section `## vX.Y.Z (YYYY-MM-DD)` with the date it's prepared.

## Workflow security
- Never put `${{ ... }}` expressions inside `run:` scripts: pass them through `env:` and use `"$VAR"`.
  Issue titles, bodies and comments are attacker-controlled; read them only in `github-script` or via `env:`.
- `permissions: {}` (or `contents: read`) at workflow level; grant each job only what it needs.
- `actions/checkout` with `persist-credentials: false`, unless the job pushes with git.
- Actions are pinned by tag (`.github/zizmor.yml`), kept current by Dependabot.

## Repo conventions
- Issue templates use GitHub's default labels (`bug`, `enhancement`, `question`); the issue validator's
  `TEMPLATES` must list every template's headings, or its issues get closed.
- Changes that only touch `CLAUDE-TODO.md` go straight to main, no PR.
- Never commit or push without the maintainer's explicit approval.
