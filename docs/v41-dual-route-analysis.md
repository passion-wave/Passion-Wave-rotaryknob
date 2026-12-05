# 4.1: Zwei Wiedergabewege – Analyse und Diskrepanzen

Stand 4. Dezember 2026 · Basis `4.0.0-beta.5` (`1849985`) · Linie `4.1.0-alpha.*`

## Auftrag

Der RotaryKnob soll zusätzlich zum bestehenden Weg über Home Assistant und
Music Assistant (HA/MA) **direkt einen Sonos-Lautsprecher** steuern können. Die
Wahl des Wegs soll für Endkunden nicht sichtbar sein. Eltern konfigurieren
Lautsprecher und Inhalte im **Webinterface des Knobs**. Dort sollen sie Spotify
und umfangreiche Radioverzeichnisse durchsuchen und Treffer mit einem Klick
freigeben. Eingabe ist das Brainstorming
[Kinder-Puck](v41-kinder-puck-framework.md).

Dieses Dokument bewertet das Brainstorming gegen den V4-Bestand und benennt
die Widersprüche. Es enthält noch keine Implementierung.

## Geprüfte Grundlagen

| Quelle | Stand | Kernaussage |
| --- | --- | --- |
| **V4**: dieses Repository | `4.0.0-beta.5`, Branch `codex/v4-onboarding-pair` | ESPHome, zwei Chips. S3 für UI, klassischer ESP32 („Bridge“) für alle Anwendungsdaten. HA-Integration `passion_wave` mit Config Flow. MA liefert Bibliothek und Wiedergabe. |
| **Brainstorming** | 4. Dezember 2026 | Sonos-only per UPnP, Spotify über die Sonos-eigene Anbindung mit Kontokennung `sn`, Webinterface und Kataloge auf dem Puck. |

Das ältere Repository `Passion-Wave-rotaryknob-spotify` ist laut
Produkteigentümer veraltet und **keine Grundlage** für 4.1. Weder Code noch
Messergebnisse daraus werden übernommen.

## Was am Brainstorming zum Bestand passt

| Annahme | Beleg in V4 | Bewertung |
| --- | --- | --- |
| S3 mit 16 MB Flash und PSRAM | `rotaryknob-s3-ui-core.yaml`: `flash_size: 16MB`, PSRAM aktiv | Bestätigt. |
| Max-Lautstärke pro Kind | „Buddy Lautstärkelimit Tag/Nacht“ (Standard 50 % / 30 %) | Vorhanden, Konzept passt. |
| Kind-Profil | Profile „Buddy · Tag“ und „Buddy · Nacht“ mit Avatar | Vorhanden, Profilkonzept passt. |
| Kinder-UI mit Kacheln und Covern | Orbit-UI mit Medienauswahl und Coveranzeige | Vorhanden, muss nur an den neuen Katalog angebunden werden. |

Nicht im V4-Projekt nachgewiesen und deshalb zuerst zu testen: Radio per UPnP
direkt auf Sonos, Spotify über die Sonos-eigene Anbindung mit `sn`, das nötige
Radio-URL-Format.

## Diskrepanzen

Spalte **Schwere**: **A** = architektonischer Widerspruch, ohne Entscheidung
nicht umsetzbar. **B** = muss im Entwurf gelöst werden. **C** = Detail.

### Architektur und Zuständigkeiten

