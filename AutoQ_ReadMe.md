# AutoQ Hinweise

Dieser Installer erwartet im "Excel Quellen Ordner" pro relevantem Projekt genau zwei Dateien:

- DB-Daten-<PROJEKT>.xlsx (z. B. DB-Daten-VOKK.xlsx)
- MES-<PROJEKT>.xlsx (z. B. MES-VOKK.xlsx)

## Ordnerstruktur

- Output Ordner: Basisverzeichnis für Projektausgaben (`db_output/<PROJEKT>/...`).
- Excel Quellen Ordner: Verzeichnis, in dem die oben genannten Excel-Dateien liegen.

## Tipps

- Benennen Sie die Dateien exakt wie oben beschrieben.
- Achten Sie auf Groß-/Kleinschreibung beim Projektkürzel.
- Bei fehlenden Dateien deaktiviert die UI die Auswahl des Projekts.

## Tests mit mehreren Projekten

Zwei Tests verhalten sich bei geladener Mehrzahl von Projekten im selben Datenbank-Kontext weniger stabil:

- EQ Device Multi Profitcenter
- MES DB Profitcenter Mismatch

Diese Tests können durch Daten anderer Projekte beeinflusst werden. (Das würde sich schon lösen lassen, aber das macht die SQL-Queries sehr komplex) Daher werden sie nur ausgeführt, wenn exakt ein Projekt für die Tests ausgewählt ist. Bei Mehrfachauswahl überspringt die Anwendung diese Tests und informiert Sie entsprechend.

## Probleme?

- Öffnen Sie den Ordner-Link in der UI und prüfen Sie, ob die Dateien vorhanden sind.
- Wenden Sie sich an den technischen Ansprechpartner, wenn die Quelldateien nicht verfügbar sind. (Also erst an Torsten und wenn der es nicht lösen kann, könnt ihr gerne Philipp als externen Berater beschäftigen)

## PowerShell-Skript als EXE konvertieren

Sie können den Installer-Build (`build_autoq.ps1`) als eigenständige EXE bereitstellen. Dafür wird das PowerShell-Modul `ps2exe` verwendet.

Schritte:

1. Modul installieren (einmalig):
	```powershell
	Install-Module ps2exe -Scope CurrentUser
	```
2. Hilfsskript verwenden, um die EXE zu erzeugen:
	```powershell
	# Im Ordner AutoQ_installer ausführen
	.\make_installer_exe.ps1 -Input build_autoq.ps1 -Output AutoQ_installer.exe
	```
	Optional mit Konsolenfenster (für Debug-Ausgaben):
	```powershell
	.\make_installer_exe.ps1 -Input build_autoq.ps1 -Output AutoQ_installer.exe -Console
	```

Nach erfolgreicher Konvertierung finden Sie die EXE im selben Ordner. Beim Start führt sie exakt die Schritte aus, die im PowerShell-Skript definiert sind (PyInstaller-Build, Datenkopie, etc.).