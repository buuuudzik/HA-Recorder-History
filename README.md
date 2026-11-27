# Home Assistant Apps

## Recorder History

[English documentation](recorder_history/DOCS.en.md)

Panel dla Home Assistant OS do raportowania rozmiaru historii encji, analizy duplikatów według zadanej delty i usuwania wybranych stanów z bazy Recorder w SQLite lub MariaDB.

### Instalacja ze sklepu

1. Skopiuj adres URL tego repozytorium.
2. W Home Assistant otwórz **Ustawienia → Aplikacje → Zainstaluj aplikację**. W menu sklepu otwórz **Repozytoria**, wklej adres i wybierz **Dodaj**.
3. W sekcji **Home Assistant Apps** wybierz **Recorder History**, zainstaluj i uruchom aplikację. Aby przypiąć panel, włącz **Pokaż na pasku bocznym**.

Supervisor buduje obraz na urządzeniu podczas instalacji. Aplikacja działa na amd64 i aarch64. Czyszczenie jest domyślnie wyłączone. Przed jego włączeniem wykonaj kopię zapasową Recorder.

[Konfiguracja, obsługa i instalacja lokalna](recorder_history/DOCS.md)
