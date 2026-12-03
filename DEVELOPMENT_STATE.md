# V4 Prüfstand – Entwicklungsstand

Stand 3. Dezember 2026. V4-Quelle `7561de9` auf `codex/v4-orbit`.
Entwicklung im separaten Worktree `Passion-Wave-rotaryknob-v4-hil`
auf `codex/v4-hil`. Version 4.0.0-beta.1.

## Ausgangslage

- Der USB-Prüfling stimmt anhand der USB-Seriennummer und der ESP32-S3-ROM-MAC
  mit dem Flashprotokoll des V4-Testgeräts überein. 16 MB Flash,
  USB-Serial/JTAG, Chiprevision 0.2. Vollständiges Backup wurde vom ROM
  gegen den Flash verifiziert. Wiederherstellungsdaten liegen lokal in
  `.hil/baseline/`.
- Integration auf der gepinnten HA-Referenz 2026.8.2: 95 Tests bestanden.
  Auf HA 2026.11.2 lag schon vor der HIL-Änderung ein Fehler in
  `test_light_schema_supports_order_and_empty_positions` vor, bei 94
  bestandenen Tests. Ausgaben liegen unter `.hil/ha-test/`.
- Das unveränderte Firmwareprofil besitzt keinen digitalen Screenshot-Export.
  Die Renderer- und Eingabeleistung des ausgelieferten Profils erfordert
  separate Hardwaremessung oder externe Instrumentierung.

## Belegte Prüfungen

- Das Entwicklungssystem erkennt, baut, flasht und startet den S3 über
  USB. Ein fehlgeschlagener USB-Start löste die Rücksicherung aus. Das
  vollständige zurückgeschriebene 16-MB-Image wurde vom ROM erneut
  verifiziert. Der zweite Zyklus zeigte die Ursache im seriellen
  Host-Transport. Ein offener Port mit unveränderten Modemsignalen ließ
  den S3 vollständig booten.
- Alle drei regulären S3-Profile wurden geprüft. Der Produktions-Build
  bestand auch nach der Standby-Korrektur. Die vier Host-Tests bestehen.
- Orbit-Standby war vor der Korrektur auf dem USB-Gerät einfarbig.
  Der HIL-Test löst ihn per langem Tastendruck im Menü aus. Das
  periodische Ausblenden des UI-Containers war die Ursache. Der
  korrigierte Bildschirm zeigte Uhr und Wetter. Tippen kehrte zur
  Ausgangsansicht zurück. 81 reale, unterschiedliche RGB565-Bilder
  lieferten die geprüften Referenzhashes.
- Isoliertes Home Assistant empfing Status und Heartbeat, warnte bei
  einer realen Heartbeat-Lücke und wechselte nach dem erneuten Start
  des LaunchAgents zurück. Dashboard und authentifizierter PNG-Abruf
  wurden geprüft. Der Nutzer bestätigte die mobile Testmeldung.
- Die Logitech BRIO hat das eingeschaltete physische Panel aufgenommen.
  Die Aufnahme wurde auf das Gerät zugeschnitten und aufrecht gedreht.
  Die digitale PNG-Schnittstelle bleibt separat verfügbar.

## Abschluss

- Drei vollständige Läufe in Folge bestanden mit je 7 Prüfungen und je
  81 pixelgenau verifizierten Gerätescreenshots. Die vorherige
  Drive-Medienreferenz zeigte noch den Lichtwert während des Übergangs.
  Eine unabhängige Wiederaufnahme bestätigte den stabilen Medienring bei
  42 Prozent. Die Pixelvergleiche blieben exakt.
- Stabilitätslauf: 1.800,03 Sekunden, 181 Messpunkte, keine USB-Fehler
  und keine unerwarteten Neustarts. Kleinster interner Heap 116.728 B.
  Encoder bis zum nächsten LVGL-Refresh in den drei Läufen im Median
  90,4–94,2 ms. Gemessen wurden 8,8 Render-Refreshs/s im
  Übergangsfenster. Beide Werte gelten für den instrumentierten S3.
- Das Codex-Goal nutzte vor dem Abschluss 296.762 von 300.000 nativen
  Tokens. Die Sitzung lieferte keine getrennte Aufschlüsselung nach
  Input, Output, Cache und Reasoning. Kontoquote und Kontextauslastung
  wurden nicht als Verbrauch gewertet.

Die klassische ESP32-Bridge, reale Hausautomation, kalibrierte
Panelmessungen, Mac-Komplettneustart und Remote-Kopplung bleiben
eigene Prüfungen. Die ESP32-Bridge- und Panel-Abnahme ist das Folge-Goal
aus GOALS.md.


## Orbit-UI am 3. Dezember 2026

Ausgangsstand des UI-Branches war `06525d0`. Überarbeitet sind die
acht Orbit-Ansichten, die Zusatzseiten, die Statuszeile und die Dialoge.
Der 172-Pixel-Sicherheitsradius begrenzt Textbreiten. Glass-Flächen
verwenden die Deckkraft der Palette über dem Profilhintergrund. Der
Timer-Editor zeigt alle Ziffern vollständig. Die Wetter-, Licht- und
Medienringe übernehmen beim Seitenwechsel den Wert des Ziels.

- **Gerät und Funktion.** Drei aufeinanderfolgende vollständige Läufe
  bestanden mit je acht Prüfungen und je 94 pixelgenauen Vergleichen.
  Die Suite prüft unter anderem Rückwege, Kelvin, Medien, Timer, Wecker,
  Fotos, Radarzoom und Buddy-Routen. Die zehn Profile lieferten 126
  zusätzliche Screenshots. Buddy-Sperren blieben berücksichtigt.
- **Optisch am USB-Prüfling.** 21 BRIO-Aufnahmen decken die erreichbaren
  Ansichten und Dialoge ab. Beim Foto-Standby ist das Kamerabild
  überbelichtet. Der digitale S3-Framebuffer zeigt dessen Layout lesbar.
- **Renderleistung.** Ein leerer Hintergrundscreen beendet nach der
  Rückkehr von Zusatzseiten das Zeichnen des alten Screens. Der Median
  des standardisierten Encoder-Tests fiel bei gleicher Navigation von
  150,7 ms auf 93,2–93,3 ms in den drei abschließenden Läufen.
- **Toolchain.** Drei reguläre S3-Profile validiert und Factory-S3 gebaut.
  Die vier Hosttests bestanden. Für die Funktionsprüfung waren die
  Demo-Daten des lokalen S3 aktiv.

Die zusammengefassten Belege liegen unter `.hil/ui-design/acceptance.json`.
