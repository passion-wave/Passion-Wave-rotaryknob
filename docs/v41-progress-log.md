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
- Abgleich mit V4 (`4.0.0-beta.5`), ursprünglich zusätzlich mit dem Repository
  `Passion-Wave-rotaryknob-spotify` (in Schritt 2 entfernt):
  [v41-dual-route-analysis.md](v41-dual-route-analysis.md). 20 Diskrepanzen,
  davon 9 mit Schwere A (zwei nur bedingt), dazu sechs offene Entscheidungen E1–E6.
- Wichtigste Befunde: Konfigurationshoheit liegt heute in HA (D3). Der S3 hat
  keine Anwendungs-Netzwerkoberfläche (D2) und keine Dateisystem-Partition
  (D14). Spotify über Sonos mit `sn` ist bisher nirgends getestet (D10).
- Nächster Schritt: Entscheidungen E1–E6, dann Proof of Concept A1.

## 2026-12-04 · Schritt 2: Grundlage korrigiert

- Der Produkteigentümer stellt klar: `Passion-Wave-rotaryknob-spotify` ist ein
  altes Projekt und wird ignoriert. Grundlage ist allein dieses Repository.
- Verifiziert: `codex/v4-onboarding-pair` (`1849985`, `4.0.0-beta.5`) ist der
  neueste 4.0-Stand, lokal gleich `origin`. Er enthält alle älteren V4-Branches
  (`v4-hil`, `v4-orbit-ui`, `v4-wohnzimmer`, `wohnzimmer-4.0.0-beta.4`).
- Analyse ohne das alte Repository neu geschrieben. Entfernt wurden die
  daraus stammenden Belege (Sonos-Radiotest am Roam 2, Spotify-Connect-Befund,
  Spotify-Quotenangaben, HTTPS-Onboarding, Code-Übernahme). Diese Punkte sind
  jetzt als „im V4-Projekt nicht nachgewiesen“ geführt und gehören in den
  Proof of Concept A1. Anzahl und Schwere der Diskrepanzen bleiben gleich.

## 2026-12-04 · Schritt 3: Entscheidungen E1–E6

- Basis bestätigt: `4.0.0-beta.5`. Nicht committete Änderungen in anderen
  Worktrees bleiben unberücksichtigt.
- E1, E2, E3: Ja. Damit gehören Ersteinrichtung und OTA ohne HA zur 4.1
  (neue Schritte A7, A8).
- E4: Spotify muss über MA **und** über Sonos spielbar sein. Kein Rückfall auf
  „nur Radio“.
- E5: Direkter Spotify-Zugang für die Suche, auf beiden Wegen gleich. Tokenweg:
  Alpha mit eigener Entwickler-App im Geräte-NVS, Produkt mit Token-Proxy.
