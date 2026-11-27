# Home Assistant Apps

## Recorder History

[English documentation](recorder_history/DOCS.en.md)

Panel dla Home Assistant OS do raportowania rozmiaru historii encji, analizy duplikatów według zadanej delty i usuwania wybranych stanów z bazy Recorder w SQLite lub MariaDB.

### Instalacja ze sklepu

1. Skopiuj adres URL tego repozytorium.
2. W Home Assistant otwórz **Ustawienia → Aplikacje → Zainstaluj aplikację**. W menu sklepu otwórz **Repozytoria**, wklej adres i wybierz **Dodaj**.
3. W sekcji **Home Assistant Apps** wybierz **Recorder History**, zainstaluj i uruchom aplikację. Aby przypiąć panel, włącz **Pokaż na pasku bocznym**.

Supervisor buduje obraz na urządzeniu podczas instalacji. Aplikacja działa na amd64 i aarch64. Czyszczenie jest domyślnie wyłączone. Przed jego włączeniem wykonaj kopię zapasową Recorder.

### Aktualizacja instalacji lokalnej

1. Skopiuj aktualny katalog `recorder_history` z repozytorium do istniejącego katalogu dodatku na urządzeniu Home Assistant, nadpisując pliki źródłowe. Przez Samba użyj udziału `local_apps`, a przez Terminal & SSH ścieżki `/local_apps/recorder_history`. W starszej instalacji katalog może być dostępny jako `/addons/recorder_history`. Po skopiowaniu plik `config.yaml` powinien znajdować się bezpośrednio w katalogu dodatku.
2. W Home Assistant otwórz sklep aplikacji i w menu `⋮` wybierz **Sprawdź aktualizacje**.
3. Otwórz lokalną aplikację **Recorder History**. Jeśli numer wersji wzrósł, wybierz **Aktualizuj**. Jeśli wersja jest taka sama, w menu aplikacji wybierz **Przebuduj**. Przebudowę możesz też uruchomić przez Terminal & SSH:

   ```sh
   ha apps rebuild --force local_recorder_history
   ```

4. Po zakończeniu sprawdź numer wersji. Jeśli aplikacja jest zatrzymana, uruchom ją i otwórz panel.

Aktualizacja w miejscu zachowuje konfigurację i zapisaną historię operacji. [Dokumentacja przebudowy lokalnej aplikacji](https://contributors.home-assistant.io/apps/guides/testing/#a-real-device)

[Konfiguracja, obsługa i instalacja lokalna](recorder_history/DOCS.md)
