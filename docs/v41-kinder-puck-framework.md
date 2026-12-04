# Kinder-Puck – Entwicklungs-Framework (Brainstorming-Eingabe)

> Eingefrorene Eingabe des Produkteigentümers vom 4. Dezember 2026, unverändert
> übernommen. Bewertung, Abgleich mit dem Bestand und Diskrepanzen stehen in
> [v41-dual-route-analysis.md](v41-dual-route-analysis.md).

Smarter Drehknopf, mit dem Kinder freigegebene Spotify-Inhalte und Radiosender auf einem Sonos-Lautsprecher abspielen. Ohne Home Assistant, ohne Music Assistant, ohne Raspberry Pi.

---

## 1. Grundprinzip

- **Der Puck ist nur eine Fernbedienung.** Er streamt kein Audio und spricht nicht selbst mit Spotify, um Musik abzuspielen.
- **Wiedergabe immer über Sonos.** Spotify ist einmalig in der Sonos-App verknüpft, Sonos spielt über seine eigene Spotify-Anbindung.
- **Ein Puck pro Kind = ein Profil.** Jeder Puck hat eigene Inhalte, einen eigenen Ziel-Lautsprecher und ein eigenes Spotify-Konto.
- **Eltern verwalten alles über ein Webinterface direkt auf dem Puck.**

```
 Eltern (Browser) ──► Webinterface auf dem Puck ──► Spotify Web API (nur Suche/Cover)
                                │
 Kind (Knopf/Touch) ──► Puck ───┴── UPnP (lokal) ──► Sonos ──► Spotify / Radio-Stream
```

---

## 2. Hardware

| Komponente | Details |
|---|---|
| Board | Guition JC3636K518C |
| Haupt-MCU | ESP32-S3, 16 MB Flash, 8 MB PSRAM: UI, WLAN, Webserver, Sonos-Steuerung |
| Display | 1,8" rund, 360×360 (ST77916), Touch (CST816) |
| Eingabe | Drehknopf + Touch |
| Zweit-MCU | klassischer ESP32: **in v1 ungenutzt**, später ggf. Bluetooth-Audio (A2DP) |

---

## 3. Software-Module (ESP32-S3)

| Modul | Aufgabe | Technik (Vorschlag) |
|---|---|---|
| **Setup** | Erst-Einrichtung WLAN | Access Point + Captive Portal |
| **Kinder-UI** | Kacheln mit Cover, Lautstärke per Knopf | LVGL |
| **Sonos-Client** | Lautsprecher finden, abspielen, Lautstärke | SSDP-Discovery, UPnP/SOAP (AVTransport, RenderingControl) |
| **Webinterface** | Profil, Inhalte, Einstellungen | ESP-IDF HTTP-Server, SPA aus LittleFS, PIN-Schutz |
| **Spotify-Suche** | Playlists/Alben/Hörspiele suchen inkl. Cover | Spotify Web API, `GET /v1/search` |
| **Speicher** | Profil + Inhalte | NVS / LittleFS (JSON) |
| **OTA** | Firmware-Updates | `esp_https_ota`, A/B-Partitionen, Rollback |

---

## 4. Datenmodell (pro Puck)

```json
{
  "profil": "Anna",
  "sonos": { "speaker_uuid": "RINCON_XXXX", "max_volume": 40 },
  "spotify_account": { "sn": 7, "label": "Anna" },
  "inhalte": [
    { "typ": "spotify", "uri": "spotify:playlist:...", "titel": "Hörspiele", "cover": "/covers/1.jpg" },
    { "typ": "radio",   "url": "https://stream.example/radio.mp3", "titel": "Kinderradio", "cover": "/covers/2.jpg" }
  ],
  "einstellungen": { "schlafenszeit": "19:30", "pin": "****" }
}
```

Cover werden beim Hinzufügen heruntergeladen, verkleinert und lokal gespeichert. So kommt die Kinder-UI ohne Internet-Abfragen aus.

---

