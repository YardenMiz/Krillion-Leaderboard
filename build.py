"""Build index.html (the Krillion podium) from scores.csv.

Usage: python3 build.py            (reads scores.csv next to this file)
       python3 build.py other.csv
"""
import csv
import datetime as dt
import html
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).parent

# Catches, best first: (emoji, name, points)
CATCHES = [
    ("🌟", "Star", 100),
    ("🏮", "Orange light", 85),
    ("🦑", "Octopus", 60),
    ("🐟", "Schooler", 30),
    ("🤡", "Clown", 15),
    ("🫧", "Bubbles", 10),
    ("⬛", "Black square", 0),
]


def load(path):
    players = defaultdict(lambda: {"total": 0, "games": 0, "best": 0, "catch": Counter(), "untracked": 0})
    puzzles, dates = set(), set()
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            score = int(row["score"])
            p = players[row["player"].strip()]
            p["total"] += score
            p["games"] += 1
            p["best"] = max(p["best"], score)
            emojis = (row.get("emojis") or "").replace("\ufe0f", "")
            if emojis:
                p["catch"].update(emojis)
            else:
                p["untracked"] += 1
            puzzles.add(int(row["puzzle"]))
            dates.add(row["date"])
    ranked = sorted(players.items(), key=lambda kv: kv[1]["total"], reverse=True)
    return ranked, puzzles, dates


# ---------- daily games and wins ----------

RECENT = 14  # someone who played in the last 14 puzzles is expected to play today


def load_games(path):
    """{puzzle: {"date": date, "scores": {player: score}}}, oldest first."""
    games = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            g = games.setdefault(int(row["puzzle"]), {"date": dt.date.fromisoformat(row["date"]), "scores": {}})
            g["scores"][row["player"].strip()] = int(row["score"])
    return dict(sorted(games.items()))


def winners(scores):
    """Everyone with the day's highest score (more than one on a tie)."""
    top = max(scores.values())
    return [n for n, s in scores.items() if s == top]


def waiting_for(games, puzzle):
    """Regular players who have no score for this puzzle yet."""
    regulars = {n for q, g in games.items() if puzzle - RECENT <= q < puzzle for n in g["scores"]}
    return sorted(regulars - set(games[puzzle]["scores"]))


def win_stats(games, today):
    """(finished games, {player: wins, best win}). A game counts once its day is over or everyone
    has played, and only if at least two people played. On a tie each winner gets the win."""
    stats = {n: {"wins": 0, "played": 0, "best": None} for g in games.values() for n in g["scores"]}
    counted = 0
    for puzzle, g in games.items():
        scores = g["scores"]
        if len(scores) < 2 or (g["date"] >= today and waiting_for(games, puzzle)):
            continue
        counted += 1
        for n in scores:
            stats[n]["played"] += 1
        for n in winners(scores):
            st = stats[n]
            st["wins"] += 1
            if st["best"] is None or scores[n] >= st["best"][0]:  # same score: keep the latest
                st["best"] = (scores[n], puzzle, g["date"])
    return counted, stats


def names(ns):
    return " &amp; ".join(f'<span dir="auto">{html.escape(n)}</span>' for n in ns)


def day(d):
    return f"{d.day} {d:%b %Y}"


def today_section(games, today):
    puzzle = next((q for q, g in games.items() if g["date"] == today), None)
    if puzzle is None:
        past = [q for q, g in games.items() if g["date"] < today]
        last = ""
        if past:
            g = games[past[-1]]
            last = (f'<p class="note">Last winner: {names(winners(g["scores"]))} with '
                    f'{max(g["scores"].values())} (#{past[-1]}, {day(g["date"])})</p>')
        return f"""
  <section class="today">
    <h2>Today's winner</h2>
    <p class="champ">No results yet today</p>{last}
  </section>"""
    scores = games[puzzle]["scores"]
    waiting = waiting_for(games, puzzle)
    won = winners(scores)
    title = "Leading today" if waiting else "Today's winner" + ("s" if len(won) > 1 else "")
    rows = ""
    for n, s in sorted(scores.items(), key=lambda kv: -kv[1]):
        place = 1 + sum(o > s for o in scores.values())
        medal = "🥇🥈🥉"[place - 1] if place <= 3 else place
        rows += (f'<li{" class=\"first\"" if place == 1 else ""}><span>{medal} '
                 f'<span dir="auto">{html.escape(n)}</span></span><b>{s}</b></li>')
    rows += "".join(f'<li class="wait"><span dir="auto">{html.escape(n)}</span><span>not played yet</span></li>'
                    for n in waiting)
    return f"""
  <section class="today">
    <h2>{title}</h2>
    <p class="champ">{"" if waiting else "👑 "}{names(won)}</p>
    <ol>{rows}</ol>
    <p class="note">Krillion #{puzzle} · {day(today)}</p>
  </section>"""