| ID | Thema | Brainstorming | V4-Bestand | Schwere | Folge / Empfehlung |
| --- | --- | --- | --- | --- | --- |
| D1 | Rolle des zweiten Chips | Klassischer ESP32 in v1 ungenutzt. Alles läuft auf dem S3. | Die Bridge trägt den gesamten Anwendungsverkehr (HA-API, Medienbibliothek, Wetter, Bilder). Invariante: Ein Produkt = S3 + ESP32 mit derselben Version. | A | Beide Wege brauchen unterschiedliche Netzwerkpfade. Vorschlag: Der HA-Weg bleibt auf der Bridge. Der Sonos-Weg und das Webinterface laufen auf dem S3. Die Bridge hat 4 MB Flash und kein PSRAM und ist für TLS, JSON-Suche und Coverbearbeitung zu knapp. |
| D2 | Netzwerkoberfläche des S3 | S3 betreibt Webserver, Sonos-Client und Spotify-Suche. | S3-Netz ist bewusst auf Provisionierung, verschlüsselte Native API und OTA begrenzt (README „Current architecture“). | A | Die 4.1 muss diese Grenze ausdrücklich aufheben und neu absichern. Ohne diese Entscheidung ist das Webinterface auf dem Knob nicht möglich. |
| D3 | Wo die Konfiguration lebt | Auf dem Puck (JSON mit Titel, URI und Cover). | Im HA Config Flow. Gespeichert werden nur MA-URIs als Sichtbarkeitsfilter. „PassionWave does not maintain a second media database“ (`docs/configuration.md`). | A | Das ist der Kernkonflikt aus dem Auftrag. Vorschlag: Der Knob wird die einzige Quelle für Freigaben, Lautsprecher und Profil. HA liest diese Daten und zeigt sie an, besitzt sie aber nicht mehr. Bestehende Freigaben in HA müssen einmalig migriert werden. |
| D4 | Routenwahl | Gibt es nicht (nur Sonos). | Gibt es nicht (nur MA). MA ist die einzige Steuerinstanz. | B | „Für den Kunden unsichtbar“ verlangt eine feste Regel. Vorschlag: Der Weg wird **beim Konfigurieren** pro Ziel festgelegt, nicht pro Wiedergabe, und es gibt keinen stillen Wechsel mitten in der Wiedergabe. In der Kinder-UI ist er nie sichtbar, im Eltern-Webinterface nur als technische Info. |
| D5 | Sonos doppelt sichtbar | Kein Thema. | MA hat einen eigenen Sonos-Provider. Derselbe Raum kann als MA-Player und als direkt gefundener Sonos-Player auftauchen. | B | Zusammenführen über die Sonos-UUID `RINCON_…`. Geprüft (Schritt 12): MA meldet sie als `active_queue`. Pro Raum darf nur ein Weg aktiv steuern. |

### Inhalte, Suche und Konten

| ID | Thema | Brainstorming | V4-Bestand | Schwere | Folge / Empfehlung |
| --- | --- | --- | --- | --- | --- |
| D6 | Freigabemodell | Nur explizit angehakte Inhalte. | Zwei Modi je Kategorie: „nur Freigaben“ oder „alles außer Ausnahmen“. Grundlage ist der MA-Katalog. Gilt für alle Profile einschließlich Buddy. | B | Ohne MA gibt es keinen Gesamtkatalog, also funktioniert „alles außer Ausnahmen“ im Sonos-Weg nicht. Für einheitliche Bedienung „nur Freigaben“ als gemeinsames Modell nehmen. Der Ausnahmemodus bleibt nur für den HA-Weg. |
| D7 | Inhalts-IDs | `spotify:playlist:…` und Stream-URL | MA-URIs (Provider-Präfix, teils nur bibliothekslokal). | B | Neutrale Inhalts-ID einführen (z. B. Spotify-Typ+ID, Radio-ID+URL). Jeder Weg löst sie selbst auf. Bibliothekslokale MA-Einträge lassen sich nicht auf den Sonos-Weg übertragen. |
| D8 | Spotify-Konto | Ein Konto pro Kind, `sn` per Anlernen aus der Sonos-Wiedergabe. | MA spielt mit dem Konto seines Spotify-Providers und streamt selbst zum Player. | A | Zwei verschiedene Kontomodelle. Im HA-Weg hat `sn` keine Bedeutung. Ein Konto pro Kind bräuchte dort eigene MA-Spotify-Provider. Die Kontobindung muss pro Weg definiert werden. |
| D9 | Spotify-Suche und Zugang | Web-API-Suche, Token über eigenen Backend-Proxy (Client-Secret nicht aufs Gerät). | Suche läuft heute nur über MA; das Gerät spricht nie mit Spotify. | A | Im HA-Weg kann die Suche über MA laufen (Bridge → HA → MA-Suche) und braucht keine eigene Spotify-App. Im Sonos-Weg braucht jede Suche eine Spotify-App plus den Proxy aus dem Brainstorming. Die aktuellen Spotify-Bedingungen (Nutzerlimit im Development Mode, Zugang zu von Spotify kuratierten Playlists) vor der Entscheidung in der Spotify-Dokumentation prüfen. |
| D10 | Spotify-Wiedergabe auf Sonos | Hauptweg: UPnP-Warteschlange mit Spotify-Container und `sn`. | Im V4-Projekt nicht vorhanden. Geprüft (Schritte 4, 6, 7): Kontoliste leer, Anlernen über die Sonos-App funktioniert, eigene Playlist mit `sn` spielt (100 Titel, `PLAYING` nach 1,9 s). | A | Höchstes technisches Risiko. Service-ID und Metadaten-Token können regional abweichen (Brainstorming nennt das selbst). Vor jeder weiteren Planung als erster Proof of Concept nachweisen. |
| D11 | Radio-Quellen | Stream-URL und Name von Hand eintragen. | Radio kommt aus den MA-Radioprovidern, eine Suche auf dem Gerät gibt es nicht. | B | Der Auftrag verlangt durchsuchbare Verzeichnisse mit Ein-Klick-Freigabe. Vorschlag: Radio-Browser (offenes Verzeichnis, kein API-Schlüssel) als gemeinsame Quelle für beide Wege, neu implementiert. Im HA-Weg prüfen, ob MA eine direkte Stream-URL abspielt. |
| D12 | Radio-URL-Format | `x-rincon-mp3radio://…` | Geprüft (Schritt 5): direkte HTTPS-/HTTP-URL und Präfix laufen beide, nur das Präfix liefert den Streamtitel. | C | MP3 mit `x-rincon-mp3radio://`, direkte URL als Rückfall. AAC/HLS getrennt prüfen. |
| D13 | Podcasts | Nicht vorgesehen | V4 führt Podcasts als eigene Kategorie. | C | Kategorie beibehalten, für den Sonos-Weg zunächst ausblenden. |