## 5. Kernabläufe

### 5.1 Inhalt hinzufügen (Eltern)
1. Im Webinterface nach einer Playlist, einem Album oder Hörspiel suchen (Spotify Web API).
2. Treffer anhaken → Spotify-URI, Titel und Cover werden im Profil gespeichert.
3. Radiosender: Stream-URL + Name eintragen.

### 5.2 Abspielen (Kind)
1. Kachel antippen.
2. Puck → Sonos per UPnP: Warteschlange leeren → Spotify-Container mit Konto-Kennung (`sn`) hinzufügen → Play.
3. Radio: Stream-URL direkt setzen (`x-rincon-mp3radio://…`) → Play.
4. Lautstärke per Drehknopf, begrenzt auf `max_volume`.

### 5.3 Spotify-Konto zuordnen („Anlernen“), Hauptweg
1. Im Webinterface „Konto anlernen“ drücken.
2. In der Sonos-App etwas über das Konto des Kindes abspielen.
3. Puck liest die laufende Track-URI (`GetPositionInfo`), extrahiert `sn=…` und speichert sie im Profil.

*Alternative:* Kontoliste mit Spitznamen direkt vom Sonos auslesen und im Webinterface auswählen. Das ist inoffiziell und je nach Firmware eingeschränkt.

### 5.4 OTA
- Puck fragt regelmäßig ein Versions-Manifest (JSON) auf dem eigenen Update-Server ab.
- Signierte Firmware, A/B-Partition, automatischer Rollback bei Fehlstart.

---

## 6. Voraussetzungen beim Kunden
- Sonos-Lautsprecher im selben WLAN
- Spotify Premium, pro Kind idealerweise ein eigenes Konto (z. B. Family-Abo)
- Alle Spotify-Konten einmalig in der Sonos-App verknüpft

---

## 7. Risiken & offene Punkte

| Thema | Risiko | Maßnahme |
|---|---|---|
| UPnP-Steuerung | Nicht offiziell dokumentiert, Sonos kann es ändern | Sonos-Client kapseln, per OTA anpassbar halten; offizielle Sonos Control API prüfen |
| Konto-Kennung `sn` / Service-ID | Format kann je nach Region/Firmware abweichen | Anlernmodus statt fester Werte |
| Spotify Web API | Entwicklerbedingungen, Nutzerlimits im Development Mode, kommerzielle Nutzung | Vor Verkauf Bedingungen prüfen; ggf. Such-Proxy auf eigenem Server; Fallback „Spotify-Link einfügen“ |
| Client-Secret | Darf nicht im Klartext auf dem Gerät liegen | Token über eigenen Backend-Proxy beziehen |
| Gleichzeitige Wiedergabe | Ein Spotify-Konto spielt nur einmal gleichzeitig | Ein Konto pro Kind |
| Sicherheit Webinterface | Kinder/Fremde im WLAN | PIN/Login, keine offenen Ports nach außen |

> Rechtliche Fragen (Spotify-/Sonos-Bedingungen für ein verkauftes Produkt) vor Markteintritt fachlich prüfen lassen.

---

## 8. Roadmap

| Phase | Ziel |
|---|---|
| **M1: Proof of Concept** | Sonos finden, Radio + eine fest eingetragene Spotify-Playlist abspielen, Lautstärke per Knopf |
| **M2: Konto-Zuordnung** | Anlernmodus, Wiedergabe über das Konto des Kindes |
| **M3: Webinterface** | Spotify-Suche, Anhaken, Radio-Verwaltung, Lautsprecherwahl, PIN |
| **M4: Kinder-UI** | Kachel-Oberfläche mit Covern, Max-Lautstärke, Schlafenszeit |
| **M5: Produktreife** | Captive-Portal-Setup, signierte OTA, Rollback, Fehlerbehandlung |
| **Später** | Zentrale Verwaltung mehrerer Pucks, Bluetooth-Audio über den Zweit-ESP32, offizielle Sonos-API |
