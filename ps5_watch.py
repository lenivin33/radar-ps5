#!/usr/bin/env python3
"""
Radar PS5 v2 : surveille des fiches produit et envoie une notification push
(appli ntfy) dès qu'une console est disponible à un prix correct.

Tourne dans le cloud (GitHub Actions, toutes les 5 min, PC éteint) ou sur ton PC.
Aucune installation : Python 3.9+ suffit.

  python ps5_watch.py --test     un passage, affiche tout ce qui est détecté
  python ps5_watch.py --ping     envoie une notification d'essai
  python ps5_watch.py --once     un passage, mémoire dans state.json (mode cloud)
  python ps5_watch.py            surveillance continue sur ce PC (Ctrl+C pour arrêter)

Sujet ntfy : variable d'environnement NTFY_TOPIC, sinon fichier topic.txt
posé à côté du script. Ne le mets jamais en clair dans un dépôt public.
"""
import argparse
import datetime as dt
import html
import http.client
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, "state.json")

# ───────────────────────── RÉGLAGES ─────────────────────────
INTERVAL = 90                 # mode PC : secondes entre deux passages (min. 60)
REMIND_EVERY = 20 * 60        # rappel tant que le stock dure
FAIL_ALERT_AFTER = 6          # fiche illisible N passages de suite -> alerte
HEARTBEAT_HOUR = 9            # heure (Paris) du message quotidien "je tourne"
FETCH_TIMEOUT = 15            # secondes max d'attente par page
PASS_BUDGET = 240             # secondes max par passage (cloud : le job est limité)

# Prix maximum accepté (écarte les revendeurs tiers à prix gonflé).
# Prix Sony au 30/11/2026 : Slim lecteur 549,99 / 1 To 649,99 ;
# Digital Slim 499,99 / 825 Go 599,99 ; Pro 899,99. Les packs jeu sont inclus.
MAX_PRICE = {"std": 700.0, "dig": 650.0, "pro": 950.0}

SONY = "https://www.playstation.com/api/pdp-redirect/?locale=fr-fr&id=PSD001-"
TARGETS = [
    # (enseigne, modèle, libellé, url)
    ("Sony",      "std", "Slim lecteur",          SONY + "PSDE01835_51-PS5CONSOLEDECL5E"),
    ("Sony",      "std", "1 To",                  SONY + "PSDE01929_59-PS5CONSOLEHB2OYE"),
    ("Sony",      "std", "pack Astro Bot",        SONY + "PSDE01835_51-PS5ASTROBO5LQOTE"),
    ("Sony",      "std", "pack Fortnite Cobalt",  SONY + "PSDE01835_51-PS5FORTNIT3TFSFE"),
    ("Sony",      "std", "pack CoD BO6",          SONY + "PSDE01835_51-PS5COD6BASNQZJTE"),
    ("Sony",      "std", "1 To pack FC 26",       SONY + "PSDE01929_59-PS5CONSOLEKOMN4E"),
    ("Sony",      "dig", "Slim",                  SONY + "PSDE01834_87-PS5DIGITAL3PVB7E"),
    ("Sony",      "dig", "825 Go",                SONY + "PSDE01916_79-PS5DIGITALKKBAEE"),
    ("Sony",      "dig", "pack Astro Bot",        SONY + "PSDE01834_87-PS5DIGITAL45YE5E"),
    ("Sony",      "dig", "pack Fortnite F.Chaos", SONY + "PSDE01916_79-PS5DIGITALKBNIIE"),
    ("Sony",      "dig", "pack FC 26",            SONY + "PSDE01916_79-PS5DIGITALNKV6OE"),
    ("Sony",      "pro", "Pro",                   SONY + "PSDE01847_03-PS5PROBASEB2ZIVE"),
    ("Sony",      "pro", "Pro 2 To",              SONY + "PSDE01942_39-PS5PROCHASASIRSE"),
    ("E.Leclerc", "std", "Slim lecteur", "https://www.e.leclerc/fp/console-playstation-5-edition-standard-modele-slim-ps5-0711719021247"),
    ("E.Leclerc", "dig", "Slim",         "https://www.e.leclerc/fp/console-playstation-5-edition-numerique-modele-slim-ps5-0711719020837"),
    ("E.Leclerc", "pro", "Pro",          "https://www.e.leclerc/fp/console-playstation-5-pro-ps5-0711719595472"),
    ("Boulanger", "std", "Slim lecteur", "https://www.boulanger.com/ref/1231149"),
    ("Boulanger", "dig", "Slim",         "https://www.boulanger.com/ref/1228868"),
    ("Boulanger", "pro", "Pro",          "https://www.boulanger.com/ref/1230556"),
]
# Enseignes qui ne répondent pas aux serveurs GitHub (testé le 30/11) :
# vérifiées seulement quand le script tourne sur ton PC.
CLOUD_SKIP = {"Boulanger"}
# Non surveillables (page anti-robot, testé le 30/11) : Amazon, Cdiscount,
# Micromania, Fnac, Darty, Carrefour. Auchan : prix visible après choix du magasin.
# Pour eux : bouton "M'alerter" / "Créer une alerte" sur leur site.
# ────────────────────────────────────────────────────────────

