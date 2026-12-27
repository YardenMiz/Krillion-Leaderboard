"""Add Krillion scores to scores.csv and rebuild index.html.

Paste results (the normal way):
    python3 add.py
  Paste a result as shared from Krillion, e.g.

      Krillion #155 🦐
      235

      🐟⬛🦑🐟⬛🐟🏮

  then say whose it is. Paste the next one, or press Enter to finish.
  The puzzle number comes from the paste and the date is worked out from it.
  The score is checked against the emojis.

Or type scores directly:
    python3 add.py Alice=380 Bob=300 "Carol Ann=250"
    python3 add.py --puzzle 160 Bob=410

Entering a score again for the same puzzle and player replaces the old one.
"""
import argparse
import csv
import datetime as dt
import os
import re
from pathlib import Path

import build

HERE = Path(__file__).parent
SCORES = HERE / "scores.csv"
FIELDS = ["puzzle", "date", "player", "score", "emojis"]

# What each catch is worth.
VALUES = {
    "⬛": 0,    # black square
    "🫧": 10,   # bubbles
    "🤡": 15,   # clown
    "🐟": 30,   # schooler
    "🦑": 60,   # octopus
    "🐙": 60,   # octopus, in case it's shared with this emoji
    "🏮": 85,   # orange light
    "🌟": 100,  # star
    "⭐": 100,
}
HEADER = re.compile(r"krillion\s*#\s*(\d+)", re.IGNORECASE)


# ---------- scores.csv ----------

def read_rows():
    with open(SCORES, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write_rows(rows):
    rows.sort(key=lambda r: (int(r["puzzle"]), r["player"]))
    tmp = SCORES.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, SCORES)  # all-or-nothing: never a half-written file


def players_in(rows):
    """Players, most active first."""
    counts = {}
    for r in rows:
        counts[r["player"]] = counts.get(r["player"], 0) + 1
    return sorted(counts, key=counts.get, reverse=True)


def anchor(rows):
    last = max(rows, key=lambda r: int(r["puzzle"]))
    return int(last["puzzle"]), dt.date.fromisoformat(last["date"])


def date_for(rows, puzzle):
    """Krillion is one puzzle a day, so count days from the last known puzzle."""
    p, d = anchor(rows)
    return d + dt.timedelta(days=puzzle - p)


def puzzle_for(rows, date):
    p, d = anchor(rows)
    return p + (date - d).days


def put(rows, known, puzzle, name, score, emojis=""):
    date = date_for(rows, puzzle)
    old = [r for r in rows if int(r["puzzle"]) == puzzle and r["player"] == name]
    for r in old:
        rows.remove(r)
    rows.append({"puzzle": puzzle, "date": date.isoformat(),
                 "player": name, "score": score, "emojis": emojis})
    note = " (replaced earlier score)" if old else (" (new player)" if name not in known else "")
    print(f"  ✓ #{puzzle} {name}: {score}{note}")


# ---------- reading a pasted result ----------

def clean(line):
    line = line.replace("\ufe0f", "").replace(" ", "")
    return line.replace("🐙", "🦑").replace("⭐", "🌟")  # one emoji per catch


def emoji_score(line):
    """Sum of the catch emojis in a line, or None if the line has none."""
    line = clean(line)
    if not line or not any(ch in VALUES for ch in line):
        return None
    unknown = [ch for ch in line if ch not in VALUES]
    if unknown:
        raise ValueError(f"don't know the value of {''.join(unknown)}")
    return sum(VALUES[ch] for ch in line)


def parse_result(lines):
    """(puzzle, stated score or None, emoji score) from a pasted result."""
    puzzle = stated = emojis = catches = None
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if m := HEADER.search(line):
            puzzle = int(m.group(1))
        elif line.isdigit() and stated is None:
            stated = int(line)
        elif (s := emoji_score(line)) is not None:
            emojis = s
            catches = clean(line)
    if puzzle is None or emojis is None:
        raise ValueError("couldn't find the 'Krillion #…' line and the emoji line")
    return puzzle, stated, emojis, catches


def read_paste():
    """Read one pasted result from the terminal. None when the user is done."""
    first = input("\nPaste a result (Enter to finish):\n").strip()
    if not first:
        return None
    lines = [first]
    # Keep reading until the emoji line arrives (the paste has a blank line inside it).
    while not any(emoji_score_safe(l) for l in lines):
        lines.append(input())
    return lines


def emoji_score_safe(line):
    try:
        return emoji_score(line) is not None
    except ValueError:
        return True  # an emoji line with an unknown emoji; parse_result reports it


def ask_player(players):
    menu = "  ".join(f"{i}) {p}" for i, p in enumerate(players, 1))
    while True:
        raw = input(f"Whose is it?  {menu}  (or type a new name): ").strip()
        if raw.isdigit() and 1 <= int(raw) <= len(players):
            return players[int(raw) - 1]
        if raw and not raw.isdigit():
            match = [p for p in players if p.lower() == raw.lower()]
            return match[0] if match else raw


def pick_score(stated, emojis):
    if stated is None or stated == emojis:
        return emojis
    print(f"  ⚠ The score says {stated} but the emojis add up to {emojis}.")
    while True:
        raw = input(f"  Which one? [{emojis}]: ").strip()
        if not raw:
            return emojis
        if raw.isdigit():
            return int(raw)


def paste_loop(rows, known):
    added = 0
    while (lines := read_paste()) is not None:
        try:
            puzzle, stated, emojis, catches = parse_result(lines)
        except ValueError as e:
            print(f"  ✗ {e}. Try pasting it again.")
            continue
        print(f"  Krillion #{puzzle} ({date_for(rows, puzzle)}): {emojis}")
        score = pick_score(stated, emojis)
        name = ask_player(players_in(rows) or sorted(known))
        put(rows, known, puzzle, name, score, catches)
        rows[-1]["_new"] = True
        added += 1
    return added


# ---------- main ----------

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scores", nargs="*", help="Name=score pairs, e.g. Bob=300 (leave out to paste results)")
    ap.add_argument("--date", type=dt.date.fromisoformat, help="YYYY-MM-DD for Name=score (default: today)")
    ap.add_argument("--puzzle", type=int, help="puzzle number for Name=score (default: from the date)")
    args = ap.parse_args()

    rows = read_rows()
    known = set(players_in(rows))
    added = 0

    if args.scores:
        puzzle = args.puzzle or puzzle_for(rows, args.date or dt.date.today())
        for pair in args.scores:
            name, sep, score = pair.rpartition("=")
            if not sep or not name.strip() or not score.strip().isdigit():
                ap.error(f"can't read {pair!r}: use Name=score")
            put(rows, known, puzzle, name.strip(), int(score))
            added += 1
    else:
        try:
            added += paste_loop(rows, known)
        except EOFError:
            print("\n  (input ended; saving what was entered)")
            added = sum(1 for r in rows if r.get("_new"))
        except KeyboardInterrupt:
            print("\n  Cancelled; nothing saved.")
            return

    if not added:
        print("No scores entered; nothing changed.")
        return
    write_rows(rows)
    print("\nLeaderboard now:")
    build.main(SCORES)


if __name__ == "__main__":
    main()
