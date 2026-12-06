#!/usr/bin/env python3
"""4000 Essential English Words - daily spaced-repetition Telegram agent.

Stateless: everything is derived from START_DATE. No database, no callbacks.
Day d: learn new words of day d, then review the groups learned
1, 3, 7, 15 and 30 days ago (expanding-interval / Leitner-style schedule).
"""
import csv, html, json, math, os, sys, time
from datetime import date, datetime
from zoneinfo import ZoneInfo

import requests

TOKEN = os.environ.get("BOT_TOKEN", "")
CHAT_ID = os.environ.get("CHAT_ID", "")
START_DATE = os.environ.get("START_DATE", "")          # YYYY-MM-DD (day 1)
TOTAL_DAYS = int(os.environ.get("TOTAL_DAYS", "50"))
NEW_DAYS = int(os.environ.get("NEW_DAYS", "40"))        # days with new words; rest = pure review
OFFSETS = [1, 3, 7, 15, 30]                             # review intervals (days)
DRY = os.environ.get("DRY_RUN") == "1"
CACHE_FILE = "cache.json"


def load_words():
    with open("words.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    rows.sort(key=lambda r: (int(r["book"]), int(r["unit"])))   # keeps book order
    return [r["word"] for r in rows]


def load_cache():
    try:
        return json.load(open(CACHE_FILE, encoding="utf-8"))
    except Exception:
        return {}


def lookup(word, cache):
    if word in cache:
        return cache[word]
    info = {"ph": "", "pos": "", "def": "", "ex": ""}
    try:
        r = requests.get(
            "https://api.dictionaryapi.dev/api/v2/entries/en/" + requests.utils.quote(word),
            timeout=15)
        if r.status_code == 200:
            e = r.json()[0]
            info["ph"] = e.get("phonetic") or next(
                (p["text"] for p in e.get("phonetics", []) if p.get("text")), "")
            m = e["meanings"][0]
            info["pos"] = m.get("partOfSpeech", "")
            d0 = m["definitions"][0]
            info["def"] = d0.get("definition", "")
            info["ex"] = d0.get("example") or next(
                (d["example"] for d in m["definitions"] if d.get("example")), "")
            cache[word] = info
        time.sleep(0.2)
    except Exception:
        pass
    return info


def send(text):
    if DRY:
        print(text, "\n" + "-" * 60)
        return
    for _ in range(3):
        r = requests.post(
            f"https://api.telegram.org/bot{TOKEN}/sendMessage",
            json={"chat_id": CHAT_ID, "text": text, "parse_mode": "HTML",
                  "disable_web_page_preview": True},
            timeout=30)
        if r.status_code == 200:
            break
        time.sleep(3 if r.status_code != 429 else r.json().get("parameters", {}).get("retry_after", 5))
    time.sleep(1.1)


def send_chunks(header, lines, limit=3500):
    buf = header
    for ln in lines:
        if len(buf) + len(ln) + 2 > limit:
            send(buf)
            buf = ""
        buf += ("\n\n" if buf else "") + ln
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
        return print("Not started yet")
    if day > TOTAL_DAYS:
        return print("Finished")

    def group(d):
        if 1 <= d <= NEW_DAYS:
            return words[(d - 1) * per_day: d * per_day]
        return []

    new = group(day)
    reviews = [(o, group(day - o)) for o in OFFSETS]
    reviews = [(o, g) for o, g in reviews if g]
    n_rev = sum(len(g) for _, g in reviews)
    cache = load_cache()

    send(f"<b>📘 Day {day}/{TOTAL_DAYS}</b>\nNew: {len(new)}  |  Review: {n_rev}"
         f"\nEstimated time: {round((len(new) * 10 + n_rev * 4) / 60)} min")

    if new:
        lines = []
        for w in new:
            i = lookup(w, cache)
            ph = f" {html.escape(i['ph'])}" if i["ph"] else ""
            pos = f" <i>({html.escape(i['pos'])})</i>" if i["pos"] else ""
            ln = f"<b>{html.escape(w)}</b>{ph}{pos}"
            if i["def"]:
                ln += f"\n{html.escape(i['def'])}"
            if i["ex"]:
                ln += f"\n▫️ <i>{html.escape(i['ex'])}</i>"
            lines.append(ln)
        send_chunks("<b>🆕 New words</b>", lines)

    for o, g in reviews:
        lines = []
        for w in g:
            i = lookup(w, cache)
            hint = (i["def"][:110] + ("…" if len(i["def"]) > 110 else "")) if i["def"] else "—"
            lines.append(f"<b>{html.escape(w)}</b> — <tg-spoiler>{html.escape(hint)}</tg-spoiler>")
        send_chunks(f"<b>🔁 Review (learned {o} day{'s' if o > 1 else ''} ago)</b>\nRecall first, then tap the spoiler.",
                    ["\n".join(lines[k:k + 20]) for k in range(0, len(lines), 20)])

    json.dump(cache, open(CACHE_FILE, "w", encoding="utf-8"), ensure_ascii=False)


if __name__ == "__main__":
    main()