MODELS = {"std": "PS5", "dig": "PS5 Digital", "pro": "PS5 Pro"}
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
BLOCK_MARKERS = ("captcha", "un instant", "just a moment", "access denied",
                 "vérification de sécurité", "verifying you are human",
                 "incapsula", "request unsuccessful", "_incapsula_resource")


def now_paris():
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo("Europe/Paris"))
    except Exception:  # Windows sans base tzdata : approximation hiver
        return dt.datetime.now(dt.timezone(dt.timedelta(hours=1)))


def get_topic():
    t = os.environ.get("NTFY_TOPIC", "").strip()
    if not t:
        try:
            with open(os.path.join(HERE, "topic.txt"), encoding="utf-8") as f:
                t = f.read().strip()
        except OSError:
            pass
    return t


# ───────────── lecture des pages ─────────────

def fetch(url):
    """Retourne (statut, html). Statut 0 = erreur réseau."""
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept-Language": "fr-FR,fr;q=0.9",
        "Accept": "text/html,application/xhtml+xml"})
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT) as r:
                try:
                    body = r.read()
                except http.client.IncompleteRead as e:   # Sony coupe parfois la fin
                    body = e.partial
                return r.status, body.decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, ""
        except TimeoutError:
            return -1, ""          # site muet : inutile de réessayer
        except Exception as e:
            if "timed out" in str(e):
                return -1, ""
            if attempt == 0:
                time.sleep(3)
    return 0, ""


def to_float(x):
    try:
        return float(re.sub(r"[\s  ]", "", str(x)).replace(",", "."))
    except ValueError:
        return None


def walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk(v)


def from_jsonld(page):
    """Offres déclarées dans les balises JSON-LD : liste de (en_stock, prix)."""
    offers = []
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S | re.I):
        try:
            data = json.loads(html.unescape(m.group(1)).strip())
        except Exception:
            continue
        for d in walk(data):
            if "offers" not in d:
                continue
            for o in walk(d["offers"]):
                av = str(o.get("availability", ""))
                if not av:
                    continue
                price = to_float(o.get("price") or o.get("lowPrice"))
                ok = bool(re.search(r"InStock|LimitedAvailability|OnlineOnly|PreOrder|BackOrder", av))
                off = bool(re.search(r"OutOfStock|SoldOut|Discontinued", av))
                if ok or off:
                    offers.append((ok, price))
    return offers


def from_text(page):
    """Secours : lit le texte visible. Retourne (True/False/None, prix)."""
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", page, flags=re.S | re.I)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"\s+", " ", text).lower()
    unavailable = re.search(r"indisponible|rupture|non disponible|cr[ée]er une alerte|alerte stock|momentan[ée]ment", text)
    can_buy = "ajouter au panier" in text or "ajouter à mon panier" in text
    m = re.search(r"vendu\s+([\d.,\s]+)\s*€", text)
    price = to_float(m.group(1)) if m else None
    if unavailable:
        return False, price
    if can_buy and price is not None:
        return True, price
    return None, price


def from_sony_cta(page):
    """Fiches playstation.com : lit le bouton d'achat principal.
    Leur JSON-LD dit parfois InStock alors que la page affiche
    "Non disponible à l'achat" (constaté le 30/11), donc le bouton fait foi.
    Retourne (True/False, prix) ou None si ce n'est pas une fiche Sony."""
    m = re.search(r'data-qa="mfeCtaMain#offer0#finalPrice"[^>]*>([^<]*)<', page)
    if not m:
        return None
    label = html.unescape(m.group(1)).strip()
    if "UNAVAILABLE" in page[m.start():m.start() + 6000] or "disponible" in label.lower():
        return False, None
    pm = re.search(r"\d[\d\s  .]*,\d{2}|\d+\.\d{2}", label)
    if pm:
        return True, to_float(pm.group(0))
    return None


