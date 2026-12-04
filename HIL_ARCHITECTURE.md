# Passion Wave V4 USB-Prüfstand

V4 Orbit basiert hier auf Commit `7561de9`. Der JC3636K518C nutzt ESP32-S3,
ESP-IDF, LVGL 9.5, ein rundes 360×360-RGB565-QSPI-Display, CST816-Touch,
EC1 über den ESP32-PCNT und einen DRV2605. Die klassische ESP32-Bridge
kommuniziert im normalen Produkt per UART mit 2 Mbit/s und stellt HA-Daten
bereit. Der lokale Prüfstand betreibt den S3 über USB-Serial/JTAG mit
isolierten Demo-Daten. Die Testkonfiguration hält WLAN beim Boot deaktiviert
und verbindet das Anwendungsprotokoll der Bridge nicht mit dem UART.

## Aufbau und Start

Im V4-HIL-Worktree ausführen. Docker und Python 3.13 werden vorausgesetzt.

```sh
umask 077
mkdir -p .hil
python3.13 -m venv .hil/venv
.hil/venv/bin/python -m pip install -r tools/hil/requirements.txt
cp -n tools/hil/config.example.json .hil/config.json
hil() { .hil/venv/bin/python -m tools.hil "$@"; }
hil discover
```

USB-VID/PID, Seriennummer und ROM-MAC des freigegebenen S3 in
`.hil/config.json` eintragen. Volle Identifikatoren, Rohflash und Logs
bleiben lokal. `hil probe` prüft den Bootloader, die eFuses und 16 MB Flash.
`hil backup` erstellt den einmaligen Ausgangssnapshot mit ROM-Vergleich und
SHA-256. `hil flash` prüft den SHA des zuletzt gebauten Laborartefakts und
die Recovery-Datei. Bei einem fehlgeschlagenen Flash oder USB-Boot versucht
der Controller die vollständige Rücksicherung. `hil restore` schreibt und
verifiziert das originale 16-MB-Image. Für den ROM-Pfad ohne automatischen
USB-Reset BOOT halten, RESET kurz betätigen, BOOT loslassen, USB-Bindung
prüfen und `hil restore` erneut starten.

```sh
hil goal start --infrastructure 'V4 USB HIL und HA-Watchdog qualifizieren'
hil build
hil flash
hil state
hil screenshot
hil logs --seconds 10 --filter 'panic|error|warn'
hil encoder 2
hil tap 180 186
hil tap 180 181 --hold 0.72
hil swipe 272 184 88 184
hil suite --case touch
hil suite --case pages
hil cycle
hil soak --seconds 1800
```

Die projektübergreifende Hardwaresperre gilt pro ROM-MAC und Benutzer.
Ein laufender `cycle` hält sie vom Build bis zum letzten Test. Direkte
`esptool`-Aufrufe und andere Programme müssen für die Dauer geschlossen
sein. Firmware- und Toolchain-Caches bleiben im Worktree. Das Image nutzt
die gepinnte ESPHome-Version des Repositorys mit separatem HIL-Buildpfad.
Reports, Logs, Screenshots und Differenzbilder liegen in `.hil/runs/`.
`.hil/state.json` führt Phase und Iteration, `.hil/metrics.json` die
aggregierten Läufe.

## Firmware und Messgrenzen

`hil-s3.yaml` setzt `PW_USB_HIL`. Das USB-Protokoll akzeptiert
sequenzierte `PW1`-Kommandos im ESPHome-Hauptloop. EC1-Batches gelangen
nach PCNT und vor die gemeinsame UI-Verarbeitung. Synthetische Touchpunkte
laufen über ESPHome Touchscreen-Trigger und LVGL-Listener wie physische
CST816-Touches. Die Boardhardware vor diesen Einspeisepunkten ist separat
zu prüfen. Der S3 verfügt über keinen eigenständigen Produkt-Drucktaster in
der aktuellen Konfiguration. BOOT und RESET bleiben Hardwarefunktionen.

Der Fall `pages` folgt den sichtbaren Bedienelementen nach Radar, Fotos,
Haus, System, Wecker und in die Dialoge. Er prüft Rückwege und ausgewählte
Zustandswechsel. Für Timer-Editor, Vollbild-Cover und fotografischen Standby
startet die Testfirmware die normalen Seitenskripte, damit die Aufnahme
keinen echten Timerablauf oder eine externe Bildquelle voraussetzt. Nach
der Seitennavigation prüft der Fall die EC1-Renderlatenz auf diesem S3.
Die gemessene Baseline liegt um 90 ms. Die Prüfgrenze für den Median
beträgt 120 ms.

Die Firmware kopiert LVGL-Kacheln unmittelbar am Flush in einen
360×360×2-Byte-Schattenpuffer im PSRAM. Der Host wandelt RGB565LE in PNG.
Latenz misst bis zum Ende des nächsten LVGL-Refreshs nach der Einspeisung.
Die FPS zählen tatsächliche Flush-Refreshs im Übergangsfenster. Sie sind
keine Messung der Panel-Refresh-Rate oder einer optischen Reaktion.
Das Labor fügt dem S3 ungefähr 253 KiB PSRAM und die USB-Puffer hinzu.

