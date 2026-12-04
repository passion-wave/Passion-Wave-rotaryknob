# Firmware und Integration 4.1.0-alpha.1

**Kanal: Alpha. Nicht für Kundengeräte.** 4.1 ist die Entwicklungslinie für
den zweiten Wiedergabeweg: Der RotaryKnob soll Spotify und Radio wahlweise
über Home Assistant/Music Assistant **oder** direkt über einen Sonos-Lautsprecher
im Heimnetz steuern, konfiguriert über ein Webinterface auf dem Knob. Analyse,
Diskrepanzen und offene Entscheidungen stehen in
[docs/v41-dual-route-analysis.md](docs/v41-dual-route-analysis.md).

## Status der Versionslinien

| Linie | Status | Bedeutung |
| --- | --- | --- |
| `4.0.0-beta.*` | **Zurückgestellt** | Letzter Stand `4.0.0-beta.5` (Branch `codex/v4-onboarding-pair`, Commit `1849985`). Keine weiteren 4.0-Betas geplant. Der Stand bleibt unverändert als Basis und Rückfallpunkt erhalten; veröffentlichte Artefakte bleiben gültig. |
| `4.1.0-alpha.*` | **Aktiv** | Startet inhaltlich identisch mit `4.0.0-beta.5`, nur die Versionsmetadaten sind angehoben. |

## Änderungen gegenüber 4.0.0-beta.5

- Versionsmetadaten auf `4.1.0-alpha.1` (Integration PEP 440: `4.1.0a1`).
- Keine Funktionsänderung an Firmware oder Integration.
- Neue Planungsdokumente unter `docs/v41-*`.

## Automatisierte Nachweise

- `tools/fast-check.sh --scope integration`: bestanden (122 Tests, HA-Referenzimage).
- S3- und Bridge-Builds für diese Alpha wurden noch nicht ausgeführt.

## Manuelle Abnahme

Keine. Diese Alpha wird nicht geflasht oder veröffentlicht, bevor der
Zwei-Wege-Umbau einen prüfbaren Stand erreicht.
