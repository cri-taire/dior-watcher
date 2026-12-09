"""Surveille les créneaux de la Galerie Dior (20, 21, 23 et 30 décembre 2026)
et notifie sur téléphone (ntfy) et/ou Discord dès qu'un jour n'est plus complet."""
import os
import sys
import requests
from playwright.sync_api import sync_playwright

URL = "https://billetterie.galeriedior.com/selection/timeslotpass?productId=10228405282935&lang=fr"
YEAR, MONTH = 2026, 12          # décembre 2026
DAYS = [20, 21, 23, 30]         # le 22 est fermé au public
MOIS = "décembre"

_raw_topic = os.environ.get("NTFY_TOPIC", "").strip()
for _prefix in ("https://ntfy.sh/", "http://ntfy.sh/", "ntfy.sh/"):
    if _raw_topic.startswith(_prefix):
        _raw_topic = _raw_topic[len(_prefix):]
NTFY_TOPIC = _raw_topic.strip("/ ")
DISCORD_WEBHOOK = os.environ.get("DISCORD_WEBHOOK", "")
DEBUG = os.environ.get("DEBUG") == "1"


def notify(title: str, message: str):
    print(f"[NOTIF] {title}\n{message}")
    if not NTFY_TOPIC and not DISCORD_WEBHOOK:
        print("ATTENTION : le secret NTFY_TOPIC est vide ou absent, rien n'est envoyé !")
    if NTFY_TOPIC:
        print(f"Longueur du nom de sujet utilisé : {len(NTFY_TOPIC)} caractères")
        r = requests.post(
            "https://ntfy.sh/",
            json={"topic": NTFY_TOPIC, "title": title, "message": message,
                  "priority": 4, "click": URL, "tags": ["tickets"]},
            timeout=15,
        )
        print(f"ntfy -> HTTP {r.status_code} : {r.text[:200]}")
        r.raise_for_status()
    if DISCORD_WEBHOOK:
        r = requests.post(DISCORD_WEBHOOK,
                          json={"content": f"**{title}**\n{message}\n{URL}"},
                          timeout=15)
        print(f"discord -> HTTP {r.status_code}")


def cell_for(page, day: int):
    return page.locator(
        f'td[data-month="{MONTH - 1}"][data-year="{YEAR}"]:has(a[data-date="{day}"])'
    )


def day_state(page, day: int) -> str:
    """'free' / 'full' / 'closed' / 'other' (ex: derniers billets) / 'missing'."""
    cell = cell_for(page, day)
    if cell.count() == 0:
        return "missing"
    cls = cell.first.get_attribute("class") or ""
    if "ui-state-disabled" in cls or "ui-datepicker-unselectable" in cls:
        return "closed"
    if "datepicker_full" in cls:
        return "full"
    if "datepicker_free" in cls:
        return "free"
    return "other"  # classe inconnue (ex. "derniers billets") -> on vérifie quand même


def free_hours(page, day: int):
    cell_for(page, day).locator("a").first.click(timeout=10000)
    page.wait_for_function(
        f"document.body.innerText.includes('{day} {MOIS} {YEAR}')", timeout=15000
    )
    page.wait_for_timeout(800)
    hours = []
    for li in page.locator("li.timeslot_pass:not(.sold_out)").all():
        t = li.locator(".timeslot_time").inner_text().strip()
        if t:
            hours.append(t)
    return hours


def save_debug(page, name="debug"):
    if DEBUG:
        page.screenshot(path=f"{name}.png", full_page=True)
        open(f"{name}.html", "w", encoding="utf-8").write(page.content())


def main():
    if os.environ.get("TEST_NOTIF") == "1":
        notify("✅ Test Galerie Dior", "Si tu lis ça, les notifications fonctionnent.")
        return
    found = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_context(locale="fr-FR", timezone_id="Europe/Paris").new_page()
        try:
            page.goto(URL, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_selector(".ui-datepicker-calendar", timeout=45000)

            # S'assure que décembre est bien affiché
            for _ in range(3):
                if cell_for(page, DAYS[0]).count() > 0:
                    break
                page.locator(".ui-datepicker-next").first.click()
                page.wait_for_timeout(500)

            for day in DAYS:
                state = day_state(page, day)
                print(f"{day} {MOIS}: état = {state}")
                if state in ("free", "other"):
                    hours = free_hours(page, day)
                    print(f"   créneaux libres: {hours}")
                    if hours:
                        found[day] = hours
        except Exception:
            save_debug(page)
            raise
        finally:
            browser.close()

    if found:
        lines = [f"{d} {MOIS} : {', '.join(h)}" for d, h in found.items()]
        notify("🎟️ Galerie Dior : places disponibles !", "\n".join(lines))
    else:
        print("Rien de disponible pour le moment.")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("Erreur:", e, file=sys.stderr)
        sys.exit(1)
