#!/usr/bin/env python3
"""4000 Essential English Words (books 1-2) - daily spaced-repetition Telegram agent.

Stateless: everything is derived from START_DATE.
Day d: learn the new words of day d, then review the groups learned
1, 3, 7, 15 and 30 days ago (expanding-interval, Leitner-style schedule).
"""
import csv, html, json, math, os, random, sys, time
import arabic_reshaper
from bidi.algorithm import get_display
from PIL import Image, ImageDraw, ImageFont
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import requests

TOKEN = os.environ.get("BOT_TOKEN", "")
CHAT_ID = os.environ.get("CHAT_ID", "")
START_DATE = os.environ.get("START_DATE", "")
TOTAL_DAYS = int(os.environ.get("TOTAL_DAYS", "50"))
NEW_DAYS = int(os.environ.get("NEW_DAYS", "25"))      # days with new words; the rest = review only
MODE = os.environ.get("MODE", "morning")                  # morning = learn + review, evening = quiz
OFFSETS = [1, 3, 7, 15, 30, 45]
DRY = os.environ.get("DRY_RUN") == "1"
HERE = os.path.dirname(os.path.abspath(__file__))
DEJAVU = "/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf"
REG = os.path.join(HERE, "fonts", "Vazirmatn-Regular.ttf")
BOLD = os.path.join(HERE, "fonts", "Vazirmatn-Bold.ttf")
if not os.path.exists(REG):
    REG, BOLD = DEJAVU % "", DEJAVU % "-Bold"
LOGO = os.path.join(HERE, "logo.png")      # optional: put your logo here
JMONTHS = ["Farvardin", "Ordibehesht", "Khordad", "Tir", "Mordad", "Shahrivar",
           "Mehr", "Aban", "Azar", "Dey", "Bahman", "Esfand"]


def g2j(gy, gm, gd):
    g = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = 355666 + 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100 + (gy2 + 399) // 400 + gd + g[gm - 1]
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm, jd = 1 + days // 31, 1 + days % 31
    else:
        jm, jd = 7 + (days - 186) // 30, 1 + (days - 186) % 30
    return jy, jm, jd


def date_label(d):
    jy, jm, jd = g2j(d.year, d.month, d.day)
    return f"{jd} {JMONTHS[jm - 1]} {jy}  ·  {d.strftime('%d %b %Y')}"



def load_words():
    """Words in a fixed, mixed order: every day gets an equal share of each book
    (easy and hard together), shuffled inside the day. Same order on every run."""
    with open("words.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    books = {}
    for r in rows:
        books.setdefault(int(r["book"]), []).append((r["word"], r["fa"]))
    for b, lst in books.items():
        random.Random(2026 + b).shuffle(lst)
    n_books = len(books)
    per_book = math.ceil(max(len(v) for v in books.values()) / NEW_DAYS)
    order = []
    for d in range(NEW_DAYS):
        day_chunk = []
        for b in sorted(books):
            day_chunk += books[b][d * per_book:(d + 1) * per_book]
        random.Random(d + 1).shuffle(day_chunk)
        order += day_chunk
    seen = {w for w, _ in order}
    for b in sorted(books):                       # safety: anything left over goes at the end
        order += [x for x in books[b] if x[0] not in seen]
    return order


def load_pairs(name):
    d = {}
    try:
        for ln in open(os.path.join(HERE, name), encoding="utf-8"):
            if "|" in ln:
                w, s = ln.rstrip("\n").split("|", 1)
                d[w.strip().lower()] = s.strip()
    except OSError:
        pass
    return d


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


def send_photo(path, caption):
    if DRY:
        print("[PHOTO]", path, "|", caption.replace("\n", " / "), "\n" + "-" * 60)
        return
    for _ in range(4):
        with open(path, "rb") as f:
            r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendPhoto",
                              data={"chat_id": CHAT_ID, "caption": caption, "parse_mode": "HTML"},
                              files={"photo": f}, timeout=60)
        if r.status_code == 200:
            break
        print("Telegram error", r.status_code, r.text)
        time.sleep(5)
    time.sleep(1.1)