`hil suite --case render --record` erstellt Kandidaten für 81 Szenen.
Die annotierte Sichtprüfung gehört in `review.json` neben `report.json`.
`hil promote-references <run-verzeichnis>` übernimmt einen geprüften Satz.
Der Branch speichert die geprüften RGB565-Hashes. Bei Abweichungen schreibt
`hil suite` die exakten Hashes und, wenn lokale PNG-Referenzen vorliegen,
ein Differenzbild. Die Testfixtures setzen die Uhrzeit für reproduzierbare
Zeiger-, Datums- und Minutenpositionen.
Referenzen nur für beabsichtigte und geprüfte Designänderungen ersetzen.

Die S3-Fälle `buddy-avatars` und `media-picker` verwenden dieselbe Touch-
und Encoder-Einspeisung. Der Medienfall befüllt die vorhandenen Cache-Listen
mit Labordaten und simuliert Timeouts und Bridge-Annahmen. Die Bibliothek
bleibt damit während der USB-Prüfung offline. Gerätescreenshots dieser Fälle
haben eigene RGB565-Referenzen. Der [Testkatalog](docs/orbit-buddy-media-test-catalog.md)
führt die zusätzlichen Prüfungen am Panel und mit der verbundenen Medienkette.

## Home Assistant und Neustart

`home_assistant/packages/passion_wave_hil.yaml` als HA-Paket in einer
Testinstanz importieren. `passion_wave_hil_webhook` in lokalen HA-Secrets
als zufällige ID mit mindestens 30 Zeichen setzen. Als
`passion_wave_hil_notify_action` die eigene passende
`notify.mobile_app_…`-Aktion setzen. Im ignorierten Lab-Config den lokalen
Endpunkt unter `monitor.webhook` hinterlegen. Der Webhook nimmt nur
lokale POST-Anfragen an. Der Python-Monitor sendet einmal pro Minute,
meldet laufende Phasen bis zu ihrer Deadline und HA warnt nach drei Minuten
ohne Heartbeat. Regelmäßige Pushs nutzen denselben Notification-Tag.
[Home Assistant Webhook](https://www.home-assistant.io/triggers/webhook/)

```sh
.hil/venv/bin/python -m tools.hil.monitor --once
plist=$(.hil/venv/bin/python tools/hil/launch_monitor.py ~/Library/LaunchAgents)
plutil -lint "$plist"
launchctl bootstrap "gui/$(id -u)" "$plist"
```

Der LaunchAgent startet bei der Anmeldung nach einem Mac-Neustart. Er
verwendet `.hil/config.json` und protokolliert Transportfehler lokal.
Das Dashboard aus `home_assistant/passion_wave_hil_dashboard.yaml` nutzt
HA-Sensoren und Verlaufsdaten. Für die Bildkarte `.hil/cockpit/passion_wave_hil.png` für
HA lesbar im Testnetz bereitstellen, etwa über einen nur lesbaren
Container-Mount. Die HA-Integration Local file mit dieser Datei und der
Entity-ID `camera.passion_wave_hil` anlegen. Die Kamera-Abfrage läuft über
Home Assistant mit Authentifizierung.

## Codex und Remote

Den Worktree in VS Code oder der ChatGPT-Desktop-App öffnen und dieselbe
lokale Sitzung fortsetzen. Die beidseitige Remote-Kopplung am Mac unter
Einstellungen → Verbindungen → Steuerung dieses Mac einrichten und den
QR-Code in ChatGPT auf dem iPhone scannen. Mac wach und online halten und
das gleiche Konto und denselben Workspace auswählen. Eine Person bzw.
Sitzung steuert die aktive Arbeitskopie.
[OpenAI Remote](https://developers.openai.com/training/walkthroughs/working-on-your-phone)

Die lokale CLI unterstützt `goals` und `codex resume`. Im installierten
App-Server-Schema stehen `thread/goal/get`, `thread/goal/set` und
`thread/tokenUsage/updated`. Bei einem Client mit Zugriff auf diese
Benachrichtigung kann `hil tokens <notification.json> --goal-used …`
die Werte lokal erfassen. Eingabe- und Ausgabezahlen enthalten bereits
ihre Cache- bzw. Reasoning-Teilmengen. Das Kontextfenster und
Account-Limits sind eigene Größen. Auf dem Host aktualisiert der Monitor
Status und Budgetmeldungen ohne Modellaufrufe.
[Codex Goals](https://developers.openai.com/cookbook/examples/codex/using_goals_in_codex)

## Optische Prüfung mit USB-Kamera

Die optionale Kamera ergänzt die digitalen LVGL-PNGs um eine Aufnahme des
physischen Panels. Auf macOS den Namen mit
`ffmpeg -f avfoundation -list_devices true -i ''` ermitteln und lokal
unter `camera.device` eintragen. `camera.crop` nimmt Breite, Höhe, X
und Y der Bildregion auf. `camera.warmup_frames` gibt der Belichtung
Zeit, sich vor dem ersten gespeicherten Bild einzustellen. Bei einer kopfüber montierten Kamera
`camera.rotate_180` setzen. `hil camera` speichert ein Einzelbild mit
SHA-256 und Protokoll unter `.hil/optical/`. Der Ausschnitt kann vor dem
Speichern auf das Prüfgerät begrenzt werden. Der Kamera-Befehl funktioniert
auch während des Stabilitätstests. Ohne Kalibrierung zeigt das Bild
Sichtbarkeit und Layout, ohne Helligkeit oder Farbgenauigkeit zu messen.
