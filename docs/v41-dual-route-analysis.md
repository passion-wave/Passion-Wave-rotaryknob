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

Dieses Dokument bewertet das Brainstorming gegen den Bestand und benennt die
Widersprüche. Es enthält noch keine Implementierung.

## Geprüfte Grundlagen

| Quelle | Stand | Kernaussage |
| --- | --- | --- |
| **V4**: `Passion-Wave-rotaryknob` | `4.0.0-beta.5`, Branch `codex/v4-onboarding-pair` | ESPHome, zwei Chips. S3 für UI, klassischer ESP32 („Bridge“) für alle Anwendungsdaten. HA-Integration `passion_wave` mit Config Flow. MA liefert Bibliothek und Wiedergabe. |
| **Spotify-Edition**: `Passion-Wave-rotaryknob-spotify` | `0.1.0-dev.22`, Branch `codex/standalone-native-foundation` | Eigenständiges ESP-IDF-Projekt ohne HA/MA. Webinterface auf dem S3, Spotify-Web-API mit Token auf dem Gerät, Radio-Browser-Suche, Sonos-Radio per UPnP am Mac nachgewiesen. |
| **Brainstorming** | 4. Dezember 2026 | Sonos-only per UPnP, Spotify über die Sonos-eigene Anbindung mit Kontokennung `sn`, Webinterface und Kataloge auf dem Puck. |

Wichtig: Die Spotify-Edition ist bereits ein ausgearbeiteter Standalone-Ansatz.
Ihre Befunde widerlegen oder bestätigen mehrere Annahmen des Brainstormings.
Das Brainstorming erwähnt sie nicht.

## Was am Brainstorming plausibel ist

| Annahme | Beleg im Bestand | Bewertung |
| --- | --- | --- |
| S3 mit 16 MB Flash und 8 MB PSRAM | Spotify-Edition hat S3 rev0.2 mit 16 MiB/8 MiB identifiziert. V4 baut mit `flash_size: 16MB` und PSRAM. | Bestätigt. |
| Radio per UPnP direkt auf Sonos | Spotify-Edition, 5.10.2026: `SetAVTransportURI` + `Play` am Sonos Roam 2 hörbar bestätigt. Kein Proxy beteiligt. | Bestätigt, aber nur vom Mac aus, noch nicht vom Knob. |
| Spotify nicht per Spotify Connect, sondern über die Sonos-eigene Anbindung | Spotify-Edition: Am Roam meldet die Web API `is_restricted=true`, und das Gerät hat keine adressierbare ID. Ein so markiertes Gerät nimmt keine Web-API-Befehle an. | **Stützt** den Brainstorming-Ansatz. Connect ist für Sonos in dieser Konstellation nicht steuerbar. |
| Max-Lautstärke pro Kind | V4 hat „Buddy Lautstärkelimit Tag/Nacht“ (Standard 50 % / 30 %). | Vorhanden, Konzept passt. |
| Ein Konto spielt nur einmal gleichzeitig | Spotify-Grundregel | Plausibel. |

## Diskrepanzen

Spalte **Schwere**: **A** = architektonischer Widerspruch, ohne Entscheidung
nicht umsetzbar. **B** = muss im Entwurf gelöst werden. **C** = Detail.

### Architektur und Zuständigkeiten

