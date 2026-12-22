# Changelog

Alle relevanten Änderungen an diesem Projekt werden in dieser Datei dokumentiert.
Das Format basiert auf [Keep a Changelog](https://keepachangelog.com/de/1.0.0/),
und dieses Projekt folgt [Semantic Versioning](https://semver.org/lang/de/).

## [1.3.2] - 2026-12-22
### Fixed
- **Kompakte Pill-Höhen & vertikales Graph-Stretching (`src/ui/gpu_widget.py`, `src/ui/cpu_widget.py`, `src/ui/storage_widget.py`, `src/ui/graph_canvas.py`, `src/ui/visualizers/base.py`):**
  - Alle `QLabel`-Pills (`GPU`, `TEMP`, `VRAM`, `CPU`, `RAM`, `PAGEFAULTS`, `READ`, Header-Temperatur-/Throttle-Pill sowie Laufwerks-Pills) nutzen jetzt `QSizePolicy(Fixed, Fixed)` und `AlignCenter`/`AlignVCenter`, sodass sie sich nicht mehr vertikal auf die Zeilenhöhe aufblähen und exakt zu `POWER`/`WRITE` passen.
  - Graphen (`MiniLiveGraphWidget`), Visualizer (`BaseVisualizerWidget`) und ihre `QStackedWidget`-Container nutzen jetzt `Expanding`-SizePolicy und Stretch-Faktor `1`, damit zusätzlicher vertikaler Platz vollständig in die Graphen fließt.

## [1.3.1] - 2026-12-21
### Fixed
- **Live-Wiederherstellung nach NVIDIA-Treiber-Update (`src/sensors/nvidia_provider.py`, `src/sensors/manager.py`, `src/sensors/base.py`):**
  - Erkennt veraltete NVML-Handles nach einem Grafiktreiber-Reset oder Live-Update (wenn alle Live-Metriken ausfallen) statt fälschlicherweise `available=True` mit `--%` zu liefern.
  - Führt automatisch eine gestufte NVML-Neuinitialisierung mit Cooldown durch (erst Session-Reset via `nvmlShutdown`/`nvmlInit`, bei Bedarf vollständiger Reload der `nvml.dll` inkl. Reset des Funktionspointer-Caches unter Windows).
  - Aktualisiert `driver_version` und GPU-Metadaten in `SensorManager.list_gpus()` direkt nach der Wiederherstellung und erhält den GPU-Namen bei kurzzeitiger Nichtverfügbarkeit.

## [1.3.0] - 2026-12-19
### Added
- **Monitor-Gedächtnis & Off-Screen-Rettung (`src/ui/screen_placement.py`, `src/ui/base_widget.py`, `src/app.py`, `src/config.py`):**
  - Jedes Widget speichert zusätzlich zur globalen Position seine bevorzugte Monitor-Kennung (`preferred_screen`) sowie die relative Position (`screen_offset_x`, `screen_offset_y`) auf diesem Monitor.
  - Strikte Sichtbarkeitsprüfung (mindestens `40×40 px` Schnittfläche inkl. greifbarem Kopfbereich) mit voller Unterstützung negativer Koordinaten für Monitore links oder oberhalb des Hauptbildschirms.
  - Live-Reaktion auf Monitor-Wechsel (`screenAdded`, `screenRemoved`, `primaryScreenChanged`, `availableGeometryChanged` mit `350 ms` Debounce): Fehlt der Ziel-Monitor, weicht das Widget temporär gestaffelt auf den Hauptbildschirm aus, ohne die gemerkte Wunsch-Position zu überschreiben, und kehrt bei Wiederverbindung automatisch zurück.
  - Aktives Verschieben per Maus übernimmt den Ziel-Monitor inkl. neuer relativer Position als neuen Standard.
  - Neue Menü-Aktionen **„Position zurücksetzen“** im Widget-Kontextmenü und **„Alle Positionen zurücksetzen“** im System-Tray-Menü.

## [1.2.3] - 2026-12-11
### Changed
- **Einheitliche Widget-Header (`src/ui/icons.py`, `src/ui/gpu_widget.py`, `src/ui/cpu_widget.py`, `src/ui/storage_widget.py`):** GPU-, System- und Datenträger-Widget erhalten zweifarbige Vektor-Header-Icons und einheitlich präsente Titel in `9.5 pt bold` (`title_color`), optisch abgestimmt auf `TrafficBox`.

## [1.2.2] - 2026-12-11
### Added
- **Optionale Detailzeile im Datenträger-Widget (`src/ui/storage_widget.py`, `src/ui/settings_dlg.py`, `src/config.py`):** Neue Option **„Details unter Balken anzeigen“** (`storage_show_details`) in den Datenträger-Einstellungen, um die Textzeile unter dem Fortschrittsbalken für maximale Kompaktheit auszublenden.

### Changed
- **Datenträger-Widget Kompaktheit, Pill-Kontrast & Einfachklick (`src/ui/storage_widget.py`):**
  - Mindestbreite auf `150 px` reduziert (inkl. automatischem Ausblenden der Dateisystem-Metadaten bei sehr schmalen Karten).
  - Laufwerks-Pills (`C:`, `/`, …) auf `9.5 pt bold` vergrößert und mit kontraststarker weißer bzw. dunkler Schrift auf kräftigerem Pill-Hintergrund versehen.
  - Kompaktere Kartenhöhe und direktes Öffnen im Dateimanager per **Einfachklick** auf ein Laufwerk (Drag & Drop bleibt weiterhin erhalten).

## [1.2.1] - 2026-12-11
### Fixed
- **Dynamische Mindestbreite (`src/ui/gpu_widget.py`, `src/ui/cpu_widget.py`):** Mindestbreite von GPU- und CPU-Widget wird jetzt aus den tatsächlichen Schriftmetriken (`fontMetrics()`) und Pill-Breiten berechnet, sodass Hero-Werte auch unter `offscreen`-Rendering und abweichenden Systemschriften niemals abgeschnitten werden.

## [1.2.0] - 2026-12-11
### Added
- **Interaktive `POWER`-Pill im GPU-Widget (`src/ui/gpu_widget.py`, `src/config.py`):** Die neue `POWER`-Pill rechts neben der Leistungsanzeige schaltet per Klick die gelbe Leistungskurve im Temperatur-Graph live ein oder aus (persistent über `gpu_show_power_curve`), während der Verlaufs-Puffer im Hintergrund weiterläuft.
- **Interaktive `WRITE`-Pill im CPU-/System-Widget (`src/ui/cpu_widget.py`, `src/ui/visualizers/io_viz.py`, `src/config.py`):** Die `WRITE`-Pill rechts neben der Schreib-Rate schaltet per Klick die Write-Kurve sowohl im Kombi- als auch im Spiegel-Graph live ein oder aus (persistent über `cpu_show_disk_write_curve`), ohne die laufende Historie zu löschen.

### Changed
- **GPU-, CPU-/System- & Datenträger-Widget Telemetry-Card-Design (`src/ui/gpu_widget.py`, `src/ui/cpu_widget.py`, `src/ui/storage_widget.py`):**
  - GPU-Auslastung, Temperatur, VRAM, CPU, RAM, PageFaults, Disk I/O sowie Laufwerke im Datenträger-Widget werden einheitlich in abgesetzten Telemetry Cards mit farbigen Pill-Badges (`GPU`, `TEMP`, `VRAM`, `POWER`, `CPU`, `RAM`, `PAGEFAULTS`, `READ`, `WRITE`, sowie größere Laufwerks-Pills wie `C:` / `/`) und vergrößerten, farblich abgestimmten Hero-Zahlen dargestellt.
  - Sekundärinfos (GPU-Lüfter/Power-Limit, optionaler Speichertakt sowie CPU `Max-Kern`) sitzen übersichtlich in kompakten Fußzeilen; der Header tritt typografisch zurück.
  - Disk-Write nutzt in allen Visualizern (`graph_disk`, `DualIoMeterWidget`, `MirrorGraphWidget`) einheitlich die rote Akzentfarbe (`temp_color`) für klaren Kontrast gegenüber `READ` (`vram_color`) und `RAM` (`secondary_color`).
- **Live-Graph-Politur (`src/ui/graph_canvas.py`, `src/ui/visualizers/io_viz.py`):** Dezente abgedunkelte Innenfläche, gestrichelte 25%/50%/75%-Hilfslinien, Live-Endpunkt-Marker (inkl. sanftem Halo) sowie getrennte Sichtbarkeitssteuerung für Sekundärkurven (`set_secondary_visible()`).

## [1.1.1] - 2026-12-01
### Fixed
- **KDE Plasma KWin-Regel (`src/autostart.py`):** `[SystemBox-Taskbar]` auf den Fenstertitel-Präfix der Desktop-Widgets (`title=^SystemBox [–-].*`, `titlematch=3`) eingeschränkt, sodass Einstellungs-, Diagnose- und Update-Dialoge normal in der Taskleiste und in `Alt+Tab` sichtbar bleiben.
- **Einstellungs-Dialog (`src/ui/settings_dlg.py`, `src/app.py`):** Spontane/minimierte `hideEvent()`- und `closeEvent()`-Aufrufe überschreiben nicht mehr die gespeicherte Fenstergeometrie; ein minimierter Einstellungs-Dialog wird beim erneuten Öffnen via `showNormal()` zuverlässig wiederhergestellt.

### Changed
- **Dokumentation (`README.md`):** Linux-Installationsanleitung auf den empfohlenen Standalone-Pfad `~/.local/share/systembox/` mit `SystemBox-linux-src.tar.gz` (für den In-App-Updater) und `pacman -S pyside6 python-psutil` aktualisiert.

## [1.1.0] - 2026-11-30
### Added
- **Self-Update-Mechanismus (`src/updater.py` & „Über“-Tab):**
  - Manueller Button **„Nach Updates suchen“** auf der „Über“-Seite (fragt nur auf Klick die GitHub-Releases-API ab) inklusive **„Jetzt aktualisieren & neu starten“**.
  - Lädt unter Windows `SystemBox.exe` und unter Linux `SystemBox-linux-src.tar.gz` herunter, verifiziert zwingend die `SHA256SUMS.txt`-Prüfsumme und ersetzt die Dateien mit anschließendem automatischem Neustart (Git-Entwicklerverzeichnisse werden automatisch geschützt).
- **Programmverzeichnis & Windows-Metadaten:**
  - Neuer Button **„Programmordner“** im Tab **Allgemein** (*Diagnose & Ordner*) zum schnellen Öffnen des aktuellen Installationsordners (`get_app_dir()`).
  - Eingebettete Windows-Versionsinformationen (`VSVersionInfo`) in `SystemBox.exe` (sichtbar unter *Eigenschaften → Details*).
  - Release-Workflow (`.github/workflows/release.yml`) erzeugt zusätzlich `SystemBox-linux-src.tar.gz` inklusive SHA256-Prüfsumme.

## [1.0.0] - 2026-11-25
### Added
- **4 frei verschieb- und skalierbare Live-Desktop-Widgets:**
  - **Uhrzeit & Datum (`ClockWidget`):** 24h-/12h-Format, dynamisch skalierter Datums-Block (Tag, Monat, Wochentag, Jahr), Sekunden-Fortschrittsbalken und optionale System-Uptime.
  - **GPU-Monitor (`GpuWidget`):** Live-Auslastung, GPU-/VRAM-Takt, Temperatur, Lüfterdrehzahl (RPM / % inkl. Vektor-Lüftericon), Leistungsaufnahme (Watt vs. Power-Limit als Kombi-Graph), VRAM-Belegung, Temperatur-Warnschwelle, Drosselungs-Indikatoren und optionale Treiberversion.
  - **System (`CpuSystemWidget`):** CPU-Gesamtlast, Max-Kern-Auslastung, Frequenz, CPU-Temperatur, RAM-Auslastung, optionaler PageFaults/sec-Graph sowie kombinierter Disk-I/O-Monitor (Read/Write) mit gezielter Laufwerksauswahl inkl. Modell und Laufwerksbuchstaben.
  - **Modulare System-Visualizer:** Optional umschaltbare Darstellungsformen pro Metrik neben dem Live-Verlaufsgraphen – *Kerne als Balken (Equalizer)*, *Kern-Heatmap-Grid*, *Speicherblöcke* (8/16/32/64er Raster), *Segment-Füllbalken*, *Page-Matrix*, *R/W-Meter (Peak-Hold)* und *Spiegel-Graph (R/W)*.
  - **Datenträger (`StorageWidget`):** Speicherplatz-Übersicht mit Fortschrittsbalken, konfigurierbarer Warnschwelle, Einzel-Ausblendung von Laufwerken, Btrfs-Subvolume-Deduplizierung unter Linux, Windows-Volume-Labels und Doppelklick zum Öffnen im Dateimanager.
- **Plattformübergreifende Sensorik (ohne Admin-Rechte):**
  - Native Unterstützung für **NVIDIA** (`nvidia-ml-py` / NVML), **Linux** (`sysfs`/`hwmon`/`drm`, `/proc/vmstat`) sowie **Windows** (`psutil`, PDH, `NtQuerySystemInformation` & optionales HWiNFO Shared Memory).
- **Desktop-Integration, Themes & Bedienung:**
  - Plattformübergreifend für **Windows 10/11** und **Linux / KDE Plasma** (Wayland/XWayland/X11 inkl. `libX11`/EWMH-Taskleisten-Ausblendung und `fcntl.flock`-gesicherter `kwinrulesrc`-Synchronisation).
  - System-Tray-Menü, magnetisches Einrasten an Bildschirmrändern und anderen Widgets (Edge Snapping), HiDPI-UI-Skalierung (`70–300 %`), kuratierte Farb-Themes mit modernem Color-Picker, plattformübergreifender Autostart (`0–60 s` Startverzögerung) und optionaler Portabel-Modus (`local/config.json`).
- **Sicherheit, Datenschutz & Diagnose:**
  - 100 % lokale Verarbeitung ohne Telemetrie; atomares Speichern (`atomic_write_text`) und strenge Validierung aller Konfigurationswerte gegen fehlerhafte JSON-Strukturen und QSS-Injection.
  - Datensparsames Rotating-File-Logging (`logs/systembox.log`, max. `3 × 1 MB`) mit automatischer Maskierung sensibler Daten (`PrivacyRedactionFilter`) sowie Vorschau-Dialog für anonymisierte GitHub-Fehlerberichte im „Über“-Tab.
- **Open-Source-Release, Tests & Automatisierung:**
  - Veröffentlicht unter der **MIT-Lizenz** (`LICENSE`) mit isolierter `pytest`-Testsuite und `.github/workflows/` für automatische CI-Tests (Linux & Windows) sowie reproduzierbare Windows-Standalone-Releases (`SystemBox.exe` + `SHA256SUMS.txt`).
