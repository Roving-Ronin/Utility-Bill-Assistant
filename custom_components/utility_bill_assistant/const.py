"""Constants for Utility Bill Assistant."""

from datetime import timedelta

from utility_tariff_engine import gas as _gas

DOMAIN = "utility_bill_assistant"
NAME = "Utility Bill Assistant"

#: Bills are kept per utility; electricity is the first (gas and water follow Utility Tariff Assistant).
UTILITY_ELECTRICITY = "electricity"
UTILITY_GAS = "gas"
UTILITY_WATER = "water"
UTILITIES = (UTILITY_ELECTRICITY, UTILITY_GAS, UTILITY_WATER)
#: Bill payments: a bill's due date, a part of a bill, a regular payment ahead of the bill, a direct debit
PAYMENT_KINDS = ("bill", "instalment", "regular", "direct_debit")

UTA_DOMAIN = "utility_tariff_assistant"

# Prices (plan in use)
CONF_IMPORT_PRICE = "import_price"
CONF_EXPORT_PRICE = "export_price"
CONF_SUPPLY = "supply"  # a running total ($) or a daily rate ($/day) sensor
CONF_SUPPLY_FIXED = "supply_fixed"  # $/day when there's no sensor

# Energy (lists: a meter with several registers, several arrays or batteries)
CONF_GRID_IN = "grid_in"
CONF_GRID_OUT = "grid_out"
CONF_SOLAR = "solar"
CONF_CHARGE = "battery_charge"
CONF_DISCHARGE = "battery_discharge"
#: The solar sensor is the inverter's AC output (battery discharge in, charge out): solar = it + charge - discharge
CONF_SOLAR_INCLUDES_BATTERY = "solar_includes_battery"
ENERGY_KEYS = (CONF_GRID_IN, CONF_GRID_OUT, CONF_SOLAR, CONF_CHARGE, CONF_DISCHARGE)

# Grid export limit (a fixed or dynamic connection's cap, e.g. CSIP-AUS): applies to "without battery"
CONF_EXPORT_LIMIT = "export_limit"  # a power sensor or number (W or kW)
CONF_EXPORT_LIMIT_FIXED = "export_limit_fixed"  # kW, when there's no entity

# The plan without solar or battery
CONF_ALT_PLAN = "alt_plan"  # ALT_SAME, ALT_SENSORS, or an Utility Tariff Assistant plan entry's id
ALT_SAME = "same"
ALT_SENSORS = "sensors"
CONF_ALT_IMPORT_PRICE = "alt_import_price"
CONF_ALT_SUPPLY = "alt_supply"
CONF_ALT_SUPPLY_FIXED = "alt_supply_fixed"

# Installations
CONF_SOLAR_COST = "solar_cost"
CONF_SOLAR_INSTALLED = "solar_installed"
CONF_SOLAR_SAVED_BEFORE = "solar_saved_before"
CONF_BATTERY_COST = "battery_cost"
CONF_BATTERY_INSTALLED = "battery_installed"
CONF_BATTERY_SAVED_BEFORE = "battery_saved_before"
CONF_COUNT_FROM = "count_from"
#: Options no longer used, dropped when the prices step is saved (Best Time's appliance, removed after v0.1.0b9)
#: Settings no longer used (dropped when the options are saved): Best Time's (after v0.1.0b9), and water's fixed charges
#: billing (after v0.1.0b13: they add up day by day here, however the council bills them; maintainer 2026-12-20)
RETIRED_OPTIONS = ("window_hours", "load_kwh", "water_fixed_billing")

#: Investments that replace something: [{id, name, cost, installed, sensor, replaced_per_kwh}]
CONF_INVESTMENTS = "investments"

#: Bill periods: Utility Tariff Assistant's when it's installed, else monthly on this day
CONF_BILL_DAY = "bill_day"

#: How often the live count runs, and how far behind now it stays (statistics are compiled just after each 5 minutes)
UPDATE_INTERVAL = timedelta(minutes=5)
SETTLE = timedelta(minutes=10)
#: Older than this, hourly statistics are read (Home Assistant keeps 5-minute ones for about 10 days)
SHORT_TERM_DAYS = 7
#: A backfill reads this much at a time
BACKFILL_CHUNK = timedelta(days=14)
#: With no install date, the first count goes back this far
DEFAULT_HISTORY_DAYS = 365

STORAGE_VERSION = 1
SAVE_DELAY = 30

SERVICE_RECALCULATE = "recalculate"

# Gas and water, counted here (Option 1 stage 3): the plan in use is one of Utility Tariff Assistant's plan entries
# (its pinned plan read from the entry); the meter, the bill's figures and bill periods are this entry's own options.
CONF_GAS_PLAN = "gas_plan"  # a UTA gas plan entry's id
CONF_GAS_SENSOR = "gas_sensor"  # m³ (or MJ / kWh); none: readings by hand and bills
CONF_GAS_HEATING_VALUE = "gas_heating_value"  # MJ/m³ until a bill's are entered
CONF_GAS_CORRECTION = "gas_correction"
CONF_GAS_HEATING_ZONE = "gas_heating_zone"  # an AEMO heating value zone (Victoria)
CONF_WATER_PLAN = "water_plan"  # a UTA water plan entry's id
CONF_WATER_SENSOR = "water_sensor"  # any volume unit; none: readings by hand and bills
CONF_WATER_METER_MM = "water_meter_mm"
CONF_WATER_SEWERED = "water_sewered"
CONF_WATER_SKIP = "water_skip"  # optional charges that don't apply
CONF_WATER_FIGURES = "water_figures"  # property-value charges: the home's own figure, by charge id
CONF_WATER_BILL_INCLUDES = "water_bill_includes"  # usage, access, sewerage (default), all
#: Each utility's bill period schedule (`<utility>_billing_mode` / `_day` / `_every` / `_anchor`); starts entered
#: (a bill's end, `start_bill_period`) and the next scheduled read are kept in its store
BILLING_FIELDS = ("billing_mode", "billing_day", "billing_every", "billing_anchor")
#: The plan library's heating values (AEMO's, CC BY with attribution), read for a Victorian heating value zone
HEATING_VALUES_URL = (
    "https://raw.githubusercontent.com/Roving-Ronin/Utility-Tariff-Assistant/main/plans/AU/Gas/heating_values.json"
)
SERVICE_RECORD_METER_READING = "record_meter_reading"
#: A gas bill's figures: the Utility Tariff Engine's limits, as Utility Tariff Assistant takes them (maintainer
#: 2026-12-19: catches typos, allows leeway; real bills read about 37-42 MJ/m³ and 0.9-1.05)
GAS_HEATING_VALUE_RANGE = _gas.HEATING_VALUE_RANGE  # MJ/m³
GAS_CORRECTION_RANGE = _gas.CORRECTION_RANGE