def send_album(paths, caption):
    """Send several images as one Telegram album (max 10)."""
    if DRY:
        print("[ALBUM]", len(paths), "images |", caption.replace("\n", " / "), "\n" + "-" * 60)
        return
    media, files = [], {}
    for i, p in enumerate(paths):
        item = {"type": "photo", "media": f"attach://p{i}"}
        if i == 0:
            item.update(caption=caption, parse_mode="HTML")
        media.append(item)
        files[f"p{i}"] = open(p, "rb")
    for _ in range(4):
        for f in files.values():
            f.seek(0)
        r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMediaGroup",
                          data={"chat_id": CHAT_ID, "media": json.dumps(media)},
                          files=files, timeout=120)
        if r.status_code == 200:
            break
        print("Telegram error", r.status_code, r.text)
        time.sleep(6)
    time.sleep(1.5)


def send_quiz(question, options, correct, explanation):
    if DRY:
        print("[QUIZ]", question, options, "->", options[correct])
        return
    for _ in range(3):
        r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendPoll", json={
            "chat_id": CHAT_ID, "question": question, "options": options, "type": "quiz",
            "correct_option_id": correct, "explanation": explanation[:200], "is_anonymous": True},
            timeout=30)
        if r.status_code == 200:
            break
        print("Telegram error", r.status_code, r.text)
        time.sleep(4)
    time.sleep(1.2)


def short(fa, n=55):
    return fa if len(fa) <= n else fa[:n - 1] + "…"


def run_quiz(day, words, today_new, reviews, learned, weekly=False, n_q=10):
    """Evening quiz (testing effect). Half the questions go Persian -> English.
    On Fridays: cumulative quiz over everything learned so far."""
    rng = random.Random(day)
    pool_new, pool_rev = list(today_new), [x for _, g in reviews for x in g]
    rng.shuffle(pool_new)
    rng.shuffle(pool_rev)
    if weekly and learned:
        n_q = min(20, len(learned))
        picks = rng.sample(learned, n_q)
        title = f"<b>🏁 Weekly cumulative quiz — Day {day}</b>\n{n_q} questions from everything learned so far"
    else:
        n_new = min(len(pool_new), 6 if pool_rev else n_q)
        picks = pool_new[:n_new] + pool_rev[:n_q - n_new]
        if len(picks) < n_q:
            picks += pool_new[n_new:n_new + n_q - len(picks)]
        title = f"<b>🧠 Evening quiz — Day {day}</b>\n{len(picks)} questions · answer from memory"
    if not picks:
        return print("Nothing to quiz")
    send(title)
    all_fa = [short(fa) for _, fa in words]
    for k, (w, fa) in enumerate(picks):
        expl = f"{w} = {fa}"
        if k % 2 == 0:                                  # English -> Persian
            correct_txt = short(fa)
            wrong = set()
            while len(wrong) < 3:
                c = rng.choice(all_fa)
                if c != correct_txt:
                    wrong.add(c)
            opts = list(wrong) + [correct_txt]
            rng.shuffle(opts)
            send_quiz(w, opts, opts.index(correct_txt), expl)
        else:                                           # Persian -> English
            wrong = set()
            while len(wrong) < 3:
                c, c_fa = rng.choice(words)
                if c != w and c_fa != fa:               # avoid synonyms with the same meaning
                    wrong.add(c)
            opts = list(wrong) + [w]
            rng.shuffle(opts)
            send_quiz(f"معنی «{short(fa, 60)}» کدام واژه است؟", opts, opts.index(w), expl)
    chosen = [w for w, _ in (pool_new + pool_rev)[:3]] or [w for w, _ in picks[:3]]
    send("<b>✍️ Writing task</b>\nWrite one sentence with each word:\n"
         + "\n".join(f"• <b>{html.escape(w)}</b>" for w in chosen)
         + "\n<i>برای هر واژه یک جمله بنویس.</i>")


def send_lines(header, lines, limit=3500):
    buf = header
    for ln in lines:
        if len(buf) + len(ln) + 1 > limit:
            send(buf)
            buf = ""
        buf += ("\n" if buf else "") + ln
    if buf.strip():
        send(buf)



