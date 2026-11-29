# Recorder History

[English](DOCS.md)

Aplikacja dla Home Assistant OS z panelem w pasku bocznym. Obsługuje współczesny schemat Recorder w SQLite lub MariaDB na platformach amd64 i aarch64.

## Instalacja lokalna

1. Skopiuj katalog `recorder_history` do udziału Samba `local_apps` albo do `/local_apps` przez Terminal & SSH. Na starszych instalacjach katalog może występować pod nazwą `addons`.
2. W Home Assistant otwórz **Ustawienia → Aplikacje → Zainstaluj aplikację**. W menu sklepu wybierz **Sprawdź aktualizacje**. W sekcji aplikacji lokalnych wybierz **Recorder History**, zainstaluj ją i uruchom.
3. Otwórz interfejs aplikacji. Włącz **Pokaż na pasku bocznym**, aby mieć do niego stały dostęp.

Jeśli hostujesz całe repozytorium Git, możesz też dodać jego adres w menu repozytoriów w sklepie aplikacji Home Assistant.

## Konfiguracja

- `language: auto` używa języka interfejsu Home Assistant. Aby wymusić język, w zakładce **Konfiguracja** aplikacji ustaw **Język interfejsu** na `en`, `pl`, `de`, `fr` lub `es` i uruchom aplikację ponownie. W trybie automatycznym, gdy wykrycie obsługiwanego języka się nie powiedzie, panel otwiera się po angielsku i pokazuje wybór języka.
- `backend` wybiera bazę. Domyślne `sqlite` obsługuje plik wskazany przez `database`, domyślnie `home-assistant_v2.db`. Ścieżka jest względem katalogu konfiguracji Home Assistant.
- `enable_cleanup` jest domyślnie wyłączone. Włącz tę opcję i uruchom ponownie aplikację, aby użyć przycisku usuwania. Przed pierwszym czyszczeniem wykonaj kopię zapasową bazy Recorder.

### MariaDB

Ustaw `backend: mariadb` i podaj dane bazy, z której korzysta Recorder. Dla aplikacji MariaDB w Home Assistant OS domyślny host to `core-mariadb`.

```yaml
backend: mariadb
mariadb_host: core-mariadb
mariadb_port: 3306
mariadb_database: homeassistant
mariadb_user: homeassistant
enable_cleanup: false
```

Wpisz hasło w polu `mariadb_password` albo podaj odwołanie `!secret` w trybie YAML. Po zapisaniu uruchom aplikację ponownie. Raport i podgląd wymagają uprawnień `SELECT` do tabel `states`, `states_meta` i `state_attributes`. Czyszczenie wymaga także `UPDATE` i `DELETE` na `states`. Tabele muszą korzystać z InnoDB. Dla zewnętrznego serwera z zaufanym certyfikatem ustaw `mariadb_tls: true` i użyj nazwy hosta zgodnej z certyfikatem.

## Obsługa panelu

Zakładka **Analiza** zawiera formularz i wyniki, **Wykaz encji** pokazuje pomiary encji, a **Historia operacji** zawiera zapisane zadania. Dłuższe tabele przewijają się we własnym obszarze.

**Podsumowanie bazy** pokazuje osobno łączny rozmiar plików SQLite (z uwzględnieniem plików WAL i dziennika, jeśli istnieją) albo oszacowanie tabel i indeksów MariaDB. Widok encji korzysta z zapisanych pomiarów wszystkich encji w wykazie, niezależnie od jego filtrów. Panel sumuje zapisane pełne pomiary, także w trakcie uzupełniania wykazu. Przy niepełnym wykazie w miejscu wykresu pokazuje przewijaną listę wszystkich encji bez pełnego pomiaru. Wykres pojawia się po zapisaniu kompletu pomiarów. Znajdź nowe encje i odśwież pomiary, aby uwzględnić ostatnie zmiany: wykaz może nie zawierać jeszcze nowych encji, a zapisane pomiary mogą pochodzić z różnych chwil. Panel pokazuje zakres ich dat i datę każdej encji. Suma ze współdzieleniem dodaje indywidualne pomiary encji, więc atrybuty współdzielone między encjami mogą zostać policzone więcej niż raz. Miary encji opisują wyłącznie historię stanów: pomijane są m.in. indeksy, wolne miejsce i statystyki długoterminowe. Wykres można przełączać między miarami: encje o udziale większym niż 1% są osobnymi wycinkami, a pozostałe tworzą grupę **Pozostałe**. Podsumowanie odczytuje wykaz bez uruchamiania nowego zadania ani zapisywania wyniku w historii.

Panel wybiera pierwszy obsługiwany język z preferencji przeglądarki lub domyślnie używa angielskiego. Wybór **Polski** lub **English** można zmienić w panelu. Panel zapamiętuje go, gdy przeglądarka udostępnia pamięć lokalną.

