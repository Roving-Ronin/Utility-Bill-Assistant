# Changelog

Every release opens with a **TL;DR**: a handful of short bullets, rewritten as a whole
whenever an entry is added. Entries are direct: symptom, cause, fix, with the issue link and
credit where there is one.

## v0.1.0b23 (2026-12-23)

### TL;DR
- Needs Utility Tariff Engine 0.6.0, as Utility Tariff Assistant v2.0.0b16 does: update both together

### Changed
- The engine pin is 0.6.0 (its plan types gained EV Plan and are in title case; nothing here reads them, and no
  prices change).

## v0.1.0b22 (2026-12-23)

### TL;DR
- **A second row of tabs** under Electricity / Gas / Water: each utility's pages (Electricity: Overview, This bill,
  Savings, Save money, Plan, Prices, Efficiency, Tariff, Bills; Gas and Water: Overview, Bills)
- Tiles and headings no longer jump to other pages; the tabs do that
- Gas and water each get their own Bills page

### Changed
- **Page tabs** (`custom:uba-tabs-card`, a strip across the top of every page, the page shown highlighted; it
  scrolls sideways on a phone). The pages stay subviews, so Home Assistant's own tabs stay Electricity, Gas and
  Water. Moving between them is Home Assistant's own navigation, so the back button works as before.
- **No more links in cards**: This bill, Right now, Ways to save, Saved this bill, A unit really costs, Cheapest
  plan, Bills entered and Tariff price changes open their details when tapped, like any other tile.
- **Bills pages per utility**: Electricity's Bills page shows electricity's bills only; Gas and Water have their own
  (Gas bills, Water bills), each the Bills card on that utility without its utility tabs (`utility`, `tabs: false`).

## v0.1.0b21 (2026-12-23)

### TL;DR
- The Bills page is twice as wide, and a bill's lines ("Sold: Super FiT") stay on one line

### Changed
- **The Bills card** spans two of the page's columns (it had one, so lines wrapped), and each line's name no longer
  breaks; only a long rate ("15c for the first 30 kWh a day, then...") wraps.

## v0.1.0b20 (2026-12-21)

### TL;DR
- The dashboard's **This bill** page fills in: **Line by line** (each of your plan's periods so far, where it's
  heading and the last bill), **Day by day** and **Bill by bill** (up to twelve bills)
- The **Ways to save** tile says how many there are, not "worth up to 1"

