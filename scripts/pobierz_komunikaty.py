# ZASADA NADRZĘDNA: kronika nigdy nie usuwa ani nie zmienia automatycznie wpisów w data/news.json
# ani plików w obrazy/. Skrypt może tylko dopisywać nowe wpisy i dopinać obrazki.
# Usunięcie lub edycja wiadomości na Discordzie, usunięte lub zbanowane konto autora, skasowany
# kanał ani błąd API nie mogą niczego usunąć ze strony. Usuwanie tylko ręcznie.
"""Pobiera nowe komunikaty z kanałów aktualności na Discordzie i dopisuje je do data/news.json.

Uruchamiany przez GitHub Actions (plik .github/workflows/aktualizacja.yml).
Wymaga zmiennej środowiskowej DISCORD_TOKEN z tokenem bota.

Opcjonalna zmienna BACKFILL_OD (RRRR-MM-DD) włącza jednorazowe pobranie historii od tej daty.
Wiadomość z dnia, w którym kanał ma już ręczny wpis z archiwum, nie tworzy wtedy nowego wpisu,
tylko dopina do niego obrazki.
"""
import io
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).resolve().parent.parent
NEWS = ROOT / "data" / "news.json"
GALERIA = ROOT / "data" / "galeria.json"
CONFIG = ROOT / "config.json"
OBRAZY = ROOT / "obrazy"
API = "https://discord.com/api/v10"
DISCORD_EPOCH = 1420070400000
STREFA = ZoneInfo("Europe/Warsaw")
MAKS_OBRAZOW = 4  # tyle obrazków może mieć wpis z archiwum po dopięciu


def snowflake_z_daty(data: str) -> int:
    dt = datetime.fromisoformat(data).replace(tzinfo=STREFA)
    return (int(dt.timestamp() * 1000) - DISCORD_EPOCH) << 22


def data_backfillu():
    """Data z BACKFILL_OD albo None, gdy to zwykła aktualizacja."""
    data = os.environ.get("BACKFILL_OD", "").strip()
    if not data:
        return None
    try:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", data):
            raise ValueError
        datetime.fromisoformat(data)
    except ValueError:
        sys.exit(f"Zła data w BACKFILL_OD: {data!r}. Wpisz ją jako RRRR-MM-DD, np. 2026-01-31.")
    return data


def zapytanie(sesja, url, **params):
    while True:
        r = sesja.get(url, params=params, timeout=30)
        if r.status_code == 429:  # limit zapytań – poczekaj
            time.sleep(float(r.json().get("retry_after", 2)) + 0.5)
            continue
        if r.status_code in (401, 403, 404):
            print(f"Brak dostępu ({r.status_code}) do {url}: {r.text[:200]}")
            return None
        r.raise_for_status()
        return r.json()


def oczysc_tekst(msg: dict) -> str:
    tekst = msg.get("content", "")
    nazwy = {u["id"]: (u.get("global_name") or u["username"]) for u in msg.get("mentions", [])}
    tekst = re.sub(r"<@!?(\d+)>", lambda m: "@" + nazwy.get(m.group(1), "użytkownik"), tekst)
    tekst = re.sub(r"<#\d+>", "#kanał", tekst)
    tekst = re.sub(r"<@&\d+>", "", tekst)
    tekst = re.sub(r"<a?:\w+:\d+>", "", tekst)          # własne emoji serwera
    tekst = re.sub(r"<t:(\d+)(:\w)?>", lambda m: datetime.fromtimestamp(int(m.group(1)), STREFA).strftime("%d.%m.%Y %H:%M"), tekst)
    tekst = tekst.replace("@everyone", "").replace("@here", "")
    tekst = re.sub(r"\*\*|__|~~", "", tekst)               # pogrubienia itp. z markdownu
    tekst = re.sub(r"^#{1,3}\s+", "", tekst, flags=re.M)   # nagłówki markdownu
    return re.sub(r"\n{3,}", "\n\n", tekst).strip()


def podziel(tekst: str):
    """Pierwsza krótka linia staje się tytułem, reszta treścią."""
    linie = tekst.split("\n", 1)
    if len(linie) == 2 and 0 < len(linie[0].strip()) <= 90:
        return linie[0].strip().rstrip(":"), linie[1].strip()
    return "", tekst


def zapisz_obrazy(sesja, msg, k):
    pliki = []
    for zal in msg.get("attachments", [])[:4]:
        if not (zal.get("content_type") or "").startswith("image/"):
            continue
        try:
            from PIL import Image
            dane = sesja.get(zal["url"], timeout=60).content
            im = Image.open(io.BytesIO(dane)).convert("RGB")
            im.thumbnail((1200, 1200))
            nazwa = f"{k}-{msg['id']}-{len(pliki)}.jpg"
            OBRAZY.mkdir(exist_ok=True)
            im.save(OBRAZY / nazwa, quality=82)
            pliki.append(f"obrazy/{nazwa}")
        except Exception as e:  # obraz nie jest konieczny
            print("Nie udało się zapisać obrazu:", e)
    return pliki


