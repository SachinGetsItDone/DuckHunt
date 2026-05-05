"""
image_utils.py
--------------
GIF generation and cell mapping for Duck Hunt bot.

Grid layout — 3 rows × 4 cols (12 cells), numbered row-major:

  [ 0][ 1][ 2][ 3]
  [ 4][ 5][ 6][ 7]
  [ 8][ 9][10][11]

No grid lines are ever drawn on the image.
Players must mentally map the grid — that's the game.
"""

import io
import os
import random
from PIL import Image, ImageDraw

# ── Paths (relative to project root) ───────────────────────────────────────
BASE_DIR        = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKGROUND_PATH = os.path.join(BASE_DIR, "background.png")
DUCK_PATH       = os.path.join(BASE_DIR, "duck_sprite.png")

# ── Grid constants ──────────────────────────────────────────────────────────
GRID_ROWS  = 3
GRID_COLS  = 4
GRID_CELLS = GRID_ROWS * GRID_COLS  # 12

# Play area as fraction of image — sky starts at top, grass line at ~78%
# Left column is mostly tree; duck still spawns there on easy mode.
PLAY_TOP    = 0.05   # 5%  — top of sky
PLAY_BOTTOM = 0.78   # 78% — just above the grass
PLAY_LEFT   = 0.0
PLAY_RIGHT  = 1.0

# Duck sprite is scaled to this fraction of one cell
DUCK_SCALE = 0.70

# GIF timing
SUSPENSE_FRAMES    = 2     # blank frames before duck (each SUSPENSE_MS ms)
SUSPENSE_MS        = 350
POST_DUCK_FRAMES   = 1     # blank frames after duck disappears
POST_DUCK_MS       = 500


# ── Grid helpers ────────────────────────────────────────────────────────────

def _play_rect(img_w: int, img_h: int) -> tuple[int, int, int, int]:
    """Pixel bounding box of the play area."""
    return (
        int(img_w * PLAY_LEFT),
        int(img_h * PLAY_TOP),
        int(img_w * PLAY_RIGHT),
        int(img_h * PLAY_BOTTOM),
    )


def cell_rect(cell_index: int, img_w: int, img_h: int) -> tuple[int, int, int, int]:
    """
    Pixel bounding box (x0, y0, x1, y1) for a given cell.
    cell_index 0-based, row-major.
    """
    row = cell_index // GRID_COLS
    col = cell_index %  GRID_COLS

    ax0, ay0, ax1, ay1 = _play_rect(img_w, img_h)
    area_w = ax1 - ax0
    area_h = ay1 - ay0

    cell_w = area_w / GRID_COLS
    cell_h = area_h / GRID_ROWS

    x0 = int(ax0 + col * cell_w)
    y0 = int(ay0 + row * cell_h)
    x1 = int(ax0 + (col + 1) * cell_w)
    y1 = int(ay0 + (row + 1) * cell_h)
    return x0, y0, x1, y1


def cell_center(cell_index: int, img_w: int, img_h: int) -> tuple[int, int]:
    x0, y0, x1, y1 = cell_rect(cell_index, img_w, img_h)
    return (x0 + x1) // 2, (y0 + y1) // 2


def pick_duck_cell(difficulty: str) -> int:
    """
    Choose a random cell, with difficulty-appropriate biasing.

    Evil mode: biases toward bottom-left (near tree/grass) where
    the duck blends into the background.
    """
    if difficulty == "evil":
        # Bottom row + left columns near tree = hardest spots
        weights = [
            2, 1, 1, 1,   # row 0 — tree side weighted slightly
            2, 1, 1, 1,   # row 1
            3, 2, 1, 1,   # row 2 — bottom near grass/tree = hardest
        ]
        return random.choices(range(GRID_CELLS), weights=weights, k=1)[0]
    return random.randint(0, GRID_CELLS - 1)


# ── Duck sprite loader (cached) ─────────────────────────────────────────────
_duck_cache: Image.Image | None = None

def _load_duck() -> Image.Image:
    global _duck_cache
    if _duck_cache is None:
        _duck_cache = Image.open(DUCK_PATH).convert("RGBA")
    return _duck_cache


# ── GIF builder ─────────────────────────────────────────────────────────────

def build_round_gif(duck_cell: int, visible_ms: int) -> bytes:
    """
    Build a one-shot animated GIF for a game round.

    Sequence:
      1. SUSPENSE_FRAMES × blank background  (tension build-up)
      2. duck-visible frames                 (duration = visible_ms)
      3. POST_DUCK_FRAMES × blank background (gone — lock in your shot!)

    Returns raw GIF bytes ready for discord.File.
    """
    bg_orig = Image.open(BACKGROUND_PATH).convert("RGBA")
    img_w, img_h = bg_orig.size

    # ── Size and position the duck ──
    x0, y0, x1, y1 = cell_rect(duck_cell, img_w, img_h)
    cell_w, cell_h = x1 - x0, y1 - y0
    duck_w = max(1, int(cell_w * DUCK_SCALE))
    duck_h = max(1, int(cell_h * DUCK_SCALE))

    duck_raw  = _load_duck()
    duck_img  = duck_raw.resize((duck_w, duck_h), Image.LANCZOS)

    cx, cy   = cell_center(duck_cell, img_w, img_h)
    paste_x  = cx - duck_w // 2
    paste_y  = cy - duck_h // 2

    # ── Composite duck onto background ──
    bg_with_duck = bg_orig.copy()
    bg_with_duck.paste(duck_img, (paste_x, paste_y), duck_img)

    # ── Convert frames to palette mode for GIF ──
    def to_p(img: Image.Image) -> Image.Image:
        return img.convert("RGB").quantize(colors=256, method=Image.Quantize.MEDIANCUT)

    bg_p   = to_p(bg_orig)
    duck_p = to_p(bg_with_duck)

    # ── Build frame list ──
    frames: list[Image.Image] = []
    durations: list[int]      = []

    # Suspense frames
    for _ in range(SUSPENSE_FRAMES):
        frames.append(bg_p.copy())
        durations.append(SUSPENSE_MS)

    # Duck visible — split into individual frames so the GIF loop is smooth
    # (most GIF viewers need at least 1 frame; we use 1-3 depending on duration)
    duck_frame_count = max(1, visible_ms // 100)
    duck_frame_ms    = visible_ms // duck_frame_count
    for _ in range(duck_frame_count):
        frames.append(duck_p.copy())
        durations.append(duck_frame_ms)

    # Gone frames
    for _ in range(POST_DUCK_FRAMES):
        frames.append(bg_p.copy())
        durations.append(POST_DUCK_MS)

    # ── Encode GIF ──
    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=1,          # play once only
        optimize=False,
    )
    buf.seek(0)
    return buf.read()


def build_blank_background() -> bytes:
    """Return the plain background as PNG bytes (shown with button grid)."""
    bg = Image.open(BACKGROUND_PATH).convert("RGB")
    buf = io.BytesIO()
    bg.save(buf, format="PNG")
    buf.seek(0)
    return buf.read()
