# V4-Testkatalog für Buddy-Avatare und Medien

Für den isolierten USB-Prüfling die freigegebene ROM-MAC und das verifizierte
Recovery-Backup gemäß [Prüfstandsanleitung](../HIL_ARCHITECTURE.md) verwenden.
Die Medien-Tests mit echter Wiedergabe brauchen zusätzlich eine V4-Bridge,
Home Assistant, Music Assistant und einen isolierten Player. Die
[Goal-Vorgaben](../GOALS.md) beschreiben Abbruchgrenzen und Messwerte.

## Automatisierte Abnahme am ESP32-S3

| ID | Durchführung | Soll |
| --- | --- | --- |
| S01 | `tools/fast-check.sh --scope s3` und `python -m pytest -q tools/hil/test_host.py` ausführen. | Die drei S3-Konfigurationen validieren, Factory-S3 kompiliert und die Hosttests bestehen. |
| S02 | `hil suite --case buddy-avatars` ausführen. | Der sichtbare Avatar öffnet die Auswahl. Alle vier Felder übernehmen die richtige Figur, kehren zum Wetter zurück und erzeugen unterscheidbare RGB565-Bilder. Zurück behält die Auswahl. Tag und Nacht verwenden dieselbe Identität. Erwachsene Profile bieten die Auswahl nicht an. |
| S03 | `hil suite --case media-picker` ausführen. | Alle vier Kategorien sind direkt antippbar. Die Titelliste öffnet für eine laufende Playlist, Playlists für eine Bibliothek ohne aktive Titelliste. Touch kann die zwischengespeicherte Liste über beide Fensterränder bewegen. Der Encoder erreicht Einträge jenseits der ersten 16 Zeilen. |
| S04 | Im selben Medienfall eine Podcastfolge starten, die Bestätigung auslassen und danach eine Annahme einspeisen. | Der gewählte Eintrag erscheint mit Startfeedback. Tap und Encoder verändern die Wiedergabe darunter nicht. Beim Timeout bleibt die Kategorie geöffnet. Ein erneuter Versuch reagiert auf die simulierte Annahme und kehrt zur Medienansicht zurück. |
| S05 | `hil suite` dreimal auf derselben Firmware ausführen. | Null Fehler. Die geprüften RGB565-Referenzen bleiben stabil. Nach Zusatzseiten beträgt der Median vom Encoder bis zum nächsten Display-Refresh höchstens 120 ms. Der Picker-Einstieg liefert mindestens drei Refreshs. |
| S06 | `hil soak --seconds 1800` ausführen. | Unveränderte Boot-ID, monotone Uptime, null USB-Fehler. Internen freien und minimalen Heap, Latenz und Render-FPS im Bericht erfassen. |

## Sicht- und Bedienprüfung am Gerät

| ID | Durchführung | Soll |
| --- | --- | --- |
| P01 | In Buddy Tag und Nacht alle vier Motive wählen. Die Figuren und das Wetter bei normaler Sitzentfernung prüfen. | Kontur und Haarfarbe unterscheiden die Figuren. Gesicht, Schuhe, Temperatur, Tagesname und Wetterwerte sind vollständig sichtbar. Keine dunkle Matte um das Motiv. |
| P02 | Ein Mädchen wählen, zum anderen Buddy-Profil wechseln, den S3 neu starten und das HA-Auswahlfeld prüfen. | Die Auswahl bleibt in beiden Varianten nach einem normalen Neustart erhalten. Das HA-Feld zeigt die gewählte Variante und Änderungen dort erscheinen am Knopf. |
| P03 | In Buddy Tag, Buddy Nacht und Precision dieselbe Medienfreigabe prüfen. Für mindestens eine Kategorie eine Freigabeliste und in einer zweiten Kategorie den Modus mit Ausnahmen konfigurieren. | Jedes Profil zeigt dieselben freigegebenen Medien. Die Ausnahmeliste entfernt nur die gewählten Einträge. Der Freigabemodus mit leerer Liste zeigt keine Einträge. Wettertag und Medien-Lautstärkegrenzen funktionieren. |
| P04 | Medien sowie Wetterdetails, Szenen und Medienoptionen in Glass, Drive, Precision und Hearth jeweils in Tag und Nacht öffnen und schließen. | Dialogflächen, Akzente und Radien entsprechen dem aktiven Profil. Die Inhalte erscheinen gemeinsam, der Einstieg bewegt den Dialog sanft und endet in einer stabilen Position. Schließen führt zur ursprünglichen Ansicht. |
| P05 | Typische und lange Titel, Künstler und Unicode-Namen, kurze und lange Bibliotheken sowie leere Kategorien auf dem runden Panel ansehen. | Titel und Künstler sind beim Scannen unterscheidbar. Sehr lange Zeilen enden mit Auslassungspunkten. Die vier Kategorien, das Schließen-Symbol und die Zeilen bleiben mit dem Finger gut erreichbar. |
| P06 | Kategorie wechseln, rasch in beide Richtungen scrollen, schließen und erneut öffnen. Währenddessen am Drehknopf drehen. | Scrollen ändert die Wiedergabe und die Lautstärke nicht. Die Liste zeigt keine Zeilen der vorherigen Kategorie. Bei erneutem Öffnen zeigt der Dialog die aktuelle Titelliste oder Playlists. |

