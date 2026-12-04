# Passion Wave V4 Lab Goals

## Prüfstand qualifizieren

| Kriterium | Akzeptanz und Beleg |
| --- | --- |
| Identität und Ausgangszustand | ESP32-S3 über USB-VID/PID, eindeutige Seriennummer und ROM-MAC binden. 16-MB-Backup vollständig gegen Flash verifizieren. Quellstand, Firmware und vorhandene Integrationstests erfassen. |
| Build und Recovery | Reproduzierbaren ESPHome-Build mit inkrementellem Folge-Build, Flash, USB-Boot und Rücksicherung auf demselben Gerät belegen. |
| Eingaben | EC1, Tap, Swipe und Hold in der vorhandenen Eingabekette prüfen. EC2, GPIO-Tasten und optische Eigenschaften anhand verfügbarer Hardware separat belegen. |
| Rendering | Reale RGB565-Flushes vom S3 als PNG prüfen. Orbit-Profile, Seiten, Standby, Navigation, Medien mit langem Titel und Animationen deterministisch prüfen. Physische Panelmessungen separat erfassen. |
| Regression | Einen Fehler reproduzieren, die Ursache belegen und die Korrektur testen. Drei vollständige aufeinanderfolgende Läufe mit null Fehlern und stabilen Referenzen. Bestehende V4-Gates mit der Ausgangslage vergleichen. |
| Stabilität | Mindestens 1.800 Sekunden mit unveränderter Boot-ID und monotoner Uptime. Verbindungsfehler, freien und minimalen Heap, Latenz und Render-FPS protokollieren. |
| Home Assistant | Vorhandene Testinstanz empfängt Heartbeats und misst eine echte Lücke. Testmeldung bis zum Empfänger bestätigen. Status, Bilder und Verlauf im Cockpit verfügbar machen. |
| Fortsetzung | Schritte für VS Code, ChatGPT Desktop, Mac-Neustart und Remote dokumentieren. Lokale Zustandsdateien und exklusive Hardwaresperre prüfen. |

## Grenzen

Die globale Codex-Obergrenze beträgt 500.000 native Tokens pro Goal
(`[goals].max_goal_token_budget` in `~/.codex/config.toml`). Für den
Prüfstand gelten ohne ausdrücklich vorgegebenes Budget 300.000 Tokens für
den Aufbau und 150.000 für Folge-Goals. Für Buddy und Medien hat dieses
Goal ausdrücklich ein Budget von 500.000 Tokens.

Vier Stunden aktive Dauer, maximal 15 Build-Flash-Test-Zyklen.
Nach drei aufeinanderfolgenden
Zyklen ohne messbaren Fortschritt abbrechen. Bei 70, 85 und 95 Prozent melden.
Ab 95 Prozent Belege abschließen und keine größere Änderung beginnen. Bei
Hardwareverlust oder fehlender verifizierter Recovery keine Flashversuche
starten. Falls native Token-Telemetrie fehlt, Zeit und Iterationen als
verbindliche Grenzen nutzen.

Die aktuelle UI-Abnahme steht im
[Testkatalog für Buddy und Medien](docs/orbit-buddy-media-test-catalog.md).

## Folge-Goal

Die gesamte V4-Kette an einem getrennten ESP32-Bridge-Prüfling mit isolierten
HA-Zielen qualifizieren. EC2, Bridge-Wiederverbindung, Medien, Licht/Kelvin
und Uhrzeit mit dem S3 zusammen testen. Panelhelligkeit, Farbwiedergabe und
physische Eingabeverzögerung am Prüfgerät messen.
