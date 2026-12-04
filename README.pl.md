# Home Assistant Apps

## Recorder History

[English](README.md)

Recorder zapisuje historię, z której korzystają panele Home Assistant. Im więcej danych zapisujesz, tym szybciej rośnie baza i tym trudniej ustalić, co zajmuje w niej najwięcej miejsca. **Recorder History pomaga zdecydować, które dane warto zachować, na jak długo i ile miejsca można odzyskać.**

Sprawdź, które encje zajmują najwięcej miejsca, zobacz efekt deduplikacji przy wybranym progu i zaplanuj czyszczenie z osobnymi regułami dla nowszych i starszych danych. Panel obsługuje SQLite i MariaDB w Home Assistant OS (amd64 i aarch64).

[![Dodaj repozytorium do Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fbuuuudzik%2FHA-Recorder-History)

[![Buy me a coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-FFDD00?style=for-the-badge&logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/buuuudzik)

### Demo

<details>
<summary>Obejrzyj demo Recorder History (GIF, 19 MB)</summary>

![Animowane demo panelu Recorder History](docs/media/recorder-history-demo.gif)

</details>

### Pierwsze kroki

Zrzuty poniżej pokazują dane przykładowe.

1. **Zmierz historię.** W **Kreatorze** kliknij **Przeanalizuj wszystkie encje**. Później użyj **Sprawdź brakujące encje**, aby uzupełnić wykaz, lub **Odśwież wszystkie**, jeśli pomiary są stare.

   ![Kreator pokazuje kompletność analizy, największe encje i dzisiejsze wolne miejsce na dysku](docs/media/easy-mode.png)

2. **Wybierz encję do czyszczenia.** W **Wykazie encji** sortuj po **Rozmiarze logicznym** lub **Wpisach**. Kalendarz z plusem tworzy harmonogram, a kalendarz z haczykiem otwiera edycję. Przycisk ▶ pokazuje dostępne tryby uruchomienia.

   ![Wykaz encji z otwartym menu trybów uruchomienia harmonogramu](docs/media/entity-inventory.png)

3. **Sprawdź efekt czyszczenia.** W edytorze ustaw deltę i liczbę dni do zachowania. Na przykładowych wykresach szara linia pokazuje oryginalne odczyty, a czerwona te, które zostaną po czyszczeniu. Użyj przycisku **Test bez usuwania** w zakładce **Harmonogramy**, aby sprawdzić efekt na faktycznej historii. Po przejrzeniu wyniku uruchom odpowiedni tryb i sprawdź **Historię operacji**.

   ![Edytor harmonogramu porównuje oryginalne i zachowane odczyty dla dwóch delt rocznych](docs/media/schedule-preview.png)

4. **Odzyskaj miejsce po czyszczeniu.** W **Kreatorze** kliknij **Przelicz szacunek**. Jeśli jest miejsce do odzyskania, otwórz **Konserwację**, sprawdź zapas na dysku i wybierz odpowiednią optymalizację.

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

[Konfiguracja, obsługa i instalacja lokalna](recorder_history/DOCS.pl.md)