### Gerät, Sicherheit, Betrieb

| ID | Thema | Brainstorming | V4-Bestand | Schwere | Folge / Empfehlung |
| --- | --- | --- | --- | --- | --- |
| D14 | Coverspeicher | Cover lokal in LittleFS. | S3-Partitionstabelle (`factory-s3-partitions.csv`): zwei App-Slots à 7,75 MB plus 444 KB NVS. **Keine Dateisystem-Partition**, die 16 MB sind voll belegt. | A | Für lokale Cover muss die Partitionstabelle geändert werden (kleinere App-Slots). Das geht nicht per OTA, sondern nur per USB-Neuflash. Bestehende Geräte wären betroffen. Alternative: Cover im PSRAM zwischenspeichern und bei Bedarf neu laden. |
| D15 | Profil und Schlafenszeit | Ein Puck = ein Kind, Schlafenszeit als Uhrzeit. | Profile Buddy Tag/Nacht werden **manuell** gewählt. Eine Uhrzeitregel gibt es nicht. Freigaben gelten für alle Profile gleich. | B | Zeitgesteuerten Wechsel ergänzen. Klären, ob Freigaben künftig pro Profil gelten sollen. |
| D16 | Sicherheit Webinterface | PIN | Lebenszyklus mit Factory/Managed und verschlüsselten API-Schlüsseln (`docs/api-security-lifecycle.md`). Kein Webinterface. | B | Ein schreibendes Webinterface ist eine neue Angriffsfläche. Vorschlag: Alpha mit HTTP+PIN nur im LAN, HTTPS als eigenes späteres Gate. |
| D17 | OTA | Eigener Update-Server mit Manifest. | Kunden-OTA beider Chips läuft über die HA-Update-Entität, Veröffentlichung über die Release-Pipeline im Control-Repo. | A, falls Kunden ohne HA Ziel sind | Ohne HA gibt es heute kein Kunden-OTA. Ein eigenständiger Update-Weg für beide Chips wäre nötig. |
| D18 | Ersteinrichtung | Access Point und Captive Portal | Web-Installer und Kopplung über HA-Discovery (beta.5). Captive Portal nur zur Wiederherstellung. | B, falls Kunden ohne HA Ziel sind | Ohne HA braucht es eine eigene Einrichtung. Das Captive Portal existiert, ist aber nicht der Hauptweg. |
| D19 | Code-Basis | ESP-IDF-Module (HTTP-Server, LittleFS, `esp_https_ota`) | ESPHome-YAML mit eigenen C++-Komponenten. | B | Die neuen Module als ESPHome-Komponenten umsetzen, nicht als eigenständiges ESP-IDF-Projekt. |
| D20 | Recht | Vor Markteintritt prüfen | Kein Sonos-Direktweg, daher bisher kein Thema. | A, für Verkauf | UPnP-Steuerung ist von Sonos nicht offiziell unterstützt, Spotify-Bedingungen für ein verkauftes Produkt sind offen. Für Alpha und Pilot nicht blockierend, vor Verkauf zwingend. |

## Vorgeschlagene Zielarchitektur 4.1

```
Eltern-Browser ──HTTP──► S3: Webinterface
                           │
                           ├─ Katalog (einzige Quelle: Freigaben, Profil, Ziel)
                           ├─ Suche ─┬─ Radio-Browser (beide Wege)
                           │         ├─ Spotify Web API (Sonos-Weg, Zugang offen: D9)
                           │         └─ MA-Suche über Bridge/HA (HA-Weg)
                           │
Kind (Knopf/Touch) ──► S3: MediaRouter (Weg pro Ziel festgelegt)
                           ├─ Sonos-Weg: SSDP + UPnP/SOAP vom S3 ──► Sonos
                           └─ HA-Weg:    UART ► Bridge ► HA ► MA  ──► Player
```

