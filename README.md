# Strona serwera creative6 z kroniką z Discorda

Strona z mapą, flagami, kartami państw i kroniką. Co 15 minut GitHub sprawdza kanały aktualności Ligorii, Autarii i BRLD na Discordzie i dopisuje nowe komunikaty do kroniki. Nie potrzeba żadnego komputera ani serwera, który działa całą dobę.

**Jak to działa:** bot na Discordzie ma tylko prawo czytać kanały. GitHub Actions co 15 minut loguje się jako ten bot, pobiera nowe wiadomości, zapisuje je w `data/news.json` (zdjęcia w `obrazy/`) i odświeża stronę na GitHub Pages.

---

## Krok 1. Załóż bota (5 minut, robisz to raz)

1. Wejdź na https://discord.com/developers/applications i kliknij **New Application**. Nazwij ją np. `Kronika creative6`.
2. Po lewej wybierz **Bot**.
   - Kliknij **Reset Token**, potem **Copy**. To jest **token bota**. Zapisz go na chwilę w notatniku i **nikomu go nie pokazuj**. Kto ma token, ten steruje botem.
   - Niżej, w sekcji *Privileged Gateway Intents*, włącz **Message Content Intent** i zapisz (**Save Changes**). Bez tego bot widzi wiadomości bez treści.
   - Możesz wyłączyć **Public Bot**, żeby nikt obcy nie dodał go na swój serwer.
3. Po lewej wybierz **General Information** i skopiuj **Application ID**.

## Krok 2. Link zaproszenia dla trzech serwerów

Wklej swój Application ID w miejsce `TWOJE_ID` w tym linku:

```
https://discord.com/oauth2/authorize?client_id=TWOJE_ID&scope=bot&permissions=66560
```

Uprawnienia `66560` to tylko **Wyświetlanie kanałów** i **Czytanie historii wiadomości**. Bot nie może pisać, usuwać ani niczego zmieniać.

Wyślij link adminom serwerów Ligorii i Autarii, a sam dodaj bota na serwer BRLD. Każdy admin otwiera link, wybiera swój serwer i klika **Autoryzuj**.

> Jeśli kanał aktualności jest ukryty dla zwykłych osób, admin musi w ustawieniach kanału dać roli bota prawo **Wyświetlanie kanału** i **Czytanie historii wiadomości**.

## Krok 3. Zbierz ID trzech kanałów

W Discordzie: **Ustawienia użytkownika → Zaawansowane → Tryb dewelopera: włącz**. Potem kliknij prawym przyciskiem kanał aktualności i wybierz **Kopiuj ID kanału**. Admini innych serwerów mogą Ci podesłać swoje ID.

Wpisz je do pliku `config.json`:

```json
"L": { "nazwa": "Ligoria", "kanal_id": "123456789012345678", "autorzy": [] },
```

- `autorzy`: lista ID osób, których wiadomości mają trafiać do kroniki, np. `["987654321098765432"]`. Zostaw `[]`, żeby brać wszystkie. Przydaje się, gdy na kanale ktoś czasem odpisze „xd” albo „ok”. Krótkie wiadomości poniżej `min_znakow` (30 znaków) i tak są pomijane.
- `od_daty`: bot pobiera komunikaty od tego dnia. Starsze są już w kronice jako archiwum.

## Krok 4. Repozytorium na GitHubie

1. Na https://github.com/new utwórz repozytorium, np. `creative6`. Ustaw je jako **Public** (darmowe GitHub Pages i Actions bez limitów).
2. **Add file → Upload files** i przeciągnij **wszystkie pliki i foldery** z tej paczki (`index.html`, `config.json`, `README.md`, `centrum.jpg`, `mapa.jpg`, foldery `data`, `scripts` i `flagi`). Kliknij **Commit changes**.
3. Folder `.github` bywa ukryty i często się nie wgrywa. Sprawdź, czy w repozytorium jest plik `.github/workflows/aktualizacja.yml`. Jeśli go nie ma: **Add file → Create new file**, w nazwie wpisz dokładnie `.github/workflows/aktualizacja.yml`, wklej zawartość pliku z paczki i zatwierdź.

## Krok 5. Ustawienia repozytorium

1. **Settings → Secrets and variables → Actions → New repository secret**
   - Name: `DISCORD_TOKEN`
   - Secret: token bota z kroku 1
2. **Settings → Actions → General**: na dole, w *Workflow permissions*, zaznacz **Read and write permissions** i zapisz.
3. **Settings → Pages**: w *Source* wybierz **GitHub Actions**.

## Krok 6. Uruchom

**Actions → Aktualizacja kroniki → Run workflow**. Po minucie, dwóch strona będzie pod adresem:

```
https://TWÓJ_LOGIN.github.io/creative6/
```

Od teraz wszystko dzieje się samo co 15 minut. Każdą zmianę w plikach (np. w `config.json` albo `index.html`) strona też od razu uwzględnia.

---

## Dobrze wiedzieć

- **Opóźnienie:** GitHub uruchamia zadania „co 15 minut”, ale w praktyce bywa to 15–30 minut.
- **Edycja i usuwanie:** jeśli ktoś poprawi albo usunie wiadomość na Discordzie, w kronice zostaje pierwsza wersja. Poprawisz ją ręcznie w `data/news.json`, przyciskiem z ołówkiem na GitHubie.
- **Nic nie znika samo:** skrypt tylko dopisuje nowe wpisy i dopina obrazki. Usunięta wiadomość, zbanowane konto, skasowany kanał ani błąd Discorda niczego ze strony nie usuną. Wpisy w `data/news.json` i zdjęcia w `obrazy/` usuwa się tylko ręcznie.
- **Tytuł wpisu:** jeśli pierwsza linia wiadomości jest krótka (do 90 znaków), zostaje tytułem. Tak jak w komunikatach Ligorii: „Remont DK2”, a pod spodem treść.
- **Zdjęcia:** do 4 zdjęć z wiadomości zapisuje się w folderze `obrazy/`, pomniejszone do 1200 px. Pełna rozdzielczość trafia do `obrazy/pelne/` i wczytuje się dopiero po otwarciu zdjęcia w okienku.
- **Pełna rozdzielczość starych zdjęć:** **Actions → Aktualizacja kroniki → Run workflow**, zaznacz „Jednorazowo dociągnij pełną rozdzielczość starych zdjęć”, a datę zostaw pustą. Wystarczy raz. Zdjęcia usunięte z Discorda zostaną pomniejszone.
- **Miejsce:** strona na GitHub Pages może mieć do 1 GB. Rozmiar zdjęć sprawdzisz w folderze `obrazy/`.
- **60 dni ciszy:** GitHub wyłącza zaplanowane zadania w repozytorium, w którym przez 60 dni nic się nie zmieniło. Jeśli na żadnym kanale nie będzie nowych komunikatów przez 2 miesiące, wejdź w **Actions** i kliknij **Enable workflow**.
- **Bezpieczeństwo:** token jest tylko w *Secrets* i nie widać go w repozytorium. Gdyby gdzieś wyciekł, kliknij **Reset Token** w Developer Portal i wpisz nowy do sekretu.
- **Test bez czekania:** **Actions → Aktualizacja kroniki → Run workflow**. W logu zobaczysz, ile komunikatów dodano, albo informację „Brak dostępu”, jeśli bot nie widzi któregoś kanału.
