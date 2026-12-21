"""Setup and options: prices, energy sensors, the plan without solar or battery, and the installations.

Suggestions come from Utility Tariff Assistant (its Active Tariff prices and supply charge) and the Energy dashboard
(grid, solar and battery sensors). The options flow walks the same steps with the current settings filled in.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import selector

from .const import (
    ALT_SAME,
    ALT_SENSORS,
    CONF_ALT_IMPORT_PRICE,
    CONF_ALT_PLAN,
    CONF_ALT_SUPPLY,
    CONF_ALT_SUPPLY_FIXED,
    CONF_BATTERY_COST,
    CONF_BATTERY_INSTALLED,
    CONF_BATTERY_SAVED_BEFORE,
    CONF_BILL_DAY,
    CONF_COUNT_FROM,
    CONF_EXPORT_LIMIT,
    CONF_EXPORT_LIMIT_FIXED,
    CONF_EXPORT_PRICE,
    CONF_GAS_CORRECTION,
    CONF_GAS_HEATING_VALUE,
    CONF_GAS_HEATING_ZONE,
    CONF_GAS_PLAN,
    CONF_GAS_SENSOR,
    CONF_GRID_IN,
    GAS_CORRECTION_RANGE,
    GAS_HEATING_VALUE_RANGE,
    CONF_INVESTMENTS,
    CONF_IMPORT_PRICE,
    CONF_SOLAR,
    CONF_SOLAR_COST,
    CONF_SOLAR_INCLUDES_BATTERY,
    CONF_SOLAR_INSTALLED,
    CONF_SOLAR_SAVED_BEFORE,
    CONF_SUPPLY,
    CONF_SUPPLY_FIXED,
    RETIRED_OPTIONS,
    DOMAIN,
    ENERGY_KEYS,
    NAME,
    PAYMENT_KINDS,
    CONF_WATER_BILL_INCLUDES,
    CONF_WATER_FIGURES,
    CONF_WATER_METER_MM,
    CONF_WATER_PLAN,
    CONF_WATER_SENSOR,
    CONF_WATER_SEWERED,
    CONF_WATER_SKIP,
    UTILITY_ELECTRICITY,
    UTILITY_GAS,
    UTILITY_WATER,
)
from .sources import (
    async_energy_suggestions,
    async_known_suggestions,
    uta_active_options,
    uta_active_prices,
    uta_fuel_plans,
    uta_pinned_plan,
    uta_plans,
    utilities_found,
)
from .utilities import async_heating_zones

SENSOR = selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor"))
SENSORS = selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", multiple=True))
ENERGY_SENSORS = selector.EntitySelector(
    selector.EntitySelectorConfig(domain="sensor", device_class="energy", multiple=True)
)
MONEY = selector.NumberSelector(selector.NumberSelectorConfig(min=0, step=0.01, mode=selector.NumberSelectorMode.BOX))
RATE = selector.NumberSelector(selector.NumberSelectorConfig(min=0, step="any", mode=selector.NumberSelectorMode.BOX))
DATE = selector.DateSelector()
LIMIT = selector.EntitySelector(selector.EntitySelectorConfig(domain=["sensor", "number", "input_number"]))
KW = selector.NumberSelector(
    selector.NumberSelectorConfig(min=0, step=0.1, unit_of_measurement="kW", mode=selector.NumberSelectorMode.BOX)
)


def _opt(key: str, values: dict[str, Any]) -> vol.Optional:
    """An optional field showing `values[key]` (suggested, so clearing it really clears it)."""
    value = values.get(key)
    return vol.Optional(key, description={"suggested_value": value} if value not in (None, "", []) else None)


def _clean(user_input: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in user_input.items() if v not in (None, "", [])}


def prices_schema(values: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_IMPORT_PRICE, description={"suggested_value": values.get(CONF_IMPORT_PRICE)}): SENSOR,
            _opt(CONF_EXPORT_PRICE, values): SENSOR,
            _opt(CONF_SUPPLY, values): SENSOR,
            _opt(CONF_SUPPLY_FIXED, values): RATE,
        }
    )


def energy_schema(values: dict[str, Any]) -> vol.Schema:
    fields: dict[Any, Any] = {
        vol.Required(CONF_GRID_IN, description={"suggested_value": values.get(CONF_GRID_IN)}): ENERGY_SENSORS
    }
    for key in ENERGY_KEYS[1:]:
        fields[_opt(key, values)] = ENERGY_SENSORS
    fields[vol.Optional(CONF_SOLAR_INCLUDES_BATTERY, default=bool(values.get(CONF_SOLAR_INCLUDES_BATTERY)))] = (
        selector.BooleanSelector()
    )
    return vol.Schema(fields)


def limit_schema(values: dict[str, Any]) -> vol.Schema:
    return vol.Schema({_opt(CONF_EXPORT_LIMIT, values): LIMIT, _opt(CONF_EXPORT_LIMIT_FIXED, values): KW})


def alt_schema(hass: HomeAssistant, values: dict[str, Any]) -> vol.Schema:
    options = [selector.SelectOptionDict(value=ALT_SAME, label="The plan I'm on now")]
    options += [
        selector.SelectOptionDict(value=entry_id, label=f"Utility Tariff Assistant: {title}")
        for entry_id, title in uta_plans(hass).items()
    ]
    options.append(selector.SelectOptionDict(value=ALT_SENSORS, label="Other price sensors"))
    return vol.Schema(
        {
            vol.Required(CONF_ALT_PLAN, default=values.get(CONF_ALT_PLAN, ALT_SAME)): selector.SelectSelector(
                selector.SelectSelectorConfig(options=options, mode=selector.SelectSelectorMode.DROPDOWN)
            )
        }
    )


def alt_sensors_schema(values: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(
                CONF_ALT_IMPORT_PRICE, description={"suggested_value": values.get(CONF_ALT_IMPORT_PRICE)}
            ): SENSOR,
            _opt(CONF_ALT_SUPPLY, values): SENSOR,
            _opt(CONF_ALT_SUPPLY_FIXED, values): RATE,
        }
    )


def installs_schema(values: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            _opt(CONF_SOLAR_COST, values): MONEY,
            _opt(CONF_SOLAR_INSTALLED, values): DATE,
            _opt(CONF_SOLAR_SAVED_BEFORE, values): MONEY,
            _opt(CONF_BATTERY_COST, values): MONEY,
            _opt(CONF_BATTERY_INSTALLED, values): DATE,
            _opt(CONF_BATTERY_SAVED_BEFORE, values): MONEY,
            _opt(CONF_COUNT_FROM, values): DATE,
            _opt(CONF_BILL_DAY, values): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=31, step=1, mode=selector.NumberSelectorMode.BOX)
            ),
        }
    )


NONE = "none"
BILLING_MODES = ["reads", "monthly", "days"]
DAY = selector.NumberSelector(selector.NumberSelectorConfig(min=1, max=28, step=1, mode=selector.NumberSelectorMode.BOX))
EVERY = selector.NumberSelector(selector.NumberSelectorConfig(min=7, max=100, step=1, mode=selector.NumberSelectorMode.BOX))
FIGURE_FIELDS = ("water_figure_1", "water_figure_2", "water_figure_3")
#: Utility Tariff Assistant's Active Tariff options that pre-fill ours (theirs -> ours)
UTA_GAS_OPTIONS = {"gas_active_entry": CONF_GAS_PLAN, "gas_sensor": CONF_GAS_SENSOR,
                   "gas_heating_value": CONF_GAS_HEATING_VALUE, "gas_correction": CONF_GAS_CORRECTION,
                   "gas_heating_zone": CONF_GAS_HEATING_ZONE, "gas_billing_mode": "gas_billing_mode",
                   "gas_billing_day": "gas_billing_day", "gas_billing_every": "gas_billing_every",
                   "gas_billing_anchor": "gas_billing_anchor"}
UTA_WATER_OPTIONS = {"water_active_entry": CONF_WATER_PLAN, "water_sensor": CONF_WATER_SENSOR,
                     "water_meter_mm": CONF_WATER_METER_MM, "water_sewered": CONF_WATER_SEWERED,
                     "water_skip": CONF_WATER_SKIP, "water_figures": CONF_WATER_FIGURES,
                     "water_bill_includes": CONF_WATER_BILL_INCLUDES,
                     "water_billing_mode": "water_billing_mode", "water_billing_day": "water_billing_day",
                     "water_billing_every": "water_billing_every", "water_billing_anchor": "water_billing_anchor"}


def _plan_choice(hass: HomeAssistant, fuel: str, key: str, values: dict[str, Any]) -> dict[Any, Any]:
    plans = uta_fuel_plans(hass, fuel)
    options = [selector.SelectOptionDict(value=NONE, label="Not counted here")]
    options += [selector.SelectOptionDict(value=k, label=v) for k, v in plans.items()]
    current = values.get(key) if values.get(key) in plans else NONE
    return {vol.Required(key, default=current): selector.SelectSelector(
        selector.SelectSelectorConfig(options=options, mode=selector.SelectSelectorMode.DROPDOWN))}


def _billing(utility: str, values: dict[str, Any]) -> dict[Any, Any]:
    return {
        vol.Required(f"{utility}_billing_mode", default=values.get(f"{utility}_billing_mode") or "reads"):
            selector.SelectSelector(selector.SelectSelectorConfig(options=BILLING_MODES,
                                                                  translation_key="billing_mode")),
        _opt(f"{utility}_billing_day", values): DAY,
        _opt(f"{utility}_billing_every", values): EVERY,
        _opt(f"{utility}_billing_anchor", values): DATE,
    }


def heating_zone_options(zones: dict[str, dict[str, Any]], current: Any = None) -> list[selector.SelectOptionDict]:  # noqa: ANN401
    """None (outside Victoria, the default), then Victoria's household heating value zones by name (AEMO's plant
    zones left out); a zone set before that the table no longer lists stays, by its number."""
    rows = sorted(((str(z.get("name") or k), str(k)) for k, z in zones.items() if z.get("household", True)),
                  key=lambda row: row[0].lower())
    if current not in (None, "", NONE) and str(current) not in {k for _, k in rows}:
        rows.append((f"Zone {current}", str(current)))
    return [selector.SelectOptionDict(value=NONE, label="None"),
            *(selector.SelectOptionDict(value=k, label=name) for name, k in rows)]


def gas_schema(hass: HomeAssistant, values: dict[str, Any],
               zones: dict[str, dict[str, Any]] | None = None) -> vol.Schema:
    """Gas's settings. The heating value zone is a list of Victoria's zones by name when the table could be read,
    else the zone's number, typed."""
    current = values.get(CONF_GAS_HEATING_ZONE)
    zone: dict[Any, Any] = {_opt(CONF_GAS_HEATING_ZONE, values): selector.TextSelector()}
    if zones:
        zone = {vol.Required(CONF_GAS_HEATING_ZONE, default=str(current) if current else NONE):
                selector.SelectSelector(selector.SelectSelectorConfig(
                    options=heating_zone_options(zones, current), mode=selector.SelectSelectorMode.DROPDOWN))}
    return vol.Schema({
        **_plan_choice(hass, "gas", CONF_GAS_PLAN, values),
        _opt(CONF_GAS_SENSOR, values): SENSOR,
        _opt(CONF_GAS_HEATING_VALUE, values): HEATING_VALUE,
        _opt(CONF_GAS_CORRECTION, values): CORRECTION,
        **zone,
        **_billing("gas", values),
    })