Die Kinder-UI und das Webinterface sprechen nur mit Katalog und MediaRouter.
Welcher Weg dahinter liegt, sehen sie nicht.

## Entscheidungen des Produkteigentümers (4. Dezember 2026)

| Nr. | Frage | Entscheidung | Folge für 4.1 |
| --- | --- | --- | --- |
| E1 | Laufen Webinterface und Sonos-Client auf dem S3 (hebt die V4-Netzwerkgrenze auf, D1/D2)? | **Ja** | S3 erhält eigene Anwendungs-Netzwerkdienste. Die Bridge bleibt für den HA-Weg zuständig. |
| E2 | Wird der Knob die einzige Quelle für Freigaben, und HA nur noch Anzeige (D3)? | **Ja** | Katalog auf dem Knob. Die HA-Freigabeliste wird einmalig migriert und danach nur gespiegelt. |
| E3 | Sollen Kunden ganz ohne HA Ziel der 4.1 sein (D17/D18)? | **Ja** | OTA und Ersteinrichtung ohne HA gehören zum Umfang der 4.1 (Schritte A7, A8). |
| E4 | Spotify auf Sonos über UPnP mit `sn` verfolgen (D10)? | **Spotify muss über Music Assistant und über Sonos spielbar sein.** | Beide Wege sind Pflicht. Kein Rückfall auf „nur Radio“. Scheitert der `sn`-Weg im Proof of Concept, wird ein anderer Sonos-Weg für Spotify gesucht, statt den Umfang zu kürzen. |
| E5 | Spotify-Zugang für die Suche (D9)? | **Ja, direkter Spotify-Zugang für die Suche.** | Der Knob sucht direkt über die Spotify Web API, auf beiden Wegen gleich. Damit gibt es eine Suche und eine Trefferliste für beide Wege, auch einzelne Titel. Offen bleibt die Tokenbeschaffung (siehe unten). |
| E6 | Partitionstabelle für lokale Cover ändern (D14)? | **Nein.** Zuerst Cover im PSRAM zwischenspeichern. | Partitionstabelle bleibt, OTA-Kompatibilität bleibt erhalten. Cover werden nach Neustart neu geladen. |
| E7 | Ziel-Lautsprecher ist Mitglied einer Sonos-Gruppe (Befund Schritt 9)? | **Herauslösen** | Vor jedem Abspielen prüft der Sonos-Client die Gruppe. Folgt das Ziel einem Koordinator, wird nur das Ziel per `BecomeCoordinatorOfStandaloneGroup` herausgelöst. Andere Räume bleiben unverändert. |

### Folgefrage zu E5: Herkunft des Spotify-Tokens

Für die Suche braucht der Knob ein Zugriffstoken. Der Client-Credentials-Weg
braucht das Client-Secret der Spotify-App, das laut Brainstorming nicht im
Klartext auf das Gerät gehört.

- **Alpha:** Client-ID und Secret einer eigenen Entwickler-App werden im
  Eltern-Webinterface eingetragen und nur im NVS des Geräts gespeichert. Das ist
  ausdrücklich ein Laborweg.
- **Produkt:** Ein kleiner Token-Proxy liefert kurzlebige Tokens. Er wird vor
  dem Pilotbetrieb entschieden und gebaut.

### Folge aus E4: Spotify im HA-Weg

Für den Spotify-Treffer aus der direkten Suche muss MA dieselbe Spotify-ID
abspielen. Geprüft in Schritt 12: `music_assistant.play_media` mit
`spotify:playlist:<id>` spielt über den MA-Spotify-Provider. Damit wird die neutrale Inhalts-ID aus D7 zur
Spotify-URI selbst, die beide Wege direkt verstehen.

## Vorgeschlagene Schritte für 4.1-alpha

