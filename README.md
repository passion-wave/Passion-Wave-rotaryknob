# Orbit by Passion Wave

![Orbit, der Drehknopf für Musik, Licht und Wetter](https://www.passion-wave.com/assets/brand/orbit-vorschau.png)

Orbit ist ein Drehknopf mit rundem Touch-Display. Du steuerst damit Musik,
Licht, Wetter, Timer und Wecker, ohne das Handy in die Hand zu nehmen.

Diese Integration verbindet Orbit mit Home Assistant und Music Assistant.

## Das kann Orbit mit Home Assistant

- Musik auf jedem Player von Music Assistant: Titel, Playlists, Radio, Podcasts
- bis zu vier Lampen oder Gruppen mit Helligkeit, Lichtfarbe und Szenen
- Wetter, Regenradar und Fotos auf dem Display
- fünf Designs und der Buddy Modus für Kinder mit eigenen Lautstärke-Grenzen
- Updates für den ganzen Knopf in einem Schritt

## Voraussetzungen

- Home Assistant ab 2026.11
- Music Assistant
- ein installierter Orbit im selben WLAN, siehe
  [Orbit einrichten](https://www.passion-wave.com/install/)

## Einrichten

1. Installiere die Integration und starte Home Assistant neu.
2. Schalte Orbit aus und wieder ein. Danach hast du 20 Minuten Zeit.
3. Öffne **Einstellungen → Geräte & Dienste** und füge **Orbit by Passion Wave** hinzu.
4. Wähle deinen Orbit, Music Assistant, den Player und deine Lampen.

Integration und Orbit tragen immer dieselbe Versionsnummer.

## Hilfe

- [Betriebsanleitung](https://www.passion-wave.com/docs/), auch als
  [PDF](https://www.passion-wave.com/docs/orbit-betriebsanleitung.pdf)
- [Problem melden](https://www.passion-wave.com/support/), ohne Konto

## Für Entwickler

Firmware für das Display (ESP32-S3), Firmware für die Bridge (ESP32) und die
Integration `passion_wave` liegen zusammen in diesem Repository. Einstieg und
Verzeichnis aller Dokumente: [AGENTS.md](AGENTS.md). Aufbau der Verbindung:
[Dual-MCU Home Assistant bridge](docs/dual-mcu-ha-bridge.md). Build und
Veröffentlichung: [Build pipeline](docs/build-pipeline.md) und
[Release runbook](docs/release-runbook.md).

Technische Namen wie `rotaryknob` in Dateien, Entitäten und Firmware sind
älter als der Produktname und bleiben für Updates unverändert.

## Lizenz

MIT, siehe [LICENSE](LICENSE). Sonos, Spotify, Home Assistant und Music
Assistant sind Marken ihrer jeweiligen Inhaber.