- **Raport rozmiaru** zestawia liczbę wpisów i przybliżony rozmiar każdej encji w zakresie. W rozmiarze logicznym każdy wpis ponownie dolicza swoje atrybuty. Suma ze współdzieleniem dolicza każdy współdzielony rekord atrybutów tylko raz. Oszacowanie obejmuje dane stanów, atrybuty i stały przybliżony koszt wiersza. Rozmiar bazy obejmuje dodatkowo m.in. indeksy, strony i wolne miejsce.
- **Analiza zmienności i duplikatów** wylicza udział wpisów kwalifikujących się do usunięcia. Dla wartości liczbowych obowiązuje delta bezwzględna w jednostkach encji. Stany tekstowe muszą być identyczne. Porównanie odbywa się względem ostatniego zachowanego wpisu i wymaga identycznych zapisanych atrybutów. Pierwszy i ostatni wpis w wybranym zakresie są zachowywane.
- **Usuwanie wybranego stanu** dopasowuje pełną wartość, np. `unavailable`, z uwzględnieniem wielkości liter i spacji. Analiza i usuwanie wymagają jawnej listy encji. Dwa ostatnio zapisane wiersze danej encji są chronione w obu trybach.
- Daty stosują strefę przeglądarki. Początek jest włączny, a koniec wyłączny. Puste pola dat oznaczają całą dostępną historię.

Podgląd upraszczania i usuwania stanu pokazuje do 100 kolejnych wpisów, w tym okolicę pierwszego wpisu zakwalifikowanego do usunięcia. Kolumna **Decyzja** oznacza wpisy zachowane i przeznaczone do usunięcia.

Po zatwierdzeniu aplikacja używa listy z ostatniego podglądu, dostępnej przez dwie godziny od zakończenia analizy i do restartu dodatku. Sprawdza wyłącznie planowane wiersze i potrzebne powiązania. MariaDB zatwierdza po maksymalnie 2000 usunięć na transakcję. Po przerwaniu lub błędzie zatwierdzone partie pozostają usunięte. Aby kontynuować, wygeneruj świeży podgląd. Czyszczenie dotyczy stanów Recorder i odłącza odwołania do usuniętych wierszy podobnie jak mechanizm czyszczenia Recorder. Może to wpłynąć na wpisy wyświetlane w dzienniku aktywności. Istniejące statystyki długoterminowe są przechowywane osobno. Recorder sam obsługuje osierocone współdzielone atrybuty. Zwolnione miejsce może być wykorzystane przez kolejne zapisy. Rozmiar pliku bazy po usunięciu może pozostać taki sam.

Ponowna weryfikacja i usunięcie mogą opóźnić zapisy Recorder przy dużym zakresie. SQLite blokuje równoległe zapisy, a MariaDB blokuje odczytywane rekordy i zakresy w transakcji czyszczenia. Przy dużej bazie zacznij od jednej encji i krótkiego przedziału.

### Wzory encji

W polu **Identyfikatory encji** możesz wpisać wzór, np. `sensor.ble_rssi_*`, i kliknąć **Rozwiń wzory**. Panel zastąpi wzory posortowaną listą identyfikatorów z bazy Recorder. `*` pasuje do dowolnej liczby znaków, a `?` do dokładnie jednego. Wzory i pełne identyfikatory można łączyć. Panel rozwija wzory także przy uruchomieniu raportu lub podglądu. Wynik może zawierać do 500 encji. Operacja **Usuń historię encji** wymaga dokładnie jednej encji po rozwinięciu wzoru.

## Historia operacji i anulowanie

Panel zapisuje raporty rozmiaru, analizy duplikatów, podglądy usuwania stanów i wykonane czyszczenia. Historia pokazuje zakres, czas, wynik lub przyczynę niepowodzenia. Przycisk **Usuń z historii** usuwa wyłącznie zapis operacji z danych aplikacji. Historia pozostaje dostępna po restarcie. Aby wykonać czyszczenie na podstawie zapisanego wyniku, uruchom świeży podgląd.

W trakcie pracy panel pokazuje bieżący etap i czas od rozpoczęcia. **Przerwij operację** działa przed zatwierdzeniem transakcji. W MariaDB aplikacja kończy własną sesję zadania, co wycofuje niezapisane zmiany. Log aplikacji zawiera identyfikator zadania, kolejność etapów, czasy i status końcowy.

Po wpisaniu jednej encji panel podpowiada zapisane operacje, które jej dotyczyły. Obejmuje to raporty zbiorcze, w których encja wystąpiła w wynikach. Przycisk **Pokaż wszystkie operacje** przywraca pełną historię.

## Usuwanie historii encji

