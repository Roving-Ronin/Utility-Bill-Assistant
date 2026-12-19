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
- **No UTA code in UBA.** UTA is GPL-3.0 and UBA is MIT: reading UTA's entities, attributes and its active plan
  file at runtime is fine; copying its source is not. The shared pricing engine (next section) is MIT, so both use it.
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
- **Where things stand**: UTA still counts usage, keeps cost and bill totals, ranks plans (Cheapest Plan, each plan's
  bill estimate) and takes gas and water bills and meter readings; UBA reads those (the contract list below). They move
  to UBA in stages (CLAUDE-TODO, "Option 1"), with migrations so nothing entered is lost; until a feature has moved, it
  stays where it is and on the contract. **New billing, counting or comparison features go in UBA, not UTA.**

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
  - Active Tariff: `active_tariff_import_price`, `active_tariff_export_price`; the supply charge, first that
    exists: `active_tariff_supply_charges_lifetime` (house + control loads' fees), `active_tariff_supply_charge_lifetime`,
    `active_tariff_supply_charge_rate`; `active_tariff_cheapest_plan`; `select` `active_tariff_active_plan`.
  - Each plan entry: `{entry_id}_import_price`, `{entry_id}_supply_charge`, `{entry_id}_bill_estimate_total`,
    `{entry_id}_bill_estimate_last_bill`.
  - **Gas** (UTA v1.4.0). **Read** by UBA's Gas view and setup's Utilities line: `active_gas_tariff_import_cost_today`
    / `_total` / `_lifetime`, `_supply_charge_today` / `_total` / `_lifetime`, `_usage_mj`, `_import_price_mj`,
    `_import_price_m3`, `_supply_charge_rate`, `_cheapest_plan`, `select` `active_gas_tariff_active_plan`, `number`
    `active_gas_tariff_meter_reading` (m³; UTA v2.0.0b5, UBA v0.1.0b6's Meter Reading tile). The rest
    **available, not read yet**. Gas Tariff `active_gas_tariff_import_price_mj` /
    `_import_price_m3`, `active_gas_tariff_usage_mj` (energy, MJ, `total_increasing`) / `_usage_m3`,
    `active_gas_tariff_import_cost_today` / `_total` / `_lifetime`, `active_gas_tariff_supply_charge_today` / `_total`
    / `_lifetime`, `active_gas_tariff_supply_charge_rate`, `active_gas_tariff_cheapest_plan`; `select`
    `active_gas_tariff_active_plan`; `active_gas_tariff_bill_today` / `_total` / `_lifetime` (usage + supply),
    `active_gas_tariff_usage_mj_today` / `_total`, `_usage_m3_today` / `_total` (UTA v2.0.0b4). Each gas plan entry: the
    plan entry patterns above (its `_import_price` per MJ) plus `{entry_id}_import_price_m3`.
  - **Water** (UTA v1.5.0; no plan comparison). **Read** by UBA's Water view (and `_bill_total` by setup's Utilities line): `active_water_tariff_bill_total`,
    `_bill_today`, `_bill_lifetime`, `_usage_cost_total`, `_fixed_charges_total`, `_usage`, `_import_price`,
    `_fixed_charges_rate`, `select` `active_water_tariff_active_plan`, `number` `active_water_tariff_meter_reading` (kL;
    UTA v2.0.0b5, UBA v0.1.0b6's Meter Reading tile). The rest **available, not read yet**. Water Tariff
    `active_water_tariff_import_price` (currency per m³ = kL), `active_water_tariff_usage` (m³, water,
    `total_increasing`), `active_water_tariff_fixed_charges_rate` (per day), `active_water_tariff_usage_cost_today` /
    `_total` / `_lifetime`, `active_water_tariff_fixed_charges_today` / `_total` / `_lifetime`,
    `active_water_tariff_bill_today` / `_total` / `_lifetime` (usage + the kinds `water_bill_includes` names);
    `select` `active_water_tariff_active_plan`. Each water plan entry: `{entry_id}_import_price` (per kL),
    `{entry_id}_fixed_charges`. Water plan entries' `options.plan.fuel` is `water` (UBA's `sources.uta_plans` must leave
    them out too); Active Tariff's `water_billing_*` and `water_bill_includes` options.
- **Devices**: the Active Tariff entry's devices by identifier (domain `utility_tariff_assistant`): `active_tariff`
  (Electricity Tariff), `active_gas_tariff` (Gas Tariff), `active_water_tariff` (Water Tariff). UBA's Electricity, Gas
  and Water devices link to them ("connected via", `via_device`; UBA's `sources.uta_device`, looked up among UTA's
  entries' own devices) when they're there.
- **Actions**: UBA calls `enter_gas_bill` (start, end, heating_value, correction, start_read, end_read, next_read)
  and `enter_water_bill` (start, end, usage_kl or start_read / end_read, next_read) for a gas or water bill entered in
  UBA with its figures (`add_invoice`, its options form, `import_csv`, `read_bill`; UBA's `invoices._send_to_uta`), and
  checks the bill against the response's `bill` (gas: `usage_cost` + `supply`, returned since UTA
  v2.0.0b6; water: `usage_cost` + the included fixed charges). A refusal (ServiceValidationError) is passed on and the
  bill isn't kept.
- **Attributes**: the price sensors' `forecast` (`{time, value}`); the cheapest plan's `saving_this_bill`; water's
  `bill_total` `bill_start` (ISO date) and `fixed_charges_total` `charges` (`{id: {name, per_day, this_bill}}`); gas's
  `import_cost_total` `last_reset` (the gas bill's start).
- **Config entries**: `data.kind` (`plan` / `active`), plan entries' titles and their pinned plan's `fuel`
  (`options.plan.fuel`: gas (UTA v1.4.0) and water (v1.5.0) plan entries share electricity's unique ID patterns but
  price per MJ or kL, so UBA's `sources.uta_plans` keeps electricity only, UBA #4; absent = electricity); Active Tariff's options
  `billing_mode`, `billing_day`, `billing_every`, `billing_anchor`, `billing_starts`, `billing_next_read` (UBA's
  bill periods are UTA's; the next read is a start the day after it, never in `billing_starts`: UBA v0.1.0b2);
  **available, not read yet**: gas's own `gas_billing_*` (the same keys with `gas_`).
- **Meanings**: prices in the currency per kWh (GST included), gas per MJ (and per m³), water per kL (GST-free);
  totals monetary, `state_class: total`; the supply rate per day (water's fixed charges too).
- Cross-repo findings (a bug or a need on the other side): a GitHub issue in that repo, linked from this one's
  CLAUDE-TODO item.

## Module map

| File | Role |
|---|---|
| `engine/savings.py` | **The maths**: `Interval` (one interval's kWh and prices; `home`, `without_battery`), `Day` (a local day's totals, the bill three ways, the savings), `Ledger` (days by ISO date), `payback`. Pure |
| `engine/billing.py` | `BillCycle`: monthly on a day (clamped), every N days from an anchor, meter reads; hand starts win. Pure |
| `engine/windows.py` | `cheapest` / `now_window`: the cheapest stretch of a length in a price forecast (half-hour starts). Pure |
| `invoices.py` | Bills entered (`add_invoice`, `import_csv`, `read_bill` via HA's AI Task, the options forms …; electricity's checked against the ledger for exactly their days, `check`), payments (`add_payment`, `payment_made`, `remove_payment`; kind bill / instalment / regular / direct_debit) and reminders, each per utility (`utility_of`), `export_csv`, notifications. After Utility Costs (MIT, credited) |
| `recorded.py` | Recorder reads (executor): `async_statistics` (change / mean by row start), `async_daily_values` (a rate sensor's value each day from state history) |
| `runtime.py` | `Settings` (options + Utility Tariff Assistant plan resolved), `Runtime`: Store, pointer, hourly backfill then 5-minute live counting, supply charges, paybacks |
| `data/known_systems.json` | Systems setup recognises when the Energy dashboard doesn't name a sensor, and export limits: platform + unique ID pattern per role, each with its source |
| `sources.py` | Suggestions: Energy dashboard sensors, then known systems (`known_system_matches`), Utility Tariff Assistant entities by unique ID (`active_tariff_import_price` / `_export_price`; supply, best first: `_supply_charges_lifetime` (with control loads), `_supply_charge_lifetime`, `_supply_charge_rate`; `uta_gas_entity` / `uta_water_entity` for the Gas and Water Tariffs'; `utilities_found` for the prices step's Utilities line; each field filled on its own, Settings fill only empty price fields; plan entries `{entry_id}_import_price` / `_supply_charge`, electricity only: `uta_plans` skips gas and water by the pinned plan's `fuel`) |
| `config_flow.py` | Steps `prices` → `energy` → `alternative` (→ `alt_sensors`) → `installations`; options walk the same (`_Steps`) |
| `sensor.py` | `FigureSensor` (7 figures x today / bill / last_bill / month / year / lifetime), `PaybackSensor`, `EstimateSensor`, `YearForecastSensor`, `EfficiencySensor` (`average_rate`), `BestTimeSensor`, `SaveMoneySensor`; per utility shown (`utilities_shown`: electricity, gas and water when UTA prices them or something was entered for them; a device each) `LastInvoiceSensor`, `NextPaymentSensor` |
| `dashboard.py`, `dashboard_bill.yaml` | `build_dashboard`: the electricity pages are `dashboard_bill.yaml`, a copy of Utility Tariffs' bill dashboard (MIT, credited; maintainer 2026-12-15), with `@@uba.<key>@@` / `@@uta.<key>@@` resolved by unique ID (`@@none.<key>@@` = not published yet: a tile becomes "No data yet", a template shows its own "not yet"); loaded in the executor by `async_register_strategy`. Then Gas and Water from UTA's Gas and Water Tariff entities when it has them (`_gas_view`, `_water_view`). `test_every_template_renders` renders every markdown card |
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

**Minimum Home Assistant** (`hacs.json`): 2026.11.0, as UTA. Workflows run Python 3.14.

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
- **Bill periods** come from Utility Tariff Assistant's Active Tariff **options** (`billing_mode`, `billing_day`,
  `billing_every`, `billing_anchor`, `billing_starts`, and the day after `billing_next_read`: read, its code isn't
  used), else `bill_day`. Read each time
  (`Runtime.cycle`), never stored, so changing UTA's billing day moves UBA's periods with no recount.
- **Bills entered and payments** live in the Store beside the ledger and survive a recount (`payments`; the Store's
  `instalments` before v0.1.0b7 loads as payments). Each has a `utility` (absent = electricity). Electricity
  bills are checked against UBA's count; a gas or water bill with its figures goes to UTA's `enter_gas_bill` /
  `enter_water_bill` (Actions on the contract) and is checked against the response's `bill` (`uta_bill`, stored: UTA
  priced the bill's days from the bill's own figures); without them (or `send_to_uta` off) it's only kept (`uta` says
  why). An invoice is only
  "complete" when every one of its days was counted; a notification only for complete ones. A gas or water bill or
  payment needs UTA's Gas or Water Tariff (or one entered before), so it has a device to show on.
- **Investments** (options `investments`, id fixed at creation; unique ID `…_investment_<id>`): saving a kWh =
  `replaced_per_kwh` - the export price when the interval exported, else the import price (`_count_investments`,
  `Day.extras` id -> [kWh, saving]). Adding or removing one changes the options: a recount.
- Wording goes in `strings.json`; copy it to `translations/en.json` (the Pull Requests workflow checks).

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
