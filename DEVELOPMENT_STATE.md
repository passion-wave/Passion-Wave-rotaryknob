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

## Laufende Freigabe

Drei vollständige, pixelgenaue Testläufe und der anschließende
30-Minuten-Lauf schreiben ihre Belege in `.hil/runs/`. Die
klassische ESP32-Bridge, reale Hausautomation, kalibrierte Panelmessungen,
Mac-Komplettneustart und Remote-Kopplung bleiben eigenständige Prüfungen.
