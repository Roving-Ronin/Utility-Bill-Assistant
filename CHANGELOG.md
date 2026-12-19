# Changelog

Every release opens with a **TL;DR**: a handful of short bullets, rewritten as a whole
whenever an entry is added. Entries are direct: symptom, cause, fix, with the issue link and
credit where there is one.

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