NAVY, NAVY2 = (11, 27, 52), (22, 52, 96)
GOLD = (212, 175, 90)
INK, MUTED = (24, 34, 54), (110, 122, 146)
BG, ROW_A, ROW_B = (246, 247, 250), (255, 255, 255), (238, 241, 247)
W = 1080


def font(path, size):
    return ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.BASIC)


def fa(text):
    return get_display(arabic_reshaper.reshape(text))


def fit(draw, text, path, size, max_w, min_size=18):
    while size > min_size and draw.textlength(text, font=font(path, size)) > max_w:
        size -= 1
    f = font(path, size)
    if draw.textlength(text, font=f) > max_w:
        while text and draw.textlength(text + "…", font=f) > max_w:
            text = text[:-1]
        text += "…"
    return text, f


def brand(draw, img, x, y, light=True):
    """Logo (logo.png if present) + 'SA Invest' wordmark."""
    col = (255, 255, 255) if light else NAVY
    if os.path.exists(LOGO):
        lg = Image.open(LOGO).convert("RGBA")
        lg.thumbnail((56, 56))
        img.paste(lg, (x, y), lg)
        x += lg.width + 14
    else:
        draw.rounded_rectangle((x, y, x + 52, y + 52), 12, fill=GOLD)
        f = font(BOLD, 26)
        t = "SA"
        draw.text((x + 26 - draw.textlength(t, font=f) / 2, y + 8), t, font=f, fill=NAVY)
        x += 66
    draw.text((x, y + 2), "SA Invest", font=font(BOLD, 30), fill=col)
    draw.text((x, y + 34), "Vocabulary Program", font=font(REG, 17), fill=(170, 184, 210) if light else MUTED)


