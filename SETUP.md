# Krillion leaderboard on the Pi

The app lives in `~/projects/krillion-leaderboard` on `mypi`. It listens only on
`127.0.0.1:8790`; a Cloudflare Tunnel makes it public at https://krillion.yardenmizrahi.com.

## 1. Choose the passcode (once)

```bash
cd ~/projects/krillion-leaderboard && python3 server.py --set-passcode
```

Running it again changes the passcode and logs out every browser that remembered the old one.

## 2. Run it as a service

```bash
sudo cp ~/projects/krillion-leaderboard/krillion.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now krillion
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8790/   # expect 200
```

Logs: `journalctl -u krillion -f`

## 3. Cloudflare Tunnel

In the Cloudflare dashboard: **Zero Trust → Networks → Tunnels → Create a tunnel →
Cloudflared**, name it `pi`, choose **Debian / arm64**, and run the install command it shows
on the Pi (it installs `cloudflared` and starts it with the tunnel's token).

Then, in the tunnel's **Public hostname** step:

| Subdomain | Domain | Service |
|---|---|---|
| `krillion` | `yardenmizrahi.com` | `HTTP` → `localhost:8790` |

Cloudflare creates the `krillion` DNS record itself.

## Data

- `scores.csv`: every result (puzzle, date, player, score, emojis).
- `backups/scores-YYYY-MM-DD.csv`: a copy taken before the first change each day.
- `config.json`: passcode hash and cookie secret (never commit it).

`python3 add.py` still works on the Pi for adding scores from the terminal.
