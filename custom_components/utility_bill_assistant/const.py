"""Constants for Utility Bill Assistant."""

from datetime import timedelta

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
#: Best time: the length of a load and its energy (a dishwasher, a wash, an hour or two of car charging)
CONF_WINDOW_HOURS = "window_hours"
CONF_LOAD_KWH = "load_kwh"
DEFAULT_WINDOW_HOURS = 2.0
DEFAULT_LOAD_KWH = 2.0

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