### Fixed
- **Line by line** showed $0.00, **Day by day** "No day yet" and **Bill by bill** "One bill so far" whatever had been
  counted: the page (from Utility Tariffs' bill dashboard) reads figures the Bill sensors didn't publish. This Bill and
  Last Bill now carry them (`bill_view.py`):
  - **Line by line**: each period of the plan in use (Peak, Off-peak, Free...), each feed-in and the supply charge,
    so far, heading for (at the pace so far) and on the last bill, with the change. They're the plan comparison's
    meters for the plan in use at its rates (the price sensors don't say which period a kWh was in), so their total
    is labelled "at your plan's rates" and can differ a little from Bill so far.
  - **Day by day**: each day's bill (as UBA counts it) split by those lines, the days to come at the recent pace, and
    the last bill's days.
  - **Bill by bill**: up to twelve bills back, each with its days counted and what it came to a day.
  - Kept out of the recorder's history (they're redrawn from the count), so they add nothing to the database.
- **Ways to save** read "worth up to 1": its number is how many ways there are. It's now named **Ways to save**.

## v0.1.0b19 (2026-12-21)

### TL;DR
- **A Bills page on the dashboard** (Electricity → Bills entered): every bill with its checks and breakdown, totals
  by year, and the account's balance
- **Admins add, edit and delete bills there**; everyone else can only look
- A new **Edit a bill** action (`update_invoice`)

### Added
- **The Bills card** (`custom:uba-bills-card`, on the dashboard's new Bills page; a tab per utility when there's gas
  or water too):
  - **The account**: in credit or owing, from the latest bill's balance after it (its opening balance + amount) less
    payments marked paid since.
  - **Totals** by the year a bill ends in, and in all: how many bills, the total, a day's average, and for electricity
    the kWh bought and sold.
  - **Every bill**, newest first: its dates, days, amount (Cr for a credit) and how it checks. Tap one for its
    breakdown: each line on your plan (kWh, the plan's rate, $), the supply charge and the total; each line beside what
    was counted; the checks (the bill's kWh on your plan, what was counted on your plan, the meters at the recorded
    prices); the account before and after; the note.
  - **Add a bill, Edit, Delete** (admins only: Home Assistant refuses the card's save and delete commands for anyone
    else). The form is the one Configure > Add a bill shows: an electricity bill's kWh boxes are its plan's periods
    (an edit keeps the plan it was entered on, while that plan is still in Utility Tariff Assistant). Delete asks first.
- **Edit a bill** (`utility_bill_assistant.update_invoice`): the bill's id and its new figures, as Add a bill takes
  them; its id stays and it's checked again.
- A bill entered line by line keeps its breakdown (`lines_detail`) for the card.

## v0.1.0b18 (2026-12-21)

### TL;DR
- An electricity bill entered line by line is now **priced on your plan** two ways, exports included: its own kWh
  lines, and what UBA counted for its days
- Both work for bills from before your price sensors kept history

### Added
- **The bill's kWh priced on the plan**: each line at its period's rate on the plan in use (a capped period's first
  step up to the cap, then the next rate), bought less sold, plus the daily supply charge for the bill's days, each
  line rounded to the cent as a bill is. It needs no price history, so an older bill checks too: the December SolarMax
  bill's lines come to −$4.87, its Cr $4.87. The bill keeps it (`lines_priced`; `lines_difference` in the check).
- **What was counted, priced on the plan**: the plan comparison's meters for the plan in use over exactly the bill's
  days (bought less sold, from the meters' kWh and the plan's rates, plus the supply charge), `plan_counted` /
  `plan_counted_difference`.
- The closing message shows both beside the bill. Before, the only figure was the meters' count priced from the price
  sensors' history: with no history for the bill's days, its energy and feed-in came to nothing and only the supply
  charge was left ($80.50 against a bill of −$4.87).

## v0.1.0b17 (2026-12-21)

### TL;DR
- **An electricity bill line by line**: a kWh box for each period of your plan in use (Peak, Off-peak, Free, Super
  FiT...), each checked against what was counted for it
- **Opening balance**: the account before the bill, so you see where it stands after it
- A new bill's **Amount** starts at 0, not −100000, and says which way round credits go

### Added
- **The electricity bill form follows your plan** (Configure > Add a bill): with a plan in use in Utility Tariff
  Assistant, the two boxes "kWh bought" and "kWh exported" become one per period of that plan, bought and sold, each
  named with its rate as the plan has it ("Bought: Peak (45.331c/kWh)", "Sold: Super FiT (15c for the first 30 kWh a
  day, then Standard FiT's rate)"). Fill in the lines the bill shows (a period's steps added up); a $0 period the bill
  leaves out (a free window) stays empty. Once added, each line is shown beside what was counted for that period on that
  plan over exactly the bill's days, and the bill keeps them (Last Bill Entered's `periods`). The totals are worked out
  from the lines. Without a plan in use (or with one whose periods can't be read) the form keeps the two totals.
- **Opening balance** (optional, every bill form and the action): the account's balance before the bill, as printed
  (negative in credit: Cr $69.04 is −69.04). The bill keeps it and the balance after it (`closing_balance`, opening +
  amount: −69.04 + −4.87 = −73.91, in credit by $73.91), and the closing message says which.

### Fixed
- **Add a bill** (the settings form and the action) showed −100000 in Amount, the box's lowest allowed figure, so a bill
  saved without changing it was entered as a $100,000 credit. It now starts at 0, and its help says a credit is
  negative (Cr $4.87 is −4.87) and a bill you pay positive.

## v0.1.0b16 (2026-12-20)

### TL;DR
- Utility Tariff Engine 0.5.0, the version Utility Tariff Assistant v2.0.0b15 uses: update both together (Home Assistant
  loads one copy of the engine for both). Nothing else changes here.

### Changed
- Utility Tariff Engine 0.5.0 (it adds the step a bill has reached; prices don't change).

## v0.1.0b15 (2026-12-20)

### TL;DR
- Setup's first step says plainly what's counted here: a line each for electricity, gas and water
- **Counting starts on the first day your energy sensors have statistics for**, not months before them: those empty
  days only added supply charges (and, with a different plan for "without solar or battery", a negative solar saving)
- **Export to CSV** flags days with no energy or no prices (`unpriced_kwh`, `note`)
- After updating, **Recalculate** (or change a setting) to recount from the new start

### Changed
- **Where counting starts**: the earliest install date, *Count from* or a year back, as before, but moved up to the
  first day any energy sensor (grid, solar, battery) has statistics with energy in them. Before, a start months before
  the sensors' history counted every one of those days at the supply charge alone, with no energy: with the plan
  "without solar or battery" on a lower supply charge, each showed a negative solar saving (2.145 − 2.30 = −$0.155 a
  day), and the Lifetime and This Year savings went negative. Days in a gap in the statistics still count their supply
  charge (it was charged).
- **Export to CSV** has two more columns: `unpriced_kwh` (the home's use in hours no price was recorded for: priced
  at nothing) and `note` (`no energy`, `no prices`, `some unpriced`), so days whose figures can't be right are easy to
  find.
- **Prices**, the first step of setup and Settings: "What's counted here" lists each utility on its own line
  (electricity counted here; gas or water: how many plans Utility Tariff Assistant has and which step to choose yours
  in, or not counted when it has none), in place of one long run-on sentence. The supply charge help names Utility
  Tariff Assistant's Supply Charge Rate (its totals went in its v2.0.0b11).

## v0.1.0b14 (2026-12-20)

### TL;DR
- **Electricity Bill This Bill** is `sensor.uba_electricity_bill` (was `sensor.uba_electricity_bill_bill`), moved with
  its history
- **Water's fixed charges add up day by day**, however your council bills them: the "billed quarterly, in advance"
  setting is gone

### Changed
- This Bill's Bill has the entity ID `sensor.uba_electricity_bill`. Existing entities are moved from either earlier ID
  (`…_bill_actual_bill`, `…_bill_bill`), so history and statistics follow; one you've renamed yourself is left alone.
  The other periods keep `sensor.uba_electricity_bill_today` / `_last_bill` / `_month` / `_year` / `_lifetime`.
- Water's fixed charges (access, sewerage…) add up a day at a time, whatever the council's billing: the setting
  **Fixed charges are billed** (by the day / quarterly, in advance) is removed, and an install set to quarterly counts
  by the day from this version. Before, quarterly put a quarter's charge on each quarter's first day, so the Fixed
  Charges sensors showed $0.00 until then. Their totals catch up once, at the first start, for the days counted so far.

## v0.1.0b13 (2026-12-20)

### TL;DR
- Tidier names on the grouped devices: **Electricity Bill Today** (no dash), **Electricity Bill Without Battery -
  Today**, **Electricity Savings Payback Solar**, **Payback** *investment*. Entity IDs don't change

### Changed
- The Bill's own sensors read just their period on the Electricity Bill device: **Electricity Bill Today**, **This
  Bill**, **Last Bill**, **This Month**, **This Year**, **Lifetime** (were "Electricity Bill - Today"…).
- "Without" is capitalised where it starts a sensor's own name ("Without Battery - Today" on the Electricity Bill
  device): **Electricity Bill Without Battery - Today**, **Electricity Bill Without Solar or Battery
  - Today**.
- The paybacks read **Electricity Savings Payback Solar**, **Payback Battery** and **Payback Solar and Battery** (were
  Solar Payback…), and each investment's **Electricity Savings Payback** *name* (was *name* Payback).

## v0.1.0b12 (2026-12-20)

### TL;DR
- **Sensors grouped onto devices**: **Electricity** keeps the everyday ones; **Electricity Bill**, **Electricity
  Savings** and **Electricity Plans** sit under it, and gas has **Gas Plans**
- **Shorter names**: the devices are now **Electricity**, **Gas** and **Water** (no "Utility Bill Assistant -" in
  front), so sensors read "Electricity Bill - Today", "Gas Bill - This Bill"
- **Electricity Bill's entity IDs are shorter**: `sensor.uba_electricity_bill_today` (was `…_bill_actual_today`),
  moved with their history
- **Renaming a sensor no longer loses it** when Utility Tariff Assistant is installed

### Changed
- A utility's sensors are grouped on child devices of its device (Home Assistant 2026.9+): **Electricity Bill** (Bill,
  Bill without Battery, Bill without Solar or Battery), **Electricity Savings** (Solar, Battery and Total, the
  paybacks, investments) and **Electricity Plans** (Cheapest Plan and each plan's bill estimates); **Gas Plans** the same
  for gas. The rest, Feed-in Earned included, stay on **Electricity** (or **Gas** / **Water**). A group with nothing on
  it is removed.
- Devices are named **Electricity**, **Gas** and **Water**, and the sensors use Home Assistant's standard naming: the
  full name is the device's name followed by the sensor's own ("Electricity Bill" + "- Today"). The names stay as they
  were, except the savings: **Electricity Savings Solar - Today** (was Electricity Solar Saving - Today), **Electricity
  Savings Solar Payback**, and the plans: **Electricity Plans Cheapest Plan**, **Electricity Plans** *plan* **- This
  Bill**. A name you've set yourself on a device or sensor still wins.
- `sensor.uba_electricity_bill_actual_*` became `sensor.uba_electricity_bill_*` (today, bill, last_bill, month, year,
  lifetime). Existing entities are moved, so history and statistics follow; one you've renamed yourself is left alone.
  This integration's dashboard finds its sensors by unique ID, so it needs nothing; **your own cards naming the old IDs
  need the new ones**.

### Fixed
- With Utility Tariff Assistant installed, renaming one of this integration's entities left it unavailable: Home
  Assistant refuses the deprecated way the device was linked to Utility Tariff Assistant's (`via_device`) when an entity
  is added again. The link is now by device id (`via_device_id`).

### Rolling back
- Installing v0.1.0b11 again in HACS brings the old names and one device per utility back. The shortened entity IDs stay
  (Home Assistant keeps an entity's ID); the empty Bill, Savings and Plans devices are left behind until v0.1.0b12 or
  later removes them.

## v0.1.0b11 (2026-12-20)

### TL;DR
- **Plan comparison is here**: every plan you've added in Utility Tariff Assistant priced on your own usage, as
  metered, without the battery and without solar or battery; **Cheapest Plan**, a bill estimate per plan (this bill
  and the last, to graph), and the **plan comparison card** on the Plan page. Gas plans too
- **Gas or water can be removed** without removing the integration: **Configure** > **Remove gas or water** (keep or
  delete its bills and payments), or **Delete** on its device's page (keeps them)
- **Add a bill** asks which utility first, then shows only that utility's fields: kWh for electricity, the meter's m³
  reads with the heating value and correction factor for gas, kL or reads for water; the amount shows as $
- A gas bill can give the **MJ it prints** instead of meter reads
- Needs Utility Tariff Engine 0.4.1 (Utility Tariff Assistant v2.0.0b10 pins the same)

### Added (plan comparison, Option 1 stage 4)
- Every Utility Tariff Assistant electricity plan priced here on the same intervals as your bills (the Utility Tariff
  Engine's `compare.PlanMeter`): supply, usage, demand, less feed-in, three ways: as metered, without the battery (the
  same solar, the export limit applied) and without solar or battery. **Electricity Cheapest Plan** (state: what
  switching would have saved this bill against the plan in use; the plans ranked in its attributes) and, per plan,
  **This Bill** and **Last Bill** estimates (`sensor.uba_electricity_<plan>_bill_estimate_total`, a total you can graph),
  with the scenarios as attributes. A plan added, replaced or removed in Utility Tariff Assistant is priced from the
  last bill's start, its sensors added or removed.
- Gas: each gas plan priced over the gas counted here: **Gas Cheapest Plan** and a bill estimate per gas plan.
- The **plan comparison card** (`custom:uba-plan-comparison-card`, from Utility Tariff Assistant's, relicensed MIT),
  on the Plan page with the scenario columns.
- Add a bill: a gas bill's **Gas used (MJ)**, for bills without meter reads (also the action's `usage_mj`).

### Changed
- Ways to Save's cheaper-plan tip, the Plan page and the bill page's "Switch to the cheapest plan" read UBA's own
  comparison, no longer Utility Tariff Assistant's Cheapest Plan.
- Add a bill: the utility first (asked only when gas or water is set up), then its own form with the dates, amount ($)
  and note: electricity's kWh bought and exported, gas's start and end reads (m³), heating value, correction factor and
  next read, water's kL or start and end reads (kL) and next read. Before, every form showed electricity's kWh and gas
  and water asked for their figures on a second page.
- Device lookups by identifier and entry (Home Assistant 2026.10 refuses `async_get_device`).

### Added
- Remove gas or water: its settings, counting, store, device and sensors go, electricity untouched. Kept bills and
  payments stay hidden until its plan is chosen again, which starts its counting afresh (what Utility Tariff
  Assistant had counted isn't carried over a second time). Recorded history stays in Home Assistant's statistics.

## v0.1.0b10 (2026-12-20)

### TL;DR
- **Best Time is gone**: scheduling a load is better done by EMHASS, HAEO or Energy Manager, which know each load.
  The dashboard's Best time page is now **Prices** (today's prices, what a load costs now and at the cheapest)
- "Without" is lower case in names: **Bill without Battery**, **Bill without Solar or Battery**
- Ways to Save shows amounts as **$12.40**, not "12.40 AUD", and **always-on use is valued at the import or export
  price, whichever is higher** (it was a few cents a month on solar and a battery)

### Fixed
- Ways to Save's always-on tip valued each kWh at this bill divided by everything the home used: with solar and a
  battery that's a fraction of a cent (100 W was "worth $0.18 a month"), and a bill in credit made it negative. It now
  uses the last 30 days' import cost per kWh bought or export earned per kWh sold, whichever is higher: a kWh not used
  is one less bought, or one more exported.

### Removed
- The Electricity Best Time sensor (removed from the entity registry at start), its two settings (how long a load
  runs, the energy it uses: dropped from saved settings when the prices step is next saved), the dashboard's
  Cheapest hours card and the "run a load at … rather than now" tip in Ways to Save.

### Changed
- Names: Electricity Bill Without Battery / Without Solar or Battery are **Bill without Battery** / **Bill without
  Solar or Battery** (entity IDs and unique IDs unchanged; a name you set yourself stays).
- The dashboard's Best time page is **Prices** (path `prices`).
- The paybacks (%) show two decimals by default (they showed one); a precision you set yourself stays.
- Ways to Save's tips write amounts in dollars ("$12.40 less this bill so far"); the sensors' unit is still the
  currency code, as Home Assistant needs.

## v0.1.0b9 (2026-12-19)

### TL;DR
- Gas and water meter sensors are **filled in from Home Assistant's recorder** the first time: this bill period and the
  last, so the bill so far shows from day one, not from setup
- The **heating value zone** is a list of Victoria's towns by name (None by default, for everywhere else)
- Changing what the **Water Bill includes** rewrites its recorded history to match
- Gas and water usage sensors say when counting began (**counter_start_date**), beside the Meter Reading (the meter's
  whole total)
- A gas bill's **heating value (30-45 MJ/m³) and correction factor (0.8-1.2)** are checked, so a typo (386.6 for
  38.66) is refused rather than counted
- Needs Utility Tariff Engine 0.3.0b1 (Utility Tariff Assistant v2.0.0b9 pins the same)

### Added
- A gas or water meter sensor's days from its recorded statistics (hourly, then 5-minute rows past the last hour), once
  per meter, for this bill period and the last: days an entered bill covers keep the bill's figures, finished bill
  periods are priced again, and the lifetime usage still counts live (no weeks of use in one hour on the Energy
  dashboard). A sensor with no statistics yet keeps what was counted live.
- *Water bill includes* changed: the Water Bill's hourly statistics (today, this bill, lifetime) are rewritten with the
  fixed charges now included (five-minute statistics can't be: they age out in about 10 days).
- `counter_start_date` on Gas Usage (MJ, m³) and Water Usage: the day Utility Bill Assistant began counting (the first
  day carried over from Utility Tariff Assistant, else the day it was set up). Kept while the meter stays the same; a
  new meter sensor starts it again.

### Changed
- The heating value zone is a drop-down of Victoria's household zones by name (AEMO's plant zones left out), None by
  default; the zone's number, typed, only when the plan library's table can't be read.
- Utility Tariff Engine 0.3.0b1: the gas bill figure limits and the backfill rule come from it.

### Fixed
- A gas bill's heating value and correction factor weren't checked beyond being above 0: Add a bill, the gas bill form,
  the Gas settings, CSV imports and bills read by AI now take 30-45 MJ/m³ and 0.8-1.2 (Utility Tariff Assistant's
  limits; real bills read about 37-42 and 0.9-1.05).

## v0.1.0b8 (2026-12-19)

### TL;DR
- **Gas and water are counted here**: choose your plan (one of your Utility Tariff Assistant gas or water plans) in the
  new Gas and Water steps, and Utility Bill Assistant counts the meter, readings and bills itself, with the bill so far
  (today, this bill, lifetime), prices and usage
- **What Utility Tariff Assistant had counted carries over** the first time, so nothing entered there is lost
- **Record a meter reading** (and a Meter Reading for gas and water) for meters without a sensor
- Needs **Utility Tariff Engine** 0.2.0b1, which Home Assistant installs with this release

### Added
- **Gas and Water steps** in setup and Settings (shown when Utility Tariff Assistant has a gas or water plan): the plan
  you're on, a meter sensor (optional), the heating value and correction factor until a bill's (gas), a Victorian
  heating value zone (gas), bill periods (meter reads by default), what the Water bill includes and how fixed charges
  are billed (water), then the water plan's own settings (meter size, sewer, optional charges, property-value figures).
  Filled from Utility Tariff Assistant's gas and water settings the first time.
- **Gas sensors**: Gas Price (MJ, m³), Supply Charge Rate, Gas Usage (MJ for the Energy dashboard, m³), Usage Cost /
  Supply Charge / Bill for today, this bill and lifetime (`sensor.uba_gas_*`). **Water sensors**: Water Price (kL),
  Fixed Charges Rate, Water Usage, Usage Cost / Fixed Charges / Bill for today, this bill and lifetime
  (`sensor.uba_water_*`, the fixed charges listed on This Bill's). **Meter Reading** for each (`number.uba_gas_meter_reading`,
  `number.uba_water_meter_reading`): what the meter should read; type the dial's figure in to record a reading, or (with
  a meter sensor) to line the reading up.
- **Record a meter reading** (`record_meter_reading`: utility, reading, date, correct only): the usage since the last
  reading spread over its days.
- **Carried over from Utility Tariff Assistant**, once: the days it counted (same meter), bills and readings entered
  there, its bill periods.

### Changed
- **Gas and water bills are counted here**, not passed to Utility Tariff Assistant: a bill with its figures reprices its
  days and starts the next bill period, and is checked against what its days come to on your plan. `send_to_uta` is gone
  from Add a bill. Utility Tariff Assistant's own gas and water figures follow only its meter until it hands them over.
- The **Gas and Water pages** show Utility Bill Assistant's own figures.
- Gas and water devices show when they're set up here (or something was entered for them).

## v0.1.0b7 (2026-12-19)

### TL;DR
- **Payments** (were instalments): a bill's due date, an instalment, a regular payment or a direct debit, for any
  utility, with a reminder before each
- **Gas and Water devices**, each with its last bill entered and next payment, linked to Utility Tariff Assistant's
- **Gas and water bills go to Utility Tariff Assistant**: enter one once, with its figures, and it's checked against what
  Utility Tariff Assistant prices those days at (Utility Tariff Assistant v2.0.0b6 for gas)
- **Read a bill with AI** reads gas and water bills too

### Added
- **Payments**: `add_payment` (due, amount, kind: bill, instalment, regular, direct_debit; utility; note),
  `payment_made`, `remove_payment`, and **Add a payment** in the options. The reminder 3 days before says which utility
  and kind.
- **Gas and Water devices** ("Utility Bill Assistant - Gas" / "- Water") when Utility Tariff Assistant has a Gas or
  Water Tariff: **Last Bill Entered** (`sensor.uba_gas_last_invoice`, `sensor.uba_water_last_invoice`) and **Next
  Payment** (`sensor.uba_gas_next_payment`, `sensor.uba_water_next_payment`), also as tiles on the Gas and Water pages.
  Each Utility Bill Assistant device (Electricity too) shows as connected via Utility Tariff Assistant's matching device.
- **A Utility** on bills and payments: the actions, the options forms, the CSV import (`utility` column) and Read a
  bill with AI.
- **Gas and water bills passed on**: a gas bill with its heating value and correction factor (reads and the next read
  date if you like), or a water bill with its kL or reads, goes to Utility Tariff Assistant's Enter a gas / water bill,
  which counts the bill's days again from them and starts the next bill period. The bill is then checked against what
  Utility Tariff Assistant prices those days at, with a notification when it's 10 % or more off. The options form asks
  for those figures after you pick gas or water; **Pass on to Utility Tariff Assistant** off keeps the bill only. A
  bill Utility Tariff Assistant refuses isn't kept.
- **Read a bill with AI** for gas (heating value, correction factor, reads) and water (kL, reads), so they can be
  passed on too.

### Changed
- **Next Instalment is now Next Payment** (`sensor.uba_electricity_next_payment`): the entity is moved, keeping its
  history, and saved instalments carry over as payments. The actions `add_instalment`, `instalment_paid` and
  `remove_instalment` are now `add_payment`, `payment_made` and `remove_payment`; update any automations that use them.
- The CSV import's row type `instalment` is now `payment` (with a `kind` column).

## v0.1.0b6 (2026-12-19)

### TL;DR
- A **Gas** page, from Utility Tariff Assistant's Gas Tariff: the gas bill so far, today, plans, prices and history
- **Meter Reading** tiles on the Gas and Water pages (Utility Tariff Assistant v2.0.0b5 or newer)
- Setup's first step says which utilities it found

### Added
- **Gas page**, after the electricity pages (and before Water) when Utility Tariff Assistant has its Gas Tariff: the
  gas bill so far (gas used + supply charge, from the bill's start) and today, the plan in use and the cheapest plan,
  prices a MJ, a m³ and the supply charge a day, and gas used and the gas bill each day and month. Utility Tariff
  Assistant prices gas (blocks, heating values), so the page shows its figures.
- **Meter Reading** tiles on the Gas and Water pages: Utility Tariff Assistant's `number.uta_gas_meter_reading` and
  `number.uta_water_meter_reading` (read by unique ID), so you can see and type in the meter's figure from the
  dashboard. Left out with an older Utility Tariff Assistant.
- Setup's and Settings' first step opens with a **Utilities** line: electricity set up here, gas and water from Utility
  Tariff Assistant's Gas and Water Tariffs (or not set up there).

## v0.1.0b5 (2026-12-16)

### TL;DR
- Energy Tariff Assistant is now **Utility Tariff Assistant** (v2.0.0b1): Utility Bill Assistant reads it under its
  new name, so install that one (and remove Energy Tariff Assistant) for prices, plans, bill periods and the Water page

### Changed
- Prices, plans, supply charges, bill periods and the Water page come from Utility Tariff Assistant (domain
  `utility_tariff_assistant`, v2.0.0b1 or newer). Energy Tariff Assistant (`energy_tariff_assistant`) isn't read any
  more: with only that installed, setup suggests nothing from it and its cards show "No data yet". Price sensors you
  picked yourself keep working.
- Its name and links everywhere (README, setup text, dashboard).

## v0.1.0b4 (2026-12-15)

### TL;DR
- A new dashboard to try: a copy of Utility Tariffs' bill dashboard, card for card, on Utility Bill Assistant's and
  Energy Tariff Assistant's figures
- Cards for figures that aren't published yet say so; they're the next step

### Changed
- **The dashboard:** the electricity pages are now a copy of Utility Tariffs' bill dashboard (MIT, credited):
  **Electricity** (this bill, the day of the bill period and where it's heading, the price now with today's prices
  and the next change), **Save money**, **Savings**, **Best time**, **Tariff history**, **Efficiency**, **This bill**
  and **Plan**, with its pictures and colours as they are. They read Utility Bill Assistant's sensors and Energy
  Tariff Assistant's price, forecast and plan comparison. Figures nobody publishes yet (the bill line by line and day
  by day, bill by bill, the share saved, hour-by-hour use, price history) show "No data yet" or the card's own note.
  The old Savings, Bills and payback pages are gone from this beta; the Water page stays.

## v0.1.0b3 (2026-12-15)

### TL;DR
- A Water page on the dashboard when Energy Tariff Assistant (v1.5.0+) has your water: the water bill so far and
  what's in it, prices, and water used each day

### Added
- **Water page:** with Energy Tariff Assistant's Water Tariff set up, the dashboard gets a **Water** page: the water
  bill so far, today and the plan in use; what's in the bill from its start (water used and each fixed charge, as
  ETA's *Water bill includes* names them; charges on a council rates notice aren't in it); the price a kL and fixed
  charges a day; water used each day and the water bill each day and month. Energy Tariff Assistant prices water, so
  these are its figures; there's no page without it (#9).

## v0.1.0b2 (2026-12-12)

### TL;DR
- Bill periods roll on Energy Tariff Assistant's next scheduled meter read, as ETA's do
- Setup suggests every Energy Tariff Assistant supply charge, each field on its own
- Energy Tariff Assistant's gas and water plans no longer show among the electricity plans

### Fixed
- **Bill periods around a meter read:** Energy Tariff Assistant (v1.4.0+) starts the next bill period the day after
  the **next scheduled meter read** you give it; Utility Bill Assistant didn't read that date, so its bill, last bill
  and estimate split on a different day. It now takes the same start.
- **Gas and water plans in the plan choices:** Energy Tariff Assistant's gas (v1.4.0) and water (v1.5.0) plan entries
  share its electricity plans' sensor IDs but price per MJ or kL; they're now left out of the "without solar or
  battery" plan choices and the Plan view (#4).
- **Supply charge suggestions:** setup and Settings suggest Energy Tariff Assistant's supply charges with control
  loads first, then the house's, then the daily rate; each field is filled on its own, and Settings fills only empty
  ones (#2).
- The days between bills, when Energy Tariff Assistant's "every N days" has no length saved, default to 28 as there.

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
