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

**Split with Energy Tariff Assistant** (maintainer 2026-12-09): ETA (`Roving-Ronin/energy-tariff-assistant`,
GPL-3.0) stays as it is: tariff plans, the plan library and price sensors, for people who only want prices. UBA
is the bill and savings side and **consumes** prices: ETA's sensors and active plan by default, or any other
price sensors the user picks.
- **No ETA code in UBA.** ETA is GPL-3.0 and UBA is MIT: reading ETA's entities, attributes and its active plan
  file at runtime is fine; copying its source is not (unless the maintainer dual-licenses it).
- MIT code from `macuistin/ha-utility-tariffs` and `kakaki/ha-utility-costs` may be adapted, with credit in the
  file and the README. `macuistin/utility-tariff-data` is "All rights reserved": never use it.

## Commands

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
python -m pytest -q                      # tests/ (real in-process Home Assistant, no network)
pip install ruff && ruff check .        # lint incl. security rules (ruff.toml); Tests workflow runs it
pip install zizmor actionlint-py && zizmor . && actionlint   # workflow security + syntax; Security workflow runs both
```

**Minimum Home Assistant** (`hacs.json`): 2026.11.0, as ETA. Workflows run Python 3.14.

CI on every push and PR: Tests (Ruff, pytest), Pull Requests (compile, strings = en.json, `engine/` has no HA
imports, manifest), Security (zizmor, actionlint, CodeQL for actions and python; add javascript-typescript when
the card's JS lands), hassfest and the HACS validator.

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
