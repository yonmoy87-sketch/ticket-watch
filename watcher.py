#!/usr/bin/env python3
"""One-shot check, designed to be run every ~5 min by GitHub Actions."""
import json
import os
import pathlib
import re
import sys

import requests

URL = os.getenv("WATCH_URL", "https://starcineplex.com/movies?status=now-showing")
KEYWORDS = ["doomsday"]
NTFY_TOPIC = os.getenv("NTFY_TOPIC", "")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
STATE = pathlib.Path("state.json")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
BLOCK_HINTS = ["access denied", "captcha", "verify you are human", "attention required",
               "just a moment", "unusual traffic", "forbidden", "blocked"]


def notify(title, msg):
    print(f"ALERT: {title} - {msg}")
    if NTFY_TOPIC:
        try:
            requests.post(f"https://ntfy.sh/{NTFY_TOPIC}", data=msg.encode(),
                          headers={"Title": title, "Priority": "5",
                                   "Tags": "rotating_light,tickets"}, timeout=15)
        except Exception as e:
            print("ntfy failed:", e)
    if TELEGRAM_TOKEN and TELEGRAM_CHAT_ID:
        try:
            requests.post(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
                          data={"chat_id": TELEGRAM_CHAT_ID, "text": f"{title}\n{msg}"},
                          timeout=15)
        except Exception as e:
            print("telegram failed:", e)


def fetch_plain():
    try:
        r = requests.get(URL, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"},
                         timeout=20)
    except Exception as e:
        print("plain request error:", e)
        return None
    print("plain request status:", r.status_code)
    return r.text if r.status_code < 400 else None


def fetch_browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True,
                              args=["--disable-blink-features=AutomationControlled"])
        ctx = b.new_context(user_agent=UA, locale="en-US", timezone_id="Asia/Dhaka",
                            viewport={"width": 1366, "height": 768})
        page = ctx.new_page()
        html = None
        try:
            resp = page.goto(URL, wait_until="domcontentloaded", timeout=60000)
            print("browser status:", resp.status if resp else "none")
            page.wait_for_timeout(8000)          # let the movie list load
            html = page.content()
            print("page title:", page.title())
            if resp and resp.status >= 400:
                html = None
        except Exception as e:
            print("browser error:", str(e).splitlines()[0])
            try:                                   # use whatever did load
                html = page.content()
                print("partial page title:", page.title())
            except Exception:
                html = None
        b.close()
        return html


def main():
    if os.getenv("TEST_ALERT") == "1":
        notify("Test alert", "GitHub watcher is set up and can reach you.")
        return 0

    html = fetch_plain()
    if html is None:
        html = fetch_browser()
    if html is None:
        print("BLOCKED: could not load the page from GitHub's servers.")
        return 1

    text = re.sub(r"<[^>]+>", " ", html).lower()
    print("page loaded, characters:", len(text))
    if len(text) < 500 or any(h in text[:3000] for h in BLOCK_HINTS):
        print("WARNING: page looks like a block/error page, not the movie list.")
        print("first 300 chars:", text[:300].strip())
        return 1

    hit = next((k for k in KEYWORDS if k in text), None)
    state = json.loads(STATE.read_text()) if STATE.exists() else {"alerted": False}
    if hit and not state["alerted"]:
        notify("DOOMSDAY TICKETS MAYBE LIVE!", f"'{hit}' appeared on {URL}")
        state["alerted"] = True
        STATE.write_text(json.dumps(state))
    elif not hit and state["alerted"]:
        state["alerted"] = False
        STATE.write_text(json.dumps(state))
    print("keyword found:", bool(hit))
    return 0


if __name__ == "__main__":
    sys.exit(main())
