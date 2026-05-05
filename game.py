"""
game.py
-------
Core game state, round loop, and Discord UI (button grid View).

Round flow
──────────
1. bot.py calls GameSession.start_round()
2. GIF is sent to the channel (duck flashes in one hidden cell)
3. Blank background + DuckGridView (12 blank buttons) sent immediately after
4. Players click buttons — each click recorded with timestamp
5. After ANSWER_WINDOW seconds the View times out → reveal()
6. Scores updated, next round auto-starts after SHORT_BREAK seconds
"""

import asyncio
import time
import io
from dataclasses import dataclass, field
from typing import Optional

import discord
from discord import ui

from utils.image_utils import (
    GRID_ROWS, GRID_COLS, GRID_CELLS,
    build_round_gif, build_blank_background, pick_duck_cell,
)

# ── Timing constants ─────────────────────────────────────────────────────────

ANSWER_WINDOW = 8      # seconds players have to click after GIF
SHORT_BREAK   = 4      # seconds between rounds
MAX_ROUNDS    = 10     # game ends after this many rounds

# Duck visibility (ms) per difficulty bracket
DIFFICULTY_MS = {
    "easy":   900,
    "medium": 600,
    "hard":   400,
    "evil":   250,
}

def round_difficulty(round_num: int) -> tuple[str, int]:
    """Return (label, visible_ms) for a given round number (1-based)."""
    if round_num <= 3:
        return "easy",   DIFFICULTY_MS["easy"]
    if round_num <= 6:
        return "medium", DIFFICULTY_MS["medium"]
    if round_num <= 9:
        return "hard",   DIFFICULTY_MS["hard"]
    return "evil",       DIFFICULTY_MS["evil"]

# ── Scoring ──────────────────────────────────────────────────────────────────

BASE_POINTS         = 100
SPEED_BONUS_MAX     = 50    # extra points for being fastest correct
WRONG_PENALTY       = 20

def calc_points(rank: int, total_correct: int, difficulty: str) -> int:
    """
    rank          — 1-based position among correct answerers (1 = fastest)
    total_correct — how many people got it right this round
    difficulty    — affects multiplier
    """
    mult = {"easy": 1.0, "medium": 1.3, "hard": 1.6, "evil": 2.0}[difficulty]
    speed_bonus = max(0, SPEED_BONUS_MAX - (rank - 1) * 10)
    return int((BASE_POINTS + speed_bonus) * mult)

# ── Button grid View ─────────────────────────────────────────────────────────

class DuckGridView(ui.View):
    """
    3×4 grid of completely blank buttons.
    On click → shows 🎯 on that button for the clicker, visible to all.
    On timeout → reveals 💥 correct cell, ❌ wrong cells.
    """

    def __init__(self, session: "GameSession", correct_cell: int):
        super().__init__(timeout=ANSWER_WINDOW)
        self.session      = session
        self.correct_cell = correct_cell
        self.message: Optional[discord.Message] = None

        # Maps cell_index → list of (user_id, username, timestamp)
        self.clicks: dict[int, list[tuple[int, str, float]]] = {}

        # Track which users have already clicked (one shot per player)
        self.voted: set[int] = set()

        # Build 12 blank buttons — row-major
        for idx in range(GRID_CELLS):
            row = idx // GRID_COLS
            btn = ui.Button(
                label="\u200b",           # zero-width space — visually blank
                style=discord.ButtonStyle.secondary,
                row=row,
                custom_id=f"cell_{idx}",
            )
            btn.callback = self._make_callback(idx)
            self.add_item(btn)

    def _make_callback(self, cell_index: int):
        async def callback(interaction: discord.Interaction):
            user = interaction.user

            # One vote per player
            if user.id in self.voted:
                await interaction.response.send_message(
                    "You already fired your shot! 🔫", ephemeral=True
                )
                return

            self.voted.add(user.id)
            ts = time.monotonic()

            if cell_index not in self.clicks:
                self.clicks[cell_index] = []
            self.clicks[cell_index].append((user.id, user.display_name, ts))

            # Update the clicked button to show 🎯 for everyone
            for item in self.children:
                if isinstance(item, ui.Button) and item.custom_id == f"cell_{cell_index}":
                    existing = item.label if item.label != "\u200b" else ""
                    markers  = (existing + " 🎯").strip()
                    item.label = markers[:80]  # Discord label limit
                    break

            await interaction.response.edit_message(view=self)

        return callback

    async def on_timeout(self):
        await self._reveal()

    async def _reveal(self):
        """Replace buttons with result indicators and update scores."""
        # Gather results before mutating
        correct_clickers = self.clicks.get(self.correct_cell, [])
        correct_clickers.sort(key=lambda t: t[2])   # sort by timestamp

        wrong_clickers: list[tuple[int, str, float]] = []
        for cell, entries in self.clicks.items():
            if cell != self.correct_cell:
                wrong_clickers.extend(entries)

        difficulty, _ = round_difficulty(self.session.round_num)

        # Update scores
        for rank, (uid, uname, _) in enumerate(correct_clickers, start=1):
            pts = calc_points(rank, len(correct_clickers), difficulty)
            self.session.add_score(uid, uname, pts)

        for uid, uname, _ in wrong_clickers:
            self.session.add_score(uid, uname, -WRONG_PENALTY)

        # Update button labels to show results
        for item in self.children:
            if not isinstance(item, ui.Button):
                continue
            idx = int(item.custom_id.split("_")[1])
            if idx == self.correct_cell:
                item.label  = "💥"
                item.style  = discord.ButtonStyle.success
            else:
                # Show ❌ only on cells that were actually clicked
                if idx in self.clicks:
                    item.label = "❌"
                    item.style = discord.ButtonStyle.danger
                else:
                    item.label = "\u200b"
                    item.style = discord.ButtonStyle.secondary
            item.disabled = True

        # Build result summary
        lines = []
        if correct_clickers:
            lines.append("**✅ Got it!**")
            for rank, (_, uname, _) in enumerate(correct_clickers, 1):
                pts = calc_points(rank, len(correct_clickers), difficulty)
                medal = ["🥇", "🥈", "🥉"][rank - 1] if rank <= 3 else f"#{rank}"
                lines.append(f"{medal} **{uname}** +{pts} pts")
        else:
            lines.append("**Nobody hit the duck!** 🦆💨")

        if wrong_clickers:
            lines.append(f"\n❌ Missed: {', '.join(n for _, n, _ in wrong_clickers)} (-{WRONG_PENALTY} pts each)")

        result_text = "\n".join(lines)

        if self.message:
            try:
                await self.message.edit(content=result_text, view=self)
            except discord.HTTPException:
                pass

        # Schedule next round
        await asyncio.sleep(SHORT_BREAK)
        await self.session.advance_round()