| ID | Thema | Brainstorming | Bestand | Schwere | Folge / Empfehlung |
| --- | --- | --- | --- | --- | --- |
| D1 | Rolle des zweiten Chips | Klassischer ESP32 in v1 ungenutzt. Alles läuft auf dem S3. | V4: Die Bridge trägt den gesamten Anwendungsverkehr (HA-API, Medienbibliothek, Wetter, Bilder). Invariante: Ein Produkt = S3 + ESP32 mit derselben Version. | A | Beide Wege brauchen unterschiedliche Netzwerkpfade. Vorschlag: Der HA-Weg bleibt auf der Bridge. Der Sonos-Weg und das Webinterface laufen auf dem S3. Die Bridge (4 MB Flash, kein PSRAM) ist für TLS, JSON-Suche und Coverbearbeitung zu knapp. Die Spotify-Edition musste schon auf dem S3 HTTPS-Puffer ins PSRAM verlegen. |
| D2 | Netzwerkoberfläche des S3 | S3 betreibt Webserver, Sonos-Client und Spotify-Suche. | V4: S3-Netz ist bewusst auf Provisionierung, verschlüsselte Native API und OTA begrenzt (README „Current architecture“). | A | Die 4.1 muss diese Grenze ausdrücklich aufheben und neu absichern. Ohne diese Entscheidung ist das Webinterface auf dem Knob nicht möglich. |
| D3 | Wo die Konfiguration lebt | Auf dem Puck (JSON mit Titel, URI und Cover). | V4: Im HA Config Flow. Gespeichert werden nur MA-URIs als Sichtbarkeitsfilter. „PassionWave does not maintain a second media database“ (`docs/configuration.md`). | A | Das ist der Kernkonflikt aus dem Auftrag. Vorschlag: Der Knob wird die einzige Quelle für Freigaben, Lautsprecher und Profil. HA liest diese Daten und zeigt sie an, besitzt sie aber nicht mehr. Bestehende Freigaben in HA müssen einmalig migriert werden. |
| D4 | Routenwahl | Gibt es nicht (nur Sonos). | Spotify-Edition: genau eine Steuerinstanz pro Sitzung, kein stiller Fallback, keine Zuordnung nur über Namen. | B | „Für den Kunden unsichtbar“ und „kein stiller Fallback“ widersprechen sich nur scheinbar. Vorschlag: Der Weg wird **beim Konfigurieren** pro Ziel festgelegt, nicht pro Wiedergabe. In der Kinder-UI ist er nie sichtbar, im Eltern-Webinterface nur als technische Info. |
| D5 | Sonos doppelt sichtbar | Kein Thema. | MA hat einen eigenen Sonos-Provider. Derselbe Raum kann als MA-Player und als direkt gefundener Sonos-Player auftauchen. | B | Zusammenführen über die Sonos-UUID `RINCON_…` (in der MA-Player-ID enthalten, zu prüfen). Pro Raum darf nur ein Weg aktiv steuern. |

### Inhalte, Suche und Konten