def wrap(draw, text, fnt, max_w):
    lines, cur = [], ""
    for word in text.split():
        t = (cur + " " + word).strip()
        if draw.textlength(t, font=fnt) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def new_words_card(day, total, items, date_str, path, label=None):
    """items: list of (english, persian, collocation|None, example|None)."""
    pad, gap = 40, 20
    cw = (W - 2 * pad - gap) // 2
    head_h, foot_h, base_h = 290, 120, 66
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    f_col, f_ex = font(BOLD, 20), font(REG, 19)

    heights, ex_lines = [], []
    for en, pe, coll, ex in items:
        lines = wrap(probe, ex, f_ex, cw - 44) if ex else []
        ex_lines.append(lines)
        heights.append(base_h + (6 + 26 + 25 * len(lines) + 4 if (coll or ex) else 0))
    half, acc, split = sum(heights) / 2, 0, len(items)
    for k, h in enumerate(heights):
        if acc + h / 2 >= half:
            split = k
            break
        acc += h
    split = max(1, min(split, len(items) - 1)) if len(items) > 1 else len(items)
    cols = [list(range(0, split)), list(range(split, len(items)))]
    col_h = [sum(heights[k] for k in c) for c in cols]
    H = head_h + 30 + max(col_h) + 30 + foot_h

    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for yy in range(head_h):
        t = yy / head_h
        c = tuple(int(NAVY[n] + (NAVY2[n] - NAVY[n]) * t) for n in range(3))
        d.line((0, yy, W, yy), fill=c)
    d.rectangle((0, head_h - 5, W, head_h), fill=GOLD)
    brand(d, img, pad, 34)
    d.text((W - pad - d.textlength(date_str, font=font(REG, 22)), 44), date_str, font=font(REG, 22), fill=(170, 184, 210))
    d.text((pad, 128), f"Day {day}", font=font(BOLD, 72), fill=(255, 255, 255))
    dw = d.textlength(f"Day {day}", font=font(BOLD, 72))
    d.text((pad + dw + 14, 160), f"/ {total}", font=font(REG, 36), fill=GOLD)
    sub = label or f"New words  \u00b7  {len(items)}"
    d.text((W - pad - d.textlength(sub, font=font(BOLD, 30)), 150), sub, font=font(BOLD, 30), fill=(255, 255, 255))
    bx0, bx1, by = pad, W - pad, 242
    d.rounded_rectangle((bx0, by, bx1, by + 14), 7, fill=(52, 78, 124))
    d.rounded_rectangle((bx0, by, bx0 + max(14, int((bx1 - bx0) * day / total)), by + 14), 7, fill=GOLD)

    for c, idxs in enumerate(cols):
        x0 = pad + c * (cw + gap)
        y0 = head_h + 30
        for n, k in enumerate(idxs):
            en, pe, coll, ex = items[k]
            h = heights[k]
            d.rounded_rectangle((x0, y0, x0 + cw, y0 + h - 8), 14, fill=ROW_A if n % 2 == 0 else ROW_B)
            d.rounded_rectangle((x0, y0 + 10, x0 + 5, y0 + h - 18), 3, fill=GOLD)
            en_t, f_en = fit(d, en, BOLD, 31, 205)
            d.text((x0 + 22, y0 + 8 + (31 - f_en.size) // 2), en_t, font=f_en, fill=NAVY)
            pe_t, f_pe = fit(d, fa(pe), REG, 27, cw - 22 - 215 - 14)
            d.text((x0 + cw - 16 - d.textlength(pe_t, font=f_pe), y0 + 9 + (27 - f_pe.size) // 2), pe_t, font=f_pe, fill=INK)
            if coll or ex:
                yy = y0 + base_h - 6
                d.line((x0 + 22, yy - 2, x0 + cw - 16, yy - 2), fill=(222, 227, 238), width=1)
                yy += 4
                if coll:
                    d.text((x0 + 22, yy), "\u25b8 " + coll, font=f_col, fill=(150, 108, 22))
                yy += 26
                for ln in ex_lines[k]:
                    d.text((x0 + 22, yy), ln, font=f_ex, fill=MUTED)
                    yy += 25
            y0 += h

    fy = H - foot_h + 10
    d.line((pad, fy, W - pad, fy), fill=(214, 220, 232), width=2)
    brand(d, img, pad, fy + 24, light=False)
    msg = "Review the previous days before moving on"
    d.text((W - pad - d.textlength(msg, font=font(REG, 20)), fy + 42), msg, font=font(REG, 20), fill=MUTED)
    img.save(path, "PNG", optimize=True)
    return path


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

    if MODE == "evening":
        learned = words[: min(day, NEW_DAYS) * per_day]
        is_friday = (date.fromisoformat(START_DATE) + timedelta(days=day - 1)).weekday() == 4
        return run_quiz(day, words, new, reviews, learned, weekly=is_friday)

    header = (f"<b>📘 Day {day} / {TOTAL_DAYS}</b>\nNew: {len(new)}   |   Review: {n_rev}"
              f"\n≈ {round((len(new) * 8 + n_rev * 3) / 60)} min")
    if new:
        dlabel = date_label(date.fromisoformat(START_DATE) + timedelta(days=day - 1))
        size = math.ceil(len(new) / math.ceil(len(new) / 30))   # equal-sized cards (<= 30 words)
        parts = [new[k:k + size] for k in range(0, len(new), size)]
        paths = []
        ex, co = load_pairs("examples.txt"), load_pairs("collocations.txt")
        for n, chunk in enumerate(parts, 1):
            chunk = [(w, fa_, co.get(w.lower()), ex.get(w.lower())) for w, fa_ in chunk]
            out = f"/tmp/card_day{day}_{n}.png"
            lab = f"New words  ·  part {n}/{len(parts)}" if len(parts) > 1 else None
            new_words_card(day, TOTAL_DAYS, chunk, dlabel, out, lab)
            paths.append(out)
        for k in range(0, len(paths), 10):
            send_album(paths[k:k + 10], header if k == 0 else "")
    else:
        send(header)

    for o, g in reviews:
        send_lines(f"<b>🔁 Review — learned {o} day{'s' if o > 1 else ''} ago</b>\n"
                   "Recall first, then tap the hidden meaning.\n",
                   [f"<b>{html.escape(w)}</b> — <tg-spoiler>{html.escape(fa)}</tg-spoiler>" for w, fa in g])


if __name__ == "__main__":
    main()
