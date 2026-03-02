import pygame
import sys
import time
import math
import os

pygame.init()

# ── LILYGO S3 AMOLED 1.91" native resolution ──
GAUGE_W = 536
GAUGE_H = 240

# 2x2 grid with small gap between gauges
GAP = 6
WIN_W = GAUGE_W * 2 + GAP * 3
WIN_H = GAUGE_H * 2 + GAP * 3

screen = pygame.display.set_mode((WIN_W, WIN_H), pygame.RESIZABLE)
pygame.display.set_caption("Z32 Strip Gauges (4x LILYGO S3 AMOLED)")

# Internal canvas at exact pixel dimensions
canvas = pygame.Surface((WIN_W, WIN_H))

# ── Colors (Z31 VFD style) ──
BLACK = (0, 0, 0)
PANEL_BG = (5, 5, 5)
VFD_CYAN = (0, 255, 200)
VFD_CYAN_GLOW = (0, 100, 80)
VFD_AMBER = (255, 160, 40)
VFD_AMBER_GLOW = (100, 60, 15)
VFD_RED = (255, 40, 40)
VFD_RED_GLOW = (100, 15, 15)
DIM_SEGMENT = (15, 30, 25)
SCANLINE_COLOR = (0, 0, 0, 100)

# ── Fonts ──
FONT_PATH = os.path.join(os.path.dirname(__file__), "assets", "fonts", "DS-DIGII.TTF")
try:
    value_font = pygame.font.Font(FONT_PATH, 90)
    label_font = pygame.font.Font(FONT_PATH, 36)
    unit_font = pygame.font.Font(FONT_PATH, 28)
except FileNotFoundError:
    print("Warning: DS-DIGII.TTF not found, using fallback.")
    value_font = pygame.font.Font(None, 90)
    label_font = pygame.font.Font(None, 36)
    unit_font = pygame.font.Font(None, 28)

# ── Pre-build scanline overlay for one gauge panel ──
gauge_scanline = pygame.Surface((GAUGE_W, GAUGE_H), pygame.SRCALPHA)
for _y in range(0, GAUGE_H, 3):
    pygame.draw.line(gauge_scanline, SCANLINE_COLOR, (0, _y), (GAUGE_W, _y), 1)

# ── Glow cache ──
_glow_cache = {}
GLOW_SIZE = 8


def draw_glow_rect(surface, color, rect, glow_color=None):
    if glow_color is None:
        glow_color = color
    key = (int(rect.width), int(rect.height), glow_color)
    if key not in _glow_cache:
        w, h = int(rect.width), int(rect.height)
        gs = pygame.Surface((w + GLOW_SIZE * 2, h + GLOW_SIZE * 2), pygame.SRCALPHA)
        for step in range(4):
            alpha = int(80 * (1 - step / 4))
            inflate = int((step / 4) * GLOW_SIZE * 2)
            r = pygame.Rect(GLOW_SIZE - inflate // 2, GLOW_SIZE - inflate // 2,
                            w + inflate, h + inflate)
            pygame.draw.rect(gs, (*glow_color, alpha), r, border_radius=2)
        _glow_cache[key] = gs
    surface.blit(_glow_cache[key], (rect.x - GLOW_SIZE, rect.y - GLOW_SIZE))
    pygame.draw.rect(surface, color, rect, border_radius=1)


# ── Gauge definitions ──
# Each gauge: label, unit, min, max, warn_low, warn_high, color scheme
GAUGES = [
    {"label": "OIL",   "unit": "PSI",  "min": 0,   "max": 80,   "warn_lo": 15,  "warn_hi": None, "color": "cyan"},
    {"label": "TEMP",  "unit": "°F",   "min": 100, "max": 260,  "warn_lo": None, "warn_hi": 230, "color": "cyan"},
    {"label": "VOLT",  "unit": "V",    "min": 8,   "max": 16,   "warn_lo": 11,  "warn_hi": 15,  "color": "cyan"},
    {"label": "FUEL",  "unit": "",     "min": 0,   "max": 100,  "warn_lo": 15,  "warn_hi": None, "color": "amber"},
]

# Grid positions (2x2)
GRID_POS = [
    (GAP, GAP),                          # Top-left: Oil
    (GAP * 2 + GAUGE_W, GAP),            # Top-right: Temp
    (GAP, GAP * 2 + GAUGE_H),            # Bottom-left: Volt
    (GAP * 2 + GAUGE_W, GAP * 2 + GAUGE_H),  # Bottom-right: Fuel
]

# Bar geometry within each gauge panel
BAR_SEGMENTS = 30
BAR_X = 20
BAR_Y = 130
BAR_W = GAUGE_W - 40
SEG_GAP = 3
SEG_W = (BAR_W - (BAR_SEGMENTS - 1) * SEG_GAP) / BAR_SEGMENTS
SEG_H = 60

# Simulated values (will be replaced by real sensor data later)
sim_values = [40.0, 185.0, 13.8, 65.0]
sim_targets = [40.0, 185.0, 13.8, 65.0]
LERP = 0.08


def get_bar_color(gauge, seg_index, total, is_glow=False):
    """Color each segment based on gauge warnings."""
    frac = seg_index / total
    val = gauge["min"] + frac * (gauge["max"] - gauge["min"])

    in_danger = False
    if gauge["warn_hi"] is not None and val >= gauge["warn_hi"]:
        in_danger = True
    if gauge["warn_lo"] is not None and val <= gauge["warn_lo"]:
        in_danger = True

    if in_danger:
        return VFD_RED_GLOW if is_glow else VFD_RED

    if gauge["color"] == "amber":
        return VFD_AMBER_GLOW if is_glow else VFD_AMBER
    return VFD_CYAN_GLOW if is_glow else VFD_CYAN