| ID | Thema | Brainstorming | Bestand | Schwere | Folge / Empfehlung |
| --- | --- | --- | --- | --- | --- |
| D6 | Freigabemodell | Nur explizit angehakte Inhalte. | V4: Zwei Modi je Kategorie: „nur Freigaben“ oder „alles außer Ausnahmen“. Grundlage ist der MA-Katalog. Gilt für alle Profile einschließlich Buddy. | B | Ohne HA gibt es keinen Gesamtkatalog, also funktioniert „alles außer Ausnahmen“ nicht. Für einheitliche Bedienung „nur Freigaben“ als gemeinsames Modell nehmen. Der Ausnahmemodus bleibt nur für den HA-Weg. |
| D7 | Inhalts-IDs | `spotify:playlist:…` und Stream-URL | V4: MA-URIs (Provider-Präfix, teils nur bibliothekslokal). Spotify-Edition: Spotify-URIs und Radio-Browser-`stationuuid`. | B | Neutrale Inhalts-ID einführen (z. B. Spotify-Typ+ID, Radio-UUID+URL). Jeder Weg löst sie selbst auf. Bibliothekslokale MA-Einträge lassen sich nicht auf den Sonos-Weg übertragen. |
| D8 | Spotify-Konto | Ein Konto pro Kind, `sn` per Anlernen aus der Sonos-Wiedergabe. | V4/MA: MA streamt mit dem Konto seines Spotify-Providers selbst zum Player. Spotify-Edition: Benutzertoken auf dem Knob für Connect. | A | Drei verschiedene Kontomodelle. Im HA-Weg hat `sn` keine Bedeutung. Ein Konto pro Kind bräuchte dort eigene MA-Spotify-Provider. Kontobindung muss pro Weg definiert werden. |
| D9 | Spotify-Suche und Zugang | Web-API-Suche, Token über eigenen Backend-Proxy (Client-Secret nicht aufs Gerät). | Spotify-Edition: PKCE-Benutzertoken auf dem Knob, kein eigener Tokenserver (später um DNS-/Zertifikatsdienste ergänzt). Development Mode: höchstens fünf Nutzer je App. Erweiterte Quoten sind ein eigenes Zulassungsverfahren. | A | Im HA-Weg kann die Suche über MA laufen (Bridge → HA → MA-Suche) und braucht keine eigene Spotify-App. Im Sonos-Weg braucht jede Suche eine Spotify-App. Für ein verkauftes Produkt reicht der Development Mode nicht. Zusätzlich prüfen: Seit Ende 2024 sperrt Spotify für neue Apps nach meinem Kenntnisstand von Spotify selbst kuratierte Playlists. Viele „Hörspiel“-Playlists wären betroffen, Alben nicht. |
| D10 | Spotify-Wiedergabe auf Sonos | Hauptweg: UPnP-Warteschlange mit Spotify-Container und `sn`. | Spotify-Edition: bewusst ausgeschlossen („keine Umgehung“, Vertriebsrechte für lokale Sonos-Wege offen). Weder Knob noch Mac haben diesen Weg bisher getestet, nur Radio. | A | Höchstes technisches Risiko. Service-ID und Metadaten-Token sind regionsabhängig. Vor jeder weiteren Planung als erster Proof of Concept am Roam 2 nachweisen. |
| D11 | Radio-Quellen | Stream-URL und Name von Hand eintragen. | Spotify-Edition: Radio-Browser-Suche, Prüfung des Streams vor dem Speichern, zwölf Münchner Voreinstellungen. V4: Radio über MA-Provider. | B | Der Auftrag verlangt durchsuchbare Verzeichnisse. Radio-Browser (offen, ohne Schlüssel) als gemeinsame Quelle für beide Wege nehmen. Code aus der Spotify-Edition übernehmen. Im HA-Weg prüfen, ob MA eine direkte Stream-URL abspielt. |
| D12 | Radio-URL-Format | `x-rincon-mp3radio://…` | Am Roam 2 funktionierte die HTTPS-URL unverändert. | C | Zuerst die direkte URL versuchen, `x-rincon-mp3radio:` nur als Rückfall. HLS/AAC getrennt prüfen. |
| D13 | Podcasts | Nicht vorgesehen | V4 und Spotify-Edition führen Podcasts als eigene Kategorie. | C | Kategorie beibehalten, für den Sonos-Weg zunächst ausblenden. |

### Gerät, Sicherheit, Betrieb