## Kundeninstallation und Backend

| ID | Durchführung | Soll |
| --- | --- | --- |
| K01 | Auf Home Assistant ab 2026.11 PassionWave im Marketplace installieren. Die installierte GitHub-Version prüfen und einen gegebenenfalls angezeigten Neustart abschließen. | Core ist bereit und meldet die erwartete geladene Integrationsversion. Der Marketplace zeigt die Installation ohne ausstehenden Neustart. |
| K02 | Beide Chips per Standard-Browserassistent installieren. WLAN im S3-Dialog und nach dem USB-Neustart im Bridge-WLAN-Dialog bereitstellen. | Der Assistent akzeptiert nur den jeweils passenden Chip. Beide melden sich mit derselben Firmwareversion und sind für die Kopplung erreichbar. |
| K03 | In Geräte & Dienste PassionWave hinzufügen und die beiden Prozessoren anhand von Rolle und Geräte-ID bestätigen. Die vorgesehenen Lampen und den Music-Assistant-Player zuweisen. | Eine logische Komponente mit zwei verschlüsselten Transporten. S3 und Bridge kehren nach einem Neustart zurück. Bestehende Geräte liefern weiterhin ihren Status. |
| K04 | Ein späteres koordiniertes Firmwareupdate aus dem logischen Update-Eintrag starten. | Bridge, dann S3. Der Eintrag meldet Abschluss, beide Zielversionen und keinen Fehler. |

## Integrierte Medienwiedergabe

| ID | Durchführung | Soll |
| --- | --- | --- |
| M01 | Je einen Titel, eine Playlist, einen Radiosender und einen Podcast aus dem verbundenen Katalog antippen. | Der Name erscheint sofort im Startzustand. Genau die gewählte Quelle startet. Der Dialog schließt nach Erfolg oder beim vorgesehenen Rückfall nach bestätigter Bridge-Annahme. |
| M02 | Eine Playlist mit mindestens 48 Titeln und eine Bibliothek mit mehreren Katalogseiten verwenden. Während des Ladens in beide Richtungen scrollen und einen neu geladenen Eintrag antippen. | Der Viewport behält den sichtbaren Anker. Weitere Einträge werden geladen und passen zum gewählten Eintrag. Der Encoder ändert nur den Fokus in der Liste. |
| M03 | Verbindungsfehler der Bridge und Ablehnung von Music Assistant separat reproduzieren. In derselben Kategorie erneut versuchen. | Die Fehlermeldung ist lesbar. Keine falsche Wiedergabe, Endlosschleife oder Änderung der Lautstärke. Die Liste bleibt bedienbar und der zweite Versuch wählt die angetippte Zeile. |
| M04 | Nach einer Auswahl den Dialog sofort schließen, wieder öffnen und eine andere Quelle starten. | Eine verspätete Bestätigung der alten Auswahl darf den neueren Vorgang nicht beenden. Auch dieselbe Katalogzeile mit einer neuen Auswahlkennung erneut wählen. |
| M05 | Bei geöffneter Titelliste die Freigabe der aktiven Playlist in Home Assistant entfernen. | Die Titelliste und die entzogene Playlist verschwinden aus der Medienauswahl. Andere freigegebene Einträge sind nach dem Laden wieder verfügbar. |

Geräte-Screenshots und Messwerte werden unter `.hil/runs/` abgelegt.
Die Avatar-Karten im Wetterbild werden pixelgenau verglichen. Für die
Vollbilder der Avatar-Auswahl sind bis zu 32 abweichende Pixel und
höchstens 9 RGB-Stufen je Kanal zulässig, um Rundung beim Skalieren
transparenter Bildkanten abzudecken.
Optische BRIO-Aufnahmen und direkte Beobachtungen separat dokumentieren.
Für Fehler Profil, Quelle, letzte Berührung, Zeit, Gerätezustand,
Framebuffer und den kurzen Logausschnitt angeben.