def check(url):
    """{'state': 'stock'|'rupture'|'inconnu'|'bloque', 'price', 'via'}"""
    status, page = fetch(url)
    low = page[:6000].lower()
    if status in (403, 429, 503) or (status in (200, 202) and len(page) < 20000
                                     and any(k in low for k in BLOCK_MARKERS)):
        return {"state": "bloque", "price": None, "via": f"HTTP {status}"}
    if status == -1:
        return {"state": "bloque", "price": None, "via": f"aucune réponse en {FETCH_TIMEOUT}s"}
    if status != 200:
        return {"state": "inconnu", "price": None, "via": f"HTTP {status}"}
    sony = from_sony_cta(page)
    if sony is not None:
        ok, price = sony
        return {"state": "stock" if ok else "rupture", "price": price, "via": "bouton Sony"}
    if "playstation.com" in url:   # fiche Sony sans bouton lisible : ne pas croire le JSON-LD
        return {"state": "inconnu", "price": None, "via": "bouton Sony absent"}
    offers = from_jsonld(page)
    if offers:
        instock = [p for ok, p in offers if ok]
        if instock:
            prices = [p for p in instock if p is not None]
            return {"state": "stock", "price": min(prices) if prices else None, "via": "JSON-LD"}
        return {"state": "rupture", "price": None, "via": "JSON-LD"}
    ok, price = from_text(page)
    state = {True: "stock", False: "rupture", None: "inconnu"}[ok]
    return {"state": state, "price": price, "via": "texte"}


# ───────────── notifications ─────────────

def notify(title, body, url=None, urgent=True, tags="video_game,rotating_light"):
    print(f">>> NOTIF : {title} | {body}")
    topic = get_topic()
    if not topic:
        print("    (pas de sujet ntfy configuré : notification non envoyée)")
        return
    try:
        req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=body.encode("utf-8"), method="POST")
        req.add_header("Title", title.encode("latin-1", "replace").decode("latin-1"))
        req.add_header("Priority", "urgent" if urgent else "low")
        req.add_header("Tags", tags)
        if url:
            req.add_header("Click", url)
        urllib.request.urlopen(req, timeout=15).read()
    except Exception as e:
        print(f"    (envoi ntfy impossible : {e})")


def fmt_price(p):
    return f"{p:.2f} €".replace(".", ",") if p else "prix non lu"


def name(shop, model, lab):
    return f"{shop} · {MODELS[model]} {lab}"


# ───────────── un passage ─────────────

def run_once(state, verbose=False, beat=True):
    targets = state.setdefault("targets", {})
    counts = {"stock": 0, "rupture": 0, "inconnu": 0, "bloque": 0}
    report = []
    good, too_expensive = [], []     # stock au bon prix / offres de revendeurs trop chères
    start = time.time()
    targets_now = [t for t in TARGETS
                   if not (os.environ.get("GITHUB_ACTIONS") and t[0] in CLOUD_SKIP)]
    order = targets_now if verbose else random.sample(targets_now, len(targets_now))
    for shop, model, lab, url in order:
        if time.time() - start > PASS_BUDGET:
            print(f"    budget de {PASS_BUDGET}s dépassé : fiches restantes reportées au prochain passage")
            break
        t0 = time.time()
        res = check(url)
        report.append(f"{shop} {MODELS[model]} {lab}: {res['state']} ({res['via']}, {time.time() - t0:.0f}s)")
        counts[res["state"]] += 1
        prev = targets.get(url, {"state": None, "alerted": 0, "fails": 0, "fail_alerted": False})
        n = name(shop, model, lab)
        if verbose or res["state"] != prev["state"]:
            extra = f", {fmt_price(res['price'])}" if res["price"] else ""
            print(f'[{now_paris():%H:%M:%S}] {n:<38} -> {res["state"]:<8} ({res["via"]}{extra})')

        t = time.time()
        if res["state"] == "stock":
            if res["price"] is None or res["price"] <= MAX_PRICE[model]:
                good.append((n, url, res["price"]))
                if prev["state"] != "stock" or t - prev["alerted"] > REMIND_EVERY:
                    notify(f"PS5 EN STOCK : {shop}", f"{n} · {fmt_price(res['price'])}", url)
                    prev["alerted"] = t
            else:
                too_expensive.append(res["price"])
                if prev["state"] != "stock":
                    print(f"    au-dessus de {MAX_PRICE[model]:.0f} € : ignoré")

        # santé de la fiche
        if res["state"] in ("bloque", "inconnu"):
            prev["fails"] = prev.get("fails", 0) + 1
            if prev["fails"] >= FAIL_ALERT_AFTER and not prev.get("fail_alerted"):
                notify("Radar PS5 : fiche illisible",
                       f"{n} ne répond plus depuis {prev['fails']} passages ({res['via']}).",
                       url, urgent=False, tags="warning")
                prev["fail_alerted"] = True
        else:
            if prev.get("fail_alerted"):
                notify("Radar PS5 : fiche rétablie", f"{n} est de nouveau lisible.",
                       url, urgent=False, tags="white_check_mark")
            prev["fails"], prev["fail_alerted"] = 0, False

        prev["state"] = res["state"]
        prev["price"] = res["price"]
        prev["seen"] = now_paris().isoformat(timespec="seconds")
        targets[url] = prev
        time.sleep(random.uniform(1.0, 2.5))

    state["last_run"] = now_paris().isoformat(timespec="seconds")
    state["last_counts"] = counts
    if os.environ.get("GITHUB_ACTIONS"):
        # annotation publique : résumé lisible sur GitHub sans ouvrir le journal
        summary = " | ".join(report).replace("\n", " ")
        title = " ".join(f"{k} {v}" for k, v in counts.items())
        print(f"::notice title=Radar PS5 - {title}::{summary}")
    if beat:
        heartbeat(state, counts, good, too_expensive)
    return counts