Wybierz **Usuń historię encji** i wpisz dokładnie jeden identyfikator. Podaj **0** dla całej zapisanej historii stanów albo liczbę ostatnich dni do zachowania. Po podglądzie i potwierdzeniu Recorder przyjmuje zlecenie przez `recorder.purge_entities` i wykonuje je w tle. Recorder używa własnej konfiguracji bazy, więc sprawdź, czy panel odczytuje tę samą bazę. Wysłanego zlecenia panel nie może przerwać. Operacja jest jednorazowa, a Recorder nadal zbiera nowe dane i przechowuje statystyki długoterminowe osobno.

Po ukończeniu operacji panel pokazuje jej czas trwania. Dla czyszczenia zlecanego Recorderowi podaje czas wysłania zlecenia. W zapisanej operacji **Usuń historię encji** przycisk **Przygotuj ponowne usunięcie** tworzy nowy podgląd z tą samą encją i liczbą dni. Późniejsze czyszczenie oznacza wcześniejsze wyniki jako **Prawdopodobnie nieaktualne**, jeśli mogło objąć te same encje i zakres czasu.

## Wykaz encji

- **Przeanalizuj całą historię** zapisuje pomiar każdej encji po kolei. W trakcie widać postęp i aktualną encję. Jeśli przerwiesz zadanie, gotowe pomiary zostaną w wykazie.
- **Znajdź nowe encje** dodaje pozycje wykryte w Recorderze bez skanowania ich historii. **Przeanalizuj encje bez pomiaru** uzupełnia brakujące wyniki.
- Wykaz można przeszukać, posortować po liczbie wpisów lub rozmiarze i ograniczyć do encji bez pomiaru. Przycisk **Odśwież dane tej encji** powtarza pomiar, a **Wybierz tę encję w formularzu raportu** wpisuje ją w formularzu, skąd można uruchomić szczegółowy raport lub analizę.

Pomiar zawiera liczbę wpisów, rozmiar logiczny, rozmiar z uwzględnieniem współdzielonych atrybutów i datę pomiaru. Wykaz przechowuje ostatni zakończony pomiar każdej encji i pozostaje dostępny po restarcie. Dane dotyczą całej dostępnej historii z chwili pomiaru.

Przycisk **Wstrzymaj** przy pasku postępu pozwala zakończyć bieżący pomiar i zatrzymać się przed następną encją. **Wznów analizę** kontynuuje to samo zadanie. Pauza działa także po odświeżeniu panelu, dopóki aplikacja działa.

Przycisk odświeżania w wierszu wykazu jest dostępna także podczas skanowania. Po kliknięciu encja wskakuje na początek kolejki i zostanie zmierzona po bieżącej. Gdy kolejka jest bezczynna, pomiar rusza od razu. Podczas ręcznej pauzy encja oczekuje na wznowienie.

Przycisk rozmiaru w wierszu pokazuje bieżące oznaczenie. Wybierz jeden, dwa lub trzy słupki, aby oznaczyć encję jako małą, średnią lub bardzo dużą. Wybierz `?`, aby usunąć oznaczenie. Oznaczenie jest zapisywane. Kalendarz ze znacznikiem wskazuje powiązany harmonogram.

Ikony nad tabelą niezależnie włączają widoczność każdej kategorii. Domyślnie małe encje są ukryte. Ikona lejka odświeża wszystkie pozycje pasujące do wyszukiwania i filtrów, również te z dalszych stron.

**Wstrzymaj wszystkie harmonogramy** zatrzymuje uruchomienia automatyczne i zadania z kolejki do czasu wznowienia. Pauza jest zapisywana po restarcie i zachowuje ustawienia harmonogramów. Trwające zadania mogą się zakończyć, a ręczne zgłoszenia czekają w kolejce. Podglądy pozostają dostępne.

## Easy Mode

Easy Mode pokazuje pokrycie analizy dla znanych encji. Pomiar brakujących encji ponownie sprawdza katalog Recorder. Przy największych encjach można utworzyć lub edytować harmonogram i uruchomić wybrany tryb. Historia operacji jest dostępna w osobnej zakładce i przez skrót w Easy Mode.

Wykres korzysta z zapisanej historii czujnika `repack_data_free_sensor`. Szacunek miejsca do odzyskania korzysta z wolnych stron SQLite lub z metadanych tabel MariaDB z osobnymi plikami InnoDB. W MariaDB odczyt tych metadanych wymaga uprawnienia `PROCESS`.

## Konserwacja bazy

Zakładka **Konserwacja** zleca wbudowaną akcję `recorder.purge` z `repack: true`. Wymaga `enable_cleanup`, kopii zapasowej oraz potwierdzenia, że konfiguracja aplikacji wskazuje na aktywną bazę Recorder. Podanie liczby dni obejmuje usuwanie starszych danych w całej bazie. Puste pole wysyła okres 365 000 dni, żeby zachować istniejącą historię Home Assistant.

