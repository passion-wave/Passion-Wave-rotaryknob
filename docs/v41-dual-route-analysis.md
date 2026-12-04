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
| D5 | Sonos doppelt sichtbar | Kein Thema. | MA hat einen eigenen Sonos-Provider. Derselbe Raum kann als MA-Player und als direkt gefundener Sonos-Player auftauchen. | B | Zusammenführen über die Sonos-UUID `RINCON_…` (ob sie in der MA-Player-ID steckt, ist zu prüfen). Pro Raum darf nur ein Weg aktiv steuern. |

### Inhalte, Suche und Konten

| ID | Thema | Brainstorming | V4-Bestand | Schwere | Folge / Empfehlung |
| --- | --- | --- | --- | --- | --- |
| D6 | Freigabemodell | Nur explizit angehakte Inhalte. | Zwei Modi je Kategorie: „nur Freigaben“ oder „alles außer Ausnahmen“. Grundlage ist der MA-Katalog. Gilt für alle Profile einschließlich Buddy. | B | Ohne MA gibt es keinen Gesamtkatalog, also funktioniert „alles außer Ausnahmen“ im Sonos-Weg nicht. Für einheitliche Bedienung „nur Freigaben“ als gemeinsames Modell nehmen. Der Ausnahmemodus bleibt nur für den HA-Weg. |
| D7 | Inhalts-IDs | `spotify:playlist:…` und Stream-URL | MA-URIs (Provider-Präfix, teils nur bibliothekslokal). | B | Neutrale Inhalts-ID einführen (z. B. Spotify-Typ+ID, Radio-ID+URL). Jeder Weg löst sie selbst auf. Bibliothekslokale MA-Einträge lassen sich nicht auf den Sonos-Weg übertragen. |
| D8 | Spotify-Konto | Ein Konto pro Kind, `sn` per Anlernen aus der Sonos-Wiedergabe. | MA spielt mit dem Konto seines Spotify-Providers und streamt selbst zum Player. | A | Zwei verschiedene Kontomodelle. Im HA-Weg hat `sn` keine Bedeutung. Ein Konto pro Kind bräuchte dort eigene MA-Spotify-Provider. Die Kontobindung muss pro Weg definiert werden. |
| D9 | Spotify-Suche und Zugang | Web-API-Suche, Token über eigenen Backend-Proxy (Client-Secret nicht aufs Gerät). | Suche läuft heute nur über MA; das Gerät spricht nie mit Spotify. | A | Im HA-Weg kann die Suche über MA laufen (Bridge → HA → MA-Suche) und braucht keine eigene Spotify-App. Im Sonos-Weg braucht jede Suche eine Spotify-App plus den Proxy aus dem Brainstorming. Die aktuellen Spotify-Bedingungen (Nutzerlimit im Development Mode, Zugang zu von Spotify kuratierten Playlists) vor der Entscheidung in der Spotify-Dokumentation prüfen. |
| D10 | Spotify-Wiedergabe auf Sonos | Hauptweg: UPnP-Warteschlange mit Spotify-Container und `sn`. | Im V4-Projekt nicht vorhanden und nicht getestet. | A | Höchstes technisches Risiko. Service-ID und Metadaten-Token können regional abweichen (Brainstorming nennt das selbst). Vor jeder weiteren Planung als erster Proof of Concept nachweisen. |
| D11 | Radio-Quellen | Stream-URL und Name von Hand eintragen. | Radio kommt aus den MA-Radioprovidern, eine Suche auf dem Gerät gibt es nicht. | B | Der Auftrag verlangt durchsuchbare Verzeichnisse mit Ein-Klick-Freigabe. Vorschlag: Radio-Browser (offenes Verzeichnis, kein API-Schlüssel) als gemeinsame Quelle für beide Wege, neu implementiert. Im HA-Weg prüfen, ob MA eine direkte Stream-URL abspielt. |
| D12 | Radio-URL-Format | `x-rincon-mp3radio://…` | Kein Sonos-Direktweg vorhanden. | C | Im Proof of Concept sowohl die direkte URL als auch `x-rincon-mp3radio:` testen. HLS/AAC getrennt prüfen. |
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

## Entscheidungen des Produkteigentümers

Diese Punkte bestimmen die Umsetzung. Ohne sie beginnt keine Implementierung.

| Nr. | Frage | Empfehlung |
| --- | --- | --- |
| E1 | Laufen Webinterface und Sonos-Client auf dem S3 (hebt die V4-Netzwerkgrenze auf, D1/D2)? | Ja |
| E2 | Wird der Knob die einzige Quelle für Freigaben, und HA nur noch Anzeige (D3)? | Ja, mit einmaliger Migration |
| E3 | Sollen Kunden ganz ohne HA Ziel der 4.1 sein? Dann gehören OTA und Einrichtung ohne HA dazu (D17/D18). | Erst für 4.2. Die 4.1 setzt HA für OTA voraus. |
| E4 | Spotify auf Sonos über UPnP mit `sn` trotz offizieller Nichtunterstützung verfolgen (D10)? | Ja, aber zuerst ein Proof of Concept. Bei Fehlschlag nur Radio im Sonos-Weg. |
| E5 | Spotify-Zugang für die Suche im Sonos-Weg: eigene Spotify-App mit Token-Proxy wie im Brainstorming (D9)? | Ja für die Alpha, Produktfreigabe bei Spotify vor Verkauf klären. |
| E6 | Partitionstabelle für lokale Cover ändern, mit USB-Neuflash (D14)? | Nein. Zuerst Cover im PSRAM zwischenspeichern. |

## Vorgeschlagene Schritte für 4.1-alpha

| Schritt | Inhalt | Nachweis |
| --- | --- | --- |
| A1 | Proof of Concept vom Mac aus: Sonos finden, Radio-Stream und Spotify-Playlist mit `sn` auf einem Sonos im Heimnetz abspielen | Hörbar, Rücklesen per `GetPositionInfo` |
| A2 | Sonos-Client als ESPHome-Komponente auf dem S3: Discovery, Radio, Lautstärke mit Limit | Radio vom Knob hörbar |
| A3 | Katalogformat und neutrale Inhalts-ID, Migration aus der HA-Freigabeliste | Integrationstests |
| A4 | Webinterface auf dem S3: Lautsprecherwahl (Sonos und MA-Player zusammengeführt), Radio-Browser-Suche, Freigabe mit einem Klick | Browser-Abnahme |
| A5 | Spotify-Suche: MA-Suche im HA-Weg, Web API im Sonos-Weg | Treffer mit einem Klick freigegeben und abgespielt |
| A6 | MediaRouter in der Kinder-UI, Weg pro Ziel festgelegt | Gleiche Bedienung auf beiden Wegen |

Fortschritt und Nachweise je Schritt stehen im
[Fortschrittsprotokoll](v41-progress-log.md).
