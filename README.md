# 🦐 Krillion Leaderboard

A leaderboard for a group of friends playing the daily Krillion puzzle: podium, today's winner,
games won, best scores and catches. Live at https://krillion.yardenmizrahi.com.

It needs Python 3.12 or newer and nothing else: standard library only, no JavaScript.

## Run it locally

```bash
git clone https://github.com/YardenMiz/Krillion-Leaderboard.git
cd Krillion-Leaderboard
cp scores.example.csv scores.csv       # made-up results to play with
python3 server.py --set-passcode       # any passcode, for the "Add a result" form
python3 server.py                      # http://127.0.0.1:8790
```

Restart the server after changing a `.py` file. Changes to `template.html` show on refresh.

## Files

| File | What it does |
|---|---|
| `build.py` | Works out the statistics and builds the page |
| `template.html` | Page layout and all the CSS |
| `server.py` | Web server and the "Add a result" form |
| `add.py` | Reads pasted results; also adds scores from the terminal |
| `SETUP.md` | How the live site is hosted |

## Contributing

Pull requests are welcome.

1. Fork the repo and make a branch.
2. Make your change and check it locally with the example scores.
3. Open a pull request saying what changed, with a screenshot if it's visual.

Please keep it to the standard library, and never commit `scores.csv` or `config.json`
(both are ignored by git). Merged changes go live when the site's owner updates the server.

## License

[MIT](LICENSE)
