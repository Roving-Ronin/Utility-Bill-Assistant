<p align="center"><img src="images/brand/readme-banner.jpg" alt="Utility Bill Assistant: Australian Utility Billing &amp; Cost Tracking by Roving-Ronin" width="100%"></p>

[![Marketplace][marketplace-badge]][marketplace-url]
[![release][release-badge]][release-url]
[![downloads][downloads-badge]][release-url]
[![stars][repo-stars-badge]][repo-url]
[![license][license-badge]][license-url]
[![installs][installs-badge]][installs-url]

[![maintained][maintained-badge]][commits-url]
[![activity][activity-badge]][commits-url]
[![Validate][validate-badge]][validate-url]
[![Tests][tests-badge]][tests-url]
[![Buy Me a Coffee][bmac-badge]][bmac-url]

___

> [!WARNING]
> **Under development: please don't install this yet.** Utility Bill Assistant is being built and tested. Entities
> and settings may change between versions. Watch or star the repository to hear when the first release is out.

A Home Assistant custom integration for your utility bills. The first part is electricity: **what your solar and
battery have saved you, in dollars, and how far they've paid for themselves**, against the bill you'd have without
them, on the plan you'd be on without them.

It reads prices from [Utility Tariff Assistant][uta-url] by default (add your plans there and it follows the plan in
use), or any other price sensors (Amber, a retailer's integration, your own templates).

## What it works out

Every 5 minutes it reads what Home Assistant recorded: grid import and export, solar, battery charge and discharge,
and the prices in force. The home's own use is what came in less what went out. That home is then priced three
ways:

| | How it's priced |
|---|---|
| **Bill** | Your grid import and export as metered, at your plan, plus its supply charge |
| **Bill without Battery** | The same solar, no battery: solar covers the home first, the rest is exported up to your grid export limit; above it, it's curtailed and earns nothing |
| **Bill without Solar or Battery** | Everything from the grid, on the plan you'd be on without them (pick it from your Utility Tariff Assistant plans: often no feed-in, maybe a flat rate), with that plan's supply charge |

From those: **Battery Saving** (without battery less actual), **Solar Saving** (without either less without
battery) and **Total Saving** (they add up). A battery charged dear and used cheap shows as a negative saving: that's
real, and worth knowing.

**Payback**: give each installation's cost and install date and you get the share of its cost its savings have
covered, what's left, its average daily saving over the last year, and the projected paid-off date. If it went in
before Home Assistant's history starts, add what it saved before then.

## Setting it up

**Settings** > **Devices & services** > **Add integration** > **Utility Bill Assistant**. Every step is filled in
from what's there already:

1. **Prices**: Utility Tariff Assistant's Grid - Import Price, Grid - Export Price and Supply Charge - Lifetime when
   it's installed; otherwise pick your price sensors, and a supply charge sensor or a daily figure.
2. **Energy sensors**: suggested from the Energy dashboard; for anything it doesn't name, from the systems
   Utility Bill Assistant knows (below). Several of each are fine (two inverters, two batteries).
3. **Grid export limit**: a fixed limit (often 5 kW), or a sensor or number showing a dynamic one (CSIP-AUS).
   Suggested from the systems below.
4. **Without solar or a battery**: the plan you'd be on. Add it in Utility Tariff Assistant to pick it here, or pick
   other price sensors, or keep your current plan.
5. **Your installations**: costs, install dates, savings before Home Assistant's history.

**Systems it recognises** (by the integration and the entity's unique ID, so renamed entities still match;
`custom_components/utility_bill_assistant/data/known_systems.json`, add yours with a PR):

| System | Grid | Solar | Battery | Export limit |
|---|:-:|:-:|:-:|:-:|
| Sigenergy Local Modbus | ✓ | ✓ | ✓ | Grid Export Limitation (enable it first) |
| sigenergy2mqtt | ✓ | ✓ | ✓ | Grid Max Export Limit, cloud Grid Export Limit |
| Energy Manager | ✓ | ✓ | ✓ | Inverter Current Export Power Limit |
| Tesla Powerwall | ✓ | ✓ | ✓ | |
| Fronius | ✓ | ✓ | | |
| Sungrow ([mkaiser Modbus package](https://github.com/mkaiser/Sungrow-SHx-Inverter-Modbus-Home-Assistant)) | ✓ | ✓ | ✓ | Export power limit |
| Huawei Solar with an EMMA | ✓ | ✓ (PV yield) | ✓ | Maximum feed grid power |
| Huawei Solar without an EMMA | ✓ | ✓ ¹ | ✓ | Active power control (enable it first) |
| Solarman (Deye and others; both integrations) | ✓ | ✓ | ✓ | Grid Max Export power (Deye three-phase) |
| FoxESS Modbus | ✓ | ✓ | ✓ | Export Power Limit |
| AlphaESS | ² | ✓ | ✓ | |
| GoodWe | ✓ | ✓ | ✓ | Grid export limit |

¹ Without an EMMA, the inverter's Total yield is its output: it counts battery discharge and misses battery charge,
so solar is worked out as yield + charge - discharge (the **Solar sensor includes the battery** box, ticked for you).
With an EMMA, its own PV yield is used as it is.
² AlphaESS's grid figures don't say whether battery and grid-charging flows are in them, so pick the grid sensors
yourself. The mySigen add-on adds no energy sensors: Sigenergy Local Modbus's are used.

[open-dynamic-export](https://github.com/longzheng/open-dynamic-export) (CSIP-AUS) publishes its active limits
to MQTT without discovery: make an MQTT sensor from its `opModExpLimW` value (W) and pick it.

It then counts back through Home Assistant's history from the earliest install date (or a year back, or the date you
give; but never before the first day your energy sensors have statistics for), hour by hour, then carries on every 5 minutes. Changing a setting recounts everything; so does the
**Recalculate** action (`utility_bill_assistant.recalculate`).

## Bills, the estimate and ways to save

- **Bill periods** follow Utility Tariff Assistant's billing settings (monthly, every N days, or meter reads) when
  it's installed; otherwise monthly on the day you give. Every figure also comes for **This Bill**, **Last Bill** and
  **This Year**.
- **Bill Estimate**: where this bill is heading at the rate so far. **Year Forecast**: this year so far, plus the rest
  at the last year's average a day.
- **Average Cost per kWh** (this bill, supply and feed-in included), with where the home's energy came from (solar,
  battery, grid) and what's always on (the quietest hour of each of the last 7 days) and what that costs a year.
- **Ways to Save**: a cheaper plan (from Utility Tariff Assistant's ranking), a battery that's costing money,
  always-on use, cheap export you buy back dearer, each with what it's worth.
- **Your bills**: enter each bill in the integration's options (**Configure** > **Add a bill from your retailer**),
  with the **Add a bill** action (`utility_bill_assistant.add_invoice`), or many at once from a spreadsheet saved as
  CSV in your config folder (**Import from CSV**, `import_csv`: columns `type` (bill or payment), `start`,
  `end`, `amount`, `import_kwh`, `export_kwh`, `due`, `kind`, `utility`, `note`). Or let an AI read it: upload a photo or PDF of the
  bill in **Media**, then run **Read a bill with AI** (`read_bill`) with any AI Task entity (OpenAI, Google,
  Ollama...): it returns the period, total and kWh it read, and adds the bill if you tick **Add it**. Check what it
  read: an AI can misread a bill. The **Amount** is positive for a bill you pay and negative for a credit (Cr $4.87 is
  −4.87); the optional **Opening balance** (negative in credit) gives the account's balance after the bill. An
  electricity bill is checked against what the meters recorded for exactly its days, and a bill 10 % or more off raises
  a notification. **Entered in the options, an electricity bill has a kWh box for each period of your plan in use**
  (from Utility Tariff Assistant: Peak, Off-peak, Free, Super FiT...), each named with its rate as the plan has it;
  fill in the lines your bill shows (a period's steps added up) and each is checked against what was counted for it on
  that plan. The lines are also priced on the plan (bought less sold, plus the supply charge), and what was counted
  for the bill's days is priced on it too, so a bill checks even from before your price sensors kept history. Without a plan in use, it asks for the kWh bought and sold in total. **The dashboard's Bills page** (Electricity →
  Bills entered) lists every bill with its checks and breakdown, totals by year and the account's balance; admins add,
  edit (**Edit a bill**, `update_invoice`) and delete bills there. Gas and water bills (pick the **Utility**) go on their own device. With the
  bill's figures (gas: heating value and correction factor, and the reads if you like; water: the kL or the reads)
  their days are counted from them and the next bill period starts the day after, and the bill is checked against
  what those days come to on your plan. **Read a bill with AI** reads those figures off gas and water bills too. **Payments** (`add_payment`, `payment_made`): a bill's due
  date, an instalment, a regular payment (bill smoothing) or a direct debit, for any utility; the next one is a
  sensor, with a reminder 3 days before. **Export to CSV** (`export_csv`) writes a row a day to `utility_bill_assistant/` in
  your config folder; its `note` column flags days with **no energy** (only the supply charge counted), **no prices**
  or **some unpriced** energy (`unpriced_kwh`: priced at nothing, so those days' costs and savings are too low).

## The sensors

Grouped on the **Electricity** device and three devices under it: **Electricity Bill** (the bills), **Electricity
Savings** (the savings, paybacks and investments) and **Electricity Plans** (the plan comparison). Gas has its own
**Gas Plans** the same way. The bills, savings and Feed-in Earned each come **Today**, **This Bill**, **Last Bill**,
**This Month**, **This Year** and **Lifetime** (since counting began):

| Sensor | Entity ID |
|---|---|
| Electricity Bill (Today, This Bill …) | `sensor.uba_electricity_bill_today`, `sensor.uba_electricity_bill` (This Bill), `…_bill_last_bill` / `_month` / `_year` / `_lifetime` |
| Electricity Bill Without Battery | `sensor.uba_electricity_bill_without_battery_*` |
| Electricity Bill Without Solar or Battery | `sensor.uba_electricity_bill_without_solar_battery_*` |
| Electricity Savings Solar | `sensor.uba_electricity_saving_solar_*` |
| Electricity Savings Battery | `sensor.uba_electricity_saving_battery_*` |
| Electricity Savings Total | `sensor.uba_electricity_saving_total_*` |
| Electricity Feed-in Earned (what export actually paid; already in the savings, not added) | `sensor.uba_electricity_export_earned_*` |
| Electricity Savings Payback Solar / Battery / Solar and Battery (%) | `sensor.uba_electricity_payback_solar` / `_battery` / `_total` |
| Electricity Bill Estimate, Year Forecast | `sensor.uba_electricity_bill_estimate`, `_year_forecast` |
| Electricity Average Cost per kWh | `sensor.uba_electricity_average_rate` |
| Electricity Ways to Save | `sensor.uba_electricity_save_money` |
| Electricity Last Bill Entered, Next Payment | `sensor.uba_electricity_last_invoice`, `_next_payment` |

The Bill sensors' attributes give the kWh behind them (home, grid, solar, battery), the energy cost and supply
charge apart, and any kWh with no price recorded (`unpriced_kwh`) or where the meters disagree
(`meter_mismatch_kwh`).

## Plan comparison

Every plan you've added in Utility Tariff Assistant is priced on your own usage, the same intervals your bill is
counted from: supply, usage, demand, less feed-in, three ways: as metered, **without the battery** (the same solar,
your export limit applied) and **without solar or battery** (everything bought). **Electricity Cheapest Plan** shows what
switching to the cheapest would have saved this bill, with every plan ranked; each plan has **This Bill** and **Last
Bill** estimates you can graph. The **Plan comparison** card (`custom:uba-plan-comparison-card`) is on the dashboard's
Plan page; add it anywhere, with *Show without battery, and without solar or battery* for the scenario columns. Gas plans
are compared on the gas counted here (**Gas Cheapest Plan**). Add or remove a plan in Utility Tariff Assistant and it's
priced from the last bill's start within a few minutes. Controlled loads aren't metered here yet, so their rates aren't in
a plan's figure; discounts aren't included.

## Gas and water

Choose your gas or water plan (one you've added in Utility Tariff Assistant) in the **Gas** and **Water** steps of setup
or Settings, and Utility Bill Assistant counts it: from a meter sensor if you have one, else from meter readings you
enter (**Record a meter reading**, or type the dial's figure into the **Meter Reading**) and bills with their reads.
The first time, what Utility Tariff Assistant had already counted, and the bills and readings entered there, carry
over. With a meter sensor, this bill period and the last are filled in from Home Assistant's recorded statistics the
first time (once per meter), so the bill so far isn't only what was counted since setup; the lifetime **Usage** still
counts from setup. The steps are filled from Utility Tariff Assistant's own gas and water settings. In Victoria, pick
your town's **heating value zone** and AEMO's daily figures are used for days no bill covers; elsewhere leave it at
None.

To stop counting gas or water, use **Configure** > **Remove gas or water** and choose whether to keep or delete its
bills and payments, or **Delete** on the Gas or Water device's page (that keeps them). Its settings, counting, device
and sensors go; electricity isn't touched. Their recorded history stays in Home Assistant's statistics: delete it in
**Developer tools** > **Statistics** if you want. Choose its plan again later and it starts afresh, with any bills and
payments you kept.

- **Gas** is counted in the meter's m³ and priced in MJ: each day at its bill's heating value and correction factor
  (the last bill's until this one's is entered, or a Victorian heating value zone's daily figure), over the plan's
  blocks across the bill's days. Sensors: **Gas Price** (MJ, m³), **Supply Charge Rate**, **Gas Usage** (MJ, for the
  Energy dashboard, and m³), and **Usage Cost**, **Supply Charge** and **Bill** for today, this bill and since counting
  began (`sensor.uba_gas_*`).
- **Water** is counted in kL and priced on the plan's steps for your meter size and sewer connection, with its fixed
  charges by the day or a quarter in advance. Sensors: **Water Price** (kL), **Fixed Charges Rate**, **Water Usage**,
  and **Usage Cost**, **Fixed Charges** and **Bill** (what *Water bill includes* names) for today, this bill and since
  counting began (`sensor.uba_water_*`). Change what the Bill includes and its recorded history is rewritten to match.

Each is a device (**Gas** / **Water**) with its **Last Bill Entered** and **Next Payment**,
linked to Utility Tariff Assistant's device for that utility.

## Other investments: an EV, a heat pump

Anything that runs on electricity in place of something else: **Configure** > **Add an investment**. Give its
electricity meter, what each of its kWh replaced, and (for payback) its cost and install date. Each kWh's saving is
what it replaced less what it cost: the export price when the home was exporting at the time (spare solar ran it),
else the import price. You get **<name> Payback** (share paid off, saved, projected paid-off date), counted back to
the install date, and a gauge on the dashboard. What a kWh replaced, for example:

- **An EV** instead of a car using 7 L/100 km at $2.00/L, the EV doing 6.5 km a kWh: 7 × 2.00 ÷ 100 × 6.5 = **$0.91**.
- **A heat pump** (COP 3.5) instead of gas at 4c/MJ in an 85 % efficient heater: 3.5 × 3.6 × 0.04 ÷ 0.85 = **$0.59**.

## The dashboard

**Settings** > **Dashboards** > **Add dashboard** > **Community dashboards** > **Utility Bill Assistant**. Or make a
dashboard whose whole configuration is:

```yaml
strategy:
  type: custom:utility-bill-assistant
```

It's built from your own entities each time it opens (renamed ones too), using Home Assistant's standard cards, so
there's nothing to install. **Beta:** the electricity pages are a copy of Utility Tariffs' bill dashboard, card for
card, on Utility Bill Assistant's and Utility Tariff Assistant's figures: **Electricity** (this bill and where it's
heading, the price right now), **Save money**, **Savings**, **Prices** (today's prices, what a load costs now and at the cheapest), **Tariff history**, **Efficiency**,
**This bill** and **Plan**. Cards for figures that aren't published yet say "No data yet" or show their own "not
yet" note. **Gas** and **Water** pages follow when they're counted here, each with a **Meter Reading** tile: type
your meter's figure into it there. To change it, open the dashboard's menu and **Take control**: you get the cards as YAML
to edit.

**The savings card** works on any dashboard too: add **Utility Bill Assistant: solar and battery savings** from the
card picker, or

```yaml
type: custom:uba-savings-card
period: month   # today, week (7 days), month, year (12 months) or lifetime
```

It shows solar saved, battery saved, the total and the feed-in you were paid, with buttons to change the period.

## What the figures can't know

- **History older than about 10 days is hourly.** Solar that covered the home in one half of an hour and was exported
  in the other counts as having covered it, so backfilled hours slightly favour solar (and the battery a little
  less). From the last week on it's 5-minute.
- **Prices are the rate the price sensors showed.** Tiered rates, caps on feed-in and demand charges are priced as
  your actual usage was, not as the "without" usage would have been. Supply charges are exact.
- **A supply charge rate sensor's history** (Utility Tariff Assistant's plan Supply Charge sensors) is kept for about
  10 days; older days use today's figure.
- **Export limit history** is kept for about 10 days (it's a state, not a statistic). Before that, the fixed limit
  is used if you gave one, else the limit's value now. With no limit set, "without battery" assumes all spare solar
  could be exported.

## Credits

- The approach to solar and battery savings and payback draws on
  [consultingtedds/ha-home-energy-advisor](https://github.com/consultingtedds/ha-home-energy-advisor),
  [macuistin/ha-utility-tariffs](https://github.com/macuistin/ha-utility-tariffs) and
  [kakaki/ha-utility-costs](https://github.com/kakaki/ha-utility-costs) (all MIT). Any code adapted from them is
  credited where it's used.
- Bills checked against the meters, instalments, the CSV export and import, and other investments follow
  [kakaki/ha-utility-costs](https://github.com/kakaki/ha-utility-costs) (MIT); the bill, plan, efficiency, prices (their best-time view),
  tariff-history and save-money pages follow Utility Tariffs' bill dashboard.
- The dashboard's electricity pages are a copy of Utility Tariffs' bill dashboard
  ([macuistin/ha-utility-tariffs](https://github.com/macuistin/ha-utility-tariffs),
  `custom_components/utility_tariffs/dashboard_bill.yaml`, MIT), pointed at this integration's entities.
- The savings card follows Home Energy Advisor's "What your installation earned" card (MIT).
- The dashboard strategy script and its registration are adapted from
  [macuistin/ha-utility-tariffs](https://github.com/macuistin/ha-utility-tariffs) (MIT).
- Tariff plans and prices: [Utility Tariff Assistant][uta-url].

## Licence

MIT: see [LICENSE](LICENSE).

<!-- Badges -->
[bmac-badge]: https://img.shields.io/badge/Buy%20Me%20a%20Coffee-support-FFDD00?style=flat-square&logo=buymeacoffee&logoColor=black
[marketplace-badge]: https://img.shields.io/badge/Marketplace%20-%20Custom-orange?style=flat-square
[release-badge]: https://img.shields.io/github/v/release/Roving-Ronin/Utility-Bill-Assistant?style=flat-square&color=blue&label=Release
[downloads-badge]: https://img.shields.io/github/downloads/Roving-Ronin/Utility-Bill-Assistant/total?style=flat-square&label=Downloads
[installs-badge]: https://img.shields.io/badge/dynamic/json?color=41BDF5&logo=home-assistant&label=integration%20usage&suffix=%20installs&cacheSeconds=15600&url=https://analytics.home-assistant.io/custom_integrations.json&query=$.utility_bill_assistant.total&style=flat-square
[maintained-badge]: https://img.shields.io/badge/Maintained-yes-brightgreen?style=flat-square
[activity-badge]: https://img.shields.io/github/commit-activity/y/Roving-Ronin/Utility-Bill-Assistant?style=flat-square&label=Commit%20Activity
[license-badge]: https://img.shields.io/github/license/Roving-Ronin/Utility-Bill-Assistant?style=flat-square&label=License
[repo-stars-badge]: https://img.shields.io/github/stars/Roving-Ronin/Utility-Bill-Assistant?style=flat-square&logo=github&label=Repo%20Stars
[validate-badge]: https://img.shields.io/github/actions/workflow/status/Roving-Ronin/Utility-Bill-Assistant/validate.yaml?branch=main&label=Validate&style=flat-square
[tests-badge]: https://img.shields.io/github/actions/workflow/status/Roving-Ronin/Utility-Bill-Assistant/tests.yaml?branch=main&label=Tests&style=flat-square

<!-- Links -->
[marketplace-url]: https://my.home-assistant.io/redirect/marketplace_repository/?owner=Roving-Ronin&repository=Utility-Bill-Assistant&category=integration
[repo-url]: https://github.com/Roving-Ronin/Utility-Bill-Assistant
[release-url]: https://github.com/Roving-Ronin/Utility-Bill-Assistant/releases
[installs-url]: https://analytics.home-assistant.io/custom_integrations.json
[commits-url]: https://github.com/Roving-Ronin/Utility-Bill-Assistant/commits/main
[validate-url]: https://github.com/Roving-Ronin/Utility-Bill-Assistant/actions/workflows/validate.yaml
[tests-url]: https://github.com/Roving-Ronin/Utility-Bill-Assistant/actions/workflows/tests.yaml
[license-url]: https://github.com/Roving-Ronin/Utility-Bill-Assistant/blob/main/LICENSE
[uta-url]: https://github.com/Roving-Ronin/Utility-Tariff-Assistant
[bmac-url]: https://www.buymeacoffee.com/rovingronin