# ── Game session ─────────────────────────────────────────────────────────────

@dataclass
class PlayerScore:
    user_id:  int
    username: str
    points:   int = 0
    hits:     int = 0
    misses:   int = 0


class GameSession:
    """Manages one full Duck Hunt game in a Discord channel."""

    def __init__(self, channel: discord.TextChannel, started_by: discord.Member):
        self.channel     = channel
        self.started_by  = started_by
        self.round_num   = 0
        self.scores:  dict[int, PlayerScore] = {}
        self.active   = True
        self._current_view: Optional[DuckGridView] = None

    # ── Score helpers ────────────────────────────────────────────────────────

    def add_score(self, user_id: int, username: str, delta: int):
        if user_id not in self.scores:
            self.scores[user_id] = PlayerScore(user_id, username)
        ps = self.scores[user_id]
        ps.points   = max(0, ps.points + delta)
        ps.username = username  # keep fresh display name
        if delta > 0:
            ps.hits   += 1
        elif delta < 0:
            ps.misses += 1

    def leaderboard_embed(self, title: str = "🦆 Leaderboard") -> discord.Embed:
        embed = discord.Embed(title=title, color=0xf5a623)
        if not self.scores:
            embed.description = "No scores yet!"
            return embed

        sorted_players = sorted(self.scores.values(), key=lambda p: p.points, reverse=True)
        medals = ["🥇", "🥈", "🥉"]
        lines  = []
        for i, ps in enumerate(sorted_players):
            prefix = medals[i] if i < 3 else f"`#{i+1}`"
            lines.append(
                f"{prefix} **{ps.username}** — {ps.points} pts "
                f"(✅ {ps.hits}  ❌ {ps.misses})"
            )
        embed.description = "\n".join(lines)
        embed.set_footer(text=f"Round {self.round_num}/{MAX_ROUNDS}")
        return embed

    # ── Round loop ───────────────────────────────────────────────────────────

    async def start(self):
        """Kick off the first round."""
        await self.channel.send(
            "🎮 **Duck Hunt starting!** Watch for the duck and click where it appeared!\n"
            f"*{MAX_ROUNDS} rounds · No grid lines · First correct click wins most points*"
        )
        await asyncio.sleep(2)
        await self.advance_round()

    async def advance_round(self):
        """Move to next round or end the game."""
        if not self.active:
            return

        self.round_num += 1

        if self.round_num > MAX_ROUNDS:
            await self._end_game()
            return

        await self._run_round()

    async def _run_round(self):
        difficulty, visible_ms = round_difficulty(self.round_num)

        diff_emoji = {"easy": "🟢", "medium": "🟡", "hard": "🟠", "evil": "🔴"}[difficulty]

        # Announce round
        await self.channel.send(
            f"**Round {self.round_num}/{MAX_ROUNDS}** {diff_emoji} *{difficulty.upper()}* "
            f"— duck visible for **{visible_ms}ms** · Get ready…"
        )
        await asyncio.sleep(1.5)

        # Pick hidden cell
        duck_cell = pick_duck_cell(difficulty)

        # Build and send GIF
        gif_bytes = build_round_gif(duck_cell, visible_ms)
        gif_file  = discord.File(io.BytesIO(gif_bytes), filename="round.gif")
        await self.channel.send(file=gif_file)

        # Very short pause so GIF can start playing before grid appears
        await asyncio.sleep(0.4)

        # Send blank background + button grid
        bg_bytes = build_blank_background()
        bg_file  = discord.File(io.BytesIO(bg_bytes), filename="bg.png")

        view = DuckGridView(self, duck_cell)
        self._current_view = view

        msg = await self.channel.send(
            content=f"🎯 **Where was the duck?** You have **{ANSWER_WINDOW}s** to click!",
            file=bg_file,
            view=view,
        )
        view.message = msg

    async def _end_game(self):
        self.active = False
        # Disable current view if somehow still open
        if self._current_view:
            self._current_view.stop()

        embed = self.leaderboard_embed("🏆 Final Scores")
        await self.channel.send(
            "🎉 **Game over!** Thanks for playing Duck Hunt!\n"
            "Start a new game with `!hunt`",
            embed=embed,
        )

    def stop(self):
        """Force-stop the game (called by !stophunt)."""
        self.active = False
        if self._current_view:
            self._current_view.stop()