| ID | Thema | Brainstorming | Bestand | Schwere | Folge / Empfehlung |
| --- | --- | --- | --- | --- | --- |
| D14 | Coverspeicher | Cover lokal in LittleFS. | S3-Partitionstabelle: zwei App-Slots à 7,75 MB plus 444 KB NVS. **Keine Dateisystem-Partition**, die 16 MB sind voll belegt. | A | Für lokale Cover muss die Partitionstabelle geändert werden (kleinere App-Slots). Das geht nicht per OTA, sondern nur per USB-Neuflash. Bestehende Geräte wären betroffen. Alternative: Cover im PSRAM zwischenspeichern und bei Bedarf neu laden. |
| D15 | Profil und Schlafenszeit | Ein Puck = ein Kind, Schlafenszeit als Uhrzeit. | V4: Profile Buddy Tag/Nacht werden **manuell** gewählt. Eine Uhrzeitregel gibt es nicht. Freigaben gelten für alle Profile gleich. | B | Zeitgesteuerten Wechsel ergänzen. Klären, ob Freigaben künftig pro Profil gelten sollen. |
| D16 | Sicherheit Webinterface | PIN | V4: Lebenszyklus mit Factory/Managed und verschlüsselten API-Schlüsseln. Spotify-Edition: HTTPS mit Zertifikat pro Gerät. Abnahme M0 ist am iPhone gescheitert (Heimrouter löst den Namen nicht auf). | B | HTTP+PIN ist schwächer als die frühere Entscheidung Q02 (sicherer Schreibzugriff im Heimnetz). Vorschlag: Alpha mit HTTP+PIN nur im LAN, HTTPS als eigenes späteres Gate. |
| D17 | OTA | Eigener Update-Server mit Manifest. | V4: Kunden-OTA beider Chips läuft über die HA-Update-Entität, Veröffentlichung über die Release-Pipeline im Control-Repo. | A, falls Kunden ohne HA Ziel sind | Ohne HA gibt es heute kein Kunden-OTA. Ein eigenständiger Update-Weg für beide Chips wäre nötig. |
| D18 | Ersteinrichtung | Access Point und Captive Portal | V4: Web-Installer und Kopplung über HA-Discovery (beta.5). Captive Portal nur zur Wiederherstellung. | B, falls Kunden ohne HA Ziel sind | Ohne HA braucht es eine eigene Einrichtung. Das Captive Portal existiert, ist aber nicht der Hauptweg. |
| D19 | Code-Basis | ESP-IDF-Module | V4: ESPHome-YAML mit C++-Komponenten. Spotify-Edition: natives ESP-IDF mit eigener Historie. | B | Übernahme aus der Spotify-Edition als ESPHome-Komponenten (Radio-Browser, Streamprüfung, Webinterface). Keine Zusammenführung der Repositories. |
| D20 | Recht | Vor Markteintritt prüfen | Spotify-Edition: Gates G0 (Spotify-Produktfreigabe) und S0-LAN (Sonos-Lizenz für Vertrieb) offen. | A, für Verkauf | Für Alpha und Pilot nicht blockierend. Vor Verkauf zwingend. |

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
| E5 | Spotify-Zugang für die Suche im Sonos-Weg: eigene App mit Proxy oder PKCE auf dem Gerät (D9)? | Für die Alpha die vorhandene Lab-App im Development Mode, Produktweg später klären. |
| E6 | Partitionstabelle für lokale Cover ändern, mit USB-Neuflash (D14)? | Nein. Zuerst Cover im PSRAM zwischenspeichern. |

## Vorgeschlagene Schritte für 4.1-alpha

| Schritt | Inhalt | Nachweis |
| --- | --- | --- |
| A1 | Proof of Concept Sonos vom Mac: Spotify-Playlist mit `sn` und Radio-Browser-Sender auf dem Roam 2 | Hörbar, Rücklesen per `GetPositionInfo` |
| A2 | Sonos-Client als ESPHome-Komponente auf dem S3: Discovery, Radio, Lautstärke mit Limit | Radio vom Knob hörbar |
| A3 | Katalogformat und neutrale Inhalts-ID, Migration aus der HA-Freigabeliste | Integrationstests |
| A4 | Webinterface auf dem S3: Lautsprecherwahl (Sonos und MA-Player zusammengeführt), Radio-Browser-Suche, Freigabe mit einem Klick | Browser-Abnahme |
| A5 | Spotify-Suche: MA-Suche im HA-Weg, Web API im Sonos-Weg | Treffer mit einem Klick freigegeben und abgespielt |
| A6 | MediaRouter in der Kinder-UI, Weg pro Ziel festgelegt | Gleiche Bedienung auf beiden Wegen |

Fortschritt und Nachweise je Schritt stehen im
[Fortschrittsprotokoll](v41-progress-log.md).
