# 🦆 Duck Hunt Discord Bot

A multiplayer memory/reaction game for Discord. A duck flashes in one of 12 invisible cells — click where it was!

## Setup

### 1. Clone & install
```bash
pip install -r requirements.txt
```

### 2. Create your `.env`
```bash
cp .env.example .env
# Edit .env and paste your Discord bot token
```

### 3. Discord Developer Portal settings
Your bot needs these **Privileged Gateway Intents** enabled:
- ✅ Message Content Intent

And these **OAuth2 scopes** when generating invite URL:
- `bot`
- `applications.commands`

**Bot permissions needed:**
- Send Messages
- Embed Links
- Attach Files
- Read Message History

### 4. Run
```bash
python bot.py
```

---

## Project structure
```
duck_hunt_bot/
├── bot.py               # Discord bot, commands (!hunt, !stophunt, !score, !hunthelp)
├── game.py              # GameSession, DuckGridView (button grid), scoring
├── utils/
│   └── image_utils.py   # GIF generation, cell mapping
├── background.png       # Duck Hunt field background
├── duck_sprite.png      # Duck sprite (RGBA, transparent background)
├── requirements.txt
└── .env                 # DISCORD_TOKEN=...
```

---

## Commands
| Command | Description |
|---------|-------------|
| `!hunt` | Start a new game in this channel |
| `!stophunt` | Stop the current game (starter or admin only) |
| `!score` | Show current leaderboard |
| `!hunthelp` | Show how to play |

---

## Game flow
1. `!hunt` → bot announces the game
2. For each of 10 rounds:
   - Round announcement with difficulty + duck visibility time
   - Animated GIF: 2 suspense frames → duck flashes → gone
   - Blank background + **invisible 3×4 button grid** appears
   - Players have **8 seconds** to click the correct cell
   - Clicked cells show 🎯 in real time (everyone can see where others shot)
   - After timer: 💥 on correct cell, ❌ on wrong clicks, scores updated
   - 4-second break → next round
3. Final leaderboard shown

---

## Grid layout (players must memorize this — no lines drawn!)
```
[ 0 ][ 1 ][ 2 ][ 3 ]
[ 4 ][ 5 ][ 6 ][ 7 ]
[ 8 ][ 9 ][10 ][11 ]
```
Top-left = cell 0, bottom-right = cell 11.

---

## Scoring
| Outcome | Points |
|---------|--------|
| Correct — 1st fastest | +150 pts (×difficulty) |
| Correct — 2nd fastest | +140 pts (×difficulty) |
| Correct — 3rd fastest | +130 pts (×difficulty) |
| Correct — any rank | +100 pts min (×difficulty) |
| Wrong click | −20 pts |

**Difficulty multipliers:** Easy ×1.0 · Medium ×1.3 · Hard ×1.6 · Evil ×2.0

---

## Customising the grid

Open `utils/image_utils.py` and adjust:

```python
PLAY_TOP    = 0.05   # top of play area (fraction of image height)
PLAY_BOTTOM = 0.78   # bottom of play area (above grass line)
DUCK_SCALE  = 0.70   # duck size as fraction of one cell
```

To use a different background or duck sprite, replace `background.png` / `duck_sprite.png`.
