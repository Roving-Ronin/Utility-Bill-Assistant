# CLAUDE-TODO

Work that's planned, waiting on something, or decided against, with what's needed to pick it up again. Read
this at the start of a session (CLAUDE.md points here); update it when an item moves, and delete items once
they're released. Newest decisions win: date each status line.

## Waiting

### Repo setup
**Status (2026-12-10):** workflows, templates, skeleton integration (config flow only), docs and brand icons in place (icon sources: `images/brand/*.svg`, rendered with `rsvg-convert`, Inter font).
- **Repo description and topics:** set by the maintainer in About (HACS validator needs both).
- **Google Drive backup:** the workflow is copied from ETA; keep it **disabled** (Actions → Backup to Google
  Drive → Disable) until its three secrets (`GDRIVE_CLIENT_ID`, `GDRIVE_CLIENT_SECRET`, `GDRIVE_REFRESH_TOKEN`)
  are added, or it fails on every push.
- Repo settings: Discussions on (the issue forms link there); labels `bug`, `enhancement`, `question` exist by
  default.

## Planned

### Bill dashboard (first feature)
**Status (2026-12-10):** agreed with the maintainer; design not started.
- **Design for every utility from the start** (maintainer 2026-12-10): ETA will add gas plans, then water, so
  bills, price sources and entities are keyed by utility (`electricity`, `gas`, `water`), with electricity the
  only one built first. Nothing electricity-only (kWh, feed-in, demand) goes into the shared bill model.
- Price source: ETA by default (its grid price sensors and the active plan), or any price sensors.
- This bill so far, its estimate, the last bill; the parts (usage by period, supply charges, demand, feed-in).
- Look at ha-utility-tariffs / ha-utility-costs (MIT) for what to adapt, with credit.

### Solar and battery savings
**Status (2026-12-10):** agreed with the maintainer; design not started.
- A "plan I'd be on without solar/battery" (any ETA plan entry) plus a home consumption sensor: price the home's
  whole consumption on that plan, compare with the actual bill (and, optionally, the installation's cost for
  payback). The idea was also offered to consultingtedds/ha-home-energy-advisor.

### Gas, then water
**Status (2026-12-10):** after electricity, and waits on ETA: gas plans from EME, then water charges per
council, are on ETA's to-do (not built yet). Gas is MJ (or m³ x heating value), water kL; both have daily
supply charges and often tiers. UBA adds each once ETA has its plans and price sensors.
