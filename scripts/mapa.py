"""Odświeża obraz mapy świata (mapa.jpg) z mapy na żywo (squaremap na Aternosie).

Serwer na Aternosie działa tylko wtedy, gdy ktoś go włączy. Skrypt sprawdza więc najpierw,
czy mapa na żywo odpowiada. Jeśli nie, nic nie robi i na stronie zostaje ostatnia mapa,
czyli stan z ostatniego razu, gdy serwer był włączony.

Gdy serwer działa (najwyżej raz na ODSTEP_GODZIN), pobiera kafelki z najbliższego przybliżenia
(1 piksel = 1 blok) dla wycinka świata z mapy na stronie i nakłada je na poprzedni obraz.
Kafelki, których squaremap jeszcze nie narysował, zostają z poprzedniej wersji.

Obrazy nie trafiają do historii gałęzi main (byłoby to kilka MB przy każdej zmianie).
Są trzymane na osobnej gałęzi „mapa”, na której zawsze jest tylko jeden commit;
przed publikacją strony workflow kopiuje je stamtąd do strony.
"""
import io
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parent.parent
STAN = ROOT / "data" / "mapa.json"
MAPA = "https://creative6rl.aternos.me"
SWIAT = "minecraft_overworld"
ZOOM = 3                 # największe przybliżenie squaremapa: 1 piksel = 1 blok
KAFEL = 512              # kafel ma 512 x 512 pikseli = 512 x 512 bloków
X0, Z0 = -1264, -3296    # lewy górny róg mapy na stronie (w blokach)
SZER, WYS = 4736, 4272   # rozmiar mapy na stronie
MALA = 2400              # szerokość wersji wyświetlanej na stronie
ODSTEP_GODZIN = 3
GALAZ = "mapa"
STREFA = timezone(timedelta(hours=1))  # czas polski (zima); wystarcza do opisu „stan na”

Image.MAX_IMAGE_PIXELS = None


def git(*args, wejscie=None):
    r = subprocess.run(["git", *args], cwd=ROOT, input=wejscie, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout


def poprzednia_mapa():
    """Ostatnia mapa z gałęzi „mapa”, a jeśli jej jeszcze nie ma – mapa.jpg z main."""
    try:
        git("fetch", "--depth", "1", "origin", f"+{GALAZ}:refs/remotes/origin/{GALAZ}")
        dane = git("show", f"origin/{GALAZ}:mapa.jpg")
        return Image.open(io.BytesIO(dane)).convert("RGB")
    except Exception:
        return Image.open(ROOT / "mapa.jpg").convert("RGB")


def zapisz_na_galezi(pliki):
    """Jeden commit bez przodków na gałęzi „mapa” (stare wersje znikają z repozytorium)."""
    wpisy = []
    for nazwa, dane in pliki.items():
        sha = git("hash-object", "-w", "--stdin", wejscie=dane).decode().strip()
        wpisy.append(f"100644 blob {sha}\t{nazwa}")
    drzewo = git("mktree", wejscie=("\n".join(wpisy) + "\n").encode()).decode().strip()
    commit = git("-c", "user.name=kronika-bot", "-c", "user.email=kronika-bot@users.noreply.github.com",
                 "commit-tree", drzewo, "-m", "Mapa świata z mapy na żywo").decode().strip()
    git("push", "--force", "origin", f"{commit}:refs/heads/{GALAZ}")


def main():
    teraz = datetime.now(timezone.utc)
    stan = json.loads(STAN.read_text(encoding="utf-8")) if STAN.exists() else {}
    wymus = os.environ.get("MAPA_TERAZ") == "true"
    if stan.get("sprawdzono") and not wymus:
        ostatnio = datetime.fromisoformat(stan["sprawdzono"])
        if teraz - ostatnio < timedelta(hours=ODSTEP_GODZIN):
            print(f"Mapa: sprawdzona {ostatnio:%d.%m %H:%M} UTC, następna próba za jakiś czas")
            return

    sesja = requests.Session()
    sesja.headers["User-Agent"] = "kronika-creative6 (mapa swiata)"
    try:
        r = sesja.get(f"{MAPA}/tiles/settings.json", timeout=15)
        r.raise_for_status()
        if not any(s.get("name") == SWIAT for s in r.json().get("worlds", [])):
            raise ValueError("brak świata w ustawieniach")
    except Exception as e:
        print(f"Mapa: mapa na żywo nie odpowiada (serwer pewnie wyłączony): {e}")
        return

    mapa = poprzednia_mapa()
    if mapa.size != (SZER, WYS):
        mapa = mapa.resize((SZER, WYS))
    nowa = mapa.copy()
    pobrane = brak = 0
    for kx in range(X0 // KAFEL, (X0 + SZER - 1) // KAFEL + 1):
        for kz in range(Z0 // KAFEL, (Z0 + WYS - 1) // KAFEL + 1):
            try:
                r = sesja.get(f"{MAPA}/tiles/{SWIAT}/{ZOOM}/{kx}_{kz}.png", timeout=30)
                if r.status_code != 200:
                    brak += 1
                    continue
                kafel = Image.open(io.BytesIO(r.content)).convert("RGBA")
            except Exception:
                brak += 1
                continue
            nowa.paste(kafel, (kx * KAFEL - X0, kz * KAFEL - Z0), kafel)
            pobrane += 1
    print(f"Mapa: pobrano {pobrane} kafelków, brak {brak}")
    if pobrane == 0:
        print("Mapa: żadnego kafelka, zostawiam poprzednią mapę")
        return

    stan["sprawdzono"] = teraz.isoformat(timespec="seconds")
    # Porównanie pomniejszonych obrazów (1 piksel = 8 x 8 bloków): szum JPEG się uśrednia.
    # Liczymy pola, które wyraźnie się zmieniły – nowy budynek to kilkadziesiąt takich pól.
    maly = (SZER // 8, WYS // 8)
    rozn = ImageChops.difference(mapa.resize(maly, Image.BOX), nowa.resize(maly, Image.BOX)).convert("L")
    zmienione = sum(rozn.point(lambda v: 255 if v > 24 else 0).histogram()[255:])
    if zmienione < 20 and stan.get("stan_na"):
        print(f"Mapa: bez widocznych zmian ({zmienione} pól)")
    else:
        duza, mala = io.BytesIO(), io.BytesIO()
        nowa.save(duza, "JPEG", quality=85, optimize=True, progressive=True)
        nowa.resize((MALA, round(WYS * MALA / SZER)), Image.LANCZOS).save(
            mala, "JPEG", quality=82, optimize=True, progressive=True)
        zapisz_na_galezi({"mapa.jpg": duza.getvalue(), "mapa-mala.jpg": mala.getvalue()})
        print(f"Mapa: zapisano nową wersję (zmienionych pól: {zmienione})")
    # „stan na” = ostatni raz, gdy mapę na żywo udało się odczytać
    stan["stan_na"] = teraz.astimezone(STREFA).strftime("%Y-%m-%d %H:%M")
    STAN.write_text(json.dumps(stan, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # mapa nie może zatrzymać kroniki
        print(f"Mapa: błąd, pomijam: {e}", file=sys.stderr)