def water_schema(hass: HomeAssistant, values: dict[str, Any]) -> vol.Schema:
    return vol.Schema({
        **_plan_choice(hass, "water", CONF_WATER_PLAN, values),
        _opt(CONF_WATER_SENSOR, values): SENSOR,
        vol.Required(CONF_WATER_BILL_INCLUDES, default=values.get(CONF_WATER_BILL_INCLUDES) or "sewerage"):
            selector.SelectSelector(selector.SelectSelectorConfig(
                options=["usage", "access", "sewerage", "all"], translation_key="bill_includes")),
        **_billing("water", values),
    })


def property_charges(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """A water plan's charges set by property value (the home's own figure), at most three."""
    return [c for c in plan.get("charges") or () if c.get("property_value")][:len(FIGURE_FIELDS)]


def water_home_schema(plan: dict[str, Any], values: dict[str, Any]) -> vol.Schema | None:
    """The home's settings the water plan prices by: meter size, sewer, optional charges, property-value figures."""
    from utility_tariff_engine import water  # noqa: PLC0415

    fields: dict[Any, Any] = {}
    if sizes := water.meter_sizes(plan):
        default = values.get(CONF_WATER_METER_MM) or (plan.get("meter_sizes") or {}).get("default", sizes[0])
        fields[vol.Required(CONF_WATER_METER_MM, default=str(default))] = selector.SelectSelector(
            selector.SelectSelectorConfig(options=[str(mm) for mm in sizes], mode=selector.SelectSelectorMode.DROPDOWN))
    if any(c.get("kind") == "sewerage" for c in plan.get("charges") or ()) or plan.get("sewerage_usage") \
            or plan.get("sewered_import"):
        fields[vol.Required(CONF_WATER_SEWERED, default=values.get(CONF_WATER_SEWERED, True) is not False)] = (
            selector.BooleanSelector())
    if optional := [c for c in plan.get("charges") or () if c.get("optional")]:
        fields[vol.Optional(CONF_WATER_SKIP, default=list(values.get(CONF_WATER_SKIP) or []))] = (
            selector.SelectSelector(selector.SelectSelectorConfig(
                options=[selector.SelectOptionDict(value=c["id"], label=c["name"]) for c in optional], multiple=True)))
    figures = values.get(CONF_WATER_FIGURES) or {}
    for field, charge in zip(FIGURE_FIELDS, property_charges(plan), strict=False):
        value = figures.get(charge["id"])
        fields[vol.Optional(field, description={"suggested_value": value} if value is not None else None)] = RATE
    return vol.Schema(fields) if fields else None


HEATING_VALUE = selector.NumberSelector(selector.NumberSelectorConfig(
    min=GAS_HEATING_VALUE_RANGE[0], max=GAS_HEATING_VALUE_RANGE[1], step="any", unit_of_measurement="MJ/m³",
    mode=selector.NumberSelectorMode.BOX))
CORRECTION = selector.NumberSelector(selector.NumberSelectorConfig(
    min=GAS_CORRECTION_RANGE[0], max=GAS_CORRECTION_RANGE[1], step="any", mode=selector.NumberSelectorMode.BOX))


class _Steps:
    """The steps both flows walk, filling `self.values`."""

    hass: HomeAssistant
    values: dict[str, Any]
    found: str
    found_energy: str = ""

    def _suggest_uta(self) -> list[str]:
        """Fill each blank price field from Utility Tariff Assistant's Active Tariff, on its own (one it doesn't have
        leaves the others alone); a fixed supply charge someone entered isn't replaced by a sensor. The labels of
        what was filled."""
        labels = {CONF_IMPORT_PRICE: "import price", CONF_EXPORT_PRICE: "export price", CONF_SUPPLY: "supply charge"}
        filled = []
        for key, entity_id in uta_active_prices(self.hass).items():
            if not entity_id or self.values.get(key) or (key == CONF_SUPPLY and self.values.get(CONF_SUPPLY_FIXED)):
                continue
            self.values[key] = entity_id
            filled.append(labels[key])
        return filled

    async def _suggest(self) -> None:
        """Fill blanks from Utility Tariff Assistant and the Energy dashboard."""
        filled = self._suggest_uta()
        self.found = (
            f"Utility Tariff Assistant ({', '.join(filled)})" if filled else "nothing found: pick them below"
        )
        if self.values.get(CONF_GRID_IN):
            return
        # Energy sensors: the Energy dashboard first, then known systems for what it doesn't name
        energy_from = []
        energy = await async_energy_suggestions(self.hass)
        if any(energy.values()):
            self.values.update({k: v for k, v in energy.items() if v})
            energy_from.append("the Energy dashboard")
        known, systems = await async_known_suggestions(self.hass)
        filled = [k for k, v in known.items() if v and not self.values.get(k) and k != CONF_SOLAR_INCLUDES_BATTERY]
        for key in filled:
            self.values[key] = known[key][0] if key == CONF_EXPORT_LIMIT else known[key]
        if CONF_SOLAR in filled and known.get(CONF_SOLAR_INCLUDES_BATTERY):
            self.values[CONF_SOLAR_INCLUDES_BATTERY] = True
        if filled:
            energy_from.append(", ".join(systems))
        self.found_energy = " and ".join(energy_from) or "nothing found: pick them below"

    async def async_step_prices(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            for key in (CONF_EXPORT_PRICE, CONF_SUPPLY, CONF_SUPPLY_FIXED, *RETIRED_OPTIONS):
                self.values.pop(key, None)
            self.values.update(_clean(user_input))
            return await self.async_step_energy()
        return self.async_show_form(
            step_id="prices",
            data_schema=prices_schema(self.values),
            errors=errors,
            description_placeholders={"found": self.found, "utilities": utilities_found(self.hass)},
        )

    async def async_step_energy(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            for key in (*ENERGY_KEYS, CONF_SOLAR_INCLUDES_BATTERY):
                self.values.pop(key, None)
            self.values.update(_clean(user_input))
            if not self.values.get(CONF_SOLAR_INCLUDES_BATTERY):
                self.values.pop(CONF_SOLAR_INCLUDES_BATTERY, None)
            return await self.async_step_export_limit()
        return self.async_show_form(
            step_id="energy",
            data_schema=energy_schema(self.values),
            description_placeholders={"found": self.found_energy or "your current settings"},
        )

    async def async_step_export_limit(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            for key in (CONF_EXPORT_LIMIT, CONF_EXPORT_LIMIT_FIXED):
                self.values.pop(key, None)
            self.values.update(_clean(user_input))
            return await self.async_step_alternative()
        return self.async_show_form(step_id="export_limit", data_schema=limit_schema(self.values))

    async def async_step_alternative(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self.values[CONF_ALT_PLAN] = user_input[CONF_ALT_PLAN]
            if user_input[CONF_ALT_PLAN] == ALT_SENSORS:
                return await self.async_step_alt_sensors()
            for key in (CONF_ALT_IMPORT_PRICE, CONF_ALT_SUPPLY, CONF_ALT_SUPPLY_FIXED):
                self.values.pop(key, None)
            return await self.async_step_installations()
        return self.async_show_form(step_id="alternative", data_schema=alt_schema(self.hass, self.values))

    async def async_step_alt_sensors(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            for key in (CONF_ALT_IMPORT_PRICE, CONF_ALT_SUPPLY, CONF_ALT_SUPPLY_FIXED):
                self.values.pop(key, None)
            self.values.update(_clean(user_input))
            return await self.async_step_installations()
        return self.async_show_form(step_id="alt_sensors", data_schema=alt_sensors_schema(self.values))

    async def async_step_installations(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            for key in installs_schema({}).schema:
                self.values.pop(str(key), None)
            self.values.update(_clean(user_input))
            return await self.async_step_gas()
        return self.async_show_form(step_id="installations", data_schema=installs_schema(self.values))

    def _prefill(self, mapping: dict[str, str], plan_key: str) -> bool:
        """Blank gas or water settings from Utility Tariff Assistant's Active Tariff (its own settings for them), once:
        only while this utility isn't set up here. Whether anything was filled."""
        if self.values.get(plan_key) or getattr(self, f"_prefilled_{plan_key}", False):
            return False
        setattr(self, f"_prefilled_{plan_key}", True)
        theirs = uta_active_options(self.hass)
        filled = False
        for their_key, our_key in mapping.items():
            if theirs.get(their_key) not in (None, "", []) and self.values.get(our_key) in (None, "", []):
                self.values[our_key] = theirs[their_key]
                filled = True
        return filled

    def _take(self, user_input: dict[str, Any], keys: list[str]) -> None:
        for key in keys:
            self.values.pop(key, None)
        self.values.update(_clean(user_input))

    async def async_step_gas(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Gas, counted here: the plan in use (a Utility Tariff Assistant gas plan), the meter, the bill's figures
        until a bill's are entered, bill periods. Skipped when Utility Tariff Assistant has no gas plan."""
        keys = [str(k) for k in gas_schema(self.hass, {}).schema]
        if user_input is not None:
            self._take(user_input, keys)
            if self.values.get(CONF_GAS_HEATING_ZONE) == NONE:  # outside Victoria
                self.values.pop(CONF_GAS_HEATING_ZONE)
            if self.values.get(CONF_GAS_PLAN) == NONE:
                for key in keys:
                    self.values.pop(key, None)
            return await self.async_step_water()
        if not uta_fuel_plans(self.hass, "gas"):
            return await self.async_step_water()
        filled = self._prefill(UTA_GAS_OPTIONS, CONF_GAS_PLAN)
        zones = await async_heating_zones(self.hass)
        return self.async_show_form(
            step_id="gas", data_schema=gas_schema(self.hass, self.values, zones),
            description_placeholders={"found": "Utility Tariff Assistant's gas settings" if filled else "your settings"},
        )

    async def async_step_water(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Water, counted here: the plan in use (a Utility Tariff Assistant water plan), the meter, bill periods, what
        the Water bill includes. Skipped when Utility Tariff Assistant has no water plan."""
        keys = [str(k) for k in water_schema(self.hass, {}).schema]
        if user_input is not None:
            self._take(user_input, keys)
            if self.values.get(CONF_WATER_PLAN) == NONE:
                for key in (*keys, CONF_WATER_METER_MM, CONF_WATER_SEWERED, CONF_WATER_SKIP, CONF_WATER_FIGURES):
                    self.values.pop(key, None)
                return self._finish()
            return await self.async_step_water_home()
        if not uta_fuel_plans(self.hass, "water"):
            return self._finish()
        filled = self._prefill(UTA_WATER_OPTIONS, CONF_WATER_PLAN)
        return self.async_show_form(
            step_id="water", data_schema=water_schema(self.hass, self.values),
            description_placeholders={"found": "Utility Tariff Assistant's water settings" if filled else "your settings"},
        )

    async def async_step_water_home(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The home's settings the chosen water plan prices by."""
        plan = uta_pinned_plan(self.hass, self.values.get(CONF_WATER_PLAN)) or {}
        schema = water_home_schema(plan, self.values)
        if schema is None:
            return self._finish()
        if user_input is not None:
            for key in (CONF_WATER_METER_MM, CONF_WATER_SEWERED, CONF_WATER_SKIP, CONF_WATER_FIGURES):
                self.values.pop(key, None)
            data = dict(user_input)
            figures = {charge["id"]: float(data.pop(field)) for field, charge
                       in zip(FIGURE_FIELDS, property_charges(plan), strict=False) if data.get(field) is not None}
            for field in FIGURE_FIELDS:
                data.pop(field, None)
            if CONF_WATER_METER_MM in data:
                data[CONF_WATER_METER_MM] = int(data[CONF_WATER_METER_MM])
            self.values.update({k: v for k, v in data.items() if v not in (None, "")})
            if figures:
                self.values[CONF_WATER_FIGURES] = figures
            return self._finish()
        names = ", ".join(f"{n}: {c['name']}" for n, c in enumerate(property_charges(plan), start=1))
        return self.async_show_form(step_id="water_home", data_schema=schema,
                                    description_placeholders={"figures": names or "none"})

    def _finish(self) -> ConfigFlowResult:
        raise NotImplementedError


class UtilityBillAssistantConfigFlow(_Steps, ConfigFlow, domain=DOMAIN):
    """Add Utility Bill Assistant (one per Home Assistant)."""

    VERSION = 1

    def __init__(self) -> None:
        self.values = {}
        self.found = ""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        await self._suggest()
        return await self.async_step_prices()

    def _finish(self) -> ConfigFlowResult:
        return self.async_create_entry(title=NAME, data={}, options=self.values)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return UtilityBillAssistantOptionsFlow()


def _balance_line(checked: dict[str, Any]) -> str:
    """The account after the bill, when its opening balance was given: in credit below 0."""
    if (closing := checked.get("closing_balance")) is None:
        return ""
    return f" The account is now {'in credit by' if closing < 0 else 'owing'} ${abs(closing):.2f}."


def _period_check(checked: dict[str, Any]) -> str:
    """An electricity bill's lines beside what was counted for each, for the closing message."""
    from .bill_periods import period_lines  # noqa: PLC0415

    if not checked.get("periods"):
        return ""
    plan = checked.get("plan") or "the plan"
    note = "" if checked.get("periods_complete") else " (not every day of the bill was counted on this plan)"
    text = ""
    if (priced := checked.get("lines_priced")) is not None:
        text += (f"\n\nThe bill's kWh priced on {plan}: ${priced:.2f} (the bill is "
                 f"{checked['lines_difference']:+.2f} from that).")
    if (counted := checked.get("plan_counted")) is not None:
        text += (f"\n\nWhat was counted, priced on {plan}: ${counted:.2f} (the bill is "
                 f"{checked['plan_counted_difference']:+.2f} from that){note}.")
    return text + f"\n\nBy period{note}:\n{period_lines(checked['periods'])}"


#: Each period's kWh on a bill
KWH = selector.NumberSelector(selector.NumberSelectorConfig(
    min=0, step="any", unit_of_measurement="kWh", mode=selector.NumberSelectorMode.BOX))
#: Every bill's own fields: its dates, its total in dollars (negative for a credit; 0 to start with, not the selector's
#: minimum, which the box showed before) and a note
BILL_COMMON = {
    vol.Required("start"): DATE,
    vol.Required("end"): DATE,
    vol.Required("amount", default=0): selector.NumberSelector(selector.NumberSelectorConfig(
        min=-100000, max=100000, step=0.01, unit_of_measurement="$", mode=selector.NumberSelectorMode.BOX)),
    vol.Optional("opening_balance"): selector.NumberSelector(selector.NumberSelectorConfig(
        min=-100000, max=100000, step=0.01, unit_of_measurement="$", mode=selector.NumberSelectorMode.BOX)),
}
NOTE = {vol.Optional("note"): selector.TextSelector()}
#: Electricity: the kWh bought and exported, to check against the meters
BILL_FORM = vol.Schema({
    **BILL_COMMON,
    vol.Optional("import_kwh"): selector.NumberSelector(selector.NumberSelectorConfig(
        min=0, step="any", unit_of_measurement="kWh", mode=selector.NumberSelectorMode.BOX)),
    vol.Optional("export_kwh"): selector.NumberSelector(selector.NumberSelectorConfig(
        min=0, step="any", unit_of_measurement="kWh", mode=selector.NumberSelectorMode.BOX)),
    **NOTE,
})
INVESTMENT_FORM = vol.Schema(
    {
        vol.Required("name"): selector.TextSelector(),
        vol.Required("sensor"): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", device_class="energy")),
        vol.Required("replaced_per_kwh"): RATE,
        vol.Optional("cost"): MONEY,
        vol.Optional("installed"): DATE,
        vol.Optional("saved_before"): MONEY,
    }
)
PAYMENT_FORM = vol.Schema(
    {
        vol.Required("due"): DATE,
        vol.Required("amount"): MONEY,
        vol.Required("kind", default="bill"): selector.SelectSelector(
            selector.SelectSelectorConfig(options=list(PAYMENT_KINDS), translation_key="payment_kind")
        ),
        vol.Optional("note"): selector.TextSelector(),
    }
)


def _number(unit: str) -> selector.NumberSelector:
    return selector.NumberSelector(selector.NumberSelectorConfig(
        min=0, step="any", unit_of_measurement=unit, mode=selector.NumberSelectorMode.BOX))


#: Gas: the meter's reads (m³) and the bill's heating value and correction factor, which turn them into MJ
GAS_BILL_FORM = vol.Schema({
    **BILL_COMMON,
    vol.Optional("start_read"): _number("m³"),
    vol.Optional("end_read"): _number("m³"),
    vol.Optional("usage_mj"): _number("MJ"),
    vol.Optional("heating_value"): HEATING_VALUE,
    vol.Optional("correction"): CORRECTION,
    vol.Optional("next_read"): DATE,
    **NOTE,
})
#: Water: the kL used, or the meter's reads
WATER_BILL_FORM = vol.Schema({
    **BILL_COMMON,
    vol.Optional("usage_kl"): _number("kL"),
    vol.Optional("start_read"): _number("kL"),
    vol.Optional("end_read"): _number("kL"),
    vol.Optional("next_read"): DATE,
    **NOTE,
})
BILL_FORMS = {UTILITY_ELECTRICITY: BILL_FORM, UTILITY_GAS: GAS_BILL_FORM, UTILITY_WATER: WATER_BILL_FORM}


def _dates(data: dict[str, Any]) -> dict[str, Any]:
    return {k: cv.date(v) if k == "next_read" else v for k, v in data.items()}


def _with_utility(schema: vol.Schema, utilities: list[str]) -> vol.Schema:
    """A bill or payment form, with a Utility choice when there's gas or water too."""
    if len(utilities) < 2:
        return schema
    return schema.extend({vol.Required("utility", default=UTILITY_ELECTRICITY): selector.SelectSelector(
        selector.SelectSelectorConfig(options=utilities, translation_key="utility"))})


class UtilityBillAssistantOptionsFlow(_Steps, OptionsFlow):
    """The settings (the same steps, with what's set filled in; saving recounts from the start), or a bill or a
    payment entered in a form."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        menu = ["settings", "add_bill", "add_payment", "add_investment", "remove_investment"]
        if self._removable():
            menu.append("remove_utility")
        return self.async_show_menu(step_id="init", menu_options=menu)

    def _removable(self) -> list[str]:
        """Gas and water as shown (a device each): what Remove gas or water offers."""
        from .sensor import utilities_shown  # noqa: PLC0415

        runtime = getattr(self.config_entry, "runtime_data", None)
        if runtime is None:
            return []
        return [u for u in utilities_shown(self.hass, runtime) if u in (UTILITY_GAS, UTILITY_WATER)]

    async def async_step_remove_utility(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Remove gas or water: its settings, counting and device go; its bills and payments are kept or deleted."""
        from .utilities import async_remove_utility  # noqa: PLC0415

        removable = self._removable()
        if not removable:
            return self.async_abort(reason="nothing_to_remove")
        if user_input is not None:
            options = await async_remove_utility(self.hass, self.config_entry, user_input["utility"],
                                                 keep_entered=user_input["entered"] == "keep")
            return self.async_create_entry(data=options)
        return self.async_show_form(
            step_id="remove_utility",
            data_schema=vol.Schema({
                vol.Required("utility", default=removable[0]): selector.SelectSelector(selector.SelectSelectorConfig(
                    options=removable, translation_key="remove_utility", mode=selector.SelectSelectorMode.LIST)),
                vol.Required("entered", default="keep"): selector.SelectSelector(selector.SelectSelectorConfig(
                    options=["keep", "delete"], translation_key="remove_entered",
                    mode=selector.SelectSelectorMode.LIST)),
            }),
        )

    async def async_step_add_investment(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        import uuid  # noqa: PLC0415

        if user_input is not None:
            item = {"id": uuid.uuid4().hex[:8], **user_input}
            options = dict(self.config_entry.options)
            options[CONF_INVESTMENTS] = [*options.get(CONF_INVESTMENTS, []), item]
            return self.async_create_entry(data=options)
        return self.async_show_form(step_id="add_investment", data_schema=INVESTMENT_FORM)

    async def async_step_remove_investment(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        current = self.config_entry.options.get(CONF_INVESTMENTS, [])
        if not current:
            return self.async_abort(reason="no_investments")
        if user_input is not None:
            options = dict(self.config_entry.options)
            options[CONF_INVESTMENTS] = [i for i in current if i["id"] != user_input["id"]]
            return self.async_create_entry(data=options)
        choices = [selector.SelectOptionDict(value=i["id"], label=i["name"]) for i in current]
        return self.async_show_form(
            step_id="remove_investment",
            data_schema=vol.Schema({vol.Required("id"): selector.SelectSelector(
                selector.SelectSelectorConfig(options=choices, mode=selector.SelectSelectorMode.LIST))}),
        )

    async def async_step_settings(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        self.values = dict(self.config_entry.options)
        # Blanks only, prices only (the energy step's blanks are often left empty on purpose): a sensor Utility Tariff
        # Assistant added since setup shows up here, and nothing already set changes
        filled = self._suggest_uta()
        self.found = "your current settings" + (
            f", plus Utility Tariff Assistant for what was empty ({', '.join(filled)})" if filled else ""
        )
        return await self.async_step_prices()

    async def async_step_add_bill(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Which utility the bill is for (asked only when there's gas or water too), then that utility's own form."""
        utilities = self._utilities()
        if len(utilities) < 2:
            return await self.async_step_add_electricity_bill()
        if user_input is not None:
            return await getattr(self, f"async_step_add_{user_input['utility']}_bill")()
        return self.async_show_form(step_id="add_bill", data_schema=vol.Schema({
            vol.Required("utility", default=UTILITY_ELECTRICITY): selector.SelectSelector(selector.SelectSelectorConfig(
                options=utilities, translation_key="utility", mode=selector.SelectSelectorMode.LIST))}))

    async def async_step_add_electricity_bill(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """An electricity bill: checked against what the meters recorded for exactly its days."""
        return await self._bill_form(UTILITY_ELECTRICITY, user_input)

    async def async_step_add_gas_bill(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A gas bill: its days counted from its reads and figures (both factors needed), priced on the plan."""
        return await self._bill_form(UTILITY_GAS, user_input)

    async def async_step_add_water_bill(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A water bill: its days counted from its kL or reads, priced on the plan."""
        return await self._bill_form(UTILITY_WATER, user_input)

    def _electricity_bill_form(self) -> vol.Schema:
        """The plan in use's periods, a kWh box each, when its periods can be read; else the two totals."""
        from .bill_periods import bill_fields  # noqa: PLC0415
        from .plan_sensors import in_use_title  # noqa: PLC0415

        runtime = self.config_entry.runtime_data
        found = runtime.comparison.by_title(in_use_title(runtime))
        self._bill_fields = bill_fields(found[1]) if found else {}
        self._bill_plan = (found[0], in_use_title(runtime), found[1]) if found and self._bill_fields else None
        if not self._bill_fields:
            return BILL_FORM
        return vol.Schema({
            **BILL_COMMON,
            **{vol.Optional(label): KWH for label in self._bill_fields},
            **NOTE,
        })

    def _bill_placeholders(self, utility: str) -> dict[str, str]:
        if utility != UTILITY_ELECTRICITY:
            return {}
        if self._bill_plan:
            return {"plan": f" Each line is a period of {self._bill_plan[1]}, the plan in use: enter the kWh the bill "
                            "shows for it (a period's steps added up), and leave out a line the bill doesn't have."}
        return {"plan": ""}

    async def _bill_form(self, utility: str, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        from .bill_periods import read_fields  # noqa: PLC0415

        step = f"add_{utility}_bill"
        if user_input is None or not hasattr(self, "_bill_schema"):
            schema = self._electricity_bill_form() if utility == UTILITY_ELECTRICITY else BILL_FORMS[utility]
            self._bill_schema = schema
        schema = self._bill_schema
        placeholders = self._bill_placeholders(utility)
        if user_input is not None:
            fields = getattr(self, "_bill_fields", {}) if utility == UTILITY_ELECTRICITY else {}
            data = {k: v for k, v in user_input.items() if k not in fields}
            data = _dates(data) | {"utility": utility}
            data["start"], data["end"] = cv.date(data["start"]), cv.date(data["end"])
            if data["end"] < data["start"]:
                return self.async_show_form(step_id=step, data_schema=self.add_suggested_values_to_schema(
                    schema, user_input), errors={"end": "end_before_start"}, description_placeholders=placeholders)
            if fields and (periods := read_fields(fields, user_input)):
                data |= {"periods": periods, "plan_entry": self._bill_plan[0], "plan": self._bill_plan[1],
                         "plan_data": self._bill_plan[2]}
            return await self._save_bill(data, step, user_input)
        return self.async_show_form(step_id=step, data_schema=schema, description_placeholders=placeholders)

    async def _save_bill(self, data: dict[str, Any], step: str, user_input: dict[str, Any]) -> ConfigFlowResult:
        from homeassistant.exceptions import ServiceValidationError  # noqa: PLC0415

        from .invoices import async_add_invoice  # noqa: PLC0415

        try:
            checked = await async_add_invoice(self.hass, self.config_entry.runtime_data, data)
        except ServiceValidationError as err:  # the bill's figures couldn't be counted
            schema = self._bill_schema
            return self.async_show_form(
                step_id=step, data_schema=self.add_suggested_values_to_schema(schema, user_input),
                errors={"base": "refused"},
                description_placeholders={"detail": str(err) or str(err.translation_key or "")},
            )
        if checked["counted"] is None:  # gas or water not passed on: kept only
            return self.async_abort(reason="bill_kept", description_placeholders={
                "utility": checked["utility"], "why": checked.get("counting") or ""})
        return self.async_abort(
            reason="bill_added" if checked["utility"] == UTILITY_ELECTRICITY else "bill_added_counted",
            description_placeholders={
                "counted": f"{checked['counted']:.2f}",
                "difference": f"{checked['difference']:+.2f}",
                "complete": "" if checked["complete"] else " Some of its days weren't counted.",
                "periods": _period_check(checked),
                "balance": _balance_line(checked),
            },
        )

    async def async_step_add_payment(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        from .invoices import add_payment  # noqa: PLC0415

        if user_input is not None:
            data = dict(user_input)
            data["due"] = cv.date(data["due"])
            add_payment(self.config_entry.runtime_data, data)
            return self.async_abort(reason="payment_added")
        return self.async_show_form(step_id="add_payment", data_schema=_with_utility(PAYMENT_FORM, self._utilities()))

    def _utilities(self) -> list[str]:
        from .sensor import utilities_shown  # noqa: PLC0415

        return utilities_shown(self.hass, self.config_entry.runtime_data)

    def _finish(self) -> ConfigFlowResult:
        return self.async_create_entry(data=self.values)
