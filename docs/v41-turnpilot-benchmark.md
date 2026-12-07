# 4.1: Benchmark gegen TurnPilot

Stand 7. Dezember 2026 · Basis `4.1.0-beta.2` · Übernahmen für `4.1.0-beta.3`

## Auftrag und Quelle

Der Produkteigentümer hat den TurnPilot von pilgrim.im als Vergleich genannt.
Ein Detail fiel ihm besonders auf: Der Sonos-Account wird per QR-Code
verknüpft. Grundlage ist die Produktseite vom 7. Dezember 2026, die der
Produkteigentümer als PDF geliefert hat. Ein Gerät lag nicht vor, darum
stammen alle TurnPilot-Angaben vom Hersteller. Dieses Dokument vergleicht sie
mit dem Stand `4.1.0-beta.2`, beschreibt die Übernahmen für beta.3 und
priorisiert die übrigen Vorschläge.

## TurnPilot in Kürze

- **Gerät:**
  - 66 mm, 160 g, Metallgehäuse mit CNC-Aluring.
  - 1,8″-Rundtouchdisplay mit 360×360 Pixeln.
  - 800-mAh-Akku, USB-C, 2,4-GHz-WLAN.
  - Firmware 3.2.
  - 119 € (Vorbestellung 129 €).
  - Druckvorlage für ein Magnetdock.
- **Einrichtung:**
  - Der Knob öffnet einen Setup-Access-Point für das WLAN.
  - Danach zeigt das Display einen QR-Code. Der führt zur Sonos-Kontofreigabe auf api.sonos.com („Zugriff erlauben“).
  - Räume, Favoriten, Playlists und Klangfunktionen erkennt der Knob dann selbst; man trägt keine IP-Adressen ein.
  - Die Verknüpfung lässt sich im Menü lösen.
- **Bedienung:**
  - Drehen ändert die Lautstärke, wahlweise „Normal“, „Dynamisch“ oder „Boost“.
  - Wischen von rechts nach links springt zum nächsten Titel, von links nach rechts zum vorigen.
  - Tippen zeigt Titel und Steuerung.
  - Wischen nach oben öffnet die Musikauswahl als Kacheln: Favoriten, Radio, Playlists.
    - Sortierung wie in Sonos oder alphabetisch.
    - Gruppierung nach Typ.
    - „Zuletzt gespielt“.
  - Wischen nach unten öffnet Räume und Gruppen.
    - „Gruppe erstellen“.
    - Gruppenlautstärke oder Lautstärke pro Raum.
  - Ein zweites Wischen nach unten öffnet das Klangmenü: Bass, Höhen, Loudness, Sub- und Surround-Pegel, Nachtmodus, Sprachverbesserung.
- **Anzeige und Energie:**
  - Cover- oder Titelansicht.
  - Helligkeit und Textfarbe pro Raum.
  - Abdunkeln und Schlaf getrennt einstellbar für Akku und USB.
  - Im Schlaf sind Display und WLAN aus; Drehen weckt den Knob.
- **Pflege:**
  - Firmware-Update mit einem Tipp am Gerät; dafür braucht es mindestens 30 % Akku oder USB.
  - Sprachen: DE, EN, FR, IT, ES, NL.
- **Bewertungen auf der Seite:**
  - 4,9 von 5 aus 9 Bewertungen.
  - Kritik an der Akkulaufzeit.
  - Wunsch nach einer Wandhalterung.

## Vergleich

