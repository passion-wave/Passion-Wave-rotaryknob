# Kunden-Onboarding für ungeflashte Geräte

## Ziel

Der RotaryKnob wird zwingend ungeflasht verkauft. Kunden sollen weder eine
Entwicklungsumgebung installieren noch YAML-Dateien kopieren müssen. Der
Standardweg besteht aus einem Browser-Assistenten, zwei chipgebundenen
Firmware-Images und einer Home-Assistant-App mit typisierten Auswahllisten.

## Warum zwei Flash-Schritte notwendig bleiben

Die Komponente enthält zwei unabhängig flashbare Prozessoren:

| USB-Ziel | Aufgabe | Öffentliches Profil | Web-Manifest |
|---|---|---|---|
| ESP32-S3 | Display, Touch, EC1-Encoder, Haptik, UI | `esphome/factory-s3.yaml` | `firmware/rotaryknob/s3/manifest-{VERSION}.json` |
| ESP32 | Home-Assistant-Bridge, EC2, Netzwerk-Offload | `esphome/factory-esp32.yaml` | `firmware/rotaryknob/esp32/manifest-{VERSION}.json` |

Die USB-C-Ausrichtung bestimmt das Ziel. Eine vollautomatische Umschaltung ist
ohne zusätzliche Hardware im Gerät nicht möglich. Die Website reduziert den
unvermeidbaren manuellen Vorgang auf: flashen, Stecker drehen, erneut flashen.

## Automatisierter Releaseweg

1. `factory-s3.yaml` und `factory-esp32.yaml` binden ausschließlich
   zugangsdatenfreie Core-Dateien ein.
2. `tools/build-public-release.sh` prüft die aufgelösten schlüsselfreien
   Konfigurationen, kompiliert beide Images und erstellt Manifeste sowie
   `SHA256SUMS` aus derselben Version.
3. Die GitHub Action `.github/workflows/public-firmware.yml` wiederholt den
   Build auf jedem Release-Tag in einem fest versionierten ESPHome-Container.
4. `Passion-Wave-web/tools/import-firmware.sh` prüft die Summen, kopiert beide
   Images in getrennte Ordner und validiert Manifeste sowie Website.
5. Erst nach erfolgreicher Website-Prüfung darf deployt werden.

Private Wrapper:

- `rotaryknob-s3-ui-core.yaml`
- `managed-production-s3.yaml`
- `managed-production-esp32.yaml`
- `managed-test-s3.yaml`
- `managed-test-esp32.yaml`

Sie enthalten die lokalen `!secret`-Verweise und sind niemals Teil eines
Factory-Builds.

## Kundenweg mit minimalen Handgriffen

1. Website in Chrome oder Edge auf einem Desktop öffnen und den Namen einmal
   eingeben. Dieselbe Registerkarte schreibt den Namen und dieselbe
   Einrichtungs-ID auf beide Prozessoren. Dort auch wählen: **WLAN jetzt
   einrichten** oder **Ohne WLAN flashen** (Gerät wird übergeben oder
   verschickt).
2. USB-Datenkabel anschließen und im Portdialog `ESP32-S3` wählen.
3. `PassionWave RotaryKnob` installieren. Der Factory-Assistent erzwingt Clean
   Erase. Mit „WLAN jetzt“ nach 100 Prozent `Next` wählen und WLAN per Improv
   setzen; „ohne WLAN“ fragt nicht (`new_install_improv_wait_time: 0`).
4. Stecker abziehen, um 180 Grad drehen und erneut einstecken.
5. Im zweiten Dialog `ESP32` ohne `S3` wählen, `PassionWave RotaryKnob Bridge`
   installieren und bis `Installation complete` warten. Die Bridge fragt nie
   nach WLAN: Sie übernimmt die Netze des S3 über den UART-Link.
6. Ohne WLAN geflasht: Beim ersten Start zeigt der Knopf „WLAN einrichten“
   mit einem QR-Code (siehe unten). Ein zweiter Flash ist nie nötig.
7. PassionWave in Home Assistant ab 2026.11 über **Einstellungen → Marketplace** installieren und einen gegebenenfalls angezeigten Neustart ausführen. Die Integration kann bereits vor dem USB-Flash installiert werden.
8. Unter **Geräte & Dienste → Integration hinzufügen** PassionWave öffnen. Eine
   vorhandene PassionWave-Kachel unter **Entdeckt** führt zur selben Einrichtung.
   Die technischen ESPHome-Einrichtungen werden
   von PassionWave übernommen und ausgeblendet.
9. PassionWave innerhalb von 20 Minuten hinzufügen und den RotaryKnob einmal
   anhand des Namens und der Einrichtungs-ID im Web-Installer auswählen. Die
   Bestätigungsseite muss exakt `Wohnzimmer_rotaryknob_Display` und
   `Wohnzimmer_rotaryknob_Bridge` zeigen.
   PassionWave erzeugt je Controller einen individuellen Encryption-Key,
   provisioniert ihn und hält beide ESPHome-Transporte hinter einer logischen
   PassionWave-Komponente. Der Kunde sieht und kopiert keinen Schlüssel.
10. Bridge,
   Music-Assistant-Instanz sowie Medienplayer in typisierten UI-Auswahllisten
   festlegen. Playlist-Einträge werden automatisch aus Music Assistant
   übernommen.
11. Keine ESPHome-Geräteoption öffnen. **Allow the device to perform Home
    Assistant actions** bleibt deaktiviert; PassionWave prüft und vermittelt
    die Befehle.
12. Den kompakten Funktionskatalog auf der Website abarbeiten.