- E6: Partitionstabelle bleibt, Cover im PSRAM.
- Details: [Analyse, Abschnitt Entscheidungen](v41-dual-route-analysis.md#entscheidungen-des-produkteigentümers-4-dezember-2026).

## 2026-12-04 · Schritt 4: A1 Teil 1 – Sonos lesend geprüft

Nur lesende Abfragen vom Mac (SSDP, Gerätebeschreibung, `GetTransportInfo`,
`GetPositionInfo`, `GetMediaInfo`, `GetVolume`, `ListAvailableServices`,
`/status/accounts`). Keine Wiedergabe- oder Lautstärkebefehle gesendet.

| Prüfung | Ergebnis | Bedeutung für 4.1 |
| --- | --- | --- |
| Discovery | Zwei Geräte per SSDP gefunden (Roam 2, Move 2), Sonos-Software 98.0. Status ohne Anmeldung lesbar. | Discovery und Statusabfrage vom S3 aus sind technisch möglich. |
| Spotify-Dienst | Spotify ist Dienst-ID 9, Diensttyp damit 2311 (Wert für Europa). | Der Diensttyp wird zur Laufzeit aus `ListAvailableServices` gelesen, nicht fest eingetragen. |
| Kontoliste | `/status/accounts` antwortet, ist aber leer. | Die Brainstorming-Alternative „Kontoliste auslesen“ entfällt. Anlernen ist der einzige Weg zur `sn`. |
| Laufende Spotify-Quelle | Eine über die **Spotify-App** gestartete Wiedergabe erscheint als `x-sonos-vli:…,spotify:…` (Spotify Connect) **ohne** `sn`. | Beim Anlernen muss in der **Sonos-App** abgespielt werden. Das Webinterface muss das klar sagen und eine `x-sonos-vli`-Quelle als „falsche App“ erkennen. |

Offen für A1 Teil 2: Radio-Stream und Spotify-Playlist mit `sn` schreibend auf
einem Sonos abspielen, dieselbe Spotify-URI über MA abspielen.

## 2026-12-04 · Schritt 5: A1 Teil 2 – Radio auf Sonos abgespielt

Freigegeben vom Produkteigentümer. Ziel: Sonos Roam 2 (allein in seiner
Gruppe, Koordinator), Lautstärke für den Test auf 12 begrenzt. Sender aus dem
Radio-Browser-Verzeichnis (Suche „teddy“, Land DE), also derselbe Weg wie später
im Webinterface. Skript: `tools/sonos_poc/sonos_radio_test.py <sonos-ip>`.

| Variante | Sender | Befehle angenommen | `PLAYING` nach | Position läuft | Sendername in Sonos | Streamtitel |
| --- | --- | --- | --- | --- | --- | --- |
| HTTPS-URL direkt | Radio Teddy Classics | 55 ms | 0,9 s | ja | ja (aus unseren Metadaten) | nein |
| HTTP mit `x-rincon-mp3radio://` | Radio Teddy Kinder Disco | 1.315 ms | 4,0 s | ja | ja | **ja** |
| HTTP-URL direkt | Radio Teddy Kinder Disco | 317 ms | 2,5 s | ja | ja | nein |

- Wiederherstellung per Rücklesen bestätigt: Zustand, Lautstärke, Stummschaltung,
  Quell-URI und Metadaten exakt wie vorher.
- Folgerung für den Sonos-Client: MP3-Streams mit `x-rincon-mp3radio://` und
  ohne Schema-Präfix setzen, weil nur so der laufende Titel geliefert wird.
  Die direkte URL bleibt als Rückfall. Sendername immer als DIDL-Metadaten
  mitsenden.
- **Hörbarkeit:** technisch belegt (Zustand `PLAYING`, fortlaufende Position)
  und vom Produkteigentümer am 4.12.2026 hörbar bestätigt.
- Noch offen: AAC- und HLS-Sender, Verhalten im Standby, Lautsprecher in einer
  Gruppe als Mitglied statt Koordinator.

## 2026-12-04 · Schritt 6: A1 Teil 3 – Spotify-Konto angelernt

Konto des Produkteigentümers (nicht des Kindes) für den Test. Skript
`tools/sonos_poc/sonos_learn_account.py` beobachtet alle Sonos nur lesend,
bis eine Wiedergabe aus der Sonos-App eine Kontokennung zeigt.

| Beobachtung | Ergebnis |
| --- | --- |
| Start aus der Sonos-App | Quelle `x-rincon-queue:<Player>#0`, Titel-URI `x-sonos-spotify:spotify%3atrack%3a<id>?sid=9&flags=8232&sn=<n>`. Kennung nach wenigen Sekunden erkannt. |
| Konto-Parameter | `sn` = laufende Kontonummer im Sonos-Haushalt (hier 5), `sid=9` = Spotify, `flags=8232` für Einzeltitel. |
| Warteschlange | Sonos legt die gesamte Auswahl (hier 100 Titel) mit derselben `sid`/`sn` in die Warteschlange. |
| Metadaten | `TrackMetaData` und Warteschlange enthalten **kein** `desc`-Token. Das Token für eigene Befehle muss der Knob selbst bilden (`SA_RINCON<Diensttyp>_X_#Svc<Diensttyp>-0-Token`, Diensttyp aus `ListAvailableServices`, hier 2311). |
| Spotify-App parallel | Am zweiten Lautsprecher weiterhin `x-sonos-vli` erkannt und als „falsche App“ gemeldet. |

Folgerung: Anlernen funktioniert wie im Brainstorming beschrieben, Voraussetzung
ist die Sonos-App. Nächster Test: eigene Playlist per `AddURIToQueue` mit
`x-rincon-cpcontainer:` und `sn` abspielen.

## 2026-12-04 · Schritt 7: A1 Teil 4 – Spotify-Playlist über Sonos mit `sn` abgespielt

Freigegeben vom Produkteigentümer, einschließlich Ersetzen der Warteschlange.
Ziel Roam 2, Konto `sn=5` aus Schritt 6, Startlautstärke 12. Playlist ist eine
von Spotify kuratierte Playlist (ID-Präfix `37i9dQZF1`). Skript:
`tools/sonos_poc/sonos_spotify_test.py <sonos-ip> <spotify-link> <sn> [lautstärke]`.

Befehlskette wie im Brainstorming (5.2), ergänzt um die gelesenen Dienstwerte:

1. `ListAvailableServices` → Spotify `sid=9`, Diensttyp `2311`.
2. `RemoveAllTracksFromQueue`.
3. `AddURIToQueue` mit `x-rincon-cpcontainer:1006206cspotify%3aplaylist%3a<id>?sid=9&flags=8300&sn=5`
   und DIDL-Metadaten mit `desc` = `SA_RINCON2311_X_#Svc2311-0-Token`.
4. `SetAVTransportURI` auf `x-rincon-queue:<Player-UDN>#0`, `Seek` auf Titel 1, `Play`.

| Messung | Ergebnis |
| --- | --- |
| Eingereiht | 100 Titel, Sonos hat die Playlist selbst aufgelöst |
| Befehlskette | 775 ms |
| `PLAYING` nach | 1,9 s |
| Konto im laufenden Titel | `sn=5` |
| Lautstärke | 12 wie vorgegeben |

- **Ergebnis:** Spotify über die Sonos-eigene Anbindung ist vom Mac aus
  technisch nachgewiesen. Der Knob braucht dafür keinen Spotify-Zugang, nur
  `sn`, `sid` und den Diensttyp. Damit ist der Kern von D10 gelöst.
- Auch eine von Spotify kuratierte Playlist spielt auf diesem Weg. Die mögliche
  Einschränkung aus D9 betrifft nur die Web-API-Suche, nicht die Wiedergabe.
- Titel 1 war derselbe wie in der vorher laufenden Sonos-App-Wiedergabe
  (vermutlich dieselbe Playlist). Die Wirkung des eigenen Befehls belegen das
  Leeren der Warteschlange und die 100 von `AddURIToQueue` gemeldeten Titel.
- Noch offen: Hörbestätigung, Album und Einzeltitel, ein zweites Konto,
  derselbe Inhalt über Music Assistant.

## 2026-12-04 · Schritt 8: A1 Teil 5 – große Hörspiel-Playlist

Zweiter, sicher anderer Inhalt: Nutzer-Playlist mit „Die drei ??? Kids“,
gleiche Befehlskette wie in Schritt 7, Roam 2, Konto `sn=5`.

| Messung | Ergebnis |
| --- | --- |
| `AddURIToQueue` | Antwort nicht innerhalb von 4 s (Zeitlimit des Skripts). Sonos lud die Playlist trotzdem vollständig: **3.830 Titel**. |
| Lautsprecher während des Ladens | Weitere SOAP-Anfragen liefen ebenfalls in das 4-s-Zeitlimit. Ping und Gerätebeschreibung antworteten normal. |
| Start danach (`Seek` Titel 1, `Play`) | `PLAYING` nach 1,2 s, Titel 1 „Die drei ??? Kids Titelsong“, Konto `sn=5` |

Folgerungen für den Sonos-Client auf dem Knob:

- `AddURIToQueue` blockiert bei großen Playlists mehrere Sekunden. Der Knob
  braucht dafür ein eigenes, langes Zeitlimit (Skript jetzt 120 s), darf
  währenddessen keine weiteren Befehle an den Lautsprecher senden und muss
  im Kinder-UI „wird geladen“ zeigen.
- Ein Zeitlimit beim Einreihen ist kein Fehler. Vor einem Wiederholversuch
  die Warteschlange abfragen, sonst wird doppelt eingereiht.
- Genaue Ladedauer für 3.830 Titel noch nicht gemessen. Das Skript misst sie
  jetzt beim nächsten Lauf.
- Ergebnis A1 bis hier: Radio und Spotify (kuratierte und eigene Playlist)
  über Sonos direkt nachgewiesen. Offen: Hörbestätigung der Playlists, Album
  und Einzeltitel, Music-Assistant-Weg.

## 2026-12-04 · Schritt 9: A1 Teil 6 – Ladezeit gemessen, Gruppenfall

Wiederholung der „Die drei ??? Kids“-Playlist mit Zeitmessung, freigegeben vom
Produkteigentümer.

| Messung | Ergebnis |
| --- | --- |
| Ausgangslage | Roam 2 war inzwischen **Mitglied einer Gruppe** mit dem Move 2 (Quelle `x-rincon:<Koordinator>`; Move 2 spielte zuvor per AirPlay). |
| Befehl an ein Gruppenmitglied | `AddURIToQueue` usw. werden mit HTTP 500 abgelehnt. |
| Lösung im Test | `BecomeCoordinatorOfStandaloneGroup` am Roam 2, wie die Sonos-App bei Auswahl eines einzelnen Raums. Move 2 blieb unverändert (pausierte AirPlay-Wiedergabe). |
| `AddURIToQueue`, 3.830 Titel | **18,7 s** |
| `PLAYING` ab Tippen | **20,4 s** |
| Titel / Konto | „Die drei ??? Kids Titelsong“, `sn=5` |

Folgerungen:

- **Gruppen:** Der Sonos-Client muss vor jedem Abspielen prüfen, ob das Ziel
  einer Gruppe folgt. Produktentscheidung nötig: Ziel aus der Gruppe lösen
  (wie im Test) oder die ganze Gruppe über ihren Koordinator bespielen.
  Empfehlung: lösen, denn der Knob gehört zu einem Raum.
- **Ladezeit:** 20 s Wartezeit nach dem Tippen ist für ein Kind zu lang.
  Vorschlag zur Prüfung: Titelliste über die direkte Spotify-Suche (E5) holen,
  die ersten Titel einzeln einreihen und sofort abspielen, den Rest im
  Hintergrund in Blöcken nachladen (`AddMultipleURIsToQueue`). Kleine Inhalte
  wie Alben bleiben beim direkten Container-Einreihen.
- Skripte melden jetzt den UPnP-Fehlercode statt eines Python-Tracebacks.
- **Hörbarkeit:** „Die drei ??? Kids“ über `sn=5` vom Produkteigentümer am
  4.12.2026 hörbar bestätigt. Damit ist Spotify über Sonos direkt auch
  akustisch nachgewiesen.

## 2026-12-04 · Schritt 10: Entscheidung E7 – Gruppen

Der Produkteigentümer entscheidet: Ist der Ziel-Lautsprecher Mitglied einer
Sonos-Gruppe, löst der Knob nur diesen Lautsprecher heraus und spielt dann.
Andere Räume bleiben unverändert. Eingetragen als E7 in der
[Analyse](v41-dual-route-analysis.md).

## 2026-12-04 · Schritt 11: Arbeitsort auf `Documents/GitHub` verlegt

- Vorgabe des Produkteigentümers: Das Projekt liegt immer unter
  `Documents/GitHub/Passion-Wave-rotaryknob`, damit es von dort sauber gepusht
  werden kann.
- Temporärer Worktree `temp/pw-v4.1-alpha` entfernt. Der Haupt-Checkout steht
  jetzt auf `codex/v4.1-alpha` (vorher `codex/release-3.0.1-beta.7`).
- Token-Logger als `tools/claude_token_log.py` ins Repository übernommen und
  mit dem neuen Pfad neu gestartet.
- Noch nicht gepusht. Im Haupt-Checkout liegen ältere, nicht versionierte
  3.0-Manifeste unter `release/public/`. Sie gehören nicht zu 4.1 und werden
  beim Push nicht mitgenommen.

## 2026-12-04 · Schritt 12: A1 Teil 7 – derselbe Inhalt über Music Assistant

Home-Assistant-MCP für Claude Code eingerichtet (Benutzerkonfiguration, nicht
im Repository). Ziel: Move 2, also der Lautsprecher, der dem zweiten Knob in
HA als MA-Player zugeordnet ist. Lautstärke vorher 23 %, für den Test 12 %.

| Prüfung | Ergebnis |
| --- | --- |
| MA-Player und Sonos-Player zuordnen | `media_player.move_2` (MA) meldet `active_queue: RINCON_…` – identisch mit der Sonos-UUID aus SSDP. Daneben existiert `media_player.timo_sonos_move` aus der Sonos-Integration. |
| Aufruf | `music_assistant.play_media`, `media_id: spotify:playlist:<id>` (reine Spotify-URI wie aus der Web-API-Suche), `media_type: playlist`, `enqueue: replace` |
| Ergebnis | `playing`, „Die drei ??? Kids – 008 Nacht unter Wölfen – Teil 11“, Sonos selbst meldet `PLAYING`, Lautstärke 12 |
| Startzeit | höchstens 23 s ab Befehl (obere Grenze, enthält die Bearbeitungszeit des Agenten; genaue Messung folgt am Knob) |
| Audiopfad | Sonos spielt einen FLAC-Stream **vom MA-Server** (`http://<ma-host>:8097/single/…`), nicht über die Sonos-eigene Spotify-Anbindung. Konto ist das des MA-Spotify-Providers, nicht `sn`. |
| Startposition | Teil 11 statt Teil 1: MA hat die Warteschlange vermutlich gemischt (Shuffle der MA-Queue). |

Folgerungen:

- **E4 erfüllt:** Dieselbe Spotify-URI spielt auf beiden Wegen. Die
  Spotify-URI ist damit als gemeinsame Inhalts-ID bestätigt (D7).
- **D5 gelöst:** Doppelte Lautsprecher werden über die `RINCON_…`-UUID
  zusammengeführt. MA liefert sie als `active_queue`.
- **D8 bestätigt:** Im HA-Weg spielt das MA-Konto. Ein Kinderkonto über `sn`
  gibt es nur auf dem Sonos-Weg.
- **Neu:** Der Knob muss beim Start Shuffle und Wiederholen explizit setzen
  (`media_player.shuffle_set`), damit Hörspiele auf beiden Wegen bei Teil 1
  beginnen.
- **A1 abgeschlossen.** Radio und Spotify laufen direkt über Sonos (hörbar
  bestätigt), Spotify zusätzlich über MA. Nächster Schritt A2.

## 2026-12-04 · Schritt 13: Testgerät und Rahmen für A2

- Testgerät: der V4-USB-Prüfling im Büro (S3, Identität und verifiziertes
  16-MB-Backup im HIL-Labor `.hil/`). Er erhält kein Kundenprofil.
- Entscheidungen des Produkteigentümers:
  - Zuerst nur der Sonos-Weg auf dem S3, Ziel Roam 2. HA-Weg auf dem
    Testgerät später.
  - Licht „Büro Monitor“ (WLED) über HA wie in V4. Folgt mit dem HA-Weg auf
    dem Testgerät, ist also nicht Teil von A2.
  - Orbit-UI aus `4.0.0-beta.5` bleibt die Grundlage. Neue Anzeigen und das
    Eltern-Webinterface übernehmen ihren Stil.
  - Flashen per USB erlaubt, mit HIL-Rücksicherung. Jeder Flash wird vorher
    angekündigt.

## 2026-12-04 · Schritt 14: A2 Teil 1 – Sonos-Weg auf dem S3, geflasht

Ziel: Der V4-Knob steuert den Roam 2 direkt, ohne HA und ohne Bridge. Die
Orbit-Oberfläche aus `4.0.0-beta.5` bleibt unverändert. Der Weg ist für den
Nutzer unsichtbar.

Aufbau:

| Datei | Aufgabe |
| --- | --- |
| `esphome/pw_sonos_protocol.h` | Reine Text-Helfer (Spotify-Link, Enqueue-URI, DIDL, SOAP, SSDP). Hosttest `tests/test_sonos_protocol.py` prüft die in A1 hörbar belegten Zeichenketten. |
| `esphome/media_route.h` | Weiche für Auswahl, Play/Pause, Vor/Zurück und Lautstärke. Ohne installierte Route bleibt der Bridge-Weg unverändert. |
| `esphome/pw_sonos.h` | Eigener FreeRTOS-Task: Lautsprecher per UUID über SSDP finden, aus einer Gruppe lösen (E7), Shuffle aus, Enqueue mit 120 s Zeitfenster, Zustand alle 1–3 s abfragen. Die LVGL-Schleife wartet nie auf das Netz. |
| `esphome/sonos-route.yaml` | Testkatalog (2 Playlists, 2 Sender) in die V4-Picker-Caches; Lautsprecherzustand in dieselben Variablen wie die Bridge (Lautstärke-Bestätigung, Zustand, Titel, Position). |
| `esphome/hil-sonos-s3.yaml` | USB-Laborimage: `hil-s3.yaml` plus WLAN, ohne Demo-Modus, plus Sonos-Paket. Bauen mit `PW_HIL_PROFILE=hil-sonos-s3.yaml`. |

Haken im V4-Kern (`rotaryknob-s3-ui-core.yaml`, `orbit/controls.yaml`):
`start_selected_media`, `media_toggle_play`, `ui_next_media_previous/next`,
`media_sync_remote` (gleiche Orbit-Profilgrenze wie V4),
`request_selected_playlist_tracks` (keine HA-Titelseiten auf diesem Weg) und
`media_ready`. Neu ist das Skript `media_route_play_finished`. Es schließt das
Lade-Fenster wie das Ergebnis der Bridge. Lange Playlists nutzen den
32-s-Watchdog.

Echte Werte (Lautsprecher-UUID, `sn`, private Playlist) stehen nur in der
ungetrackten `esphome/secrets.yaml`. In `secrets.example.yaml` stehen
Platzhalter.

Ergebnis:

| Prüfung | Ergebnis |
| --- | --- |
| Build (ESPHome 2026.7.0, Docker) | erfolgreich, ohne Warnungen aus den neuen Dateien; App-Flash 92,7 % (7,53 von 8,13 MB), RAM 55,5 % |
| Flash per HIL, Image `d58540a6…` | geschrieben, Firmware antwortet über USB |
| Laufzeit | kein Neustart (Uptime 6 s → 25 s), Heap intern ~62 KB frei |
| Sonos gefunden | ja: angezeigte Lautstärke wechselt von 42 (Standard) auf 12, den Wert des Roam 2 |
| Wiedergabe vom Knob | **offen:** wartet auf Freigabe für einen hörbaren Test |

Hinweise:

- Der App-Flash ist zu 92,7 % belegt. Das Webinterface (A4) und die
  Spotify-Suche (A5) brauchen Platz. Vor A4 klären, was im Laborimage
  entfallen kann.
- Ohne HA bleibt die Wetterseite leer. Das ist erwartet und folgt mit dem
  HA-Weg.
- Die HA-Einrichtung des Testgeräts ist durch den Flash überschrieben. Das
  16-MB-Backup in `.hil/baseline` stellt sie wieder her
  (`python -m tools.hil restore`).

## 2026-12-04 · Schritt 15: A2 Teil 2 – Fehler am Knob behoben, Schnellstart belegt

Test des Produkteigentümers am Knob nach Schritt 14:

| Befund | Ursache | Behebung |
| --- | --- | --- |
| „Die drei ???“: Display blitzt, Knob landet auf der Wetterseite | Absturz (Reset-Grund `PANIC`). Vor dem ersten Spotify-Start las der Client `ListAvailableServices` (~100 KB) in einen String. Interner Heap ~62 KB, PSRAM ~167 KB frei. | Dienst-ID kommt aus der Konfiguration (9, in A1 auf dem Host gelernt). |
| Lautstärke ändert sich nicht | `orbit_dispatch_continuous` verwarf jede offene Lautstärke ohne Bridge und ohne Demo-Modus. | Lautstärke bleibt erhalten, solange eine Medien-Route bereit ist. Lichtwerte ohne Bridge werden weiter verworfen. |
| Orbit-Medienseite zeigt „nicht spielend“ | Die Zustandsübernahme rief `refresh_ui_next_media_runtime` nicht auf. | Wird wie bei der Bridge aufgerufen. |

Nachweis: Ein Encoder-Schritt am Testgerät stellt den Roam 2 von 0,12 auf 0,14
(HA-Zustand). „Die drei ???“ startet vom Knob (Produkteigentümer). Image
`c35e793f…`, Commit `9961fd5`.

Schnellstart für lange Playlists (Vorschlag des Produkteigentümers), getestet
mit `tools/sonos_poc/sonos_fast_start_test.py` auf dem Roam 2, Lautstärke 12:

| Schritt | Ergebnis |
| --- | --- |
| Lernen | Erste 3 Einträge aus der Sonos-Warteschlange (`Browse Q:0`, lokal). Die Queue-Metadaten (`Q:0/n`) lehnt Sonos beim Einreihen ab (UPnP 800). Die Metadaten werden deshalb aus der Titel-URI gebaut (`00032020spotify%3atrack%3a…` + Konto-Token). |
| Schnellstart | 3 Titel einreihen + Play: Befehle 375 ms, **`PLAYING` nach 1,1 s** (vorher 20,4 s) |
| Rest anhängen | ganze Playlist im Hintergrund: 17,5 s, 3.830 Titel. **Wiedergabe läuft ohne Stocken weiter** (Position am Ende 0:20 bei rund 21 s seit Start). |
| Steuerung währenddessen | AVTransport-Abfragen laufen teils **über 6 s in ein Zeitlimit**. Der Lautsprecher beantwortet Befehle während des Anhängens verzögert. |
| Duplikate | `RemoveTrackRangeFromQueue` ab Position 4, 3 Titel: 3.833 → 3.830, Reihenfolge korrekt |

Folgerungen für den Knob:

- Pro Playlist die ersten 3 Einträge merken: nach dem ersten Start aus der
  Warteschlange, später beim Hinzufügen im Webinterface.
- Ohne gemerkte Einträge bleibt der langsame Weg (einmalig ~18 s).
- Während des Anhängens im Hintergrund kann der Lautsprecher bis zu ~18 s
  träge reagieren. Lautstärke- und Pause-Befehle vom Knob warten in dieser
  Zeit. Offen: ob RenderingControl (Lautstärke) ebenfalls blockiert.

## 2026-12-04 · Schritt 16: A2 Teil 3 – Schnellstart im Knob

Umsetzung (Commit `606e005`, Anzeige-Fix danach):

- `pw_sonos_protocol.h`: `parse_queue_tracks` (Browse `Q:0`), Titel im DIDL
  eines Einzeltitels, `browse_queue`, `remove_track_range`. Hosttest erweitert.
- `pw_sonos.h`:
  - Nach einem vollen Einreihen liest der Knob die ersten 3 Titel aus der
    Warteschlange. Er speichert sie pro Playlist im Flash (ESPHome-Preference,
    Schlüssel aus der Playlist-ID). Sie überstehen Neustart und Tiefschlaf.
  - Gespeichert wird nur in der ESPHome-Schleife, die Tasks übergeben nur.
  - Beim nächsten Start: 3 Titel einreihen, abspielen, einmal Zustand lesen.
    Danach hängt ein zweiter Task (`pw_sonos_bg`) die ganze Playlist an und
    entfernt die Duplikate.
  - Hat sich der Anfang der Playlist geändert, lernt der Knob ihn neu.
  - Eine neue Playlist wartet, bis das Anhängen fertig ist.
  - Lautstärke und Pause/Weiter laufen am Anhängen vorbei.

Test am Knob durch den Produkteigentümer (Logs per USB, Zeitachse aus HA):

| Aktion | Ergebnis |
| --- | --- |
| 1. Start „Die drei ??? Kids“ | Lernlauf, volles Einreihen: 17,2 s |
| Radio | 0,5 s |
| 2. Start „Die drei ??? Kids“ | **Schnellstart: 0,8 s**. Der Lautsprecher stand beim Pausieren bei Sekunde 20, er spielte also sofort. |
| Anhängen im Hintergrund | 16,7 s |
| Lautstärke während des Anhängens | 3 Befehle, je **25–43 ms**, HTTP 200. HA zeigte weiter 0,08. Ob die Änderung hörbar war, ist offen. |
| Pause/Play während des Anhängens | 3,5 s und 47 ms |

Befund: Die Anzeige blieb beim Radiosender stehen. HA meldete „playing“ erst
nach 16,8 s. Der Lautsprecher meldet seinen Zustand während des Anhängens
verspätet. Zudem pausierte der Knob in dieser Zeit seine Abfragen.

Behebung (Image `dc949750…`, geflasht):

- Zustand einmal lesen, bevor das Anhängen beginnt.
- Position während des Anhängens lokal weiterzählen.
- Pause/Play sofort anzeigen.
- Lautstärkewert im Log.

Offen: hörbare Bestätigung der Anzeige und der Lautstärke mit diesem Image.

## 2026-12-05 · Schritt 17: A2 Teil 4 – Lautstärke, Pause und Schrittweite

Test des Produkteigentümers nach Schritt 16 (Logs per USB):

| Befund | Ursache | Behebung |
| --- | --- | --- |
| Lautstärke wird nicht übernommen (Test ohne Logs) | Im Test aus Schritt 16 bestätigte der Roam 2 `SetVolume` während des Anhängens (HTTP 200), HA zeigte aber weiter 0,08. Ohne Abfragen sprang die Anzeige nach 3 s zurück. | Nach jedem Befehl `GetVolume` zurücklesen und anzeigen. Weicht der Wert während des Anhängens ab, wird er danach erneut gesendet. Jeder Befehl wird mit Soll und Ist geloggt. Image `5c480903…`, Commit `249a0a5`. |
| Nachtest Lautstärke | – | **Funktioniert**, auch während des Anhängens: Soll = Ist bei jedem Befehl, 72–198 ms. Vom Produkteigentümer bestätigt. |
| Pause während des Anhängens geht nicht | Der Lautsprecher beantwortet AVTransport (Pause, Weiter, Zurück) nicht, solange er anhängt: zweimal Zeitlimit nach 4 s. RenderingControl (Lautstärke) antwortet weiter. | Pause/Play schaltet während des Anhängens sofort stumm bzw. laut (RenderingControl). Nach dem Anhängen folgt die echte Pause, danach wieder laut. Weiter/Zurück warten auf das Ende des Anhängens. |
| Lautstärkeschritt zu groß | Kinderprofile (Buddy) drehten 5 % pro Rastung, beschleunigt bis 10 %. Log: 31 → 21 → 11. | `orbit_model.h`: 2 % pro Rastung in allen Profilen (Entscheidung des Produkteigentümers). Gilt für beide Wege. |

Stand: Image `c7749184…` geflasht (Commit `e2c7fee`). Pause per Stummschaltung
und 2-%-Schritte sind gebaut, aber noch nicht am Gerät getestet.

Prüfungen:

- Hosttests `tests/test_sonos_protocol.py`, `tools/hil/test_host.py`,
  `tests/test_orbit_backlight.py`: bestanden.
- `tests/test_passion_wave_orbit.py`: lässt sich hier nicht laden, weil das
  HA-Python-Umfeld fehlt. Mit und ohne diese Änderung gleich, also vorbestehend.

Betrieb: Am 4.12. lief die Mac-Datenplatte voll (0 GB frei) und Docker hing.
Gelöscht wurden nur Build-Caches alter Arbeitskopien unter `Documents/temp`
(108 GB, wiederherstellbar) sowie alte ESPHome- und HA-Images. Quellcode,
Release-Artefakte, `.release-pipeline` und `.hil` blieben erhalten. Die
gepinnten Images (ESPHome 2026.7.0, HA 2026.8.2 und 2026.11.2) sind noch da.

## 2026-12-05 · Schritt 18: A2 abgeschlossen – Gerätetest Pause, Weiter/Zurück, 2 %

Test des Produkteigentümers am Knob mit Image `c7749184…` (Commit `e2c7fee`),
hörbar auf dem Roam 2, ohne Log-Aufzeichnung:

| Prüfung | Ergebnis |
| --- | --- |
| Pause während des Anhängens (stumm, nach dem Anhängen echte Pause, Play setzt fort) | bestanden |
| Pause und sofort Play während des Anhängens | bestanden |
| Weiter während des Anhängens (wartet auf das Ende), danach Zurück | bestanden |
| Lautstärke langsam: 2 % pro Rastung | bestanden |
| Lautstärke schnell gedreht: Sprung 8 → 32 | bestanden, fühlt sich laut Produkteigentümer gut an |

Beobachtung: Der HIL-Zustand meldete vor dem Test einen minimalen freien
internen Heap von 3.276 Bytes (aktuell ~48 KB frei, Uptime 3 min). Es gab
keinen Absturz. Einen Vergleichswert aus V4 gibt es noch nicht. Wird vor A4
gemessen, weil das Webinterface zusätzlichen internen Speicher braucht.

**A2 abgeschlossen.** Offen bleibt aus A2 nur: Eine lautere Einstellung aus
der Sonos-App regelt der Knob noch nicht auf das Profil-Limit herunter.
Nächster Schritt: A3.

## 2026-12-05 · Schritt 19: A3 Bestandsaufnahme – Freigaben und Katalog

Geprüft (nur lesend): HA-Integration `passion_wave`, Optionen der echten
HA-Instanz, gepinntes HA-Image 2026.11.2, Testkatalog in `sonos-route.yaml`.

| Befund | Beleg | Folge für A3 |
| --- | --- | --- |
| HA speichert je Kategorie nur URIs, ohne Titel und Cover (`visible_*`, `excluded_*`, `*_approval_mode`) | `const.py`, `media.py` (`MediaApproval`) | Titel und Cover müssen bei der Migration aus MA geholt werden. |
| Echte Instanz: zwei Knobs, Playlists nur als bibliothekslokale MA-URIs (`library://playlist/<n>`), 15 bzw. 19 Einträge; Radio und Podcasts nur mit dem alten Platzhalter `__all__` | `core.config_entries`, nur Formen gezählt | Ohne Auflösung ist keine Freigabe auf dem Sonos-Weg nutzbar. `__all__` ergibt heute eine leere Liste (`configured_media_uris`), es gibt also nichts zu migrieren. Kein Knob nutzt den Ausnahmemodus. |
| Der HA-Dienst `music_assistant.get_library` liefert Name, Bild und `library://`-URI, aber keine Provider-Zuordnung | Aufruf über den HA-MCP | Die Spotify-ID kommt darüber nicht. |
| Die MA-Integration stellt ihren Client als `entry.runtime_data.mass` bereit. `mass.music.get_item_by_uri()` liefert `provider_mappings` mit `provider_domain` und `item_id`. | HA-Image 2026.11.2, `music_assistant/__init__.py`, `music_assistant_client` | Die Migration kann in der HA-Integration jede `library://`-URI in eine `spotify:`-URI auflösen. Das ist eine interne API und braucht einen Versionstest. |
| Cover der MA-Playlists sind Spotify-URLs (`mosaic.scdn.co`, `i.scdn.co`) | `get_library` | Auf beiden Wegen direkt nutzbar (PSRAM-Cache, E6). |
| Der Knob-Katalog besteht heute aus vier Testeinträgen in `sonos-route.yaml`, die in die V4-Picker-Caches geschrieben werden (Name, URI, Typ) | `sonos-route.yaml` | A3 ersetzt sie durch den gespeicherten Katalog. |
| Speicher auf dem S3: NVS 444 KB, die JSON-Bibliothek ist bereits gelinkt | `factory-s3-partitions.csv`, `rotaryknob-s3-ui-core.yaml` | Ein Katalog mit ~100 Einträgen (~20 KB) braucht keine neue Partition und kaum zusätzlichen App-Flash. |

Vorschlag und offene Entscheidungen: siehe Chat vom 5.12., Übernahme in
`v41-dual-route-analysis.md` nach Entscheidung.

## 2026-12-05 · Schritt 20: A3 bis A8 – eine Firmware, zwei Betriebsarten

Auftrag: 4.1 vollständig umsetzen (Plan und Entscheidungen E8–E10 in der
[Analyse](v41-dual-route-analysis.md#umsetzungsplan-41-5-dezember-2026)).

| Baustein | Dateien | Nachweis |
| --- | --- | --- |
| Katalog (A3) | `pw_catalog_core.h`, `pw_catalog.h`, `catalog.py`, `tests/fixtures/catalog/` | Gleiche Regeln in C++ und Python, gemeinsame Beispieldateien, gleiche JSON-Ausgabe. Speicher im NVS (`pw41`), im RAM nur als JSON im PSRAM; Einträge werden einzeln verarbeitet. |
| Migration (A3) | `catalog_sync.py` | Löst V4-Freigaben über den MA-Client in Spotify-URIs auf, schickt sie einmal an den Knob (`pw_catalog_import`), spiegelt danach (`get_catalog`). 11 Tests, gesamte Integrationssuite 167 bestanden. |
| Webinterface (A4, A5) | `pw_web.h`, `web/index.html` → `pw_web_ui.h` (7,5 KB gzip) | PIN, Lautsprechersuche (SSDP mit Raumnamen), Katalog, Radio-Browser- und Spotify-Suche im Browser der Eltern, Spotify-Konto übernehmen, Update. Smoke-Test `tools/v41-smoke.py` bestanden. |
| Betriebsarten (A6) | `v41-app.yaml` | „Sonos Direkt“ und „Music Assistant“; Wechsel über das Webinterface mit Neustart, am Gerät in beide Richtungen geprüft. Ein über OTA aktualisierter V4-Knob und ein Knob mit erster HA-Verbindung starten in „Music Assistant“. |
| Einrichtung (A7) | `v41-app.yaml` | QR-Code mit der Adresse des Knobs, solange er nicht eingerichtet ist, nach fünf schnellen Tipps oder per Webinterface. Screenshot und Webcam bestätigen die Anzeige. |
| Update (A8) | `pw_version.h` | Update über das Website-Manifest aus dem Webinterface; nur neuere SemVer-Versionen werden angeboten (das Manifest nennt noch 3.0.1-beta.6). |
| Website | `Passion-Wave-web`, Branch `codex/v4.1-alpha` | Installer mit Wahl der Betriebsart, Kundendoku 4.1, Spotify-Anleitung, PKCE-Rückrufseite ohne Secret. |

Befunde und Behebungen am Gerät:

| Befund | Ursache | Behebung |
| --- | --- | --- |
| Interner Heap nach dem Start nur 320 Bytes minimal | mbedTLS allokierte intern; `CONFIG_SPIRAM_USE_CAPS_ALLOC` hält `malloc` grundsätzlich intern | `CONFIG_MBEDTLS_EXTERNAL_MEM_ALLOC`; Katalog und Puffer explizit im PSRAM. Danach ~38 KB frei, Minimum 12–21 KB. |
| Absturz bei der Lautsprechersuche (PANIC) | Stack des Webserver-Tasks zu klein, danach Speichermangel beim Lesen der Gerätebeschreibung | Suche in eigenem Task, liest nur die ersten 4 KB in den PSRAM; die Seite fragt das Ergebnis ab. |
| QR-Code nicht sichtbar | Orbit legt sein Wurzelobjekt später auf dieselbe LVGL-Ebene | Overlay auf `lv_layer_sys()`. |
| Fünf Tipps ohne Wirkung | Abfrage der Touch-Liste verpasst kurze Tipps | `touchscreen.on_touch`. |
| Update bot 3.0.1-beta.6 an | `update.http_request` meldet jede abweichende Version | SemVer-Vergleich, Host-Test `tests/web_api_test.cpp`. |

Wiederholbare Skripte: `tools/v41-check.sh` (Host- und HA-Tests),
`tools/v41-build.sh` (Build, nur Fehler und Speicher), `tools/v41-flash-smoke.sh`
(Flash, Boot-Log, Smoke-Test, Backtrace-Dekodierung), `tools/build-web-ui.py`.

Stand Laborimage: App-Flash 93,5 %, statischer RAM 55,8 %. Öffentliches
Factory-Image (`factory-s3.yaml`, Captive Portal plus Webinterface): Build
erfolgreich, App-Flash 94,3 %, RAM 55,9 %.

Offen:

- Hörbarer Test der 4.1-App (Wiedergabe aus dem Katalog, Abspielen aus dem
  Webinterface) durch den Produkteigentümer.
- Music-Assistant-Betrieb am Testgerät mit HA (Testgerät ist nicht mit HA
  gekoppelt) und echte Migration der HA-Freigaben.
- Freigegebenes Firmware-Set 4.1.0-alpha.1 über die Release-Pipeline und
  Veröffentlichung der Website (braucht Freigabe; „Alpha must never reach
  production“ im Web-Repo).

## Schritt 21: Release-Kandidat 4.1.0-alpha.1 vorbereiten

Freigabe des Produkteigentümers: Alpha produktiv auf der Website veröffentlichen.

- Versionen in Firmware, Web und Control auf 4.1.0-alpha.1 angeglichen
  (`tools/release prepare` verlangt einen gleichen Ausgangsstand; die Firmware
  war schon umgestellt, deshalb wurden die übrigen Stellen mit denselben
  Funktionen des Skripts nachgezogen). OIDs mit `tools/release pin` gepinnt.
- `tools/validate_docs.py` (Control) liest Markdown jetzt über `git ls-files`,
  sodass `.hil/venv` und `.cache` nicht mehr als „nicht indexiert“ gelten.
- Neues Control-Skript `tools/with-pinned-node.sh`: lädt Node/npm aus dem
  Releasevertrag einmalig geprüft (SHASUMS256) nach `~/.cache` und startet
  den Befehl damit, ganz ohne nvm.
- `tools/build.sh` verwirft einen CMake-Cache aus der jeweils anderen
  ESP-IDF-Umgebung (deterministischer Build gegenüber interaktivem Build),
  statt mit „idf.py fullclean“ abzubrechen.

## 2026-12-05 · Schritt 22: Radio-Fehler 714, PSRAM-Mangel, Tab „Lautsprecher“

Auslöser: Log des Produkteigentümers vom 5.12. (`.hil/runs/20261205T161057…`):
jeder Sender nach dem ersten scheiterte mit „SetAVTransportURI rejected:
HTTP 500“; nach 4,5 h Laufzeit „[E][lvgl] Failed to allocate 65522 bytes“,
danach Watchdog-Neustart.

| Befund | Ursache | Behebung | Nachweis |
| --- | --- | --- | --- |
| Bayern 3 startet nicht (HTTP 500) | Direkte HTTPS-Adresse ohne Dateiendung (`…/live/mp3/mid`): Sonos leitet den Typ aus der Endung ab und meldet UPnP 714 (Illegal MIME-Type). | Jede Stream-Adresse bekommt `x-rincon-mp3radio://`; HTTPS bleibt darin erhalten (`x-rincon-mp3radio://https://…`). Abgelehnte SOAP-Befehle loggen jetzt den UPnP-Fehlercode, abgelehnte Sender ihre Adresse. | `tools/sonos_poc/sonos_radio_check.py` am Roam 2: alte Regel 714, neue Regel 20 von 20 Sendern PLAYING (MP3, AAC, HLS, HTTP und HTTPS). Host-Test `tests/sonos_protocol_test.cpp`. |
| LVGL-Allokation scheitert, Neustart | `CONFIG_SPIRAM_RODATA` spiegelte 6,2 MB rodata (davon 4,1 MB für 15 Wetterbilder à 368×368 RGB565) in den 8-MB-PSRAM. Beim Start blieben 76 KB PSRAM frei; ESPHome stellt LVGL nach dem ersten Fehlschlag dauerhaft auf internen RAM um. | `CONFIG_SPIRAM_RODATA: n` (Code bleibt im PSRAM). Das QSPI-Panel braucht während Flash-Schreibvorgängen kein XIP. | Nach Flash: PSRAM frei 6.238.588 statt 77.788 Bytes, interner Heap 38 KB (min. 19 KB), Smoke-Test bestanden, Boot ohne zusätzliche LVGL-Laufzeitwarnungen. |
| Tab „Lautsprecher“ begann mit der Betriebsart | – | Sonos-Modus: Lautsprecherwahl oben, Suche startet beim Öffnen von selbst, solange kein Lautsprecher gewählt ist. Betriebsart als aufklappbarer Bereich am Ende, mit Erklärung beider Modi und Verweis auf die Website. Music-Assistant-Modus: Statuskarte mit Anleitungslink. | `node --check`, Smoke-Test (UI 7.956 Bytes gzip). |

HIL-Suite (Profil `hil-sonos-s3.yaml`): `animation` bestanden, keine
unerwarteten Neustarts. `render`, `pages` und `media-picker` vergleichen mit
V4-Referenzen und V4-Testdaten (z. B. mehr als 16 Radioeinträge); der
4.1-Laborkatalog hat sechs Einträge. Die Abweichungen sind Inhalt, nicht
Darstellung: Die Lage von rodata ändert keine Pixel.

Skripte: `tools/sonos_poc/sonos_radio_check.py` (neu), `tools/v41-smoke.py`
meldet sich mit `PW_PIN` an und prüft dann auch bei gesetzter PIN alles.
Website: Moduswechsel und automatische Suche in `docs/index.html` beschrieben.

## 2026-12-05 · Schritt 23: Hörtest, Sprünge, Cover, Katalog nach Art

Hörtest des Produkteigentümers (Radio, Spotify, Auswahl, Sprünge, Lautstärke,
Moduswechsel): Punkte 2, 3, 5, 6 und 7 bestanden; Punkt 8 (Dauerlauf) aus
Zeitgründen offen. Befunde und Wünsche:

| Befund oder Wunsch | Ursache | Behebung | Nachweis |
| --- | --- | --- | --- |
| Bayern 3 zeigt „stream.mp3?cid=…“ statt des Senders | Der Sender leitet weiter; Sonos meldet das Ziel als TrackURI, der Knob hielt das für fremde Wiedergabe. | Weicht TrackURI ab, fragt der Client einmal `GetMediaInfo`; ist CurrentURI der eigene Sender, gilt das Ziel als Alias. Dateinamen-artige Titel werden als Stream angezeigt. | Display „Bayern 3“, Liedtitel in der zweiten Zeile; Host-Test `looks_like_stream_file`. |
| Mehrfaches Weiter springt zu weit | Jeder Druck stand in der Warteschlange. | Ein neuer Sprung ersetzt alle wartenden; Zurück startet den Titel neu, nur ein zweites Zurück innerhalb 2 s geht einen Titel zurück. Bei Radio sind Sprünge wirkungslos. | Hörtest-Nachtest bestanden; Host-Test `previous_goes_back`. |
| Weiter/Zurück bei Radio | – | Tasten ausgegraut, solange ein Sender läuft. | Screenshot `.hil/runs/20261205T184805…`. |
| Webinterface trennt Inhalte nicht | – | Katalog gruppiert nach Playlists, Radio, Podcasts mit Anzahl; ↑ verschiebt innerhalb der Gruppe. | Hörtest-Nachtest bestanden. |
| Cover auf Medienseite und Bildschirmschoner | – | Medienseite: Coverscheibe 64 px über dem Titel. Bildschirmschoner: Scheibe 172 px, darunter Uhr und Titel. Quelle: Album-Art des Lautsprechers, bei Radio das Katalogbild (JPEG oder PNG). | Screenshots `…182057…` bis `…184805…` (Spotify, Hörspiel, Bayern 3), `standby.png` in `…183708-suite`. |

Der Weg zum Cover deckte eine Kette von Fehlern auf:

| Befund | Ursache | Behebung |
| --- | --- | --- |
| Cover lud nie | Die Speicherprüfung nutzte `esp_get_free_heap_size()` (nur interner RAM). | `heap_caps_get_free_size(MALLOC_CAP_8BIT)`. |
| Watchdog-Neustart in Schleife | `online_image` öffnet die Verbindung synchron in der Hauptschleife; Sonos lieferte `/getaa` für ein ungecachtes Spotify-Cover erst nach 13 s. | Eigener Task `pw_cover` (Core 0, Stack im PSRAM) lädt das Bild. |
| `abort()` beim Dekodieren | `JpegDecoder` (~25 KB) wird mit `new` angelegt; der interne Heap hat höchstens ~21 KB am Stück. `CONFIG_SPIRAM_USE_CAPS_ALLOC` (von ESPHomes `psram` fest gesetzt) hält `malloc` intern. | `heap_caps_malloc_extmem_enable(4096)` beim Start: Anforderungen ab 4 KB gehen zuerst in den PSRAM (wie `CONFIG_SPIRAM_USE_MALLOC`). |
| Deadlock, Watchdog bei leerlaufenden CPUs | Der Webserver hielt beim Ausliefern an `127.0.0.1` die Sperre, die die Hauptschleife ebenfalls braucht. | Entfallen: `pw_cover` dekodiert selbst (JPEGDEC, pngle) direkt auf 368 und 124 px. Kein lokaler Endpunkt mehr. |
| Hauptschleife 2,5 s blockiert | `online_image` dekodiert 640×640 Pixel einzeln in der Schleife. | Wie oben, Dekodieren dauert 0,5 s (JPEG) bzw. 1 s (PNG) auf Core 0. |
| Scheibe zeigte nur Punkte | LVGL skaliert RGB565 über RGB565A8; ESPHome kompiliert das Format nicht mit (`LV_DRAW_SW_SUPPORT_RGB565A8 0`). | Orbit legt je Cover einmal eine Scheibe in exakter Größe an (Box-Filter, PSRAM) und zeichnet ohne Skalierung. Gilt auch für Music Assistant. |
| Nach Neustart kein Sender erkannt | Der Knob kannte nur selbst gestartete Sender. | Der Katalog übergibt Sender mit ihrer Sonos-Adresse; ein fremder Stream wird einmal per `GetMediaInfo` zugeordnet. Log „Radio recognised: Bayern 3“. |

Dauerlauf nach dem letzten Flash (Profil `hil-sonos-s3.yaml`, Bayern 3 mit
Bayern-3-Logo): 240 s, 0 Fehler, 0 unerwartete Neustarts, interner Heap
minimal 24.024 Bytes (vorher 12–21 KB), PSRAM frei 5,8 MB
(`.hil/runs/20261205T184818.695589-soak/report.json`).

Benachrichtigung: Braucht der Agent den Produkteigentümer, steht die Aufgabe
auf der Home-Assistant-Seite „Claude“ (`claude-auftraege`), dazu eine kurze
Push-Nachricht, die diese Seite öffnet.

## 2026-12-05 · Schritt 24: Music-Assistant-Modus, Kopplung, Freigaben übernommen

Testgerät: Labor-Knob (S3 und Bridge 4.1.0-alpha.1), Home Assistant mit
PassionWave 4.1.0a1. Die beiden vorhandenen Knobs blieben unberührt und
geladen.

| Schritt | Ergebnis |
| --- | --- |
| Lab-Images `lab-ma-esp32.yaml`, `lab-ma-s3.yaml` | Öffentliche Factory-Images plus Labor-WLAN aus `secrets.yaml`, damit der Test ohne Improv-Schritt auskommt. Kopplung bleibt der Kundenweg. |
| Einrichtungs-ID | `tools/lab-setup-identity.py` schreibt den `pw_setup`-Datensatz für einen Lab-Flash. |
| Webinterface | Playlists, Radio, Podcasts als farbige Reiter über der Liste. |
| Kopplung | HA erkennt den Knob per mDNS; PassionWave installiert je Chip einen eigenen Schlüssel und legt beide ESPHome-Einträge an. |
| Übernahme der Freigaben | Log `catalog migration … items 9, both_routes 4, music_assistant_only 5, skipped [], pushed True`. Knob `/api/status`: `mode music_assistant`, `ha connected`, `bridge true`, `catalog 9`. |

Befunde bei der Kopplung:

| Befund | Ursache | Behebung |
| --- | --- | --- |
| Alte ESPHome-Einträge der Bridge wurden mit totem Schlüssel übernommen | `async_secure_pair_endpoint` gab einen vorhandenen Eintrag ungeprüft zurück. | Ein neu installierter Chip bekommt den neuen Schlüssel in den alten Eintrag. Test `test_reinstalled_processor_rekeys_the_stale_entry`. |
| PassionWave hing bei „Waiting for the selected PassionWave processors“ | Das Schlüsselfenster der Bridge (20 min nach dem Einschalten) war abgelaufen; der Fehler wurde verdeckt, weil der alte Eintrag als „schon gekoppelt“ galt. | Der alte Eintrag zählt nur, wenn sein Schlüssel verbindet; sonst sieht der Kunde „Fenster geschlossen, Knob neu starten“. Test `test_closed_window_with_a_dead_key_is_reported`. Bridge per USB-Reset neu gestartet, erneut gekoppelt. |
| ESPHome-Verbindung hing nach dem Schlüsselwechsel | Home Assistant verband sich in der Lücke, bevor der Chip den neuen Schlüssel aktiv hatte. | Kopplung wartet, bis der neue Schlüssel verbindet, und lädt erst dann neu. |

Offen aus diesem Schritt: Senderlogos im WebP-Format (z. B. CHILLOUT ANTENNE)
zeigt der Knob nicht, er dekodiert nur JPEG und PNG. Die Update-Prüfung meldet
auf dem Alpha-Kanal 3.0.1-beta.6 als „latest“.

## 2026-12-05 · Schritt 25: Darstellung im Webinterface, Weg aus Buddy

Wunsch des Produkteigentümers: Wie kommt man aus Buddy wieder zu den anderen
Stilen? Befund: Der Stil war nur die Home-Assistant-Entität „RotaryKnob Orbit
Profile“. In Sonos Direkt gab es keinen Weg zurück, am Knob selbst auch nicht.

| Teil | Umsetzung |
| --- | --- |
| Webinterface | Karte „Darstellung“ im Tab „Gerät“: fünf Stile mit Beispielbild, der aktive ist markiert. Liegt hinter der Eltern-PIN, ein Kind kommt also nicht allein aus Buddy. |
| Beispielbilder | Wetterseite je Stil aus dem Orbit-Simulator (`tools/render-orbit-reference.mjs`), 144 px WebP in `web/themes/`, von `tools/build-web-ui.py` als Data-URI eingebettet (zusammen 11,5 KB). |
| API | `POST /api/settings {"theme": 0–4}`; `/api/status` meldet `theme`. Die Hauptschleife setzt das Profil, Tag oder Nacht bleibt. |
| Website | Abschnitt „6. Display style“ mit den Bildern, Hilfe „How do I get out of Buddy?“ (fünfmal tippen → QR-Code → PIN → Gerät → Darstellung). |
| Release | Der laufende Kandidaten-Build wurde abgebrochen; 4.1.0-alpha.1 war nicht veröffentlicht und wird mit dieser Funktion neu gebaut. |

## 2026-12-05 · Schritt 26: Kandidat 4.1.0-alpha.1 lokal gebaut und geprüft

| Schritt | Ergebnis |
| --- | --- |
| Alte, nie veröffentlichte 4.1-Binärdateien vom Vormittag | Website zeigte 3.0.1-beta.6, Datei 404, kein GitHub-Release. Aus `release/public` und Web beiseitegelegt, damit der Build nicht an „Immutable artifact … different bytes“ scheitert. |
| `tools/release build --channel alpha --version 4.1.0-alpha.1` | Bestanden, 8 Gates, 1253 s (Budget 3300 s). Lokale Diagnose-Quittung, keine Veröffentlichungsgrundlage. |
| Manifeste | Erzeugte Manifest- und Worker-Texte in Firmware und Web committet, OIDs danach neu gepinnt (Runbook Abschnitt 7). |
| `tools/release check --channel alpha --version 4.1.0-alpha.1` | Bestanden auf sauberen Bäumen. Beim ersten Lauf nach jedem Pin überschreitet `firmware-fast` mit kaltem Cache das Budget `integration_fast` (160 s > 120 s); der zweite Lauf ist aus dem Cache grün. |

Noch offen und nur nach Zustimmung des Produkteigentümers: Push der drei
Branches, Hosted-CI-Kandidat und dessen Import, Website-Deploy.

## 2026-12-05 · Schritt 27: Veröffentlichung freigegeben, Hosted-CI

Der Produkteigentümer hat der Veröffentlichung zugestimmt. Die drei Branches
`codex/v4.1-alpha` sind auf GitHub.

| Lauf | Ergebnis | Ursache und Behebung |
| --- | --- | --- |
| 47576151220 | Abbruch beim Secret-Scan | Sechs Fehlalarme von gitleaks: Avatar-Kennungen (`"key": "blond-…"`) in entfernten Design-Dateien. Per Fingerprint in `.gitleaksignore` ausgenommen. |
| 47576634949 | Build bestanden, danach Web-Baum geändert | Die Binärdateien tragen die Commit-Zeit (`SOURCE_DATE_EPOCH`). Nach dem lokalen Diagnose-Build kamen weitere Firmware-Commits hinzu (darunter `release/public`), also baute CI andere Bytes als die im Web registrierten. |

Reihenfolge ab jetzt: Firmware einfrieren, lokal genau diesen Stand bauen,
nur die Web-Registry committen, pinnen, dann Hosted-CI. `release/public` im
Firmware-Repository wird nicht mehr committet; der Eintrag aus Schritt 26
beschreibt den lokalen Build vom Stand `148641c`.

Die Website wird erst nach einer weiteren Entscheidung deployt: Alpha ist im
Code von öffentlicher Infrastruktur ausgeschlossen, weil das Website-Manifest
jedem Knob das Update anbietet.

## 2026-12-06 · Schritt 28: 4.1.0-alpha.1 veröffentlicht

Entscheidung des Produkteigentümers: Die Alpha geht an jeden Knob; alle drei
Knobs im Einsatz gehören ihm. Control erlaubt Alpha deshalb `publish-assets`
(Asset-Prerelease und damit die Website); Staging, HACS-Release und
Geräte-Rollout bleiben für Alpha gesperrt.

| Schritt | Ergebnis |
| --- | --- |
| Kandidat | Firmware `a0dca95`, Web `0107ab3` (mit `main` zusammengeführt), Control `68437e6`. |
| Hosted-CI | Lauf 47580756692 bestanden. Bytes identisch mit dem lokalen Diagnose-Build: S3 factory `4373430b…`, S3 OTA `e89fea0a…`, Bridge factory `5449a562…`, Bridge OTA `91c2a4d6…`. |
| Import | Receipt `3d724fcc…`; der lokale Diagnose-Zeiger wurde zur Seite gelegt. |
| `publish-assets` | Prerelease `v4.1.0-alpha.1-assets`, 11 Dateien, Ziel `a0dca95`. |
| Website | PR #40 (Web) gemergt, `c642e36`. Ein Fixture-Fix im Web-Test (`spotify/`-Seite) kam nach dem Kandidaten hinzu, ohne Einfluss auf Inhalte oder Firmware. |
| Live-Prüfung | Beide Manifeste auf www.passion-wave.com zeigen 4.1.0-alpha.1; alle vier Firmware-Dateien laden mit HTTP 200 und haben die Receipt-Hashes; Doku „6. Display style“ und „How do I get out of Buddy?“ sind online. |

Offen: Installation auf den beiden vorhandenen Knobs und dem Labor-Knob über
das Update in Home Assistant oder das Webinterface, erst nach Freigabe.

## 2026-12-06 · Schritt 29: PIN-Paket für die nächste Version

Entscheidung des Produkteigentümers: 4.1.0-beta.1 ist genau die getestete
Alpha-Version. Das PIN-Paket kommt in die Version danach und liegt deshalb auf
dem Branch `codex/v4.1-pin-recovery` (Firmware und Web); `codex/v4.1-alpha`
bleibt unverändert.

| Teil | Umsetzung |
| --- | --- |
| Wiederherstellungscode | 16 Zeichen Crockford-Base32 (80 Bit Zufall), Format `XXXX-XXXX-XXXX-XXXX`, auf dem Knob nur als gesalzener SHA-256 gespeichert (`esphome/pw_recovery.h`, Hosttest `tests/recovery_test.cpp`). Er wird nur einmal angezeigt: beim ersten PIN-Setzen, auf Wunsch neu (Gerät → Eltern-PIN), und nach jeder Nutzung. |
| PIN vergessen | `POST /api/recover {code, pin}` ohne Anmeldung. Fünf falsche Codes sperren 15 Minuten. Einstellungen und Freigaben bleiben. |
| Knobs von 4.1.0-alpha.1 | Sie haben noch keinen Code. Die Seite weist im Tab Gerät darauf hin; die nächste PIN-Änderung oder der Knopf erzeugt ihn. |
| Home Assistant (MA-Modus) | PassionWave → Konfigurieren ist jetzt ein Menü: Zuordnung oder „Eltern-PIN neu setzen“. Das ruft die ESPHome-Aktion `pw_set_parent_pin` auf dem S3 auf. |
| Kindersicherheit der Aktionen | Ein ungepaarter Knob (Sonos Direkt) nimmt in den ersten 20 Minuten nach dem Einschalten den öffentlichen Null-Schlüssel an. `pw_set_parent_pin` und `pw_catalog_import` wirken deshalb nur, wenn ein echter Schlüssel installiert ist. Der Katalog-Import war in 4.1.0-alpha.1 in diesem Fenster ohne Schlüssel erreichbar. |
| Abgelehnt | Ein globaler Schlüssel für Sicherungen: Er stünde in der öffentlichen Firmware. Sicherung und Konfigurator kommen später mit einem eigenen Schlüssel pro Knob, der mit dem Wiederherstellungscode verschlüsselt ist. |
| Website | Hilfe „PIN forgotten“ und der Setup-Schritt zur PIN auf dem Web-Branch, erst mit der Firmware veröffentlichen. |

Prüfungen: S3-Labor-Image kompiliert ohne Warnung in den geänderten Dateien; `tools/v41-check.sh` (Host-C++ mit neuem Recovery-Test, Web-UI,
HA-Tests) und `tools/fast-check.sh --scope integration` (177 bestanden, davon 7
neue Tests für den HA-Menüpunkt) bestanden.

## 2026-12-06 · Schritt 30: Website-Installer ohne Setup-Kennung, Fix live; beta.1 vorbereitet

Befund aus dem Labortest: Ein über www.passion-wave.com installierter Knob
meldet `pw_pair` leer, PassionWave findet ihn nicht (ESPHome schon). Der
4.1-Installer schrieb den `pw_setup`-Sektor nicht; der Schreiber lag nur auf
dem nie gemergten Web-Branch `codex/v4-onboarding-pair` (4.0.0-beta.5). Der
MA-Test aus Schritt 24 lief mit `tools/lab-setup-identity.py` und hat das
verdeckt.

| Schritt | Ergebnis |
| --- | --- |
| Fix | Web-PR #41: Namensfeld in Schritt 1, beide Factory-Manifeste bekommen denselben Sektor, Flash-Knöpfe erst danach aktiv; `validate-site` prüft die Verdrahtung. |
| Prüfung | `npm run validate`, Node-Test der Kennung, Headless Chrome lokal und live: beide Blob-Manifeste mit `PWI1`, Name und derselben ID an 0xFFF000 (S3) und 0x3FF000 (Bridge). |
| Produktion | Auf Anweisung des Produkteigentümers direkt gemergt (`ffaa066`), live nach rund 90 s. |
| Antworten unterwegs | Der Produkteigentümer antwortet auf der HA-Seite „Claude“ oder direkt aus der Push-Nachricht; HA legt jede Antwort in einer lokalen To-do-Liste ab, die der Agent liest. |
| beta.1 | Entscheidung: kein Vorab-Umweg, ein vollständiger 4.1.0-beta.1 mit PIN-Paket, Schlüssel-Sperre und Installer-Fix. `tools/release prepare` hat alle Versionsflächen gesetzt; Branches `codex/v4.1-beta`. |

## 2026-12-06 · Schritt 31: Stand und Übergabe an einen neuen Chat

### Repositories (nichts davon ist gepusht, außer wo vermerkt)

| Repo | Branch | Stand |
| --- | --- | --- |
| Firmware | `codex/v4.1-beta` | `49240c9` PIN-Paket, `528100d` beta.1-Versionsflächen, danach dieser Log-Eintrag. Basis `codex/v4.1-alpha` (`a64b5fe`, auf GitHub). `codex/v4.1-pin-recovery` ist im Beta-Branch enthalten. |
| Web | `codex/v4.1-beta` | Basis `origin/main` `ffaa066` (Installer-Fix, live). Darauf PIN-Hilfe (`695da33`) und beta.1-Versionsflächen (`c7fd87c`). Die Installer-Seite verweist schon auf `manifest-4.1.0-beta.1.json`; die Manifeste entstehen erst beim Build. |
| Control | `codex/v4.1-beta` | `fa289e7` Vertrag 4.1.0-beta.1, `57372c0` Pin auf Firmware `528100d` und Web `c7fd87c`. Nach diesem Log-Commit neu pinnen. |

Stashes in Firmware: lokale `release/public`-Ausgaben der Alpha-Builds (bewusst
nicht committet). Untracked und harmlos: `.cache/`, alte
`release/public/*/manifest-3.0.0-beta.{7,13}.json`.

### Erledigt in diesem Abschnitt

- PIN-Paket (Schritt 29), Website-Installer-Fix live (Schritt 30, Web-PR #41).
- Antwortweg für den Produkteigentümer: HA-Seite „Claude“ mit Feld
  `input_text.claude_antwort`, Push mit Antwort-Knöpfen (iPhone), Automationen
  „Claude: Antwort aus Benachrichtigung“ und „Claude: Antwort an Claude
  weitergeben“, To-do-Liste `todo.claude_antworten`. HA schreibt sie sofort
  nach `/config/.storage/local_todo.claude_antworten.ics`; der Agent liest die
  Datei über die Freigabe `/Volumes/config` (Polling-Skript, Monitor).
- Labor-Bridge: Setup-Kennung „Labor Knob“ per esptool nachgetragen (vor dem
  Installer-Fix, inzwischen überholt).

### Unterbrochen

Der lokale Diagnose-Build `tools/release build --channel beta --version
4.1.0-beta.1` (Run `20261206T111132Z`) brach mit dem Sitzungsende ab; die
verwaisten ESPHome-Container wurden gestoppt. Er muss neu laufen.

### Offen, in dieser Reihenfolge

1. Firmware-Log-Commit neu pinnen (`tools/pin-candidate-oids` in Control
   pinnt sofort, auch mit `--help`), dann lokaler Diagnose-Build (rund 21 min).
2. Danach nur die Web-Registry committen (Manifeste, Worker-Routen), erneut
   pinnen, `tools/release check --channel beta --version 4.1.0-beta.1`. Der
   erste Lauf nach jedem Pin kann am Budget `integration_fast` scheitern
   (kalter Cache); der zweite ist grün.
3. Push der drei `codex/v4.1-beta`-Branches, Hosted-CI-Kandidat, Import
   (`import-ci-candidate.py --run-id`), `publish-assets`. Die Bytes müssen
   identisch mit dem lokalen Build sein; nach dem Build keine Firmware-Commits.
4. Manuelle Beta-Abnahmen (Pflicht vor `authorize`): `clean-install`
   (Labor-Knob über die Website), `update-timo`, `update-marco`,
   `physical-cover-media`. Danach `authorize` und `promote` (normales
   GitHub-Release `v4.1.0-beta.1`, Marketplace-Installation in HA, stabile
   Manifeste, Web-PR mergen, Geräte einzeln über HA).
5. Firmware- und Control-Branches nach `main`, wenn beta.1 steht.

### Wartet auf den Produkteigentümer

Auf der HA-Seite steht: Labor-Knob über die korrigierte Website neu
einrichten (Name „Labor Knob“, Music Assistant) und PassionWave innerhalb von
20 Minuten hinzufügen. Die alten ESPHome-Einträge des Labor-Knobs (S3 `6ea024`,
Bridge `d2a7ac`) stehen auf „Schlüssel entfernt“; PassionWave übernimmt sie
beim Koppeln mit neuem Schlüssel. Marcos und Timos Knobs laufen unverändert auf
3.0.1-beta.16.

### Noch nicht am Gerät geprüft

Theme-Auswahl und Buddy-Ausgang, PIN-Paket (Wiederherstellungscode, HA-Menü,
Sperre ohne Schlüssel), Installer-Fix mit echtem Flash. Offen seit alpha.1:
WebP-Senderlogos werden auf dem Knob nicht angezeigt.

### Hinweise für die Werkzeuge

`sed -i` ist hier GNU (`sed -i 's/…/'`, ohne `''`); in zsh bricht ein Glob
ohne Treffer den Befehl ab (`find` statt `ls dev/cu.usbmodem*`). Node nur über
`tools/with-pinned-node.sh`. Einen HA-Token darf der Agent nicht selbst
anlegen.

## 2026-12-06 · Schritt 32: 4.1.0-beta.1 bauen und veröffentlichen

Während der Pipeline nur als Entwurf geführt: Jeder Firmware-Commit nach dem
Pin hätte den Beta-Build und die Byte-Gleichheit mit Hosted-CI gebrochen.

| Schritt | Ergebnis |
| --- | --- |
| Pin | Control `4f08153` pinnt Firmware `46e7dca`, Web `c7fd87c` (Übergabe Punkt 1). |
| Diagnose-Build | `tools/release build --channel beta --version 4.1.0-beta.1` neu gestartet. |

### Neue Anforderung: Bridge-Flash ohne manuellen Neustart (PW-WEB-002)

Rückmeldung des Produkteigentümers: Der Flashprozess ist fehleranfällig, weil
die Bridge (klassischer ESP32, CH340) nach „Installation complete“ von Hand
neu gestartet werden muss und der Kunde danach erneut in die WLAN-Einrichtung
einsteigen muss.

Analyse ESP Web Tools 10.4.0 (vendored):
- Nach dem Schreiben: `setRTS(true)`, 100 ms, `setRTS(false)`; DTR wird dabei
  auf den letzten Stand gesetzt (nach ClassicReset `false`). Danach
  `disconnect()` und für Improv ein neues `open()` desselben Ports.
- Der Improv-Client fragt jede Sekunde neu und wartet
  `new_install_improv_wait_time` (120 s). Timing ist also nicht die Ursache;
  die Bridge-App läuft nach dem Flash nicht oder antwortet nicht.
- Hypothese: Das erneute Öffnen setzt DTR/RTS (macOS/Chrome) und hält den
  ESP32 über die Auto-Reset-Schaltung im Download-Modus fest, bis Strom weg ist.

### Fehler: Timerende kaum wahrnehmbar (gemeldet 2026-12-06)

Befund im Code (`esphome/rotaryknob-s3-ui-core.yaml`): Am Timerende läuft
`play_timer_done_haptic` genau einmal und nur bei `haptic_enabled`; ist das
Display im Schlaf, wird es nicht geweckt (`show_timer_page` nur ohne Schlaf).
Der Wecker (`alarm_alert_active`) ruft nur `play_haptic_feedback` einmal auf.
Ein Lautsprecher-Alarm existiert nicht.

Anforderung: Timer (und Wecker) enden in einem konfigurierbaren
Vibrationsalarm (Aus / Einmal / Wiederholen bis Stopp, Muster wählbar,
unabhängig vom Klick-Feedback) und optional in einem Alarmton auf dem
zugeordneten Lautsprecher; Display wird geweckt; Stopp per Drehen, Drücken
oder Tippen. Zeitpunkt (beta.1 oder beta.2): Entscheidung offen.

Entscheidung des Produkteigentümers (Variante A): beta.1 bleibt unverändert,
der Timer- und Wecker-Alarm kommt in 4.1.0-beta.2.

### Labor-Knob über die Website neu eingerichtet

| Prüfung | Ergebnis |
| --- | --- |
| Setup-Kennung | S3 `6ea024` und Bridge `d2a7ac` melden über `_passionwave._tcp` denselben `pw_pair` und `pw_name=Büro`: Installer-Fix aus Schritt 30 mit echtem Flash bestätigt. |
| Kopplung | PassionWave-Eintrag „Büro_rotaryknob“ per Discovery (12:37), S3 und Bridge verbunden, `system_status` ohne Problem, 4.1.0-alpha.1. |
| Bridge ohne Abziehen | Physisch beobachtet: „Open bridge Wi-Fi setup again“ direkt nach „Installation complete“ fand **kein** Improv; erst nach 2 s USB-Trennung. PW-WEB-002 reproduziert. |
| Nebenbefund | Entitäts-IDs heißen `…wohnzimmer_rotaryknob_…`, obwohl das Gerät „Büro_rotaryknob“ heißt (Registry-Wiederverwendung). `update.…_firmware` meldet `latest_version` leer. Für den Rollout prüfen. |

### PW-WEB-002: Ursache gefunden, Website-Fix vorbereitet

Messung an der Labor-Bridge (CH340, `/dev/cu.usbserial-1130`) ohne Flash,
Skript spielt die Leitungsfolge von ESP Web Tools 10.4.0 nach:

| Fall | Ablauf | Ergebnis |
| --- | --- | --- |
| C | Reset mit IO0 high, Improv jede Sekunde | App bootet, Improv antwortet |
| A | wie ESP Web Tools: Hard-Reset, Port schließen, neu öffnen (DTR+RTS gesetzt, wie macOS beim `open()`) | 20 s lang **0 Bytes**: ESP32 hängt im Reset, kein Improv |
| B | wie A, nach dem Öffnen DTR/RTS freigeben | App bootet, Improv antwortet |

Ursache: Nach „Installation complete“ öffnet ESP Web Tools den Port neu
(`port.open`, ohne `setSignals`). macOS setzt DTR und RTS; die
Auto-Reset-Schaltung der Bridge hält EN dann low, bis USB getrennt wird.

Fix (Web, keine Firmware-Bytes): `assets/site.js` umhüllt
`SerialPort.prototype.open` und gibt DTR/RTS nach jedem Öffnen eines
USB-UART-Chips frei (WCH 0x1A86, Silicon Labs 0x10C4, FTDI 0x0403); der native
USB des S3 (0x303A) bleibt unberührt, esptool setzt beim Flashen seine eigene
Folge. Installer- und Doku-Text: WLAN folgt im selben Dialog; Abziehen nur noch
als Rückfallweg. `validate-site` prüft die Freigabe. Hosttest mit simuliertem
Web Serial bestanden. Physische Abnahme im `clean-install`-Gate.

### Diagnose-Build, Registry, Pin, Push

| Schritt | Ergebnis |
| --- | --- |
| Diagnose-Build | Run `20261206T113609Z` bestanden (firmware-full 2138 s, web-import/-full, cross-repo). Receipt-SHA `db52ba21…` (nur Diagnose). |
| Bytes (lokal) | S3 factory `75c77a71…`, S3 OTA `06d112c6…`, Bridge factory `8a584740…`, Bridge OTA `4504ba74…`. |
| Web | `ef82c6c` Registry (Manifeste, Prüfsummen, Worker-Routen), `9bf92f5` PW-WEB-002-Fix; `npm run validate` grün. |
| Firmware | unverändert `46e7dca`; lokale `release/public`-Ausgaben gestasht. |
| Pin | Control `7f468f5`: Firmware `46e7dca`, Web `9bf92f5`. `tools/release check` im ersten Lauf grün. |
| Push | Alle drei `codex/v4.1-beta` auf GitHub. Hosted-CI Run 47648108095 gestartet. |

Prozesslücke: `update-timo`/`update-marco` sind vor `authorize` Pflicht,
Staging ist gesperrt und HA bietet das Update erst mit dem stabilen Manifest an,
das erst `promote` deployt.

### Hosted-CI, Import, Asset-Release, Web-PR

| Schritt | Ergebnis |
| --- | --- |
| Hosted-CI | Run 47648108095 bestanden (Control `7f468f5`, Firmware `46e7dca`, Web `9bf92f5`). |
| Import | Lokaler Diagnose-Zeiger beiseitegelegt (`candidate-index/4.1.0-beta.1.local-diagnostic.json.bak`). Receipt `d9e909dc…`, Artefakt `sha256:1e175db0…`. Alle vier Binärdateien byte-identisch mit dem lokalen Build. |
| `publish-assets` | Prerelease `v4.1.0-beta.1-assets`, 11 Dateien, Ziel `46e7dca`. |
| Web-PR | #42 (Entwurf), `validate-build-worker` und Cloudflare-Build grün. Die Vorschau liefert Installer, Fix und beta.1-Manifeste, die Manifeste verweisen aber auf `www`-Downloads (dort 404 bis `promote`). |

Blocker vor `authorize`: Keine der vier Beta-Abnahmen ist mit beta.1 über den
Kundenweg vor `promote` erreichbar; außerdem fehlen `PW_HA_URL`/`PW_HA_TOKEN`.
Entscheidung beim Produkteigentümer angefragt (A: Abnahmen direkt nach
`promote` mit Rückrollen; B: Wartungswege vor `promote`).

### Pipeline-Anpassungen (Entscheidung Produkteigentümer: Weg A)

| Commit (Control) | Inhalt |
| --- | --- |
| `87eb898` | Beta: die vier physischen Gates laufen direkt nach `promote` (`post_promotion_manual_gates`); `authorize` verweigert jedes fehlgeschlagene Gate; RC unverändert. |
| `c700b10` | `promote --ha-via-agent`/`--ha-evidence`: HA-Schritte ohne Token durch den Agenten; hält vor dem Website-Deploy an. |

Hosted-CI Run 47654238731 (Control `c700b10`), Receipt `00c3edb3…`, Bytes
weiterhin identisch; Asset-Release um das neue Receipt ergänzt; `authorize`
13:46 UTC.

### Veröffentlichung

| Schritt | Ergebnis |
| --- | --- |
| GitHub-Release | `v4.1.0-beta.1` (normal, kein Prerelease) an `46e7dca`, durch `promote`. |
| Marketplace | `promote` brach ab: Es erwartet `latest_version == 4.1.0b1`, der Marketplace führt Tags (`v4.1.0-beta.1`) und hatte das Repo seit 08:51 nicht neu gelesen. Repo per MCP neu gelesen; MCP-Benutzer hat den Marketplace-Hinweis nicht bestätigt, daher Installation mit dem Token des Produkteigentümers über `update.install` (`version: v4.1.0-beta.1`). Manifest `4.1.0b1`, HA-Neustart, Core RUNNING nach ~90 s, `passion_wave` geladen, drei Einträge `loaded`. |
| Website | Wrangler-Login abgelaufen; daher Runbook 8.6: Web-PR #42 gemergt (`ccd1d89`, Baum identisch mit `9bf92f5`). Nach ~60 s: beide stabilen Manifeste 4.1.0-beta.1, alle vier Downloads mit Receipt-Hashes, Installer auf beta.1 mit PW-WEB-002-Fix. |
| Journal | `promote`-Journal bleibt beim Schritt `install-hacs-and-restart` stehen (Website außerhalb des Prozesses deployt). |

Folgefehler für Control: `update_hacs_and_restart` muss das Tag `v<version>`
statt der PEP-440-Version vergleichen und das Repo vorher neu einlesen;
`tools/marketplace-status.mjs` aus dem Runbook existiert nicht.

### Beta-Abnahmen nach `promote`

| Gate | Ergebnis |
| --- | --- |
| `clean-install` | **bestanden** (20:37 UTC). Labor-Knob über `www` neu installiert (Music Assistant, „Büro“), S3 und Bridge 4.1.0-beta.1. Bridge-WLAN kam im selben Dialog **ohne USB-Trennung**: PW-WEB-002 physisch bestätigt. |
| `physical-cover-media` | **bestanden**. Erster Versuch „Nicht verfügbar“: Im Einrichtungsdialog war `media_player.sonos_roam_airplay` gewählt, ein MA-Player, der `unavailable` ist. Nach Umstellung auf „Roam 2“ über „Konfigurieren“: Titel, Interpret und Cover stimmen auf Medienseite und Cover-Schoner (Produkteigentümer „cover ok“). Diagnose: Bridge→S3-Cover 63 167 Bytes, Dekodierung 3 255 ms. |
| `update-timo`, `update-marco` | Auf Entscheidung des Produkteigentümers für beta.1 ausgelassen (nicht als bestanden eingetragen; die Pipeline kennt nur `passed`/`failed`). |

Befunde für beta.2:
- Einrichtungsdialog (`_connection_schema`) listet alle MA-Player aus der
  Entity-Registry, auch nicht erreichbare, ohne Kennzeichnung. Erreichbare
  zuerst anbieten, nicht erreichbare ausblenden oder markieren.
- Nach der Neuinstallation meldete PassionWave ein Statusproblem, bis der
  Eintrag entfernt und neu hinzugefügt wurde (alter Eintrag mit alter
  Setup-Kennung). Eine Neuinstallation mit neuer Kennung soll den bestehenden
  Eintrag per Discovery übernehmen oder eine Reparatur anbieten.
- `update.…_firmware` des Labor-Knobs: `installed_version` 4.1.0-beta.1,
  `latest_version` leer.
- Cover im Music-Assistant-Modus erscheint spät: gemessen `decode=3255ms`
  (63 KB, 512 px, ESPHome-`runtime_image` dekodiert zweimal: 368 px Vollbild
  und Medienseiten-Scheibe, Task Priorität 1 auf Core 0). Dazu 2,5 s
  Ruhezeit nach jeder Berührung und 2 s Mindestabstand zwischen Versuchen.
  beta.2: MA-Cover über `pw_cover` (JPEGDEC, blockweise direkt auf 368/124 px,
  wie Sonos Direkt), Ruhezeit nur für laufende Listen, Medienseite zuerst.

Ursache `latest_version` leer: Die Update-Entität las die Manifeste erst nach
dem ersten Abfrageintervall (6 h). Nach jedem HA-Neustart (hier die
Marketplace-Installation) blieb sie bis dahin leer, auch bei Timo und Marco.

Der HA-Token des Produkteigentümers war nach dessen „gelöscht“ noch gültig
(HTTP 200); die lokale Datei ist gelöscht, der Agent nutzt ihn nicht mehr.

## 2026-12-06 · Schritt 33: 4.1.0-beta.2 (Alarm, Kopplung, Update-Anzeige)

Auftrag des Produkteigentümers: beta.2 vollständig veröffentlichen, auf den
Labor-Knob spielen und Music Assistant sowie Sonos Direkt vollständig testen;
Roam 2 darf dabei nur mit Lautstärke 0 angesteuert werden.

| Bereich | Änderung |
| --- | --- |
| Timer und Wecker (S3) | Ende löst `start_alarm_ring` aus: Display wird geweckt (auch aus Schlaf und Bildschirmschoner), Timer- bzw. Weckerseite. Vibration nach `Timer-Alarm Vibration` (Aus / Einmal = drei Impulse / Wiederholen bis Stopp alle 1,5 s), unabhängig vom Klick-Feedback, Effekt aus „Timer Done Haptic Effect“. Stopp durch Drehen (wird verbraucht, keine weitere Aktion), jede Berührung, STOP/Reset auf der Seite oder nach 2 min. |
| Lautsprecher-Alarm | `Timer-Alarm Lautsprecher` 0–100 % (0 = aus, Standard). Sonos Direkt: `media_route::chime` → `pw_sonos` setzt die Lautstärke, liest sie zurück und spielt den eingebauten Sonos-Ton (`x-rincon-buzzer:0`) nur bei exakt bestätigter Lautstärke. Music Assistant: neue Aktion 18 (`ALARM_SOUND`) über die Bridge (generischer Weg, Bridge unverändert) → Integration spielt `/passion_wave/alarm.wav` als MA-Durchsage (`announce`, `announce_volume`). MA hebt Durchsagen auf seine Mindestlautstärke an; deshalb sendet die Integration bei 0 % nichts. Der Ton ist generiert (drei Glockenschläge, 16 kHz, keine Fremdaudiodatei). |
| Neu installierter Knob | Discovery eines eingerichteten Knobs mit neuer Setup-Kennung startet „Neu koppeln“: beide Prozessoren erhalten neue Schlüssel, der bestehende Eintrag bekommt Kennung, S3-Eintrag und Bridge-Registrierung; Medienplayer, Lichter und Freigaben bleiben. Kein Entfernen und Neuanlegen mehr. |
| Player-Auswahl | Der Dialog bietet nur erreichbare MA-Player an; ein konfigurierter, gerade nicht erreichbarer Player bleibt wählbar und ist markiert. |
| Update-Anzeige | `latest_version` wird direkt nach dem Einrichten gelesen statt nach 6 h. |
| Control | Marketplace-Tag `v<version>` oder PEP-440-Version gelten als exakt; `update_entity` wird bis zum Angebot wiederholt. Runbook ohne das fehlende `marketplace-status.mjs`. |

Nicht in beta.2 (Analyse für beta.3): Das MA-Cover dekodiert der S3 mit
ESPHomes `runtime_image` (3,3 s für 512 px, zweimal). `pw_cover` (JPEGDEC,
0,5 s) zeigt im Sonos-Weg nur Orbit-Scheiben; der Vollbild-Cover-Schoner
(Seite 6) hängt an `media_cover_image`. Ein Wechsel braucht beide Wege
gemeinsam. Ebenfalls offen: WebP-Senderlogos.

Prüfungen: HA-Testsuite 2026.8.2 und 2026.11.2 je 181 bestanden (neue Tests:
Update-Abfrage beim Einrichten, nur erreichbare Player, Neu-Kopplung,
Alarmton/0 % still); `tools/v41-check.sh` (Host-C++, Web-UI, HA) grün;
ESPHome-Konfiguration S3 und Bridge gültig; Control 47 Tests.

## 2026-12-07 · Schritt 34: 4.1.0-beta.2 veröffentlicht, Labor-Knob und Tests

| Schritt | Ergebnis |
| --- | --- |
| Kandidat | `prepare` und Kundendeltas in allen drei Repos; Pin Firmware `5dc988c`, Web `680a089` (Registry), Control `35dfc5c`. Lokaler Diagnose-Build grün (Firmware 1928 s, inklusive „Alarm testen“). `release check` grün (erster Lauf nur über dem lokalen Zeitbudget `integration_fast`, 147 s > 120 s). |
| Hosted-CI | Run 47706780401 bestanden. Import nach Beiseitelegen des lokalen Zeigers (`candidate-index/4.1.0-beta.2.local-diagnostic.json.bak`); Receipt `a2dce72f…`, Artefakt `sha256:6c8a2a47…`. Alle vier Binärdateien byte-identisch mit dem lokalen Build. |
| Assets | Prerelease `v4.1.0-beta.2-assets`, 11 Dateien, Ziel `5dc988c`. |
| Freigabe | `authorize` ohne Vorab-Gates; nach der Freigabe offen: clean-install, physical-cover-media, update-marco, update-timo. |
| Marketplace | `promote --ha-via-agent` legte `v4.1.0-beta.2` (normales Release, `5dc988c`) an. Installation durch den Produkteigentümer, HA-Neustart 14:39 UTC, Core RUNNING, `passion_wave` geladen, Neustart-Reparatur weg. |
| Website | Wrangler-Login weiter abgelaufen; Runbook 8.6: Web-PR #43 gemergt (`a0ef0dd`, Baum identisch mit `680a089`). Nach 70 s beide stabilen Manifeste 4.1.0-beta.2, alle vier Downloads mit Receipt-Hashes, Installer auf beta.2. |
| Knob-Update | Labor-Knob Büro über `update.install` (nur `entity_id`): Bridge und S3 4.1.0-beta.2, `phase=complete`, `last_error` leer, keine Offline-Phase im 10-s-Raster. Nach dem HA-Neustart zeigte die Update-Entität sofort eine Version (Fix aus beta.2 wirksam). |

Tests mit Roam 2 nur bei Lautstärke 0. Ein Wächter las die Lautstärke jede
Sekunde per UPnP und hätte sie auf 0 gesetzt; er musste nie eingreifen.
Kamerabilder: `.hil/optical/beta2-acceptance-20261207/` (lokal, mit SHA256SUMS).

| Music Assistant | Ergebnis |
| --- | --- |
| Sender über Knob (`/api/play`) | Roam 2 spielt Beats Radio, Cover-URL auf dem S3. |
| Spotify-Playlist über MA | Spielt; Bridge meldet „S3 hat Cover-URL übernommen“. |
| Nächster Titel / Pause aus HA | Neue Cover-URL 0,4 s nach dem Titelwechsel auf dem S3; Pause kommt an. |
| Vollbild-Cover | Von der Wetter-Startseite aus Medien-Vollbild nach rund 40 s ohne Bedienung; Titel sofort, Albumcover 15–35 s nach Start (bekannte Latenz, beta.3). |
| PNG-Senderlogo | TuneIn-Logo (PNG, 3,4 KB) erscheint nicht; nach über 60 s weiter Platzhalter. Neuer beta.3-Punkt (zusammen mit WebP). |
| „Alarm testen“, Lautsprecher 0 % | Display zeigt Wecker mit „Alarm“ und STOP; nach 120 s selbständig „Aus“/OFF. MA-Wiedergabe läuft unverändert weiter, keine Durchsage. |

| Sonos Direkt | Ergebnis |
| --- | --- |
| Umschalten | `/api/settings` Modus sonos + Roam 2: Neustart, Lautsprecher erreichbar. |
| Katalog des Labor-Knobs | Nichts abspielbar: Spotify braucht die gelernte Kontonummer (`sn` = 0 → UNSUPPORTED), `ma:`-Sender/Podcasts haben keine Stream-URL. Erwartetes Verhalten; ein reiner MA-Katalog ist für Sonos Direkt leer. |
| Stream-Sender (temporärer Test-Eintrag, danach entfernt) | Roam 2 PLAYING über `x-rincon-mp3radio`, Lautstärke 0; Knob zeigt Sendername und PLAYING trotz Weiterleitung. |
| Pause am Lautsprecher | Knob meldet STOPPED. |
| „Alarm testen“, Lautsprecher 0 % | Kein Sonos-Ton, Stream und Lautstärke unverändert. |
| Bildschirmschoner beim Abspielen | Auch mit Cover-URL bleibt die Wetterseite; im MA-Gegentest von derselben Seite erscheint das Medien-Vollbild. Bestätigt den beta.3-Punkt. |
| Rückstellung | Modus music_assistant, Lautsprecher leer, Vibration wieder „Wiederholen bis Stopp“, Roam 2 pausiert. |

Nicht prüfbar unter den Vorgaben: Lautsprecher-Alarm über 0 % (MA-Durchsage
und Sonos-Ton wären hörbar), Vibration und Stopp per Drehen/Berührung (keine
Eingabeinjektion in Produktionsfirmware), „Neu koppeln“ (braucht eine
Neuinstallation über die Website). Diese Wege decken die Integrationstests ab.

Gate `physical-cover-media` für beta.2 eingetragen (Kamera, Beobachtungen
oben). Offen: clean-install, update-timo, update-marco. Die sieben für beta.1
eingeschalteten Diagnose-Sensoren sind wieder deaktiviert.

Entscheidung des Produkteigentümers (2026-12-07): Timo und Marco bleiben auf
3.0.1-beta.16 und bekommen die nächste stabile Version; `update-timo` und
`update-marco` werden für beta.2 nicht durchgeführt und nicht als bestanden
eingetragen. `clean-install` bleibt für beta.2 offen.

## 2026-12-07 · Schritt 35: Benchmark TurnPilot, Übernahmen für beta.3

Vergleich mit dem TurnPilot (pilgrim.im) laut Produktseite:
[v41-turnpilot-benchmark.md](v41-turnpilot-benchmark.md). Vier Übernahmen,
unveröffentlicht (Linie beta.3):

| Übernahme | Umsetzung |
| --- | --- |
| Sonos-Favoriten übernehmen | UPnP `FV:2` in Seiten zu 20 (max. 100); Spotify und direkte Radiostreams in die Freigabe, Duplikate bleiben; einmal automatisch bei leerer Freigabe; Spotify-`sn` aus den Favoriten, wenn noch keine bekannt; Webinterface-Schaltfläche und `/api/sonos/favorites` |
| Wischen auf dem Cover | Bildschirmschoner mit Cover: rechts→links nächster, links→rechts voriger Titel (nur mit Titelsprung, Buddy-Regel wie die Tasten) |
| Drehverhalten | Gleichmäßig / Dynamisch (Vorgabe, wie bisher) / Boost; HA-Select „Drehverhalten“ und Webinterface |
| Dimmen am Netzteil | statt fest 15 min: HA-Number „Display Dimmen am Netzteil“ 0–120 min (0 = nie) und Webinterface |

Prüfung: `tools/v41-check.sh` bestanden (neu `tests/orbit_model_test.cpp`),
Docs-Index geprüft. Lokaler S3-Build `factory-s3.yaml` bestanden: OTA
7 697 952 Bytes gegenüber 7 689 456 Bytes beta.2 (CI), also etwa
+8,5 KB; Flash 94,7 %, RAM 56,3 %. Noch nicht auf einem Knob getestet.

## 2026-12-07 · Schritt 36: clean-install beta.2 bestanden, Feedback

| Gate | Ergebnis |
| --- | --- |
| `clean-install` | **bestanden** (16:35 UTC eingetragen). Labor-Knob über `www` gelöscht und neu installiert (Music Assistant, „Büro“), S3 und Bridge 4.1.0-beta.2; in HA beide Prozessoren verbunden, Update-Entität zeigt beta.2 auf beiden. Eingetragen auf den Contract-OIDs (Firmware `5dc988c`, Web `680a089`), danach zurück auf `codex/v4.1-beta`. |

Feedback des Produkteigentümers und Umsetzung (für beta.3):
- **Website-Installer, falsche Steckrichtung:** ESP Web Tools meldete nur
  einen inkompatiblen Chip und blieb dann auf „Connecting“ hängen.
  - `assets/site.js` erkennt die Seite jetzt an der USB-Vendor-ID: Espressif-USB beim S3, USB-UART-Brücke beim ESP32.
  - Bei falscher Seite schließt sie den Port und meldet „Stecker um 180° drehen“. ESP Web Tools zeigt einen fehlgeschlagenen `open()` als Hinweis an und öffnet keinen Dialog.
  - Web-Commit `22cc6f2`, noch nicht live.
- **Logo in HA fehlt:**
  - Seit HA 2026.3 liefert eine Custom-Integration ihr Logo selbst mit, in `custom_components/passion_wave/brand/`.
  - Neu sind dort `icon.png` (256 px) und `icon@2x.png` (512 px): das Markenzeichen der Website, erzeugt mit `tools/build-brand-icon.py`.
  - Kommt mit dem nächsten Marketplace-Release.

## 2026-12-07 · Schritt 37: Cover-Karussell, Kandidat 4.1.0-beta.3

Auftrag des Produkteigentümers: nächstes und voriges Cover als wischbare
Auswahl, Start per Tippen, mehrfach wischen; beta.3 vollständig
veröffentlichen, auf den Knob spielen und alle Funktionen testen.
Entscheidungen: Music Assistant und Sonos Direkt, ganze Warteschlange,
Drehen bleibt Lautstärke, nach 6 s zurück.

| Bereich | Umsetzung |
| --- | --- |
| Modell | `pw_carousel_core.h`: Seiten zu 10, 30 Titel um den gewählten, Wiederholung nach 5 s, bei jedem Öffnen neu gelesen |
| Anzeige | `pw_carousel.h`: Overlay auf `lv_layer_top`, 216 px Mitte und 96 px Nachbarn, Vorschaubilder auf Kern 0 mit den `pw_cover`-Dekodern, fünf in PSRAM; Neuzeichnen direkt beim Wischen |
| Sonos Direkt | `Browse Q:0` mit Interpret und Cover, Position aus `GetPositionInfo`, Start über `Seek TRACK_NR` und `Play`; Cover-Bildschirmschoner auch während der Wiedergabe |
| Music Assistant | S3-Textsensor „PassionWave Queue Request“ → `carousel.py` (MA-Client `get_queue_items`, Bildproxy 256 px, `play_index`) → S3-Action `pw_queue_window` |
| Abnahme | S3-Action `pw_carousel_input` (next, previous, tap, close, state) |

Prüfungen: `tools/v41-check.sh` grün (neu `carousel_core`), HA-Tests 2026.11.2
grün (neu `test_passion_wave_carousel.py`), lokaler S3-Build `factory-s3.yaml`
Flash 94,9 %, RAM 56,5 %. Die MA-Schnittstelle (`get_active_queue`,
`play_index`, `get_media_item_image_url(size)`, Player-ID = `unique_id`) im
HA-Image 2026.11.2 geprüft.

## 2026-12-07 · Schritt 38: 4.1.0-beta.3 veröffentlicht, Labor-Knob und Tests

| Bereich | Ergebnis |
| --- | --- |
| Veröffentlichung | Marketplace `v4.1.0-beta.3`, Website (beide Manifeste, vier Downloads per Hash geprüft, Installer mit 180°-Hinweis). `promote` endete an `wrangler` (Login abgelaufen); Website nach Runbook 8.6 über Web-PR #44 (Baum gleich Kandidat). |
| Integration | Vom Produkteigentümer aus dem Marketplace installiert, HA neu gestartet, drei Einträge geladen. |
| Update Labor-Knob 6ea024 | Erster Versuch mit schlafendem S3: Bridge aktualisiert, Auftrag mit „Not connected“ abgebrochen; danach setzte das Öffnen der seriellen Schnittstelle die Bridge vor der Boot-Bestätigung zurück (Rollback auf beta.2). Zweiter Versuch: beide Prozessoren auf beta.3. |

Fehler und Korrekturen für beta.4 (auf `codex/v4.1-beta`, nicht veröffentlicht):

| Commit | Inhalt |
| --- | --- |
| `70a9eb5` | Update wartet, bis beide Prozessoren mit HA verbunden sind (Status-Entität verfügbar). |
| `78b03bc` | Karussell MA: music-assistant-client 1.6 schreibt `w=$256&h=$256`; weserv liefert dann 640 px (69 KB statt 11,5 KB). Die Integration repariert die URL. |
| `7a6e876` | Sonos Direkt: Karussell nur, wenn der Lautsprecher `x-rincon-queue:<uuid>#0` spielt. Music Assistant spielt seine eigene Warteschlange (`#22`, 12 Titel); beta.3 bot dabei die alte Sonos-App-Warteschlange (3830 Titel) mit falscher Position an, Tippen hätte in der MA-Warteschlange gesucht. |
| `51a1907` | „Wach halten“ und „scrollwheel Vibration“ überlebten keinen Neustart: Template-Schalter ohne `restore_mode` sind `ALWAYS_OFF` und überschreiben beim Start den gespeicherten Wert. Jetzt `restore_mode: DISABLED`. Vibration beim Drehen war dadurch nach jedem Neustart aus. |

Tests auf beta.3 (Kamera `.hil/optical/beta3-acceptance-20261207`, Roam 2 auf Lautstärke 0, Wächter aktiv):

| Test | Ergebnis |
| --- | --- |
| Drehverhalten, Dimmen am Netzteil | HA → Knob und Web → HA ohne Neustart; zurück auf Dynamisch / 15. |
| MA-Karussell öffnen | Fenster aus HA (aktuell 0, 94 Titel), weserv-Cover sichtbar. |
| Mehrfach wischen | Wischer vor der Antwort bleiben erhalten; viermal weiter bis „Wings“. |
| Tippen startet | `p:`-Anfrage, MA spielt den gewählten Titel („I Try“), neues Fenster zeigt ihn als aktuell. |
| Schließen nach 6 s | Ja. |
| „Alarm testen“, Lautsprecher 0 % | Weckerseite, nach 120 s selbständig aus; kein Ton, Lautstärke unverändert. |
| Sonos Direkt umschalten | Neustart, Roam 2 erreichbar; leerer Katalog zeigt „Einrichten“-QR (Systemebene, liegt über dem Karussell, gewollt). |
| Favoriten-Import | 3 gelesen, 3 nicht unterstützt: die Favoriten des Roam 2 sind Sonos-Radio-Kategorien (Container). Kontonummer 5 gelernt und übernommen (bleibt gespeichert). |
| Cover-Schoner beim Abspielen (Sonos) | Orbit-Standby mit Cover und Titel: beta.2-Punkt behoben. |
| Sonos-Karussell | `Q:0` mit Lautsprecher-Covern; Tippen auf +2 → UPnP Track 4 („Kapitel 03“). |
| Rückstellung | Modus music_assistant, Lautsprecher leer, Katalog leer, Roam 2 pausiert. |

## 2026-12-08 · Schritt 39: 4.1.0-beta.4 veröffentlicht, Cover-Ursache, Alpha-Modus

Freigegeben: Firmware `1e4798f`, Web `6d550fa`, CI-Lauf 48053531614,
Asset-Release `v4.1.0-beta.4-assets`, Integration v4.1.0-beta.4 (Marketplace,
Eigentümer), Web-PR #45 gemergt (Wrangler ohne Token, wie beta.3). Labor-Knob
„Büro_rotaryknob“ per logischem HA-Update: Bridge, dann S3, 14:04 → 14:07,
Phase `complete`. Timo und Marco bleiben auf 3.0.1-beta.16.

Befunde während der Abnahme:

| Befund | Ursache | Behebung |
| --- | --- | --- |
| „Nicht verfügbar“ auf der Medienseite | Music Assistant verlor den Sonos um 03:52 und versuchte es nicht erneut | MA-App neu gestartet (Eigentümer) |
| Kein Vollbild-Cover, Cover verschwindet | fanart.tv-Originale bis 765 KB (Grenze 320 KB), PNG/WebP-Logos | weserv-JPEG für Internet-Cover (`063b926`) |
| Playlist-Cover fehlt immer | Bridge-UART-Asset: 512-px-Cover (75–93 KB) brauchte 7 s, danach `Asset-Fehler cover code=13` (Prüfung auf freien *internen* RAM, obwohl JPEG-Puffer im PSRAM liegen); alle 12 s neuer Versuch | MA-Cover lädt der S3 direkt (`pw_cover`, wie Sonos Direkt), Bridge-Route aus (`2c23e34`) |
| Weiße Ränder im Vollbild | `online_image` skaliert nicht-quadratische Bilder in die 368 px hinein | 368×368 mit `LV_IMAGE_ALIGN_COVER`, direkte Frames sind zentriert zugeschnitten |
| Lautstärke im Vollbild passte nicht zum Theme | eigener pinker LVGL-Bogen | Orbit-Indikator der Medienseite (`orbit_ui.h`) |
| Regen immer „—“ | met.no liefert kein `precipitation_probability` | offen, beta.5 (mm bzw. Stundenvorhersage) |

Diagnose ohne Serielle: die deaktivierten Diagnosesensoren `ESP32 Media Cover
Proxy/URL Status`, `ESP32 Radar Proxy Status` und `S3 Radar Proxy Status/Bytes`
wurden in HA aktiviert; ihre Historie zeigte die Schleife Übertragung → code=13.

Alpha-Modus (`1644c19`, `docs/alpha-channel.md`): `tools/alpha` baut lokal mit
`x.y.z-alpha.0+devN`, flasht per ESPHome-OTA im LAN und prüft die Version über
`/api/status`; `check` lief in 17 s mit einer Ausgabezeile. OTA-Pfad bisher nur
per `config` geprüft (Ersatz der Version greift), erster echter Lauf in der
nächsten Alpha-Runde.

## 2026-12-08 · Schritt 40: Abnahme beta.4 durch den Eigentümer (Test 2), Rückmeldungen

Ergebnis Test 2 (MA, Spotify-Playlist auf dem Roam 2):

| Punkt | Rückmeldung | Bewertung |
| --- | --- | --- |
| A1 Playlist-Cover | weder kleines noch Vollbild-Cover, Skip daher nicht prüfbar | **Fehler beta.4**, Ursache unten |
| A2–A7 Füllen, Lautstärke im Vollbild, Karussell, Schließen, Radio-Karussell, Tipp aufs kleine Cover | nicht prüfbar (hängen am Cover) | nach der Behebung erneut testen |
| A8 Vibration | spürbar | bestanden |
| B1 Alarm mit Lautsprecher > 0 % | am Lautsprecher nicht hörbar | **Fehler**, offen |
| B2 Boost | „very responsive“ | bestanden |
| B3 Dimmen am Netzteil | nicht geprüft, Dauer fehlte | Dauer im nächsten Test angeben: 15 min ohne Eingabe (HA „Display dimmen am Netzteil“) |
| B4 Deep Sleep | nicht geprüft, Dauer fehlte | auf Akku, „Wach halten“ aus, keine Wiedergabe: Display aus nach 60 s, Deep Sleep 75 s danach (≈ 2,5 min); im Test angeben |
| B5 Logo beim Start | kein Logo | **neu**: Startlogo, 3 s stehen lassen |
| B6 180°-Hinweis im Web-Installer | kommt | bestanden |
| B7 QR schließen | Tipp aufs Display schließt | bestanden |

Neue Fehler und Vorgaben des Eigentümers:

- Auf der Wetterseite soll Drehen die Lautstärke ändern, nicht die Tage
  (gleiche Regel wie überall: Drehen = Lautstärke).
- Die Schwachstellen der Bewertung (QR-Fehlauslösung beim Wischen, HA-Knöpfe
  in Sonos Direkt, Wetter schwer lesbar, Systemeinstellungen überladen,
  IP abgeschnitten, kein Akkustand, zwei verschiedene Cover-Schoner) nach den
  zentralen Vorgaben ändern, bei Unsicherheit beim Eigentümer nachfragen
  (HA-Seite `claude-auftraege`).

Ursache „kein Cover“ (A1): beta.4 lässt MA-Cover vom S3 selbst laden
(`pw_cover`) und hat die Bridge-Route abgeschaltet, startet die
Lade-Task `pw_cover::fetcher.start()` aber nur im Sonos-Zweig von
`v41-app.yaml`. In MA kam die URL an (Bridge-Sensor „S3 hat Cover-URL
übernommen“, `resolved=118`, MA-Imageproxy 512 px, Baseline-JPEG 65 KB,
HTTP 200), heruntergeladen wurde sie nie. Die Abnahme vor dem Release lief nur
mit Sonos Direkt und auf der Kamera; MA-Cover waren nicht im eigenen Test.
Behebung `30837b8`: Task in beiden Modi starten, Regressionstest
`tests/test_v41_cover_fetcher.py` im `tools/v41-check.sh` (schlägt auf beta.4
fehl). Noch nicht geflasht: erster echter `tools/alpha`-Lauf, danach A1–A7
erneut.

Lehre für die Abnahme: vor jedem Kandidaten beide Modi (MA und Sonos Direkt)
selbst prüfen, im MA-Modus mindestens Cover klein, Vollbild und Skip über
die Diagnosesensoren und die Kamera.

## 2026-12-08 · Schritt 41: Alpha-Modus, Backlog beta.5, Absturz nach OTA

Erster echter Alpha-Lauf (`tools/alpha`). Was der Lauf an Werkzeug-Fehlern
zeigte, ist behoben:

- `tools/alpha` stürzte beim ersten S3-Build ab, weil der Build-Ordner von
  einem deterministischen Release-Build konfiguriert war (`/root/.cache`
  gegen `/config/.esphome`). `reset_foreign_cmake()` löscht so einen fremden
  CMake-Ordner (danach einmal Vollbuild, ca. 10 min).
- Kein Build mehr starten, während Dateien geändert werden: dev3 und dev5
  enthielten Zwischenstände.

MA-Cover (Backlog 0): Der S3 dekodierte das Cover („Cover aktiv“), der
Abgleich in `v41-app.yaml` verlangte aber das Legacy-Widget
`media_page_cover_image_widget`, das Orbit beim Start auf `nullptr` setzt.
Orbit bekam das Cover deshalb nie. Neuer Diagnosesensor „S3 Cover Status“
(Ladezeit, HTTP, Bytes, Decode-Zeit).

Umgesetzt (Backlog 1–16, außer 10): Wetter (Drehen = Lautstärke, Tipp wechselt
den Tag, Regen in mm, Min/Max-Bogen mit rotem Punkt, Regen der nächsten
2 h stündlich), Wetter in Sonos Direkt über Open-Meteo mit Ort aus der
Weboberfläche, Radar/Haus/Fotos ohne HA ausgeblendet und im Web ausgegraut,
JPEG-Prüfung für Radar Code 13 gelockert, Fünffach-Tipp nur aus kurzen Tipps
(nie aus Wischern), Systemseite reduziert, IP zentriert, Akkustand unten,
ein Cover-Bildschirmschoner (3A), Web-Update in Sonos Direkt erst Bridge dann
S3, in MA über das logische HA-Update samt Hinweis „Integration veraltet“,
Startlogo 3 s (Eigentümer: Symbol 2 „Ring mit Lücke“, Name „Orbit“).
Offen für beta.6: HA-Fotoquellen im Web anklickbar (Backlog 10).

### Absturz nach jedem S3-OTA (dev7 bis dev14)

Symptom: OTA erfolgreich, `verify-s3` scheitert, der Knob meldet weiter dev3.
Der Bootloader rollt zurück, weil der S3 innerhalb der 90 s bis
`boot_is_good_after` neu startet. Der S3 hat im Produkt keinen eigenen
USB-Anschluss (am Mac nur der CH340 der Bridge), ein Backtrace war nicht
lesbar; Markierungen über das HA-Log kamen nicht an, weil der S3 vor der
API-Verbindung starb.

Vorgehen: Vermutungen (Startlogo vor LVGL, JPEG-Prüfung, Zeichencode) per
Bisect ausgeschlossen (dev8, dev10, dev11), dann eine Relais-Diagnose: der S3
schickt Markierungen über die UART-Verbindung an die Bridge (`DIAG_TEXT`), die
Bridge loggt sie, HA nimmt das Bridge-Log auf. Ergebnis dev14: alle neuen
Pfade liefen durch, freier Stack der Hauptschleife 2572 B, interner RAM
58 KB; WLAN nach 4,9 s, letzter Lebensbeweis 5,56 s.

Ursache: `/api/status` baute das JSON als ein einziger Ausdruck mit etwa 90
temporären Strings; beta.5 fügte zehn Felder hinzu. Alle Temporäre eines
Ausdrucks leben bis zu dessen Ende, GCC reserviert ihren Platz beim Eintritt
in die Funktion. Der Web-Server-Task hat nur 4096 + 256 B Stack: die erste
Statusabfrage nach dem Start (`tools/alpha verify` fragt sofort) lief über.
Behebung `1b2ba43`: JSON in kurzen Anweisungen, `Settings::save()` ebenso;
Regressionstest `tests/test_v41_web_stack.py` (höchstens 8 Teile je Ausdruck
in `pw_web.h` und `pw_catalog.h`). dev15 läuft über die 90 s hinaus.

Nebenbefunde mit Test: `if/else`-Kette im Update-Status durch eine eingefügte
Zeile zerrissen (Build-Fehler, `tests/test_v41_update_flow.py`); Akkustand bei
y=342 außerhalb des Textradius 172, wurde nie gezeichnet (jetzt y=336).

Lehre: Für den S3 gibt es ohne USB nur das Relais über die Bridge. Die
Diagnose ist wieder entfernt; bei einem nächsten Absturz vor der API-Verbindung
zuerst dieses Relais einbauen statt zu raten (spart Bisect-Runden à 10 min).

## 2026-12-08 · Schritt 42: Test 3 des Eigentümers, Korrekturen (dev18–dev22)

Rückmeldung zu Test 3 (A1-B4), alle Befunde mit Regressionstest in
`tests/test_v41_test3.py` (plus `tests/test_passion_wave_carousel.py`).

Ursachen, die mehr als einen Befund erklärten:

- **ESPHome `web_server_idf` kennt nur 200/204/400/401/404/409/422.** Jeder
  andere Code geht als „500 Internal Server Error“ hinaus. „Sonos Favoriten
  übernehmen“ antwortete 202 (S3: Fehler 500), die Startseite bei gültigem
  ETag 304 (N7: leere Antwort, der Browser behielt die Seite der Vorversion;
  die drei vermissten Karten gab es erst seit 16:36). `send_()` bildet jetzt
  auf bekannte Codes ab, die Seite geht immer ganz hinaus (24 KB) und lädt
  sich nach einem Firmware-Wechsel selbst neu.
- **LVGL meldet nach einem Wisch einen Klick.** Der 360-px-Knopf des
  Vollbild-Covers führte nach jedem Wisch (und nach einem Karussell-Tipp)
  zurück zur Medienseite (A5). Dazu galt ein Wisch, dessen letzter Punkt nahe
  am Start lag, als Tipp und wählte im Karussell einen Titel. Neu:
  `touch_swipe_moved` (größte Auslenkung ≥ 24 px) und Sperre des Knopfs.
- **Falsche Playlist in MA (20:37).** Die Knob-Liste ist seit 4.1 der
  Katalog, die Bridge spielt per Index aus der HA-Bibliothek. Index 0 war
  dort ein anderer Eintrag (11 Titel ab „Gitarrenschmiede“ statt „Kontor
  Sunset Chill 2027“, geprüft über das Spotify-Embed). Neu: der S3 sendet
  `c:<seq>:<Katalog-ID>` an HA, die Integration spielt den Katalogeintrag.
- **Startlogo am Netzteil (N1):** Orbit baut seine Wurzel auf derselben
  Top-Ebene und verdeckte das Logo; es bleibt jetzt 3 s im Vordergrund.
  Kamera: nach USB-Reset am Netzteil ist das Logo zu sehen.

Weitere Änderungen: Lautstärke-Bogen „jetzt“/„+3 h“ (N2, vorher stand „2 h“
bei drei Stunden), Systemseite mit Lauftext und Haus (N4), Timer/Wecker als
eine Seite mit Reitern und antippbaren Ziffern, Uhr-Abzeichen oben auf allen
Seiten, Weboberfläche: Helligkeit (Feature, 30-100 % des Themenwerts),
Dimmen im Akkubetrieb (Standard 60 s, Display aus 90 s), Timer/Wecker am
Lautsprecher (B1, nur MA), letzter Startgrund (B4, Tiefschlaf sichtbar);
Radio-Suche mit Stream-Adresse statt Verzeichnis (radio-browser.info war
gestört, 503/502), MA-only-Einträge markiert („Keine Inhalte“ in Sonos
Direkt), Knob-Text „freigegeben“ statt „verfügbar“.

Werkzeug: `pw_test_input` (nur mit gekoppeltem HA) dreht, tippt, hält und
wischt über den echten Touch-Pfad; damit sind Bedienabläufe ohne Finger
prüfbar. `tools/alpha ha` kopiert mit `rsync --inplace` (die SMB-Freigabe
verweigert rsyncs Temp-Namen „._*“).

HIL dev20/dev21 (Kamera, `pw_test_input`): Fehler 500 weg, neue Karten
sichtbar, Wetter „jetzt“/„+3 h“, Reiter Timer/Wecker, „Wecker an“,
Systemseite mit laufender Versionszeile und Haus-Knopf. Gefunden und
behoben: Drehen auf der Zeitseite lief noch über den alten Timer-Zweig
(Seite 23 war von `orbit_rotate` ausgenommen: Minutenschritte von der
gespeicherten Dauer, Minimum 10 s); nach dem Start zeigte die Seite 01:00
statt der gespeicherten Dauer; Hinweis abgeschnitten, Reset-Knopf kaum
sichtbar (jetzt mit Ring); Abzeichen lag unter dem Rand (y 26 → 34, auf der
Medienseite links neben dem Cover); „Display Helligkeit“ war in HA
„unbekannt“ bis zur ersten Änderung.

Offen: S4 (Moduswechsel zurück nach MA „nicht sauber“) ohne Details nicht
nachvollziehbar, im Selbsttest geprüft; Akkulaufzeit-Optimierung für beta.6.

## 2026-12-08 · Schritt 43: 4.1.0-beta.5 auf dem offiziellen Weg

- Commits `d77269f` (Korrekturen Test 3), `36f0048` (Versionsflächen),
  `8c4bbee` (Release-Zusammenfassung, Doku-Index `alpha-channel.md`); Web
  `13ff4af` und `8cdd3d4` (Registry beta.5), Control `ccf3fab` (Pin).
  `prepare` hatte den historischen Satz „Knobs set up with 4.1.0-beta.4 have
  no recovery code yet“ auf beta.5 umgeschrieben; zurückgesetzt.
- Lokaler Diagnose-Build (Node 22.18.0 über `with-pinned-node.sh`): alle
  Gates grün, nur das Zeitbudget `full_cold` überschritten (3793 s > 3300 s,
  lokale Maschine); `check` ebenso (`integration_fast` 336 s > 120 s).
- Hosted-CI-Lauf 48173546902 grün, Import verifiziert (Receipt
  `11ea332a…`), Asset-Release `v4.1.0-beta.5-assets` (11 Assets),
  Web-PR #46, `authorize` ohne Vor-Gates, `promote --ha-via-agent` hat
  `v4.1.0-beta.5` im Marketplace veröffentlicht und auf die Installation
  durch den Eigentümer gewartet.
- 2026-12-09: Eigentümer installiert `v4.1.0-beta.5` (14:11) und startet
  HA neu (16:24); Core läuft, `update.passionwave_update` zeigt beta.5, alle
  drei `passion_wave`-Einträge geladen. Erneutes `promote --ha-evidence`
  scheiterte nacheinander an drei Stellen:
  1. „Dirty-State weicht ab“: der Fortschrittslog war uncommittet. Die
     Fingerprint-Prüfung hasht auch `git diff HEAD` der getrackten
     `release/public`-Dateien; diese Build-Ausgaben müssen im Zustand des
     Builds bleiben, nur fremde Änderungen gehören in den Stash.
  2. Wrangler-OAuth seit 17.10. abgelaufen; Eigentümer hat `wrangler login`
     erneuert (der erste Versuch wurde nicht abgeschlossen).
  3. Deploy der stabilen Website gelang (Worker-Version `4318594a`), dann
     `verify-stable-payloads` mit HTTP 403: Cloudflare beantwortet den
     Standard-Agenten `Python-urllib` jetzt mit Fehler 1010 (Gerät, HA/aiohttp,
     curl und Browser bekommen 200). Der automatische Rollback scheiterte
     zusätzlich, weil das Tool den ältesten Eintrag aus
     `wrangler deployments list` (aufsteigend sortiert, max. 10) und dessen
     Deployment-ID statt der Worker-Version nahm. Live blieb der korrekte
     neue Stand; alle vier Payloads per curl byte-gleich zum Receipt.
     Wiederaufnahme mit eigenem User-Agent nur für diesen Lauf (Hash-Prüfung
     unverändert): `promote.json` `passed`. Fix im Control-Repo `5b1e653`
     mit zwei Regressionstests (nicht gepusht).
- Website live: `/install/` und beide Manifeste melden 4.1.0-beta.5.
  Web-PR #46 gemergt (`436bda6`).
- Büro_rotaryknob über die HA-Update-Entität auf 4.1.0-beta.5 (Bridge zuerst,
  dann S3): 17:08:18 → 17:09:48, 90 s. Danach 55/55 Entitäten verfügbar,
  „Display Helligkeit“ direkt nach dem Boot veröffentlicht (100).
- Offen: `clean-install`, `physical-cover-media` (Kamera zeigt das Display
  nicht mehr), „c:“-Playlist-Pfad (braucht Wiedergabe am Roam 2), Sonos-
  Direkt-Selbsttest (PIN). Timo und Marco bewusst nicht aktualisiert.


## 44. beta.6 – Fotos aus HA, Radar in Sonos Direkt, Bridge-Taktsenkung

- 2026-12-09/10: Umfang beta.6 umgesetzt (Commit `b5579bb`): Fotoquellen aus
  HA-Medienquellen im Webinterface (nur MA-Modus, in Sonos ausgegraut),
  drei Fotos je Knopf alle 30 min, DWD-Regenradar in Sonos Direkt (über die
  Bridge, drei Zoomstufen), Bridge-DFS 80/240 MHz mit Latenzfenster.
- Hardwaretests (Alpha Bridge dev26, S3 dev25):
  - Bridge im simulierten Akkubetrieb 80 MHz im Leerlauf, 240 MHz bei Eingabe
    und nach Simulationsende; Radar über UART auch bei 80 MHz.
  - Sonos Direkt: Mehr-Seite (Radar, System, Profil), DWD-Radar mit Zoom,
    Wetter, Drehen = Lautstärke (Roam 2 auf 0), Katalog-Wiedergabe, Pause.
    Wechsel zurück zu MA sauber (alle Entitäten, HA-Radar, Cover).
  - „c:“-Pfad in MA: HA startet `music_assistant.play_media`, Roam 2 spielt
    den MA-Stream (Lautstärke 0).
- Gefundene Fehler, jeweils mit Regressionstest:
  1. Bridge-Build: `std::clamp(int32_t, int, int)` – Action-Ints sind auf
     Xtensa `long`; Regel-Test für alle Actions.
  2. Sonos-Radar Code 2: Bridge-HTTP-Client ohne CA-Store, HTTPS scheiterte
     sofort; der 750-ms-Retry erzeugte vermutlich das Link-Flattern.
     `crt_bundle_attach`, Stack 12 KB, HTTPS-Timeout 10 s.
  3. Fotoquellen: Direkt nach einem HA-Neustart war iCloud noch nicht
     bereit; die unvollständige Liste blieb 30 min im Cache und
     „Fotoquellen aktualisieren“ half nicht. Unvollständige Listen gelten
     jetzt nur 60 s. Ein Fehler einer Quelle (iCloud: „not finished
     indexing“, IndexError) bricht nicht mehr die ganze Liste ab.
  4. Fotos am Knopf: Die Bridge lud sie über `homeassistant.local`, das im
     Netz des Eigentümers nicht auflöst (Code 2 nach ~9 s DNS-Timeout);
     Floorplan und Radar kommen schon als absolute IP-URLs. Neue
     Bridge-Action `pw_photo_base` (gespeichert), die Integration sendet bei
     jedem Rendern `get_url` (intern). Ein Fehler zeigte endlos „Lade Bild“,
     jetzt „Kein Foto“. Alpha Bridge dev27/S3 dev28 per Kamera geprüft:
     Foto sichtbar, falsche Adresse → „Kein Foto“, korrigiert → Foto.
  5. Fotos kamen zufällig „truncated“ an: `StreamReader.read(n)` liefert
     höchstens n Bytes, oft nur den ersten Block (große iCloud-Fotos wären
     fast immer gescheitert). Jetzt ganzer Body mit Größenlimit.
- Beobachtet, nicht geändert: MA-Entität `media_player.roam_2` stand seit
  16:25 still; DWD-Grundkarte hell gegenüber dem Nacht-Theme.
- Release-Check fand: neuer Diagnosesensor „ESP32 CPU Minimum“ ohne
  `disabled_by_default` (Vertragstest) – behoben vor dem finalen Pin.
- Release 10.12.: CI-Lauf 48525976544, Promotion 8/8, Website-PR #47
  gemergt. Büro-Knopf: Bridge per ESPHome-OTA mit der offiziellen
  `esp32-4.1.0-beta.6.ota.bin` (md5 9ad5008a…; die Alpha meldete schon
  „4.1.0-beta.6“, daher bot weder Integration noch Bridge das Update an),
  S3 über `update.wohnzimmer_rotaryknob_firmware`. Danach geprüft: Cover,
  Radar, Fotos (4 von 5 Ladevorgängen ok, ~2 s), Taktsenkung 80 MHz im
  simulierten Akkubetrieb. Timo und Marco nicht aktualisiert.
- Beobachtet für beta.7: erster Foto-Abruf direkt nach dem Radar (Seite
  über Wetter betreten) lief in Code 10 (Timeout, 12 s), die folgenden
  sofort ok – vermutlich belegter Asset-Proxy der Bridge; ein Retry auf
  dem S3 wäre die Lösung.

## 45. beta.7 (Alpha) – Katalog-Playlists in Music Assistant, Sichern/Massenimport, Spotify-Suche ohne App

- Fehler (Eigentümer, 10.12. 18:19): „Kontor Sunset Chill 2027“ aus dem
  Katalog spielte, das Medienfenster blieb offen und die Titelliste blieb
  bei „Wird geladen“. Ursachen: (1) der „c:“-Start (beta.5) beendete nur
  den Ladezustand, nichts schloss das Fenster; (2) die Titelliste fragte
  die Bridge nach der Playlist an der Katalog-Position, die Bridge kennt
  aber nur die HA-Bibliothek (gleicher Fehler wie beta.5 Test 3 beim
  Abspielen). Jetzt antwortet HA auf „c:“ mit `pw_picker_titles` (erste
  Seite der MA-Warteschlange, oder Fehler), das Fenster schließt dann;
  weitere Seiten mit „W:“, ein Titel startet sein Warteschlangen-Element
  („p:“). Ein Wächter beendet jede unbeantwortete Titelanfrage nach 40 s.
- Webinterface: Freigabe sichern (JSON-Datei), Datei laden (ersetzen oder
  ergänzen), viele Spotify-Links/Stream-Adressen auf einmal. Neuer
  Endpunkt `/api/catalog/import` schreibt einmal statt einmal pro Eintrag.
  Titel werden auf 80 Byte gekürzt (vorher 80 Zeichen: lange Titel mit
  Umlauten/Emoji wurden abgelehnt).
- Spotify-Suche ohne eigene Spotify-App: im Music-Assistant-Modus sucht
  HA über Music Assistant und dessen Spotify-Anmeldung („s:“, search.py);
  leere Suche = Playlists der MA-Bibliothek. Sonos Direkt behält Links und
  die optionale eigene Spotify-App.
- Alpha S3 dev29 (Bridge unverändert offizielle beta.6). Über die Web-API
  geprüft: Import 1 hinzugefügt / 2 übersprungen (Duplikat, ungültig),
  Entfernen, Suche validiert (Zeilenumbruch → 400) und erreicht HA als
  „s:1:Sunset“.

### 45a. beta.7 Alpha – Test nach HA-Neustart (10.12., 19:30–19:45)

- Suche über Music Assistant: „Kontor“ und „Sunset“ liefern Spotify-Playlists
  (je etwa 3 s), leere Suche listet 27 Bibliotheks-Playlists. Fehler gefunden:
  eine MA-Playlist ohne Namen erschien als „library://playlist/118“; jetzt
  „Playlist ohne Namen“ (Regressionstest
  `test_untitled_library_playlist_gets_a_readable_title`).
- Katalog-Start (über `/api/play`, Lautstärke 0): `c:1` → HA startet in 7 s,
  antwortet mit 20 von 85 Titeln, der Knopf übernimmt sie (`pending` leer,
  `has_more`). „W:“ (weitere Seiten) und „p:“ (Titel antippen) nur per Test
  geprüft: ohne Kamerablick keine blinde Bedienung des Auswahlfensters.
- Hinweis: Das Öffnen der USB-Seriell-Schnittstelle des S3 startet ihn neu
  (USB_UART_CHIP_RESET), auch mit DTR/RTS aus.

### 45b. beta.7 – Auffälligkeiten (Eigentümer, 10.12. abends)

- Name: Das Gerät heißt „Orbit“, klein daneben „by Passion Wave“. Das fehlt
  bisher überall: Das Webinterface zeigt „Passion Wave“ (Titel und
  Kopfzeile, nur ein Farbkreis als Symbol), die HA-Integration heißt
  „PassionWave“ und hat kein eigenes Symbol. Soll: Webinterface und
  HA-Integration zeigen „Orbit“ mit Symbol und „by Passion Wave“.
- Podcasts: Die Spotify-Suche im Webinterface sucht nur Playlists und Alben.
  „Handelsblatt“ findet deshalb nur die Playlist „Handelsblatt Disrupt“; die
  Podcasts (z. B. „Handelsblatt Morning Briefing“) liefert Music Assistant
  nur mit dem Suchtyp „podcast“ (`library://podcast/22`). Der Katalog kann
  Podcasts schon als `ma:`-Eintrag (Art „podcast“, nur Music Assistant).
- Play/Pause: Der Knopf zeigt immer „Play“. Ursache außerhalb des Knopfs: Alle
  Music-Assistant-Player in HA (MA 2.10.15) stehen seit dem HA-Neustart auf
  „idle“, `roam_2` sogar seit 8.12. 20:21, obwohl der Sonos über die
  MA-Warteschlange spielt (`media_player.unnamed_room` = playing). Die Bridge
  meldet den Zustand des MA-Players weiter.
- Startzeit einer Playlist: Knopf → HA unter 0,1 s (einmal 3 s durch den
  Katalog-Export vom S3 vor jedem Start). Music Assistant holt vor dem ersten
  Ton alle Titel der Playlist bei Spotify (Kontor, 85 Titel: 6 s). Seit 19:36
  bremst Spotify Music Assistant („Spotify Rate Limiter“, Wiederholung nach
  10–40 s, auch ohne Anfragen des Knopfs); Suchen laufen dann in die
  Zeitüberschreitung und liefern nur Bibliothekstreffer.

### 45c. beta.7 – Podcasts, Orbit-Name, Ausweichlösung für Music Assistant, schneller Start

- Suche: Filter Alle/Playlists/Alben/Podcasts (`s:<seq>:<typen>:<suche>`,
  Buchstaben p/a/c; altes Format bleibt lesbar). Podcasts werden `ma:`-Einträge
  der Art „podcast“ (`ma:library://podcast/22`, `ma:spotify://podcast/<id>`
  ohne Instanz-Suffix). Getestet (Alpha dev30, 20:47–20:58): „Handelsblatt“
  liefert 19 Playlists und 8 Podcasts, Filter „Podcasts“ nur Podcasts,
  „Meine Alben“ 30 Alben, ungültiger Filter 400.
- Fehler gefunden: Das Webinterface schickte beim Freigeben keine Art; der
  Knopf lehnt `ma:`-Einträge ohne Art ab (400 „kind“). Jetzt geht die Art mit.
- Play/Pause und Titel: Der Music-Assistant-Player bleibt auf „idle“ mit dem
  ersten Titel (auch nach HA-Neustart). Der Knopf nimmt dann den Sonos-Player
  mit derselben unique_id. Geprüft: Knopf zeigt „Skibidi Toilet“ wie der
  Sonos, MA meldet weiter „Das Polizeiboot“.
- Start: HA merkt sich den Katalog 10 Minuten. Start-Befehl bis Anfrage bei
  Music Assistant 0,2 s statt 3–13,5 s.
- Offen außerhalb des Knopfs: Spotify bremst Music Assistant seit heute Abend
  etwa alle 30 s („Spotify Rate Limiter“). Ein Podcast-Start scheiterte daran
  zweimal (MA: „No playable items found“, „took longer than 60 seconds“).
- Name: Webinterface „Orbit · by Passion Wave“ mit der Passion-Wave-Marke,
  HA-Integration und Marketplace „Orbit by Passion Wave“, Gerät „Orbit“ von
  „Passion Wave“. Die Produktnamen der Firmware-Manifeste bleiben (Vertrag).

### 45d. beta.7 – offizielle Freigabe und Test auf dem Büro-Knopf (11./12.12.)

- Pipeline: CI-Lauf 48644075488, Assets `v4.1.0-beta.7-assets` (11 Dateien),
  Marketplace-Tag `v4.1.0-beta.7`, Firmware-Manifeste live, Web-PR #48
  gemergt. HA-Nachweis: Neustart 12.12. 13:00:57 UTC (HA 2026.11.2), Eintrag
  geladen, Integration 4.1.0b7.
- HA-Core-Update auf 2026.12.2 scheitert viermal an der vorherigen Sicherung
  („No space left on device“, Platte 89,3 von 97,7 GB). Muss der Eigentümer
  lösen (Platz schaffen oder Update ohne Sicherung).
- Büro-Knopf über `update.wohnzimmer_rotaryknob_firmware` (Kundenweg): S3
  alpha dev30 und Bridge beta.6 → 4.1.0-beta.7 in unter 2 Minuten, Phase
  „complete“, kein Fehler. Webinterface: Titel „Orbit · by Passion Wave“.
- Suche auf der offiziellen Firmware: „Handelsblatt Morning Briefing“ mit
  Filter c → nur Podcast, pa → 20 Playlists, Alle → 20 Playlists und 10
  Podcasts; ungültige Filter („pp“, „z“) → 400 „types“. Alben nicht
  prüfbar: Spotify bremst, Music Assistant liefert selbst für „Beatles“ keine
  Alben, Künstler oder Titel.
- Bekannt, kosmetisch: Nach dem koordinierten Update zeigt der Knopf unter
  „Integration“ „nicht verfügbar“. Die Bridge hat die Versionsmeldung direkt
  nach dem Neuladen verloren (die ESPHome-Aktion existiert, bevor die
  Verbindung steht). Im Normalbetrieb kommt sie an: Nach dem Neuladen der
  Integration stand dort wieder 4.1.0-beta.7. Behebt sich beim nächsten
  Status-Push von selbst. Für beta.8: Versions-Sync erst senden, wenn die
  Bridge verbunden ist, mit Regressionstest.
- Roam 2 war beim Test nicht erreichbar; Hörtests stehen aus.

### 45e. beta.8 – Cover-Fix, CI-Kandidat als Entwurfs-Release, Freigabe (13.12.)

- Inhalt: nur der Cover-Fix (06eea4e). Sonos-Zwillinge lieferten das Cover als
  relativen Proxy-Pfad; die Bridge setzte eine Adresse davor, die der Knopf
  nicht auflöst (HTTP 0 nach 7 s). `broker.cover_url()` macht sie jetzt mit
  `get_url` absolut, plus 2 Regressionstests.
- CI blockiert: Der Gratis-Plan der Organisation hat 500 MB Artefaktspeicher,
  ein Kandidat hat etwa 400 MB; GitHub zählt gelöschte Artefakte erst nach
  6–12 Stunden heraus. Erst scheiterte zusätzlich die Workflow-Datei an
  doppelten `retention-days`-Schlüsseln (Control afd77f5, Test auf doppelte
  Schlüssel in jedem `with:`-Block). Lösung (Control 77b3a36): Der Kandidat
  reist als privater Entwurfs-Release des Control-Repos; der Import nimmt nur
  den Entwurf des Laufs von `github-actions[bot]` am exakten Control-OID mit
  passendem ZIP-Digest an und löscht ihn danach. Kein GitHub-Budget nötig.
- Pipeline: CI-Lauf 49119914359, Assets `v4.1.0-beta.8-assets` (11 Dateien),
  Marketplace-Tag `v4.1.0-beta.8`, Firmware-Manifeste live und geprüft,
  Web-PR #49 gemergt. HA-Nachweis: Eigentümer installiert und startet neu
  (16:16), Eintrag geladen, Integration 4.1.0b8, Cover-Status „Cover aktiv
  210597 B“.
- Um 17:29:50 startete HA erneut neu, nicht durch den Agenten; Ursache offen
  (Platte zu 96 % voll).
- Büro-Knopf über `update.wohnzimmer_rotaryknob_firmware`: S3 und Bridge
  4.1.0-beta.7 → 4.1.0-beta.8, fertig 17:32:45, kein Fehler.
- „Integration: nicht verfügbar“ trat wieder auf. Die Vermutung aus 45d war
  unvollständig: Der Sync nach dem Bridge-Update kommt an, aber danach startet
  das S3 neu, beginnt mit dem Platzhalter und bekommt die Version nicht
  erneut. Ein manueller Aufruf der Bridge-Aktion stellte sie sofort her. Fix
  88a4350 (für beta.9, noch nicht ausgeliefert): Nach dem S3-Update wartet
  der Job begrenzt auf die S3-Verbindung der Bridge und sendet Version und
  Runtime-Snapshot erneut; 3 Regressionstests, HA-Tests 326 bestanden,
  2 übersprungen.
- Offen nach der Freigabe: Gates `clean-install` und `physical-cover-media`,
  Hörtests (Roam 2 nicht erreichbar). `update-timo` und `update-marco` bleiben
  bewusst offen: Diese Knöpfe werden nicht aktualisiert.

### 45f. beta.9 – WLAN-Einrichtung am Knopf, gemerkte Netze (13.12.)

- Auftrag: Knöpfe ohne WLAN ausliefern können; ohne WLAN-Anbindung fordert
  der Knopf die Einrichtung per QR ein, auch wenn ein bekanntes Netz
  verloren geht; frühere Netze bleiben gemerkt (Urlaubsbetrieb); eine
  Einrichtung im Webinterface erreicht beide Chips.
- Firmware (f592497): `pw_wifi_core.h` führt ein Buch von bis zu 8 Netzen
  (neueste zuerst, Last-Writer-Wins mit Grabsteinen), `pw_wifi.h` hält es
  auf beiden Chips im eigenen Speicher und gleicht es über die neuen
  UART-Frames `WIFI_SYNC` (64) und `WIFI_NETWORK` (65) ab. Beim ersten
  Start übernehmen beide Chips das von ESPHome/Improv gespeicherte Netz
  (Migration ohne Zutun). Nach 30 s offline probiert der Chip alle
  gemerkten Netze, nach 70 s öffnet er den Einrichtungs-Zugangspunkt.
- ESPHome-Befund: Der Fallback-AP wird nur einmal pro Start aufgebaut
  (`ap_setup_` wird nie zurückgesetzt). Ein zweiter Ausfall im selben
  Start bekam keinen AP mehr. `reopen_ap_()` schaltet APSTA und startet
  das Captive Portal erneut; Regressionstest in `test_v41_wifi.py`.
- Ein unkonfigurierter Knopf startet das Captive Portal, das alle GETs
  annimmt. `pw_web` registriert seinen Handler deshalb schon bei on_boot
  300, also vor dem Portal.
- Anzeige: „WLAN einrichten“ / „Kein WLAN“ mit wechselndem QR (1/2 Handy
  mit dem Knopf-AP verbinden, 2/2 Einrichtungsadresse), „WLAN verbunden“
  nach dem Beitritt. Tippen blendet den Hinweis 2 bzw. 10 Minuten aus.
- Webinterface: Assistent (Suche, Auswahl, Passwort, Verbinden) und
  WLAN-Karte (aktuelles Netz, Bridge-Stand, gemerkte Netze, Vergessen,
  Netz vorab hinzufügen). Routen hinter der PIN, kein Passwort verlässt
  das Gerät.
- Installer (Web 6a473ec): Wahl „WLAN jetzt“ oder „später am Knopf“;
  die Bridge fragt kein WLAN mehr ab, sie lernt es vom S3.
- HA: Aktionen `pw_wifi_test`, `pw_wifi_remember`, `pw_wifi_forget`,
  Diagnose-Sensor „WLAN-Speicher“ (standardmäßig deaktiviert).
- Nachweis am Büro-Knopf (Alpha dev37/dev38, Seriell-Log des S3):
  Migration „1 Netze · c120e382“ auf beiden Chips gleich; Merken und
  Vergessen über HA erreichen beide Chips („gleich“); Buch übersteht
  3 Neu-Flashes; Ausfall ohne Netze: AP an → „setup“ → Rückkehr →
  „joined“ → AP aus; Verlust zweimal im selben Start: AP wieder offen →
  „lost“ → Rückkehr → „joined“ → „none“. Cover danach „Cover aktiv“.
- Nicht ohne Eigentümer prüfbar: QR mit einem Handy scannen, Captive-Seite
  im AP-Modus, echter Flash „ohne WLAN“ über den Installer (würde die
  Kopplung des Büro-Knopfs löschen).
- Enthält außerdem 88a4350 (Integrationsversion nach dem S3-Update erneut
  senden).
- Pipeline: Docs-Gate verlangte eine versionsfreie Kundenanleitung
  (e8ddf26). Der lokale Build braucht Node 22.18 aus dem Toolchain-Cache.
  CI-Lauf 49171482631, Assets `v4.1.0-beta.9-assets` (11 Dateien),
  Web-PR #50 gemergt, Manifeste live (S3 8086096 B, Bridge 1260896 B),
  Installer mit WLAN-Wahl live, Marketplace-Tag `v4.1.0-beta.9`.
  Promote wartet auf den HA-Nachweis (Installation 4.1.0b9 und Neustart
  durch den Eigentümer).

### 45g. beta.9 – Timo, Marco und Büro aktualisiert, Testfenster 08–12 (14.12.)

- Ausgangslage 08:02: Marketplace-Integration noch 4.1.0b8 (Installation durch
  den Eigentümer offen), Promote wartet weiter auf den HA-Nachweis. Die
  Firmware-Manifeste sind seit Web-PR #50 live; alle Update-Entitäten zeigen
  `latest_version` 4.1.0-beta.9, damit ist beta.9 die ausgerollte Version.
- Büro (Bridge d2a7ac, S3 6ea024): Bridge 4.1.0-beta.9 sauber (08:02:09
  manifest → 08:02:23 ota_complete). Der S3-Schritt meldete „Device did not
  confirm a fresh manifest or OTA start“, obwohl der S3 lief: Während des
  HTTP-OTA blockiert die S3-Hauptschleife, „checking“/„manifest_ready“
  erreichen HA nie; das erste Lebenszeichen ist der Neustart (08:04:01), der
  4 s nach dem 90-s-Startfenster kam. Geräte-Registry danach „4.1.0-beta.9
  (ESPHome 2026.7.0)“, `/api/status` ebenso. `homeassistant.update_entity`
  setzte den Job auf complete.
- Timo (Bridge 918d3c, S3 a13c8c): 3.0.1-beta.16 → 4.1.0-beta.9, complete
  ohne Fehler (08:18).
- Marco (Bridge 9186b4, S3 a142a4): 3.0.1-beta.16 → 4.1.0-beta.9; derselbe
  Fehlalarm wie im Büro (Bridge fertig 08:19:07, S3-Neustart 08:20:39 genau
  am Fensterende), S3 tatsächlich auf beta.9, danach complete.
- Fix a6af93a (für beta.10, nicht ausgerollt): Geht die Statusentität nach
  angenommener Install-Aktion auf unavailable, übernimmt die Versionswarte
  (5 min); Startfenster 180 s; 3 Regressionstests, HA-Tests 352 bestanden.
- „Integration: nicht verfügbar“ auf dem Büro-Knopf (bekannt, Fix 88a4350 in
  4.1.0b9): Version über `passion_wave_receive_integration_version` an allen
  drei Bridges neu gesendet.
- Erste Prüfung 08:25: alle drei Cover aktiv (Büro 210597 B, Timo 127574 B,
  Marco 77369 B), WLAN-Speicher Büro „1 Netze · Bridge gleich“, kein neuer
  passion_wave-Fehler im Systemlog.
- Prüfung 08:52: alle drei Update-Entitäten 4.1.0-beta.9/complete; Cover
  unverändert aktiv; Büro `/api/status` firmware 4.1.0-beta.9, integration
  4.1.0-beta.8, WLAN-Speicher gleich; Marketplace weiter v4.1.0-beta.8
  (Promote wartet). Systemlog: nur die beiden Fehlalarme von 08:04/08:20 und
  bekannte Fremdmeldungen (ESPHome-Dashboard nicht erreichbar, Fotos-DMS).
- Prüfung 09:20: unverändert stabil (alle drei 4.1.0-beta.9/complete, Cover
  aktiv, Büro integration 4.1.0-beta.8, WLAN-Speicher gleich, keine neuen
  Log-Einträge). Marketplace bot beta.9 nicht an: Er liest installierte
  Custom-Repos nur alle 48 h; `update_information` (Repo 1239685243) behob es,
  `update.passionwave_update` zeigt seither v4.1.0-beta.9. Ab jetzt nach jedem
  Marketplace-Tag ausführen. Alte `unavailable`-Einträge (Timo/Marco
  `avatar_hair`, `morning_avatar_06_00_10_00`, Marco `media_runtime_*`) waren
  schon vor dem Update so (Registry-Reste aus 3.0), kein beta.9-Effekt.
- Prüfung 10:20: Knöpfe unverändert stabil. Eigentümer installierte
  4.1.0b9 um 09:43 (Dateien auf der HA-Freigabe identisch mit dem Tag); HA
  noch nicht neu gestartet, geladen ist weiter b8. Marketplace-Fehler dabei:
  „The archive expands to 208741134 bytes, the limit is 104857600 bytes“ –
  schon bei beta.8 so (alte 3.0-Binärdateien unter release/), Installation
  lief über den Einzeldatei-Fallback. Fix ef23bbf: `release/** export-ignore`,
  Archiv 10 MB, 3 Tests (für beta.10).
- Prüfung 11:20 (ausgeführt 11:30–11:51): Eigentümer startete HA um 10:44
  neu; 4.1.0b9 geladen, alle drei passion_wave-Einträge `loaded`, Büro
  /api/status meldet Firmware und Integration 4.1.0-beta.9 (Workaround mit
  `receive_integration_version` nicht mehr nötig). Update-Entitäten Büro,
  Timo, Marco: 4.1.0-beta.9 = latest, kein Update läuft; Cover Timo 127574 B,
  Marco 77369 B aktiv. Log seit Neustart: keine passion_wave-Fehler, esphome
  nur bekannte Warnungen (Dashboard-Schlüssel, rain_warner). Promote beta.9
  mit `--ha-evidence` bestanden (alle 7 Schritte, Web-Deploy, 4 Payloads
  verifiziert, öffentliche Manifeste 4.1.0-beta.9). Dafür kurz auf den
  gepinnten Stand e8ddf26 mit den Build-Ausgaben aus dem Stash gewechselt
  (Fingerprint enthält den Diff unter release/public), danach zurück auf den
  Branch. Hinweis für beta.10: Promote verlangt HEAD = gepinnter OID und die
  Build-Ausgaben im Arbeitsbaum – Nachträge erst nach dem Promote committen.
- Abschluss 11:52: Büro, Timo, Marco unverändert auf 4.1.0-beta.9 (kein
  Update offen), Cover aktiv (Büro 210597 B, Timo 127574 B, Marco 77369 B),
  keine neuen `unavailable`-Entitäten, keine passion_wave-Fehler im Log.
  Testfenster 08–12 Uhr ohne Ausfall. Gefundene Fehler: falscher
  S3-Fehlschlag bei stillem OTA (a6af93a), Marketplace-Archiv über 100 MB
  (ef23bbf), Marketplace prüft Custom-Repos nur alle 48 h (Ablauf:
  `update_information` nach jedem Tag). Offen beim Eigentümer: WLAN-Einrichtung
  per QR/Captive-Portal mit Handy an einem Knopf ohne WLAN, Flash „später am
  Knopf“, HA-Speicher (96 %), ESPHome-Dashboard-App, Gates clean-install und
  physical-cover-media, Hörtests.

### 45h. beta.10 freigegeben, beta.11 begonnen (2026-12-14/15)

- beta.10 am 14.12. gebaut (lokal 4067 s, Performancebudget 3300 s nur
  Warnung), CI-Lauf 49357150915, Web-PR #51, OTA Büro 19:47, Timo 19:50,
  Marco 19:53. Promote am 15.12. nach Integration 4.1.0b10 und HA-Neustart
  abgeschlossen. Besuchen-Button an Orbit, S3 und Bridge bei Timo und Marco;
  der Büro-Knopf war seit 14:25 offline (S3 und Bridge gleichzeitig, kein
  Ping), sein Eintrag blieb in `setup_retry`.
- Eigentümer-Befunde 15.12.: PW-UI-009 (Buddy: kein Weg aus Timer/Wecker) und
  PW-UI-010 (nachts im Kinderzimmer zu hell). Für beta.11 umgesetzt: Zeit als
  letzte Buddy-Wischseite und Menüeintrag, Zeit-Knopf auf „Mehr“ entfernt;
  Helligkeit 10–100 % im Web und per Drehen auf der System-Seite; Nachtmodus
  (an/aus, von, bis, Zielhelligkeit) im Web, alle 15 s gegen die HA-Uhr, mit
  Obergrenze am Backlight-Ausgang für Bildschirmschoner und Vollbild-Cover.
  Seitenfolgen, Nachtfenster und Helligkeitsrechnung als Host-Test in
  `tests/orbit_model_test.cpp`, Regeln in `tests/test_v41_beta11.py`.

### 45i. beta.11 ausgerollt, Werksreset für beta.12 (2026-12-16/17)

- beta.11 am 16.12. gebaut (lokal 3418 s, Budget 3300 s nur Warnung),
  CI-Lauf 49870643457, Web-PR #52, OTA Büro 20:04, Marco 20:08, Timo 20:11
  (Timos Entität lud das Manifest erst beim zweiten `update_entity`).
  Integration 4.1.0b11 am 17.12. 07:56 installiert, HA-Neustart 16:46,
  Promote danach bestanden (erster Versuch scheiterte einmalig an
  Zusatztext nach dem JSON von `wrangler deployments list`, Wiederholung
  sauber). Marcos Knopf beim Promote offline (`setup_retry`), Büro wieder
  online.
- PW-UI-011 (Eigentümer 16.12.): Werksreset ohne Neuinstallation bei
  vergessener PIN. Umgesetzt für beta.12: fünf Taps auf den System-Titel,
  Code eindrehen, „Zurücksetzen“; S3 fragt die Bridge (`FACTORY_RESET` 66,
  Antwort 67), Bridge löscht ihr NVS nach der Antwort, S3 danach seins.
  Firmware und `pw_setup` bleiben. Host-Tests `orbit_model_test.cpp`,
  `reset_core_test.cpp`, Regeln `test_v41_beta12.py`.

### 45j. beta.12 ausgerollt, Werksreset am Büro-Knopf geprüft (2026-12-17)

- beta.12 am 17.12. gebaut, CI-Lauf 50120339761, Web-PR #53. OTA Büro-Bridge
  19:38, Timo 19:52, Marco 19:56. Integration 4.1.0b12 über den Marketplace,
  HA-Neustart 21:00, Promote mit Nachweis bestanden.
- Büro-S3: Das Update brach in Sonos Direkt viermal ab (`ota_error:18`
  bei 30–88 %, über HA und über die Weboberfläche, auch nach Neustart und
  direkt am Router). Nach dem Wechsel in den HA-Modus durch den Eigentümer
  lief es in unter einer Minute durch (21:09). Neu erfasst als PW-FW-009.
- PW-UI-011 physisch am Büro-Knopf (Freigabe des Eigentümers), ferngesteuert
  über `pw_test_input`: fünf Taps auf den Titel, Prüf-Tap auf den
  Vibrationsschalter (schaltete nicht, Dialog offen), dann je eine Raste
  drehen und „Zurücksetzen“ antippen. Bridge und S3 gingen um 21:17:38/39
  gleichzeitig vom Netz und kamen nicht ins Heimnetz zurück. Der erste
  Durchlauf lief ins Leere, weil der Bildschirmschoner (30 s) den Dialog
  in der Pause zwischen zwei Skripten geschlossen hatte; mit „Wach halten“
  und einem Lauf ohne Pause klappte es. Der Eigentümer bestätigte danach
  die WLAN-Einrichtung mit QR-Codes am Knopf. Offen: Neueinrichtung per
  Handy und neue Verbindung in HA.

### 45k. beta.13 ausgerollt, Neu-Koppeln bestätigt (2026-12-19)

- beta.13 lokal in 42 min gebaut, CI-Lauf 50406057580, Web-PR #54. OTA über
  HA: Timo 08:09, Marco 08:13; Büro durch den Eigentümer über die Webseite des
  Knopfs, vor 15:19. Integration 4.1.0b13 über den Marketplace, HA-Neustart
  15:18 bis 15:20, Promote mit Nachweis um 15:24 bestanden.
- PW-HA-011 im echten Fall bestätigt: „neu koppeln“ erschien nach dem
  HA-Neustart, Player und Licht blieben, die ESPHome-Anfragen verschwanden.
- HA-Neustart gemessen: 14:41:35 bis 14:43:34 und 15:18:51 bis 15:20:48.
  Passion Wave selbst braucht beim Start 0,2 s.
- Neu für beta.14: PW-HA-012, PW-HA-013, PW-UI-014, PW-MEDIA-013, PW-WEB-005,
  dazu PW-WEB-003. Eigentümer-Vorgabe: Integration und Knöpfe tragen immer
  denselben Versionsnamen.
- Offen: Akkumessung am Büro-Knopf, dunkle Nachtuhr und 1 bis 4 % Helligkeit
  am Gerät ansehen.

### 45l. beta.14 umgesetzt, noch nicht gebaut (2026-12-19)

- Umgesetzt: PW-HA-012, PW-HA-013, PW-HA-014, PW-UI-014, PW-MEDIA-013,
  PW-WEB-003 und PW-WEB-005. Einzelheiten und Tests je Eintrag in
  `docs/known-issues.md`.
- Neuer Browsertest `tests/web_page_test.mjs`: fährt die Weboberfläche in
  Chrome gegen einen nachgebauten Knopf. Er läuft von Hand, nicht in
  `tools/v41-check.sh`, weil er Chrome braucht.
- Beim Durchlesen gefunden und behoben: Der Webserver des Knopfs schickt 429
  als 409. Die Übernahme hätte bei zu vielen PIN-Versuchen „antwortet nicht“
  gemeldet statt „bitte 1 Minute warten“.
- Testbuild S3 und Bridge bestanden. S3: Flash 98,9 % (8 036 487 von
  8 126 464 Byte, rund 90 KB frei), RAM 57,5 %. Seit beta.9 kamen 16 KB
  dazu; größere Bilder oder Schriften passen nicht mehr ohne Aufräumen.
- Für beta.14 ist ein Neustart von Home Assistant nötig.
- Akkumessung am Büro-Knopf läuft seit 20:46 (ohne Strommessgerät, über die
  Akkuspannung in Home Assistant).
- Offen: Release-Build, OTA und die Prüfungen am Gerät.

### 45m. Akkumessung am Büro-Knopf abgeschlossen (2026-12-20)

Knopf mit beta.13, HA-Modus, ohne Netzteil und ohne Strommessgerät. Die
Prozentwerte sind aus der Spannung gerechnet, keine echte Ladung; sie taugen
nur für den groben Vergleich der Phasen.

| Phase | Zeit | Spannung | Anzeige | Punkte/h |
|---|---|---|---|---|
| A wach, Display 5 % | 20:46–22:46 | 4,126 → 3,846 V | 96,3 → 74,6 % | rund 11 |
| B wach, Display 100 % | 22:47–00:47 | 3,846 → 3,570 V | 74,6 → 38,0 % | rund 18 |
| C Tiefschlaf des S3 | 00:49–04:16 | ab 3,550 V | 36,7 % → leer | höchstens rund 11 |

- Laufzeit zusammen rund 7,5 h. Die Bridge verschwand um 04:16:32 aus dem
  Netz, die beiden anderen Bridges liefen weiter. Am 20.12. blieb der Knopf
  beim Antippen ohne Netzteil dunkel (Eigentümer): Akku leer.
- Unsicher: 3,55 V unter Last entsprechen vermutlich weniger als 36,7 %
  Ladung. Phase C ist deshalb eine Obergrenze, keine genaue Rate.
- Befund im Code: Nur der S3 hat Tiefschlaf. Die Bridge bleibt mit WLAN an
  und ist damit im Ruhezustand vermutlich der größte Verbraucher (nicht
  einzeln gemessen). Der S3 läuft wach fest mit 240 MHz.
- Reihenfolge für die Optimierung: 1. Bridge schläft mit dem S3 und wacht mit
  ihm auf, 2. Frequenzregelung des S3 im Leerlauf, 3. seltenere Abfragen im
  Akkubetrieb. Danach dieselbe Messung wiederholen.

### 45n. Produktionsversion 4.1.0 vorbereitet (2026-12-20)

- Auftrag: vollständige Produktionsversion, deutsche Betriebsanleitung, neue
  Website, Problemmeldung ohne GitHub für Kunden. Kanal `stable`, Version ohne
  Zusatz. Enthält alles aus beta.14 (nie gebaut) und die Punkte unten.
- Website (PW-WEB-006): alles aus einer Quelle (`site/`), interaktive Anleitung
  mit Suche und Orbit zum Ausprobieren, PDF mit 33 Seiten, Formular auf
  `/support/`, 404-Seite. Die Prüfung lehnt alte Namen und Vorabhinweise ab.
- Beim Nachzeichnen des Displays gefunden und behoben: PW-UI-015, PW-UI-016,
  PW-HA-008. Testbuild von S3 und Bridge bestanden (S3: 98,9 % Flash).
- Für 4.1.0 ist ein Neustart von Home Assistant nötig.
- Offen: Angaben für das Impressum, Schlüssel für das Formular, Prüfungen am
  Büro-Knopf, danach Veröffentlichung und OTA.
- Erster Produktions-Build lokal: alle Firmware-Schritte in 51 min bestanden,
  danach stoppte die nur für RC und Produktion vorgeschriebene Doppelbau-
  Prüfung an der eigenen Ausgabe in `release/public`. Behoben. Im Hosted CI
  läuft der Doppelbau jetzt auf zwei Runnern (`rc-reproducibility.yml`, Gate
  `two-runner-repro`), nicht zusätzlich im Kandidatenlauf.

### 45o. 4.1.0 auf dem Büro-Knopf (2026-12-20)

- Doppel-Build auf zwei Runnern bitgleich (Lauf 50634950442). Der erste
  Kandidatenlauf 50635848471 fiel am Ende durch, weil die Manifeste von 4.1.0
  im Web-Repo fehlten; der Ablauf prüft das jetzt vor dem Bau.
- Büro-Knopf über das Netz: beta.13 auf 4.1.0 (15:44 bis 15:46), zurück auf
  beta.13 (15:48 bis 15:50), wieder auf 4.1.0 (15:52 bis 15:54). PIN, WLAN,
  Player, Licht und Anzeige-Einstellungen blieben erhalten.
- Prüfung durch den Eigentümer am Gerät (Musik, Playlist, Licht, Wetter, Haus,
  Timer, Nachtuhr, Webseite des Knopfs, Akku mit Schiebeschalter): alles in
  Ordnung. Einziger Wunsch: normale Helligkeit unter 10 % (PW-UI-017).
- Neu erfasst: PW-HA-015, PW-FW-010.

### 45p. 4.1.1-beta.1 auf Timos Knopf (2026-12-23)

- Fix für PW-MEDIA-014 (Zufall und Titel wiederholen) als Beta. Lokal mit dem
  festgelegten ESPHome-Image gebaut, nicht auf der Website veröffentlicht.
- Timos Knopf über das Netz: Bridge 918d3c 14:21 bis 14:22, Display a13c8c
  14:22 bis 14:27. Beide melden `project_version=4.1.1-beta.1`, PIN und WLAN
  blieben erhalten.
- Die Integration in HA läuft noch auf 4.1.0. Der Teil auf HA-Seite (Modi beim
  Start einer neuen Playlist zurücksetzen) wirkt erst mit 4.1.1b1.
- Physische Prüfung offen.