| Thema | TurnPilot | Passion Wave 4.1.0-beta.2 | Bewertung |
| --- | --- | --- | --- |
| Sonos-Anbindung | Sonos-Cloud-API mit Konto-Freigabe (OAuth) per QR-Code | lokales UPnP; Lautsprecher im Webinterface wählen, kein Konto, keine Cloud | Wir sind ohne Internet und ohne Herstellerkonto lauffähig; TurnPilot braucht beides, ist aber bequemer |
| Einrichtung | QR → Sonos-Freigabe, Inhalte kommen automatisch | QR → Webinterface des Knobs, Inhalte von Hand freigeben, Spotify-Konto („sn“) separat übernehmen | **Lücke**, in beta.3 geschlossen (siehe Übernahme 1) |
| Inhalte | alle Sonos-Favoriten, Playlists, Radio | kuratierte Freigabeliste (Eltern), Spotify-Suche, Radioverzeichnis, bis 100 Einträge | Wir sind kindgerechter (nur Freigegebenes); TurnPilot hat weniger Pflegeaufwand |
| Kinder | kein Kindermodus | Buddy-Profil mit Lautstärkegrenze Tag/Nacht, Eltern-PIN, keine Beschleunigung | **Vorsprung** |
| Weitere Wege | nur Sonos | zusätzlich Music Assistant über Home Assistant (jeder MA-Player) | **Vorsprung** |
| Mehr als Musik | – | Licht, Wetter, Timer und Wecker, Radar, Fotos (Home Assistant) | **Vorsprung** |
| Drehverhalten | Normal / Dynamisch / Boost wählbar | fest dynamisch (×2 / ×5), Buddy gleichmäßig | **Lücke**, in beta.3 geschlossen (Übernahme 3) |
| Titel wechseln | Wischen links/rechts | Tasten auf der Medienseite; auf dem Cover-Bildschirmschoner verließ jedes Wischen das Cover | in beta.3 überholt: Cover-Karussell über die ganze Warteschlange, Start per Tippen (Übernahme 2) |
| Räume / Gruppen | Gruppen bilden, Gruppen- und Einzellautstärke | ein Lautsprecher; ein gruppierter Lautsprecher löst sich vor dem Abspielen | Lücke, Vorschlag P2 |
| Klang | Bass, Höhen, Loudness, Sub, Surround, Nacht, Sprache | – | Lücke, Vorschlag P2 |
| Auswahl | Kacheln, Sortierung, Gruppierung, „Zuletzt gespielt“ | Picker nach Playlist/Radio/Podcast in der Reihenfolge der Freigabe | kleine Lücke, Vorschlag P3 |
| Energie | Dimmen und Schlaf für Akku und USB getrennt | Akku einstellbar; am Netzteil fest 15 min | **Lücke**, in beta.3 geschlossen (Übernahme 4) |
| Update | ein Tipp am Gerät, ≥30 % Akku | Webinterface und Home-Assistant-Update-Entity; Website-Installer | gleichwertig; Akku-Schwelle prüfen (Vorschlag P3) |
| Sprachen | 6 | Deutsch | Lücke, für den deutschen Markt nachrangig |
| Zubehör | Magnetdock (3D-Druck) | – | Vorschlag P3; Wandhalterung ist der häufigste Wunsch in den TurnPilot-Bewertungen |

## Übernahmen in 4.1.0-beta.3

### 1. Sonos-Favoriten übernehmen

Der Wert hinter dem TurnPilot-QR-Code liegt darin, dass die Inhalte ohne
Handarbeit da sind. Die Kontofreigabe selbst ist dafür nicht nötig. Den
größten Teil davon liefern wir lokal und ohne Konto:

- **Was der Knob liest:**
  - Er liest die Favoriten des gewählten Lautsprechers („Meine Sonos“, UPnP ContentDirectory `FV:2`), in Seiten zu 20 und höchstens 100 Einträge.
  - Übernommen werden Spotify-Playlists, -Alben und -Titel sowie Radiosender mit direkter Stream-Adresse, jeweils mit Cover.
  - Schon freigegebene Einträge bleiben unverändert.
  - Nicht direkt abspielbare Favoriten (TuneIn und andere Dienste mit Kontotoken) werden gezählt und im Webinterface genannt.
- **Automatisch:**
  - Ist die Freigabeliste nach der Einrichtung leer, übernimmt der Knob die Favoriten einmal selbst.
  - Die Einrichtungsschritte im Webinterface fallen damit auf PIN und Lautsprecher.
- **Von Hand:**
  - Im Webinterface unter „Inhalte“ steht die Schaltfläche „Sonos-Favoriten übernehmen“, nur in Sonos Direkt.
  - API: `POST /api/sonos/favorites` startet, `GET` meldet den Stand.
- **Spotify-Konto:**
  - Die Favoriten tragen die Spotify-Kontonummer des Lautsprechers (`sn`).
  - Ist noch keine bekannt, übernimmt der Knob sie daraus.
  - Der Schritt „Spotify-Titel abspielen und Übernehmen tippen“ entfällt damit in den meisten Haushalten.

Code:
- `esphome/pw_sonos_protocol.h`: `browse_favorites`, `parse_favorites`.
- `esphome/pw_sonos.h`: `import_favorites`, `take_favorites`.
- `esphome/pw_catalog_core.h`: `item_from_favorite`.
- `esphome/pw_catalog.h`: `Store::add_all`.
- `esphome/v41-app.yaml`: Abschnitt „Sonos favorites -> catalog“.

Tests: `tests/sonos_protocol_test.cpp`, `tests/catalog_core_test.cpp`.

### 2. Cover-Karussell: Titel der Warteschlange wischen und antippen

Auftrag des Produkteigentümers: das nächste und das vorige Cover als
Auswahl wischbar machen und per Tippen starten, mehrfach wischen, wenn die
Leistung reicht. Entscheidungen: beide Wege (Music Assistant und Sonos
Direkt), die ganze Warteschlange, Drehen bleibt Lautstärke, nach 6 s zurück
zum laufenden Titel.

