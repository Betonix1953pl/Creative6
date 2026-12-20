"""Pobiera nowe komunikaty z kanałów aktualności na Discordzie i dopisuje je do data/news.json.

Uruchamiany przez GitHub Actions (plik .github/workflows/aktualizacja.yml).
Wymaga zmiennej środowiskowej DISCORD_TOKEN z tokenem bota.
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
CONFIG = ROOT / "config.json"
OBRAZY = ROOT / "obrazy"
API = "https://discord.com/api/v10"
DISCORD_EPOCH = 1420070400000
STREFA = ZoneInfo("Europe/Warsaw")


def snowflake_z_daty(data: str) -> int:
    dt = datetime.fromisoformat(data).replace(tzinfo=STREFA)
    return (int(dt.timestamp() * 1000) - DISCORD_EPOCH) << 22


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


def main():
    token = os.environ.get("DISCORD_TOKEN")
    if not token:
        sys.exit("Brak DISCORD_TOKEN – dodaj go w Settings → Secrets and variables → Actions.")
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    news = json.loads(NEWS.read_text(encoding="utf-8"))
    znane = {it["id"] for it in news["items"]}
    sesja = requests.Session()
    sesja.headers.update({"Authorization": f"Bot {token}", "User-Agent": "creative6-kronika (github actions)"})

    nowe = []
    for k, kan in cfg["kanaly"].items():
        cid = str(kan.get("kanal_id", ""))
        if not cid.isdigit():
            print(f"{kan['nazwa']}: brak ID kanału w config.json – pomijam")
            continue
        # zacznij od najnowszej znanej wiadomości z tego kanału albo od daty startowej
        po = max([int(it["id"]) for it in news["items"] if it.get("k") == k and it["id"].isdigit()],
                 default=snowflake_z_daty(cfg.get("od_daty", "2026-12-12")))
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
                if len(tekst) < cfg.get("min_znakow", 30) and not (tekst and obrazy_msg):
                    continue  # krótkie odpowiedzi typu „ok”, „xd”
                tytul, tresc = podziel(tekst)
                kiedy = datetime.fromisoformat(msg["timestamp"]).astimezone(STREFA)
                nowe.append({
                    "id": msg["id"], "k": k, "date": kiedy.strftime("%Y-%m-%d"), "time": kiedy.strftime("%H:%M"),
                    "title": tytul, "text": tresc, "images": zapisz_obrazy(sesja, msg, k), "src": "discord",
                })
                znane.add(msg["id"])
            if len(partia) < 100:
                break
        print(f"{kan['nazwa']}: sprawdzone; ostatnia partia: {len(partia or [])} wiad., dlugosci tresci: {[len(m.get('content', '')) for m in (partia or [])]}, typy: {[m.get('type') for m in (partia or [])]}")

    if not nowe:
        print("Brak nowych komunikatów.")
        return
    news["items"].extend(nowe)
    news["items"].sort(key=lambda it: (it["date"], it.get("time", "")), reverse=True)
    news["updated"] = datetime.now(timezone.utc).astimezone(STREFA).strftime("%d.%m.%Y, %H:%M")
    NEWS.write_text(json.dumps(news, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Dodano {len(nowe)} komunikat(ów).")


if __name__ == "__main__":
    main()