def draw_gauge(surface, gx, gy, gauge, value):
    """Draw a single gauge panel at (gx, gy) on the surface."""
    panel = pygame.Surface((GAUGE_W, GAUGE_H))
    panel.fill(PANEL_BG)

    base_color = VFD_AMBER if gauge["color"] == "amber" else VFD_CYAN
    glow_color = VFD_AMBER_GLOW if gauge["color"] == "amber" else VFD_CYAN_GLOW

    # Label (top-left)
    lbl = label_font.render(gauge["label"], True, glow_color)
    panel.blit(lbl, (20, 15))
    lbl = label_font.render(gauge["label"], True, base_color)
    panel.blit(lbl, (18, 13))

    # Numeric value (top-right area)
    if gauge["unit"] == "V":
        val_str = f"{value:.1f}"
    elif gauge["unit"] == "":
        val_str = f"{int(value)}"
    else:
        val_str = f"{int(value)}"

    # Check if value is in warning zone
    in_warn = False
    if gauge["warn_hi"] is not None and value >= gauge["warn_hi"]:
        in_warn = True
    if gauge["warn_lo"] is not None and value <= gauge["warn_lo"]:
        in_warn = True

    val_color = VFD_RED if in_warn else base_color
    val_glow = VFD_RED_GLOW if in_warn else glow_color

    vg = value_font.render(val_str, True, val_glow)
    vc = value_font.render(val_str, True, val_color)
    vx = GAUGE_W - vc.get_width() - 25
    panel.blit(vg, (vx + 2, 8))
    panel.blit(vc, (vx, 6))

    # Unit label (next to value)
    if gauge["unit"]:
        ul = unit_font.render(gauge["unit"], True, base_color)
        panel.blit(ul, (vx - ul.get_width() - 8, 40))

    # Bar segments
    val_range = gauge["max"] - gauge["min"]
    fill_frac = max(0.0, min(1.0, (value - gauge["min"]) / val_range))
    active_segs = int(fill_frac * BAR_SEGMENTS)

    for i in range(BAR_SEGMENTS):
        sx = BAR_X + i * (SEG_W + SEG_GAP)
        rect = pygame.Rect(int(sx), BAR_Y, int(SEG_W), SEG_H)

        if i < active_segs:
            core = get_bar_color(gauge, i, BAR_SEGMENTS, is_glow=False)
            glow = get_bar_color(gauge, i, BAR_SEGMENTS, is_glow=True)
            draw_glow_rect(panel, core, rect, glow_color=glow)
        else:
            pygame.draw.rect(panel, DIM_SEGMENT, rect, border_radius=1)

    # Min/max labels under bar
    min_lbl = unit_font.render(str(int(gauge["min"])), True, glow_color)
    max_lbl = unit_font.render(str(int(gauge["max"])), True, glow_color)
    panel.blit(min_lbl, (BAR_X, BAR_Y + SEG_H + 8))
    panel.blit(max_lbl, (BAR_X + BAR_W - max_lbl.get_width(), BAR_Y + SEG_H + 8))

    # Scanlines
    panel.blit(gauge_scanline, (0, 0))

    surface.blit(panel, (gx, gy))


# ── Main Loop ──
clock = pygame.time.Clock()
running = True
sim_time = 0.0
actual_win_w, actual_win_h = WIN_W, WIN_H

print("Z32 Strip Gauges running  |  Q = quit")

try:
    while running:
        dt = clock.tick(60) / 1000.0
        sim_time += dt

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.VIDEORESIZE:
                actual_win_w, actual_win_h = event.w, event.h
                screen = pygame.display.set_mode((actual_win_w, actual_win_h), pygame.RESIZABLE)
            elif event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_ESCAPE, pygame.K_q):
                    running = False

        # Simulated sensor values (gentle wandering for demo)
        sim_targets[0] = 35 + 15 * math.sin(sim_time * 0.3) + 10 * math.sin(sim_time * 0.7)  # Oil: 20-60 PSI
        sim_targets[1] = 185 + 30 * math.sin(sim_time * 0.2) + 15 * math.sin(sim_time * 0.5)  # Temp: 140-230
        sim_targets[2] = 13.8 + 1.5 * math.sin(sim_time * 0.4) + 0.5 * math.sin(sim_time)     # Volt: 11.8-15.8
        sim_targets[3] = max(5, sim_targets[3] - 0.3 * dt)  # Fuel: slowly drains

        for i in range(4):
            sim_values[i] += (sim_targets[i] - sim_values[i]) * LERP

        # Draw
        canvas.fill(BLACK)

        for i, (gauge, pos) in enumerate(zip(GAUGES, GRID_POS)):
            draw_gauge(canvas, pos[0], pos[1], gauge, sim_values[i])

        # Scale to window
        scale = min(actual_win_w / WIN_W, actual_win_h / WIN_H)
        sw = int(WIN_W * scale)
        sh = int(WIN_H * scale)
        scaled = pygame.transform.smoothscale(canvas, (sw, sh))

        screen.fill(BLACK)
        screen.blit(scaled, ((actual_win_w - sw) // 2, (actual_win_h - sh) // 2))

        pygame.display.flip()

except KeyboardInterrupt:
    pass
except Exception as e:
    import traceback
    traceback.print_exc()
finally:
    pygame.quit()
    os._exit(0)
