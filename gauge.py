"""Single vertical gauge for a LILYGO S3 AMOLED 1.91" (240x536 portrait).

Usage:
    python gauge.py oil
    python gauge.py temp
    python gauge.py volt
    python gauge.py fuel
"""
import pygame
import sys
import time
import math
import os

GAUGE_NAME = sys.argv[1].lower() if len(sys.argv) > 1 else "oil"

pygame.init()

# ── LILYGO S3 1.91" in portrait ──
CANVAS_W = 240
CANVAS_H = 536
canvas = pygame.Surface((CANVAS_W, CANVAS_H))

# Half-size window for simulation on the Pi desktop
screen = pygame.display.set_mode((CANVAS_W // 2, CANVAS_H // 2), pygame.RESIZABLE)

# ── Colors (Z31 VFD) ──
BLACK = (0, 0, 0)
VFD_GREEN = (0, 255, 140)
VFD_GREEN_GLOW = (0, 90, 50)
VFD_RED = (255, 40, 40)
VFD_RED_GLOW = (100, 15, 15)
DIM_SEGMENT = (10, 22, 15)
SCANLINE_COLOR = (0, 0, 0, 90)

# ── Fonts ──
FONT_PATH = os.path.join(os.path.dirname(__file__), "assets", "fonts", "DS-DIGII.TTF")
try:
    value_font = pygame.font.Font(FONT_PATH, 58)
except FileNotFoundError:
    value_font = pygame.font.Font(None, 58)

# ── Scanline overlay ──
scanline_surf = pygame.Surface((CANVAS_W, CANVAS_H), pygame.SRCALPHA)
for _y in range(0, CANVAS_H, 3):
    pygame.draw.line(scanline_surf, SCANLINE_COLOR, (0, _y), (CANVAS_W, _y), 1)

# ── Glow cache ──
_glow_cache = {}
GLOW_SIZE = 5


def draw_glow_rect(surface, color, rect, glow_color=None):
    if glow_color is None:
        glow_color = color
    key = (int(rect.width), int(rect.height), glow_color)
    if key not in _glow_cache:
        w, h = int(rect.width), int(rect.height)
        gs = pygame.Surface((w + GLOW_SIZE * 2, h + GLOW_SIZE * 2), pygame.SRCALPHA)
        for step in range(4):
            alpha = int(70 * (1 - step / 4))
            inflate = int((step / 4) * GLOW_SIZE * 2)
            r = pygame.Rect(GLOW_SIZE - inflate // 2, GLOW_SIZE - inflate // 2,
                            w + inflate, h + inflate)
            pygame.draw.rect(gs, (*glow_color, alpha), r, border_radius=1)
        _glow_cache[key] = gs
    surface.blit(_glow_cache[key], (rect.x - GLOW_SIZE, rect.y - GLOW_SIZE))
    pygame.draw.rect(surface, color, rect, border_radius=1)


# ── Gauge configs ──
# Z31 style: just the VFD elements (bar + number). Labels go on the physical plate.
GAUGE_DEFS = {
    "oil":  {"min": 0,   "max": 80,  "warn_lo": 15,  "warn_hi": None, "fmt": "d"},
    "temp": {"min": 100, "max": 260, "warn_lo": None, "warn_hi": 230,  "fmt": "d"},
    "volt": {"min": 8,   "max": 16,  "warn_lo": 11,  "warn_hi": 15,   "fmt": ".1f"},
    "fuel": {"min": 0,   "max": 100, "warn_lo": 15,  "warn_hi": None, "fmt": "d"},
}

gauge = GAUGE_DEFS.get(GAUGE_NAME, GAUGE_DEFS["oil"])
pygame.display.set_caption(GAUGE_NAME.upper())

# ── Vertical bar geometry ──
BAR_SEGMENTS = 25
BAR_LEFT = 30
BAR_RIGHT = CANVAS_W - 30
BAR_BOTTOM = CANVAS_H - 30
BAR_TOP = 80
BAR_HEIGHT = BAR_BOTTOM - BAR_TOP
SEG_GAP = 3
SEG_H = (BAR_HEIGHT - (BAR_SEGMENTS - 1) * SEG_GAP) / BAR_SEGMENTS
SEG_W = BAR_RIGHT - BAR_LEFT


def get_bar_color(seg_index, is_glow=False):
    frac = seg_index / BAR_SEGMENTS
    val = gauge["min"] + frac * (gauge["max"] - gauge["min"])

    in_danger = False
    if gauge["warn_hi"] is not None and val >= gauge["warn_hi"]:
        in_danger = True
    if gauge["warn_lo"] is not None and val <= gauge["warn_lo"]:
        in_danger = True

    if in_danger:
        return VFD_RED_GLOW if is_glow else VFD_RED
    return VFD_GREEN_GLOW if is_glow else VFD_GREEN


# ── Simulation ──
sim_value = (gauge["min"] + gauge["max"]) / 2.0
sim_target = sim_value
LERP = 0.08

SIM_PATTERNS = {
    "oil":  lambda t: 40 + 15 * math.sin(t * 0.3) + 10 * math.sin(t * 0.7),
    "temp": lambda t: 185 + 30 * math.sin(t * 0.2) + 15 * math.sin(t * 0.5),
    "volt": lambda t: 13.8 + 1.5 * math.sin(t * 0.4) + 0.5 * math.sin(t),
    "fuel": lambda t: max(5, 70 - t * 0.3),
}
sim_fn = SIM_PATTERNS.get(GAUGE_NAME, SIM_PATTERNS["oil"])

# ── Main Loop ──
clock = pygame.time.Clock()
running = True
sim_time = 0.0
win_w, win_h = CANVAS_W // 2, CANVAS_H // 2

try:
    while running:
        dt = clock.tick(60) / 1000.0
        sim_time += dt

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.VIDEORESIZE:
                win_w, win_h = event.w, event.h
                screen = pygame.display.set_mode((win_w, win_h), pygame.RESIZABLE)
            elif event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_ESCAPE, pygame.K_q):
                    running = False

        sim_target = sim_fn(sim_time)
        sim_target = max(gauge["min"], min(gauge["max"], sim_target))
        sim_value += (sim_target - sim_value) * LERP

        # ── Draw ──
        canvas.fill(BLACK)

        # Warning state
        in_warn = False
        if gauge["warn_hi"] is not None and sim_value >= gauge["warn_hi"]:
            in_warn = True
        if gauge["warn_lo"] is not None and sim_value <= gauge["warn_lo"]:
            in_warn = True

        val_color = VFD_RED if in_warn else VFD_GREEN
        val_glow = VFD_RED_GLOW if in_warn else VFD_GREEN_GLOW

        # Numeric value (centered at top, just the number -- like Z31 VFD)
        if gauge["fmt"] == ".1f":
            val_str = f"{sim_value:.1f}"
        else:
            val_str = f"{int(sim_value)}"

        vc = value_font.render(val_str, True, val_color)
        vg = value_font.render(val_str, True, val_glow)
        vx = (CANVAS_W - vc.get_width()) // 2
        canvas.blit(vg, (vx + 1, 16))
        canvas.blit(vc, (vx, 15))

        # Vertical bar (fills bottom to top)
        val_range = gauge["max"] - gauge["min"]
        fill_frac = max(0.0, min(1.0, (sim_value - gauge["min"]) / val_range))
        active_segs = int(fill_frac * BAR_SEGMENTS)

        for i in range(BAR_SEGMENTS):
            seg_y = BAR_BOTTOM - (i + 1) * (SEG_H + SEG_GAP) + SEG_GAP
            rect = pygame.Rect(BAR_LEFT, int(seg_y), SEG_W, int(SEG_H))

            if i < active_segs:
                core = get_bar_color(i, is_glow=False)
                glow = get_bar_color(i, is_glow=True)
                draw_glow_rect(canvas, core, rect, glow_color=glow)
            else:
                pygame.draw.rect(canvas, DIM_SEGMENT, rect, border_radius=1)

        # Scanlines
        canvas.blit(scanline_surf, (0, 0))

        # Scale to window
        scale = min(win_w / CANVAS_W, win_h / CANVAS_H)
        sw = int(CANVAS_W * scale)
        sh = int(CANVAS_H * scale)
        scaled = pygame.transform.smoothscale(canvas, (sw, sh))

        screen.fill(BLACK)
        screen.blit(scaled, ((win_w - sw) // 2, (win_h - sh) // 2))

        pygame.display.flip()

except KeyboardInterrupt:
    pass
except Exception:
    import traceback
    traceback.print_exc()
finally:
    pygame.quit()
    os._exit(0)