def obrazy_bez_nadpisywania(sesja, msg, k):
    """Jak zapisz_obrazy, ale plików, które już są w obrazy/, nie zapisuje od nowa."""
    gotowe = sorted(OBRAZY.glob(f"{k}-{msg['id']}-*.jpg"))
    if gotowe:
        return [f"obrazy/{p.name}" for p in gotowe]
    return zapisz_obrazy(sesja, msg, k)


def dopnij_do_archiwum(sesja, wpis, msg, k, obrazy_msg):
    """Dopina do ręcznego wpisu obrazki i ID wiadomości. Tytułu, tekstu ani tagów nie zmienia."""
    obrazy = wpis.get("images") or []
    wolne = max(MAKS_OBRAZOW - len(obrazy), 0)
    dodane = []
    if wolne and obrazy_msg:
        pobrane = obrazy_bez_nadpisywania(sesja, {**msg, "attachments": obrazy_msg[:wolne]}, k)
        dodane = [o for o in pobrane if o not in obrazy][:wolne]
    if dodane:
        wpis["images"] = obrazy + dodane
    wpis.setdefault("discord_ids", []).append(msg["id"])
    return len(dodane)


def obrazy_galerii(sesja, msg, k):
    """Wszystkie zdjęcia z wiadomości na kanale galerii (do 10). Plików, które już są, nie pobiera od nowa."""
    pliki = []
    zdjecia = [z for z in msg.get("attachments", []) if (z.get("content_type") or "").startswith("image/")]
    for i, zal in enumerate(zdjecia[:10]):
        nazwa = f"g{k}-{msg['id']}-{i}.jpg"
        if not (OBRAZY / nazwa).exists():
            try:
                from PIL import Image
                dane = sesja.get(zal["url"], timeout=60).content
                im = Image.open(io.BytesIO(dane)).convert("RGB")
                im.thumbnail((1600, 1600))
                OBRAZY.mkdir(exist_ok=True)
                im.save(OBRAZY / nazwa, quality=85)
            except Exception as e:  # obraz nie jest konieczny
                print("Nie udało się zapisać obrazu z galerii:", e)
                continue
        pliki.append(f"obrazy/{nazwa}")
    return pliki