- **Öffnen:**
  - Music Assistant: waagerecht wischen auf dem Vollbild-Cover (Seite 6).
  - Sonos Direkt: waagerecht wischen auf dem Cover-Bildschirmschoner. Der
    erscheint in Sonos Direkt jetzt auch während der Wiedergabe, weil es dort
    kein Vollbild-Cover wie in Music Assistant gibt.
  - Rechts→links zeigt den nächsten Titel, links→rechts den vorigen.
- **Ansicht:** Das gewählte Cover groß in der Mitte (216 px), die Nachbarn
  angeschnitten am Rand (96 px), darunter „Nächster Titel“ / „3 Titel weiter“,
  Titel und Interpret.
- **Bedienung:**
  - Jedes weitere Wischen geht einen Titel weiter, bis an beide Enden der
    Warteschlange.
  - Tippen startet den gezeigten Titel; auf dem laufenden Titel schließt
    Tippen nur.
  - Wischen nach oben oder unten schließt; nach 6 s ohne Eingabe geht es
    zurück zum laufenden Titel.
  - Drehen bleibt Lautstärke.
- **Leistung:**
  - Jedes Wischen zeichnet die Ansicht sofort neu, ohne Animation.
  - Die Vorschaubilder lädt und dekodiert ein eigener Task auf Kern 0
    (dieselben JPEG/PNG-Dekoder wie `pw_cover`). In PSRAM bleiben fünf
    Bilder: das gewählte, die beiden Nachbarn und je eines dahinter.
  - Die Warteschlange kommt in Seiten zu 10 Titeln; behalten werden 30 Titel
    um den gewählten.
  - Ohne Bild zeigt das Feld eine leere Kachel und „Lade …“, bis Titel und
    Bild da sind.
- **Rückfall:** Ist keine Warteschlange verfügbar (Radio, Stream, HA nicht
  verbunden), springt Wischen auf dem Bildschirmschoner wie in beta.2 zum
  nächsten oder vorigen Titel, auf Seite 6 verlässt es das Cover.

Datenwege:

| Weg | Warteschlange lesen | Titel starten |
| --- | --- | --- |
| Sonos Direkt | UPnP `Browse Q:0` in Seiten, Position aus `GetPositionInfo` (`Track`) | `Seek TRACK_NR` und `Play` |
| Music Assistant | S3-Textsensor „PassionWave Queue Request“ (`w:<seq>:<start>:<anzahl>`); die Integration liest die Queue des MA-Players über den MA-Client und antwortet mit der S3-Action `pw_queue_window` (JSON) | Textsensor `p:<seq>:<queue_item_id>` → `player_queues.play_index` |

Die Vorschaubilder lädt der S3 direkt: in Sonos Direkt vom Lautsprecher
(`/getaa`), in Music Assistant vom MA-Bildproxy in 256 px. Die Bridge bleibt
dabei außen vor.

- **Code:**
  - `esphome/pw_carousel_core.h` (Modell, ohne LVGL),
    `esphome/pw_carousel.h` (Vorschaubilder, Overlay).
  - `esphome/pw_sonos.h`: `queue_page`, `play_queue_index`;
    `esphome/pw_sonos_protocol.h`: `parse_queue_entries`, `seek_track`.
  - `custom_components/passion_wave/carousel.py`.
  - `handle_fast_touch_swipe` und der Tipp-Pfad in
    `esphome/rotaryknob-s3-ui-core.yaml`; Provider in `esphome/v41-app.yaml`.
  - Fernbedienung für Support und Abnahme: S3-Action `pw_carousel_input`
    (`next`, `previous`, `tap`, `close`, `state`; nur mit gekoppeltem Home
    Assistant), antwortet mit dem Zustand des Karussells.
- **Tests:** `tests/carousel_core_test.cpp`, `tests/sonos_protocol_test.cpp`,
  `tests/test_passion_wave_carousel.py`.

### Cover in Music Assistant: Weg und Vergleich

TurnPilot kennt nur Sonos; das Cover kommt dort aus der Sonos-Cloud-API.
Bei Passion Wave läuft das Cover in Music Assistant so:

1. Music Assistant setzt `entity_picture` des Players.
2. Die Integration sendet Zustand, Titel, Interpret und Cover-URL nach
   0,25 s Beruhigung an die Bridge.
3. Die Bridge lädt das Bild vom MA-Bildproxy (512 px) und schickt es über
   den bestätigten UART-Datenstrom an den S3.
4. Der S3 dekodiert 124 px für die Medienseite und 368 px für das
   Vollbild-Cover. Das Vollbild erscheint 10 s nach der letzten Eingabe.

Bewertung:
- Titel, Interpret und Cover wechseln zusammen. Ein halb aktualisiertes Bild
  wie bei reinen Bild-URLs gibt es nicht.