def runs_page():
    """Page GitHub des passages du radar (lien du message quotidien)."""
    repo = os.environ.get("GITHUB_REPOSITORY")
    if repo:
        return f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{repo}/actions"
    return None


def heartbeat(state, counts, good, too_expensive):
    p = now_paris()
    today = p.date().isoformat()
    if p.hour >= HEARTBEAT_HOUR and state.get("heartbeat_day") != today:
        ok = counts["stock"] + counts["rupture"]
        lines = [f"{ok}/{sum(counts.values())} fiches lues."]
        if good:
            n, url, price = good[0]
            lines.append(f"EN STOCK au bon prix : {n} · {fmt_price(price)}"
                         + (f" (+{len(good) - 1} autre(s))" if len(good) > 1 else ""))
            link = url
        else:
            lines.append("Aucune PS5 au prix officiel pour l'instant.")
            link = runs_page()
        if too_expensive:
            lines.append(f"{len(too_expensive)} offre(s) de revendeurs ignorée(s), "
                         f"dès {fmt_price(min(too_expensive))}.")
        if counts["bloque"] or counts["inconnu"]:
            lines.append(f"Fiches illisibles : {counts['bloque'] + counts['inconnu']}.")
        notify("Radar PS5 actif", "\n".join(lines), link, urgent=False, tags="green_circle")
        state["heartbeat_day"] = today


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true", help="un passage, détail complet, sans mémoire")
    ap.add_argument("--ping", action="store_true", help="notification d'essai")
    ap.add_argument("--once", action="store_true", help="un passage avec mémoire (cloud)")
    ap.add_argument("--passes", type=int, default=1, help="avec --once : nombre de passages")
    ap.add_argument("--gap", type=int, default=120, help="avec --passes : secondes entre passages")
    a = ap.parse_args()

    if a.ping:
        notify("Test Radar PS5", "Si tu lis ceci, les notifications fonctionnent.", urgent=False)
        return
    if a.test:
        print(run_once({}, verbose=True, beat=False))
        return
    if a.once:
        state = load_state()
        t_start = time.time()
        for i in range(max(1, a.passes)):
            if i:
                if time.time() - t_start > 150:   # premier passage trop lent : on s'arrête là
                    break
                time.sleep(a.gap)
            print(run_once(state, verbose=(i == 0)))
            save_state(state)
        return

    print(f"Surveillance de {len(TARGETS)} fiches toutes les ~{INTERVAL}s. Ctrl+C pour arrêter.")
    state = load_state()
    while True:
        try:
            run_once(state)
            save_state(state)
        except KeyboardInterrupt:
            print("\nArrêt.")
            return
        except Exception as e:
            print("Erreur inattendue :", e)
        time.sleep(max(60, INTERVAL) * random.uniform(0.85, 1.15))


if __name__ == "__main__":
    main()