def pobierz_galerie(sesja, cfg):
    """Zdjęcia z kanałów „galeria” (galeria_id w config.json) -> data/galeria.json.

    Tylko dopisuje: nowe wiadomości ze zdjęciem trafiają do galerii, nic nie jest usuwane ani zmieniane.
    Pierwsza linia tekstu wiadomości staje się podpisem zdjęcia.
    """
    gal = json.loads(GALERIA.read_text(encoding="utf-8")) if GALERIA.exists() else {"updated": "", "items": []}
    znane = {it["id"] for it in gal["items"]}
    nowe = []
    for k, kan in cfg["kanaly"].items():
        cid = str(kan.get("galeria_id", ""))
        if not cid.isdigit():
            continue
        po = max([int(it["id"]) for it in gal["items"] if it.get("k") == k] + [0])
        while True:
            partia = zapytanie(sesja, f"{API}/channels/{cid}/messages", after=str(po), limit=100)
            if not partia:
                break
            partia.sort(key=lambda m: int(m["id"]))
            for msg in partia:
                po = max(po, int(msg["id"]))
                if msg["id"] in znane or msg.get("type", 0) not in (0, 19):
                    continue
                autorzy = [str(a) for a in kan.get("autorzy", [])]
                if autorzy and msg["author"]["id"] not in autorzy:
                    continue
                if not any((z.get("content_type") or "").startswith("image/") for z in msg.get("attachments", [])):
                    continue
                obrazy = obrazy_galerii(sesja, msg, k)
                if not obrazy:
                    continue
                tekst = oczysc_tekst(msg)
                podpis = tekst.split("\n", 1)[0].strip()[:140]
                kiedy = datetime.fromisoformat(msg["timestamp"]).astimezone(STREFA)
                nowe.append({"id": msg["id"], "k": k, "date": kiedy.strftime("%Y-%m-%d"),
                             "time": kiedy.strftime("%H:%M"), "caption": podpis, "images": obrazy})
                znane.add(msg["id"])
            if len(partia) < 100:
                break
        print(f"{kan['nazwa']}: galeria sprawdzona")
    if not nowe:
        return 0
    gal["items"].extend(nowe)
    gal["items"].sort(key=lambda it: (it["date"], it.get("time", "")), reverse=True)
    gal["updated"] = datetime.now(timezone.utc).astimezone(STREFA).strftime("%d.%m.%Y, %H:%M")
    GALERIA.parent.mkdir(exist_ok=True)
    GALERIA.write_text(json.dumps(gal, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Galeria: dodano {len(nowe)} zdjęć/wiadomości.")
    return len(nowe)


def main():
    backfill = data_backfillu()
    token = os.environ.get("DISCORD_TOKEN")
    if not token:
        sys.exit("Brak DISCORD_TOKEN – dodaj go w Settings → Secrets and variables → Actions.")
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    news = json.loads(NEWS.read_text(encoding="utf-8"))
    znane = {it["id"] for it in news["items"]}
    znane.update(str(d) for it in news["items"] for d in it.get("discord_ids", []))
    sesja = requests.Session()
    sesja.headers.update({"Authorization": f"Bot {token}", "User-Agent": "creative6-kronika (github actions)"})

    nowe = []
    dopiete = pominiete = 0
    for k, kan in cfg["kanaly"].items():
        cid = str(kan.get("kanal_id", ""))
        if not cid.isdigit():
            print(f"{kan['nazwa']}: brak ID kanału w config.json – pomijam")
            continue
        if backfill:
            po = max(snowflake_z_daty(backfill), 0)
        else:
            # zacznij od najnowszej znanej wiadomości z tego kanału albo od daty startowej
            # (po backfillu najnowsza znana może być starsza niż od_daty – wtedy liczy się od_daty)
            po = max([int(it["id"]) for it in news["items"] if it.get("k") == k and it["id"].isdigit()]
                     + [snowflake_z_daty(cfg.get("od_daty", "2026-12-12"))])
        while True:
            partia = zapytanie(sesja, f"{API}/channels/{cid}/messages", after=str(po), limit=100)
            if not partia:
                break
            partia.sort(key=lambda m: int(m["id"]))
            for msg in partia:
                po = max(po, int(msg["id"]))
                if msg["id"] in znane or msg.get("type", 0) not in (0, 19):
                    continue
                autorzy = [str(a) for a in kan.get("autorzy", [])]
                if autorzy and msg["author"]["id"] not in autorzy:
                    continue
                tekst = oczysc_tekst(msg)
                obrazy_msg = [z for z in msg.get("attachments", []) if (z.get("content_type") or "").startswith("image/")]
                za_krotka = len(tekst) < cfg.get("min_znakow", 30) and not (tekst and obrazy_msg)
                kiedy = datetime.fromisoformat(msg["timestamp"]).astimezone(STREFA)
                if backfill and (obrazy_msg or not za_krotka):
                    data = kiedy.strftime("%Y-%m-%d")
                    pasujace = [it for it in news["items"]
                                if it.get("src") == "archiwum" and it["date"] == data and k in it.get("k", "")]
                    opis = f"wiadomość {msg['id']} z {data}: {' '.join(tekst.split())[:80] or '(bez tekstu)'}"
                    if len(pasujace) == 1:
                        ile = dopnij_do_archiwum(sesja, pasujace[0], msg, k, obrazy_msg)
                        znane.add(msg["id"])
                        dopiete += 1
                        print(f"{kan['nazwa']}: dopięto do {pasujace[0]['id']} (obrazki: +{ile}), {opis}")
                        continue
                    if pasujace:
                        pominiete += 1
                        print(f"{kan['nazwa']}: DO RĘCZNEGO SPRAWDZENIA, pasuje kilka wpisów "
                              f"({', '.join(it['id'] for it in pasujace)}), {opis}")
                        continue
                if za_krotka:
                    continue  # krótkie odpowiedzi typu „ok”, „xd”
                tytul, tresc = podziel(tekst)
                nowe.append({
                    "id": msg["id"], "k": k, "date": kiedy.strftime("%Y-%m-%d"), "time": kiedy.strftime("%H:%M"),
                    "title": tytul, "text": tresc, "images": obrazy_bez_nadpisywania(sesja, msg, k), "src": "discord",
                })
                znane.add(msg["id"])
            if len(partia) < 100:
                break
        print(f"{kan['nazwa']}: sprawdzone; ostatnia partia: {len(partia or [])} wiad., dlugosci tresci: {[len(m.get('content', '')) for m in (partia or [])]}, typy: {[m.get('type') for m in (partia or [])]}")

    if backfill:
        print(f"Backfill od {backfill}: nowe wpisy: {len(nowe)}, dopięte do archiwum: {dopiete}, "
              f"do ręcznego sprawdzenia: {pominiete}.")
    if not backfill:
        pobierz_galerie(sesja, cfg)

    if not nowe and not dopiete:
        print("Brak nowych komunikatów.")
        return
    news["items"].extend(nowe)
    news["items"].sort(key=lambda it: (it["date"], it.get("time", "")), reverse=True)
    news["updated"] = datetime.now(timezone.utc).astimezone(STREFA).strftime("%d.%m.%Y, %H:%M")
    NEWS.write_text(json.dumps(news, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Dodano {len(nowe)} komunikat(ów).")


if __name__ == "__main__":
    main()