| Schritt | Inhalt | Nachweis |
| --- | --- | --- |
| A1 | Proof of Concept vom Mac aus: Sonos finden, Radio-Stream und Spotify-Playlist mit `sn` auf einem Sonos im Heimnetz abspielen. Zusätzlich dieselbe Spotify-URI über MA abspielen. | Hörbar, Rücklesen per `GetPositionInfo` bzw. MA-Playerstatus |
| A2 | Sonos-Client als ESPHome-Komponente auf dem S3: Discovery, Radio, Spotify, Lautstärke mit Limit | Radio und Spotify vom Knob hörbar |
| A3 | Katalogformat mit Spotify-URI bzw. Radio-ID als Inhalts-ID, Migration aus der HA-Freigabeliste | Integrationstests |
| A4 | Webinterface auf dem S3: Lautsprecherwahl (Sonos und MA-Player zusammengeführt), Radio-Browser-Suche, Freigabe mit einem Klick | Browser-Abnahme |
| A5 | Direkte Spotify-Suche über die Web API für beide Wege, Cover im PSRAM | Treffer mit einem Klick freigegeben und auf beiden Wegen abgespielt |
| A6 | MediaRouter in der Kinder-UI, Weg pro Ziel festgelegt | Gleiche Bedienung auf beiden Wegen |
| A7 | Ersteinrichtung ohne HA: WLAN über Captive Portal, danach Webinterface | Neues Gerät ohne HA in Betrieb genommen |
| A8 | OTA ohne HA für beide Chips: Manifest-Abfrage, Pair-Update, Rollback | Update und Rollback ohne HA am Gerät |

Stand 5. Dezember 2026:

- **A1 abgeschlossen.**
- **A2 abgeschlossen** auf dem USB-Testgerät (`hil-sonos-s3.yaml`, Ziel
  Roam 2): Radio, Spotify mit Schnellstart, Lautstärke mit Rücklesen in
  2-%-Schritten, Pause (auch während des Anhängens), Weiter/Zurück. Das
  Profil-Lautstärkelimit greift für Knob-Befehle. Eine lautere Einstellung aus
  der Sonos-App regelt der Knob noch nicht herunter.
- **A3 bis A8 umgesetzt** (Schritt 20): Katalog und Migration, Webinterface,
  Betriebsarten, QR-Einrichtung, Update ohne HA, Website. Offen sind die
  hörbare Abnahme, der Music-Assistant-Betrieb am Testgerät und die
  Veröffentlichung.

## Umsetzungsplan 4.1 (5. Dezember 2026)

Auftrag des Produkteigentümers: beide Betriebsarten lauffähig, Einrichtung und
Betrieb so einfach wie möglich, QR-Code auf dem Knob führt in die
Konfiguration, Flashen über die Website, Kundendoku auf der Website.

Entscheidungen (5.12.):

| Nr. | Frage | Entscheidung |
| --- | --- | --- |
| E8 | Ausnahmemodus „alles außer Ausnahmen“ | Entfällt. Die Migration übernimmt ihn einmalig als feste Liste. |
| E9 | Playlists ohne Spotify-Zuordnung | Bleiben als Einträge nur für den HA-Weg (`ma:`-ID, `routes: ["ma"]`). |
| E10 | Eine oder zwei Firmwares | **Eine Firmware**, zwei Betriebsarten, gewählt im Webinterface: **„Sonos Direkt“** (ohne Home Assistant) und **„Music Assistant“** (mit Home Assistant). |

Bausteine:

| Schritt | Umsetzung |
| --- | --- |
| A3 | `pw_catalog_core.h` (IDs, Regeln, Host-Test), `pw_catalog.h` (NVS, JSON, Picker), `custom_components/passion_wave/catalog.py` (Referenz und Migration), gemeinsame Beispieldateien in `tests/fixtures/catalog/`. |
| A4 | Webinterface auf dem S3 über ESPHome `web_server_base`, eigene Oberfläche im Orbit-Stil (`web/`, per Skript in einen Header gepackt). PIN-Schutz. Radio-Suche läuft im Browser der Eltern direkt gegen Radio-Browser, der Knob speichert nur das Ergebnis. |
| A5 | Spotify: Link einfügen (immer möglich) und Suche im Browser. Das Spotify-Token holt eine Rückrufseite auf der Website per PKCE. Kein Client-Secret auf Gerät oder Website. |
| A6 | Betriebsart im NVS: „Sonos Direkt“ installiert den Sonos-Weg, „Music Assistant“ spielt über Bridge, HA und MA. Der Katalog speist in beiden Fällen den Picker. |
| A7 | Website flasht den S3 und richtet das WLAN per Improv ein. Danach zeigt der Knob einen QR-Code mit seiner Adresse. Die Bridge wird nur für „Music Assistant“ geflasht. |
| A8 | Update ohne HA: Der Knob prüft das Website-Manifest (`update.http_request`), das Webinterface startet das Update. |
| HA | Die Integration migriert die alte Freigabeliste einmalig (MA-Client löst Spotify-IDs auf), schickt den Katalog per ESPHome-Aktion an den S3 und zeigt ihn danach nur noch an. |

Fortschritt und Nachweise je Schritt stehen im
[Fortschrittsprotokoll](v41-progress-log.md).