- Die Bridge bleibt der einzige Weg für das laufende Cover, weil sie auch
  ohne WLAN des S3 funktioniert.
- Für das Karussell lädt der S3 die Vorschaubilder selbst. Der UART-Strom
  schafft mehrere Bilder pro Sekunde nicht, und das laufende Cover soll nicht
  warten müssen.
- TurnPilot zeigt beim Wischen nur den Titelwechsel. Das Karussell zeigt
  vorher, was kommt, und startet erst beim Tippen. Für Kinder ist das
  vorhersehbarer.

### 3. Drehverhalten wählbar

- **Stufen:**
  - „Gleichmäßig“: keine Beschleunigung.
  - „Dynamisch“: der bisherige Verlauf, ×2 unter 60 ms und ×5 unter 30 ms zwischen zwei Rastungen.
  - „Boost“: ×2 unter 100 ms, ×4 unter 60 ms, ×8 unter 30 ms.
- **Buddy** beschleunigt nie.
- **Einstellen:**
  - Home-Assistant-Select „Drehverhalten“.
  - Webinterface, Reiter „Gerät“, Karte „Bedienung“.
  - Vorgabe „Dynamisch“; der Knob verhält sich also wie bisher.
- **Code:** `orbit::Turn`, `orbit::turn_factor` in `esphome/orbit_model.h`.
- **Test:** `tests/orbit_model_test.cpp`.

### 4. Dimmen am Netzteil einstellbar

- **Bisher:** Am Netzteil mit vollem Akku dimmte der Knob fest nach 15 Minuten.
- **Neu:**
  - Home-Assistant-Number „Display Dimmen am Netzteil“: 0–120 Minuten, 0 = nie.
  - Webinterface, gleiche Karte: 5, 15, 30, 60 Minuten oder nie.
  - Vorgabe 15 Minuten wie bisher.

## Weitere Vorschläge (nicht umgesetzt)

| Prio | Vorschlag | Aufwand | Anmerkung |
| --- | --- | --- | --- |
| P1 | **Sonos-Konto per QR-Code (Cloud-API)** | groß | Braucht eine registrierte Sonos-Entwickler-App, einen OAuth-Redirect über unsere Website (Worker) und eine Tokenablage auf dem Knob. Bringt TuneIn/Sonos-Radio, Gruppen über die Cloud und sauberes Spotify-Abspielen ohne `sn`. Nachteile: Cloud- und Internetabhängigkeit, Datenschutz, Sonos-Freigabeprozess. Empfehlung: erst nach Übernahme 1 entscheiden, ob der Rest der Lücke für Kunden spürbar ist |
| P1 | Cover-Latenz (15–35 s) senken | mittel | Befund beta.2; beeinflusst den Eindruck von Übernahme 2 direkt |
| P1 | Cover-Bildschirmschoner in Sonos Direkt | mittel | Befund beta.2; ohne ihn greift Übernahme 2 in Sonos Direkt nur, wenn ein Cover dekodiert ist |
| P2 | Räume und Gruppen | groß | Lokal über `AVTransport` (`x-rincon:`-Gruppenbildung) und `GroupRenderingControl`; UI: Wischen nach unten auf der Medienseite |
| P2 | Klangmenü | mittel | Lokal über `RenderingControl`: `SetBass`, `SetTreble`, `SetLoudness`, `SetEQ` (`NightMode`, `DialogLevel`, `SubGain`). Für Buddy gesperrt |
| P2 | PNG-Senderlogos in Music Assistant | klein–mittel | `online_image` ist seit ESPHome 2026.7 auf ein Format festgelegt (JPEG); PNG über einen JPEG-Proxy der Integration liefern |
| P3 | „Zuletzt gespielt“ und alphabetische Sortierung im Picker | klein | Reihenfolge der Freigabe bleibt Vorgabe (Eltern bestimmen sie bewusst) |
| P3 | Update-Schutz bei niedrigem Akku | klein | Installation unter 30 % Akku ohne Netzteil ablehnen |
| P3 | Wandhalterung und Dock | klein (Mechanik) | Druckvorlage; häufigster Wunsch in den TurnPilot-Bewertungen |
| P3 | Weitere Sprachen | mittel | Erst bei Vertrieb außerhalb des deutschen Sprachraums |

## Bewusst nicht übernommen

- **Alle Favoriten ungefiltert im Picker:** Für Kinder bleibt die
  Freigabeliste die einzige Quelle. Übernahme 1 füllt sie nur vor; die Eltern
  können jeden Eintrag wieder entfernen.
- **Helligkeit und Textfarbe pro Raum:** Wir steuern einen Lautsprecher pro
  Knob; die Orbit-Themen decken die Darstellung ab.