Po sprawdzeniu rozmiaru bazy aplikacja wymaga co najmniej dwukrotności tego rozmiaru plus 512 MiB wolnego miejsca. SQLite korzysta z pomiaru wolnego miejsca na dysku pliku bazy. Dla MariaDB podaj `repack_data_free_sensor` i `repack_temp_free_sensor`. Muszą to być czujniki rzeczywistych dysków danych i plików tymczasowych serwera MariaDB, raportujące wolne miejsce w jednostkach B, GB, GiB lub innych wielokrotnościach bajtów. Jeśli bazę i pliki tymczasowe przechowujesz na tym samym dysku, możesz podać tę samą encję. Jeśli serwer używa kilku dysków tymczasowych, podaj czujnik raportujący najmniej wolnego miejsca wśród nich. Aplikacja blokuje uruchomienie przy niedostępnym lub starszym niż 5 minut odczycie oraz przy niewystarczającym miejscu.

Kontrola jest ponawiana przed wysłaniem, a Recorder wykonuje zadanie w tle. Wolne miejsce może się zmienić przed rozpoczęciem przebudowy. [Wymagania dotyczące miejsca](https://www.home-assistant.io/integrations/recorder/#disk-space-requirements) · [Akcja Recorder](https://www.home-assistant.io/actions/recorder.purge/)

### Utrata połączenia z MariaDB podczas analizy

Opcja `mariadb_analysis_timeout` określa czas oczekiwania na dane z MariaDB podczas analiz i czyszczenia. Domyślnie wynosi 600 sekund. Po utracie połączenia w trakcie pomiaru encji aplikacja zapisuje jej identyfikator w logu i ponawia pomiar na nowym połączeniu. Jeśli ponowna próba się nie powiedzie, zapisane pomiary pozostają w wykazie. Po sprawdzeniu logów MariaDB możesz uruchomić **Przeanalizuj encje bez pomiaru**.

W **Konserwacji** możesz też wybrać jedną tabelę z bazy MariaDB. Dodatek wykonuje wtedy `OPTIMIZE TABLE` na tej tabeli i sprawdza wolne miejsce na podstawie jej rozmiaru. Konto MariaDB potrzebuje uprawnień `SELECT` i `INSERT` do wybranej tabeli.

## Harmonogramy i czyszczenie bez podglądu

W zakładce **Harmonogramy** wybierz jedną encję i ustaw uproszczenie z deltą lub usunięcie historii z okresem zachowania. Przy uproszczeniu okres zachowania wyznacza, ile ostatnich dni pominąć. **Deduplikuj całą historię** pomija ten limit w kolejnych wykonaniach. **Deduplikuj teraz całą historię** może pominąć go jednorazowo, bez zmiany harmonogramu. Obie opcje stosują deltę i ewentualny dodatkowy stan do usunięcia. Są dostępne wyłącznie przy upraszczaniu. Możesz wybrać termin jednorazowy, codzienny, tygodniowy albo miesięczny. Harmonogram używa strefy zapisanej przy jego utworzeniu. Pomija miesiące bez wybranego dnia i godziny nieistniejące przy zmianie czasu.

**Uruchom teraz** wykonuje zadanie od razu, także gdy harmonogram jest wstrzymany. **Wstrzymaj** wyłącza przyszłe uruchomienia. **Przerwij operację** zatrzymuje trwające zadanie, dopóki zarządza nim dodatek. Zadania usuwania całej historii, które przyjął już Recorder, nadal wykonują się w tle. Dodatek zapisuje kolejkę i uruchamia zadania pojedynczo w kolejności terminów. Dla kolejnych zgłoszeń tego samego harmonogramu można pominąć nowe zgłoszenie, zachować jedno oczekujące (domyślnie) albo kolejkować wszystkie, również terminy z czasu przerwy w działaniu dodatku. Wstrzymanie, usunięcie lub edycja harmonogramu usuwa jego oczekujące zadania. Operacje zlecone bezpośrednio do Recorder wykonują się dalej we własnym trybie Home Assistant. Historię wykonania znajdziesz pod nazwą harmonogramu. **Test bez usuwania** pokazuje przewidywany wynik na podstawie ustawień harmonogramu i zapisuje go w historii jako test. Kolejny termin pozostaje ten sam.

W analizie ustaw liczbę wpisów próbki od 1 do 1000. Wykres jest dostępny dla próbki z co najmniej dwiema wartościami liczbowymi jednej encji. Przy upraszczaniu możesz podać dodatkowy dokładny stan do usunięcia. Podgląd pokazuje do 30 znalezionych stanów nieliczbowych. **Wyczyść teraz** wybiera kandydatów i od razu wykonuje czyszczenie po potwierdzeniu.