Home Assistant muss Geräte- und Automationsanlage aus Sicherheitsgründen
bestätigen lassen. Diese Bestätigungen werden bewusst nicht durch externe
Skripte umgangen. Manuelle `configuration.yaml`- oder `.storage`-Änderungen
gehören nicht zum Kundenweg.

## WLAN-Einrichtung am Knopf (ab 4.1.0-beta.9)

Beide Prozessoren merken sich bis zu acht WLAN-Netze (`pw_wifi_core.h`) und
geben sie ESPHome vor dem WLAN-Start; ESPHome verbindet sich mit dem besten
erreichbaren. Ein neues Netz löscht die alten nicht: Nach dem Urlaub findet
der Knopf das Heim-WLAN von selbst wieder.

- **Ohne Netz** (ohne WLAN geflasht): Der S3 startet sofort seinen
  Einrichtungs-Access-Point und zeigt „WLAN einrichten“.
- **Netz verloren**: Nach einer Minute ohne bekanntes Netz startet der
  Access-Point; der Knopf zeigt „Kein WLAN“ mit dem zuletzt genutzten Netz.
  Er sucht im Hintergrund weiter nach den gemerkten Netzen.
- Der QR-Code wechselt alle acht Sekunden: **1/2** verbindet das Handy mit
  dem Access-Point des Knopfs, **2/2** öffnet `http://192.168.4.1/`. Die
  meisten Handys öffnen die Seite nach Schritt 1 selbst (Captive Portal).
- Die Seite führt in drei Schritten: Netz aus der Liste wählen, Passwort,
  verbinden. Ist eine Eltern-PIN gesetzt, fragt sie zuerst danach. Erst ein
  Netz, mit dem sich der S3 verbunden hat, wird gemerkt; der S3 gibt es dann
  über den Link an die Bridge weiter (letzte Änderung gewinnt, Vergessen
  bleibt als Grabstein erhalten).
- Ein Tipp aufs Display blendet den Hinweis aus (zwei Minuten bei „WLAN
  einrichten“, zehn bei „Kein WLAN“). Solange die Seite offen ist, schläft
  der Knopf nicht ein.
- Unter **Gerät → WLAN** stehen die gemerkten Netze. Ein Netz lässt sich dort
  vorab hinzufügen (Urlaub, ungetestet gespeichert) oder vergessen.
- Diagnose: Sensor „WLAN-Speicher“ auf beiden Chips (Anzahl, Prüfsumme,
  gleich wie der andere Chip). Testaktion `pw_wifi_test` (Sekunden, `empty`)
  simuliert einen WLAN-Ausfall ohne das echte Netz zu verändern.

Bestehende Geräte übernehmen beim Update das von ESPHome gespeicherte Netz
(Improv bis beta.8) einmalig in den Speicher.

## OTA und Rettungsweg

Beide öffentlichen Profile enthalten:

- `dashboard_import` für Adoption in ESPHome;
- passwortloses ESPHome-OTA im lokalen Netz;
- `safe_mode`;
- einen Fallback-Access-Point;
- `improv_serial` für erneute WLAN-Provisionierung.
- Clean-Erase-Vorgabe gegen alte Namen, Netzdaten und API-Schlüssel;
- ein 20-minütiges API-Provisionierungsfenster mit `api.encryption` ohne
  einkompilierten Schlüssel;
- keine direkten Geräte-/Home-Assistant-Sprünge im Improv-Dialog;
- Onboarding-Wachschutz bis zur ersten Home-Assistant-Verbindung.

Die Release-Artefakte bleiben chipgebunden. Home Assistant stellt sie dem
Kunden jedoch als ein Geräteupdate bereit und führt Bridge → Verifikation →
S3 → Verifikation automatisch aus. Fällt OTA aus, wird nur der betroffene Chip
über den passenden Web-Installer wiederhergestellt.

## Qualitätsgates vor jedem Verkauf

1. Drei Konfigurationsläufe in einem Checkout ohne `secrets.yaml`.
2. Vollständiger Compile beider Factory-Profile.
3. SHA-256-Prüfung nach dem Kopieren in die Website.
4. Manifesttest: exakt ein Build und korrekte Chipfamilie je Schritt.
5. Link-, Sprach-, Bild- und Mobilansichtstest der Website.
6. Physischer Neuinstallationslauf an einem zurücksetzbaren Testgerät:
   S3-Flash → S3-WLAN → Bridge-Flash → Bridge-Neustart → Bridge-WLAN →
   Discovery → App → Encoder/Touch/Medien/Licht/Wetter → OTA.
7. Zweiter physischer Lauf mit absichtlich falscher USB-Ausrichtung und
   Wiederherstellung über den Assistenten.

Ein reiner Softwaretest kann den USB-Multiplexer, das konkrete Kabel und die
WLAN-Discovery nicht beweisen. Deshalb bleibt das physische Release-Gate
verpflichtend.

## Affiliate- und Bildpflege

Der Bestelllink steht ausschließlich in
`Passion-Wave-web/assets/site-config.js`. Bis eine echte Partner-URL vorliegt,
ist dort ein funktionierender, nicht vergüteter Lieferantenlink hinterlegt.
Nach Erhalt des Deep-Links werden nur `orderUrl` und `affiliateActive`
aktualisiert.

Die beiden SVG-Dateien mit `placeholder` im Namen markieren feste
Foto-Slots. Sie werden nach dem Fotoshooting durch optimierte Produktbilder
ersetzt; Seitenstruktur und responsive Bildflächen bleiben unverändert.
