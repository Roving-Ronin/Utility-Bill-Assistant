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
    CONF_LOAD_KWH,
    CONF_WINDOW_HOURS,
    CONF_COUNT_FROM,
    CONF_EXPORT_LIMIT,
    CONF_EXPORT_LIMIT_FIXED,
    CONF_EXPORT_PRICE,
    CONF_GRID_IN,
    CONF_INVESTMENTS,
    CONF_IMPORT_PRICE,
    CONF_SOLAR,
    CONF_SOLAR_COST,
    CONF_SOLAR_INCLUDES_BATTERY,
    CONF_SOLAR_INSTALLED,
    CONF_SOLAR_SAVED_BEFORE,
    CONF_SUPPLY,
    CONF_SUPPLY_FIXED,
    DOMAIN,
    ENERGY_KEYS,
    NAME,
    PAYMENT_KINDS,
    UTILITY_ELECTRICITY,
    UTILITY_GAS,
)
from .sources import (
    async_energy_suggestions,
    async_known_suggestions,
    uta_active_prices,
    uta_plans,
    utilities_found,
)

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
            _opt(CONF_WINDOW_HOURS, values): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0.5, max=12, step=0.5, unit_of_measurement="h",
                                              mode=selector.NumberSelectorMode.BOX)
            ),
            _opt(CONF_LOAD_KWH, values): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0.1, max=100, step=0.1, unit_of_measurement="kWh",
                                              mode=selector.NumberSelectorMode.BOX)
            ),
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
            for key in (CONF_EXPORT_PRICE, CONF_SUPPLY, CONF_SUPPLY_FIXED, CONF_WINDOW_HOURS, CONF_LOAD_KWH):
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
            return self._finish()
        return self.async_show_form(step_id="installations", data_schema=installs_schema(self.values))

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


BILL_FORM = vol.Schema(
    {
        vol.Required("start"): DATE,
        vol.Required("end"): DATE,
        vol.Required("amount"): selector.NumberSelector(
            selector.NumberSelectorConfig(min=-100000, max=100000, step=0.01, mode=selector.NumberSelectorMode.BOX)
        ),
        vol.Optional("import_kwh"): RATE,
        vol.Optional("export_kwh"): RATE,
        vol.Optional("note"): selector.TextSelector(),
    }
)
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


OPTIONAL_NUMBER = selector.NumberSelector(selector.NumberSelectorConfig(min=0, step="any", mode=selector.NumberSelectorMode.BOX))
GAS_BILL_FORM = vol.Schema(
    {
        vol.Optional("heating_value"): OPTIONAL_NUMBER,
        vol.Optional("correction"): OPTIONAL_NUMBER,
        vol.Optional("start_read"): OPTIONAL_NUMBER,
        vol.Optional("end_read"): OPTIONAL_NUMBER,
        vol.Optional("next_read"): DATE,
    }
)
WATER_BILL_FORM = vol.Schema(
    {
        vol.Optional("usage_kl"): OPTIONAL_NUMBER,
        vol.Optional("start_read"): OPTIONAL_NUMBER,
        vol.Optional("end_read"): OPTIONAL_NUMBER,
        vol.Optional("next_read"): DATE,
    }
)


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
        return self.async_show_menu(
            step_id="init", menu_options=["settings", "add_bill", "add_payment", "add_investment", "remove_investment"]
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
        errors: dict[str, str] = {}
        if user_input is not None:
            data = dict(user_input)
            data["start"], data["end"] = cv.date(data["start"]), cv.date(data["end"])
            if data["end"] < data["start"]:
                errors["end"] = "end_before_start"
            elif data.get("utility", UTILITY_ELECTRICITY) != UTILITY_ELECTRICITY:
                self._bill = data  # its figures next, for Utility Tariff Assistant
                return await (self.async_step_add_gas_bill() if data["utility"] == UTILITY_GAS
                              else self.async_step_add_water_bill())
            else:
                return await self._save_bill(data, "add_bill", {})
        return self.async_show_form(
            step_id="add_bill",
            data_schema=self.add_suggested_values_to_schema(_with_utility(BILL_FORM, self._utilities()), user_input or {}),
            errors=errors,
        )

    async def async_step_add_gas_bill(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A gas bill's figures, passed on to Utility Tariff Assistant's enter_gas_bill (both factors needed)."""
        if user_input is not None:
            return await self._save_bill(self._bill | _dates(user_input), "add_gas_bill", user_input)
        return self.async_show_form(step_id="add_gas_bill", data_schema=GAS_BILL_FORM)

    async def async_step_add_water_bill(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A water bill's kL or reads, passed on to Utility Tariff Assistant's enter_water_bill."""
        if user_input is not None:
            return await self._save_bill(self._bill | _dates(user_input), "add_water_bill", user_input)
        return self.async_show_form(step_id="add_water_bill", data_schema=WATER_BILL_FORM)

    async def _save_bill(self, data: dict[str, Any], step: str, user_input: dict[str, Any]) -> ConfigFlowResult:
        from homeassistant.exceptions import ServiceValidationError  # noqa: PLC0415

        from .invoices import async_add_invoice  # noqa: PLC0415

        try:
            checked = await async_add_invoice(self.hass, self.config_entry.runtime_data, data)
        except ServiceValidationError as err:  # Utility Tariff Assistant refused the bill's figures
            schema = {"add_gas_bill": GAS_BILL_FORM, "add_water_bill": WATER_BILL_FORM}.get(step, BILL_FORM)
            return self.async_show_form(
                step_id=step, data_schema=self.add_suggested_values_to_schema(schema, user_input),
                errors={"base": "uta_refused"},
                description_placeholders={"detail": str(err) or str(err.translation_key or "")},
            )
        if checked["counted"] is None:  # gas or water not passed on: kept only
            return self.async_abort(reason="bill_kept", description_placeholders={
                "utility": checked["utility"], "why": checked.get("uta") or ""})
        return self.async_abort(
            reason="bill_added" if checked["utility"] == UTILITY_ELECTRICITY else "bill_added_uta",
            description_placeholders={
                "counted": f"{checked['counted']:.2f}",
                "difference": f"{checked['difference']:+.2f}",
                "complete": "" if checked["complete"] else " Some of its days weren't counted.",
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
