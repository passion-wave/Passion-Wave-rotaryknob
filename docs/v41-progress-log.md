# 4.1-alpha – Fortschrittsprotokoll

Ein Eintrag pro abgeschlossenem logischen Schritt. Neueste Einträge unten.
Tokenverbrauch der Sitzung: [v41-token-log.md](v41-token-log.md).

## 2026-12-04 · Schritt 0: Version 4.1.0-alpha.1 angelegt

- Branch `codex/v4.1-alpha` von `codex/v4-onboarding-pair` (`1849985`,
  `4.0.0-beta.5`), Worktree `temp/pw-v4.1-alpha`.
- Versionsmetadaten in `VERSION`, Integration (`const.py`, `manifest.json`
  → `4.1.0a1`) und allen neun ESPHome-Einstiegen angehoben. Sonst keine
  Änderung.
- 4.0-Beta-Linie in [RELEASE.md](../RELEASE.md) und
  [DEVELOPMENT_STATE.md](../DEVELOPMENT_STATE.md) als zurückgestellt markiert.
- Prüfung: `tools/fast-check.sh --scope integration`, 122 Tests bestanden.
  S3- und Bridge-Builds nicht ausgeführt. Nichts geflasht, nichts gepusht.

## 2026-12-04 · Schritt 1: Analyse und Diskrepanzen

- Brainstorming unverändert abgelegt:
  [v41-kinder-puck-framework.md](v41-kinder-puck-framework.md).
- Abgleich mit V4 (`4.0.0-beta.5`) und der Spotify-Edition (`0.1.0-dev.22`):
  [v41-dual-route-analysis.md](v41-dual-route-analysis.md). 20 Diskrepanzen,
  davon 9 mit Schwere A (zwei nur bedingt), dazu sechs offene Entscheidungen E1–E6.
- Wichtigste Befunde: Konfigurationshoheit liegt heute in HA (D3). Der S3 hat
  keine Anwendungs-Netzwerkoberfläche (D2) und keine Dateisystem-Partition
  (D14). Spotify über Sonos mit `sn` ist bisher nirgends getestet (D10).
- Nächster Schritt: Entscheidungen E1–E6, dann Proof of Concept A1.