def wins_section(games, today):
    counted, stats = win_stats(games, today)
    if not counted:
        return ""
    most = max(st["wins"] for st in stats.values())
    # Best score, win or lose: every game counts, including today's. Same score: the latest.
    high = {n: max((g["scores"][n], q, g["date"]) for q, g in games.items() if n in g["scores"]) for n in stats}

    def best_cell(best, column):
        if not best:
            return "<td>–</td>"
        score, puzzle, date = best
        cls = ' class="top"' if score == max(b[0] for b in column if b) else ""
        return f"<td{cls}>{score}<small>#{puzzle} · {day(date)}</small></td>"

    body = ""
    for n, st in sorted(stats.items(), key=lambda kv: -kv[1]["wins"]):
        rate = f'{100 * st["wins"] / st["played"]:.0f}%' if st["played"] else "–"
        best = best_cell(st["best"], [x["best"] for x in stats.values()]) + best_cell(high[n], high.values())
        body += (f'<tr><th scope="row" dir="auto">{html.escape(n)}</th>'
                 f'<td{" class=\"top\"" if st["wins"] == most else ""}>{st["wins"]}</td>'
                 f'<td>{st["played"]}</td><td>{rate}</td>{best}</tr>')
    return f"""
  <section class="catches wins">
    <h2>Games won</h2>
    <div class="scroll"><table>
      <thead><tr><th></th><th>Won</th><th>Played</th><th>Win rate</th><th>Best win</th><th>Best score<small>win or lose</small></th></tr></thead>
      <tbody>{body}</tbody>
    </table></div>
    <p class="note">Highest score of the day wins; on a tie, everyone tied gets the win.
      Best win: the highest score that won a day.</p>
  </section>"""


def step(place, name, p):
    avg = p["total"] / p["games"]
    return f"""
      <div class="spot place-{place}">
        <div class="who">
          <span class="medal">{"🥇🥈🥉"[place - 1]}</span>
          <span class="name" dir="auto">{html.escape(name)}</span>
          <span class="total">{p["total"]:,}</span>
          <span class="meta">{p["games"]} games · avg {avg:.0f} · best {p["best"]}</span>
        </div>
        <div class="block"><span>{place}</span></div>
      </div>"""


def breakdown(ranked):
    head = "".join(
        f'<th title="{name} · {pts} pts"><span class="e">{e}</span>{name}<small>{pts}</small></th>'
        for e, name, pts in CATCHES
    )
    body = ""
    for n, p in ranked:
        cells = ""
        for e, _, _ in CATCHES:
            top = max(q["catch"][e] for _, q in ranked)
            cls = ' class="top"' if top and p["catch"][e] == top else ""
            cells += f"<td{cls}>{p['catch'][e]:,}</td>"
        body += f'<tr><th scope="row" dir="auto">{html.escape(n)}</th>{cells}</tr>'
    missing = sum(p["untracked"] for _, p in ranked)
    note = (f'<p class="note">{missing} score{"s" if missing != 1 else ""} entered without emojis '
            "aren't counted here.</p>") if missing else ""
    return f"""
  <section class="catches">
    <h2>Catches</h2>
    <div class="scroll"><table>
      <thead><tr><th></th>{head}</tr></thead>
      <tbody>{body}</tbody>
    </table></div>
    <p class="note">Highlighted: most of that catch.</p>{note}
  </section>"""


def render(csv_path, extra_header="", flash=""):
    """The leaderboard page as HTML. extra_header/flash are trusted HTML from the server."""
    ranked, puzzles, dates = load(csv_path)
    games, today = load_games(csv_path), dt.date.today()
    top = ranked[:3]
    # Visual order on a podium: 2nd, 1st, 3rd
    order = [i for i in (1, 0, 2) if i < len(top)]
    podium = "".join(step(i + 1, *top[i]) for i in order)
    rest = "".join(
        f'<li><span dir="auto">{html.escape(n)}</span><b>{p["total"]:,}</b></li>'
        for n, p in ranked[3:]
    )
    page = (HERE / "template.html").read_text(encoding="utf-8")
    page = (
        page.replace("{{PODIUM}}", podium)
        .replace("{{REST}}", f'<ol start="4" class="rest">{rest}</ol>' if rest else "")
        .replace("{{BREAKDOWN}}", wins_section(games, today) + breakdown(ranked))
        .replace("{{RANGE}}", f"Puzzles #{min(puzzles)}–#{max(puzzles)} · {min(dates)} to {max(dates)}")
        .replace("{{ACTIONS}}", extra_header)
        .replace("{{FLASH}}", flash + today_section(games, today))
    )
    return page, ranked


def main(csv_path=None):
    page, ranked = render(csv_path or (sys.argv[1] if len(sys.argv) > 1 else HERE / "scores.csv"))
    (HERE / "index.html").write_text(page, encoding="utf-8")
    for i, (n, p) in enumerate(ranked, 1):
        print(i, n, p["total"])


if __name__ == "__main__":
    main()
