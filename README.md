<p align="center"><img src="custom_components/utility_bill_assistant/brand/logo@2x.png" alt="Utility Bill Assistant: Bill Estimates &amp; Solar + Battery Savings by Roving-Ronin" width="700"></p>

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

___

> [!WARNING]
> **Under development: please don't install this yet.** Utility Bill Assistant is being built. This version
> sets up nothing yet. Watch or star the repository to hear when the first release is out.

A Home Assistant custom integration for your utility bills: what this bill is heading for, where the money went,
and what your solar and battery have saved you.

It reads prices from [Energy Tariff Assistant][eta-url] by default: add your plans there, and Utility Bill
Assistant follows the plan in use. Any other price sensors work too (Amber, a retailer's integration, your own
templates).

## Planned

- **Bill dashboard:** this bill so far and its estimate, the last bill, and what each part cost (usage by period,
  supply charges, demand, feed-in).
- **Solar and battery savings:** compares your bill with the one you'd have without them, using your home's
  consumption and the plan you'd be on without them (often a different plan: add it in Energy Tariff Assistant
  and pick it here).
- Later: gas, then water.

## Credits

- Ideas from [macuistin/ha-utility-tariffs](https://github.com/macuistin/ha-utility-tariffs) and
  [kakaki/ha-utility-costs](https://github.com/kakaki/ha-utility-costs) (both MIT). Any code adapted from them is
  credited where it's used.
- Tariff plans and prices: [Energy Tariff Assistant][eta-url].

## Licence

MIT: see [LICENSE](LICENSE).

<!-- Badges -->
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
[eta-url]: https://github.com/Roving-Ronin/energy-tariff-assistant
