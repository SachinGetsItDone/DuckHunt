"""
bot.py
------
Duck Hunt Discord Bot — entry point.

Commands
────────
!hunt         — Start a new Duck Hunt game in this channel
!stophunt     — Force-stop the current game (started-by or admin only)
!score        — Show current leaderboard mid-game
!hunthelp     — How to play
"""

import os
import asyncio

import discord
from discord.ext import commands
from dotenv import load_dotenv

from game import GameSession

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")

# ── Bot setup ─────────────────────────────────────────────────────────────────

intents          = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)

# channel_id → GameSession
active_games: dict[int, GameSession] = {}


# ── Events ────────────────────────────────────────────────────────────────────

@bot.event
async def on_ready():
    print(f"✅  Logged in as {bot.user} ({bot.user.id})")
    print("    Duck Hunt bot is ready!")


# ── Commands ──────────────────────────────────────────────────────────────────

@bot.command(name="hunt")
async def hunt(ctx: commands.Context):
    """Start a new Duck Hunt game."""
    cid = ctx.channel.id

    if cid in active_games and active_games[cid].active:
        await ctx.send(
            "🦆 A game is already running in this channel! "
            "Use `!stophunt` to end it first."
        )
        return

    session = GameSession(channel=ctx.channel, started_by=ctx.author)
    active_games[cid] = session

    try:
        await session.start()
    except Exception as e:
        await ctx.send(f"❌ Game crashed: `{e}`")
        active_games.pop(cid, None)
        raise
    finally:
        # Clean up once the game finishes naturally
        active_games.pop(cid, None)


@bot.command(name="stophunt")
async def stophunt(ctx: commands.Context):
    """Force-stop the current game."""
    cid = ctx.channel.id
    session = active_games.get(cid)

    if not session or not session.active:
        await ctx.send("No active Duck Hunt game in this channel.")
        return

    # Only the person who started it (or admins) can stop it
    is_admin = ctx.author.guild_permissions.administrator
    if ctx.author.id != session.started_by.id and not is_admin:
        await ctx.send("Only the player who started the game (or an admin) can stop it.")
        return

    session.stop()
    active_games.pop(cid, None)

    embed = session.leaderboard_embed("🛑 Game Stopped — Final Scores")
    await ctx.send("Game stopped.", embed=embed)


@bot.command(name="score")
async def score(ctx: commands.Context):
    """Show the current leaderboard."""
    session = active_games.get(ctx.channel.id)
    if not session:
        await ctx.send("No active Duck Hunt game in this channel. Start one with `!hunt`!")
        return
    await ctx.send(embed=session.leaderboard_embed())


@bot.command(name="hunthelp")
async def hunthelp(ctx: commands.Context):
    """Show how to play."""
    embed = discord.Embed(
        title="🦆 How to Play Duck Hunt",
        color=0x5865f2,
    )
    embed.add_field(
        name="1️⃣  Watch the GIF",
        value="A duck will flash briefly somewhere on screen.\n"
              "The field is divided into an **invisible 3×4 grid** — no lines shown!",
        inline=False,
    )
    embed.add_field(
        name="2️⃣  Remember where it was",
        value="After the GIF, a blank button grid appears.\n"
              "Click the cell where you think the duck appeared.",
        inline=False,
    )
    embed.add_field(
        name="3️⃣  Score points",
        value="✅ Correct click = **100+ pts** (more for being fastest)\n"
              "❌ Wrong click = **-20 pts**\n"
              "🔴 Evil rounds = **2× multiplier**",
        inline=False,
    )
    embed.add_field(
        name="Difficulty",
        value="🟢 Easy (rounds 1-3): 900ms\n"
              "🟡 Medium (rounds 4-6): 600ms\n"
              "🟠 Hard (rounds 7-9): 400ms\n"
              "🔴 Evil (round 10+): 250ms near tree/grass",
        inline=False,
    )
    embed.set_footer(text="!hunt · !stophunt · !score · !hunthelp")
    await ctx.send(embed=embed)


# ── Run ────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if not TOKEN:
        raise RuntimeError("DISCORD_TOKEN not set in .env")
    bot.run(TOKEN)
