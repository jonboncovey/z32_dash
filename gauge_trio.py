"""Three-gauge cluster: OIL / TEMP / VOLT — Z31 floating-bar style.

Each gauge is two thin vertical rails with a single thick horizontal
bar that slides up/down to show the current value. Numeric readout above.

Window is 3 x LILYGO S3 panels (720x536) at half size.
"""
import pygame
import sys
import time
import math
import os

pygame.init()

# ── Canvas: 3 LILYGO S3 panels side by side ──
PANEL_W = 240
PANEL_H = 536
CANVAS_W = PANEL_W * 3
CANVAS_H = PANEL_H
canvas = pygame.Surface((CANVAS_W, CANVAS_H))

screen = pygame.display.set_mode((CANVAS_W // 2, CANVAS_H // 2), pygame.RESIZABLE)
pygame.display.set_caption("Z32 – OIL / TEMP / VOLT")

# ── Colors (Z31 VFD) ──
BLACK = (0, 0, 0)
VFD_GREEN = (0, 255, 140)
VFD_GREEN_GLOW = (0, 90, 50)
VFD_RED = (255, 40, 40)
VFD_RED_GLOW = (100, 15, 15)
RAIL_COLOR = (0, 120, 70)
SCANLINE_COLOR = (0, 0, 0, 90)

# ── Fonts ──
FONT_PATH = os.path.join(os.path.dirname(__file__), "assets", "fonts", "DS-DIGII.TTF")
try:
    value_font = pygame.font.Font(FONT_PATH, 56)
except FileNotFoundError:
    value_font = pygame.font.Font(None, 56)

# ── Scanline overlay ──
scanline_surf = pygame.Surface((CANVAS_W, CANVAS_H), pygame.SRCALPHA)
for _y in range(0, CANVAS_H, 3):
    pygame.draw.line(scanline_surf, SCANLINE_COLOR, (0, _y), (CANVAS_W, _y), 1)

# ── Gauge definitions ──
GAUGES = [
    {"name": "OIL",  "min": 0,   "max": 80,  "good_lo": 20,  "good_hi": 65,   "fmt": "d"},
    {"name": "TEMP", "min": 100, "max": 260, "good_lo": 160, "good_hi": 220,   "fmt": "d"},
    {"name": "VOLT", "min": 8,   "max": 16,  "good_lo": 12,  "good_hi": 14.8,  "fmt": ".1f"},
]

# ── Rail / bar geometry (per panel) ──
RAIL_LEFT = 60
RAIL_RIGHT = PANEL_W - 60
RAIL_TOP = 90
RAIL_BOTTOM = PANEL_H - 40
RAIL_HEIGHT = RAIL_BOTTOM - RAIL_TOP
RAIL_THICKNESS = 4

BAR_THICKNESS = 22    # Height of the floating bar
BAR_OVERHANG = 6      # How far the bar extends past the rails (gap = rail inset minus this)

# ── Glow for the floating bar ──
GLOW_SIZE = 8
_glow_cache = {}


def draw_glow_rect(surface, color, rect, glow_color):
    key = (int(rect.width), int(rect.height), glow_color)
    if key not in _glow_cache:
        w, h = int(rect.width), int(rect.height)
        gs = pygame.Surface((w + GLOW_SIZE * 2, h + GLOW_SIZE * 2), pygame.SRCALPHA)
        for step in range(5):
            alpha = int(60 * (1 - step / 5))
            inflate = int((step / 5) * GLOW_SIZE * 2)
            r = pygame.Rect(GLOW_SIZE - inflate // 2, GLOW_SIZE - inflate // 2,
                            w + inflate, h + inflate)
            pygame.draw.rect(gs, (*glow_color, alpha), r)
        _glow_cache[key] = gs
    surface.blit(_glow_cache[key], (rect.x - GLOW_SIZE, rect.y - GLOW_SIZE))
    pygame.draw.rect(surface, color, rect)


def draw_gauge(surface, panel_x, gauge_def, value):
    val_range = gauge_def["max"] - gauge_def["min"]
    frac = max(0.0, min(1.0, (value - gauge_def["min"]) / val_range))

    # Value goes from bottom (min) to top (max)
    bar_y = RAIL_BOTTOM - frac * RAIL_HEIGHT - BAR_THICKNESS // 2
    bar_y = max(RAIL_TOP, min(RAIL_BOTTOM - BAR_THICKNESS, bar_y))

    in_danger = value < gauge_def["good_lo"] or value > gauge_def["good_hi"]
    bar_color = VFD_RED if in_danger else VFD_GREEN
    bar_glow = VFD_RED_GLOW if in_danger else VFD_GREEN_GLOW
    val_color = VFD_RED if in_danger else VFD_GREEN
    val_glow_c = VFD_RED_GLOW if in_danger else VFD_GREEN_GLOW

    # Numeric value (centered at top)
    if gauge_def["fmt"] == ".1f":
        val_str = f"{value:.1f}"
    else:
        val_str = f"{int(value)}"

    vc = value_font.render(val_str, True, val_color)
    vg = value_font.render(val_str, True, val_glow_c)
    vx = panel_x + (PANEL_W - vc.get_width()) // 2
    surface.blit(vg, (vx + 1, 18))
    surface.blit(vc, (vx, 17))

    # Two thin vertical rails
    left_rail_x = panel_x + RAIL_LEFT
    right_rail_x = panel_x + RAIL_RIGHT
    pygame.draw.line(surface, RAIL_COLOR, (left_rail_x, RAIL_TOP),
                     (left_rail_x, RAIL_BOTTOM), RAIL_THICKNESS)
    pygame.draw.line(surface, RAIL_COLOR, (right_rail_x, RAIL_TOP),
                     (right_rail_x, RAIL_BOTTOM), RAIL_THICKNESS)

    # Floating horizontal bar (sits between the rails with a gap)
    gap = 6  # px gap between rail inner edge and bar edge
    bar_rect = pygame.Rect(
        left_rail_x + RAIL_THICKNESS + gap,
        int(bar_y),
        (right_rail_x - left_rail_x) - RAIL_THICKNESS * 2 - gap * 2,
        BAR_THICKNESS,
    )
    draw_glow_rect(surface, bar_color, bar_rect, bar_glow)


# ── Simulation ──
sim_values = [40.0, 185.0, 13.8]
LERP = 0.08

SIM_FNS = [
    lambda t: 40 + 15 * math.sin(t * 0.3) + 10 * math.sin(t * 0.7),
    lambda t: 185 + 30 * math.sin(t * 0.2) + 15 * math.sin(t * 0.5),
    lambda t: 13.8 + 1.5 * math.sin(t * 0.4) + 0.5 * math.sin(t),
]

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

        for i in range(3):
            target = SIM_FNS[i](sim_time)
            target = max(GAUGES[i]["min"], min(GAUGES[i]["max"], target))
            sim_values[i] += (target - sim_values[i]) * LERP

        # ── Draw ──
        canvas.fill(BLACK)

        for i, g in enumerate(GAUGES):
            draw_gauge(canvas, i * PANEL_W, g, sim_values[i])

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
