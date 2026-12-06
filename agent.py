#!/usr/bin/env python3
"""4000 Essential English Words (books 1-2) - daily spaced-repetition Telegram agent.

Stateless: everything is derived from START_DATE.
Day d: learn the new words of day d, then review the groups learned
1, 3, 7, 15 and 30 days ago (expanding-interval, Leitner-style schedule).
"""
import csv, html, math, os, sys, time
from datetime import date, datetime
from zoneinfo import ZoneInfo

import requests

TOKEN = os.environ.get("BOT_TOKEN", "")
CHAT_ID = os.environ.get("CHAT_ID", "")
START_DATE = os.environ.get("START_DATE", "")
TOTAL_DAYS = int(os.environ.get("TOTAL_DAYS", "50"))
NEW_DAYS = int(os.environ.get("NEW_DAYS", "40"))
OFFSETS = [1, 3, 7, 15, 30]
DRY = os.environ.get("DRY_RUN") == "1"


def load_words():
    with open("words.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    rows.sort(key=lambda r: (int(r["book"]), int(r["unit"])))
    return [(r["word"], r["fa"]) for r in rows]


def send(text):
    if DRY:
        print(text, "\n" + "-" * 60)
        return
    for _ in range(4):
        r = requests.post(
            f"https://api.telegram.org/bot{TOKEN}/sendMessage",
            json={"chat_id": CHAT_ID, "text": text, "parse_mode": "HTML"},
            timeout=30)
        if r.status_code == 200:
            break
        print("Telegram error", r.status_code, r.text)
        wait = r.json().get("parameters", {}).get("retry_after", 4) if r.status_code == 429 else 4
        time.sleep(wait)
    time.sleep(1.1)


def send_lines(header, lines, limit=3500):
    buf = header
    for ln in lines:
        if len(buf) + len(ln) + 1 > limit:
            send(buf)
            buf = ""
        buf += ("\n" if buf else "") + ln
    if buf.strip():
        send(buf)


def main():
    if not START_DATE:
        sys.exit("START_DATE is not set")
    words = load_words()
    per_day = math.ceil(len(words) / NEW_DAYS)
    today = datetime.now(ZoneInfo("Asia/Tehran")).date()
    day = int(os.environ.get("DAY_OVERRIDE") or (today - date.fromisoformat(START_DATE)).days + 1)
    if day < 1:
        return print(f"Not started yet (day {day}); START_DATE={START_DATE}, today={today}")
    if day > TOTAL_DAYS:
        return print("Finished")

    def group(d):
        return words[(d - 1) * per_day: d * per_day] if 1 <= d <= NEW_DAYS else []

    new = group(day)
    reviews = [(o, group(day - o)) for o in OFFSETS]
    reviews = [(o, g) for o, g in reviews if g]
    n_rev = sum(len(g) for _, g in reviews)

    send(f"<b>📘 Day {day} / {TOTAL_DAYS}</b>\nNew: {len(new)}   |   Review: {n_rev}"
         f"\n≈ {round((len(new) * 10 + n_rev * 4) / 60)} min")

    if new:
        send_lines("<b>🆕 New words</b>\n",
                   [f"<b>{html.escape(w)}</b> — {html.escape(fa)}" for w, fa in new])

    for o, g in reviews:
        send_lines(f"<b>🔁 Review — learned {o} day{'s' if o > 1 else ''} ago</b>\n"
                   "Recall first, then tap the hidden meaning.\n",
                   [f"<b>{html.escape(w)}</b> — <tg-spoiler>{html.escape(fa)}</tg-spoiler>" for w, fa in g])


if __name__ == "__main__":
    main()
