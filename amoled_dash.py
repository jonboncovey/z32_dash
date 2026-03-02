import pygame
import sys
import time
import math
import select
import tty
import termios
import os

from dash_sim import (
    state as led_state, INDICATORS, BLINK_HZ, pixels,
    KEY_MAP, BLINKER_PAIR,
)


def read_key_ssh():
    """Non-blocking key read from the terminal (SSH friendly)."""
    if not sys.stdin.isatty():
        return None
    if select.select([sys.stdin], [], [], 0)[0]:
        ch = sys.stdin.read(1)
        if ch == "\x1b":
            seq = sys.stdin.read(2)
            if seq == "[A":
                return "UP"
            if seq == "[B":
                return "DOWN"
            if seq == "[D":
                return "LEFT"
            if seq == "[C":
                return "RIGHT"
            return "ESC"
        return ch.lower()
    return None


old_settings = None
if sys.stdin.isatty():
    old_settings = termios.tcgetattr(sys.stdin)
    tty.setcbreak(sys.stdin.fileno())

pygame.init()

# 5.5" AMOLED landscape: 1920x1080 is the native panel resolution.
# All drawing happens on this fixed canvas, then it's scaled to the window.
CANVAS_WIDTH = 1920
CANVAS_HEIGHT = 1080
canvas = pygame.Surface((CANVAS_WIDTH, CANVAS_HEIGHT))

win_w, win_h = 960, 540  # Initial window size (half native, easy to resize)
screen = pygame.display.set_mode((win_w, win_h), pygame.RESIZABLE)
pygame.display.set_caption("Z32 AMOLED Dash")

# ── Colors (VFD style) ──
BLACK = (0, 0, 0)
VFD_CYAN = (0, 255, 200)
VFD_CYAN_GLOW = (0, 100, 80)
VFD_RED = (255, 40, 40)
VFD_RED_GLOW = (100, 15, 15)
VFD_PEAK = (200, 255, 255)
DIM_SEGMENT = (15, 30, 25)
SCANLINE_COLOR = (0, 0, 0, 120)

# ── Fonts ──
FONT_PATH = os.path.join(os.path.dirname(__file__), "assets", "fonts", "DS-DIGII.TTF")
try:
    speed_font = pygame.font.Font(FONT_PATH, 320)
    rpm_num_font = pygame.font.Font(FONT_PATH, 180)
except FileNotFoundError:
    print("Warning: DS-DIGII.TTF not found, falling back to default font.")
    speed_font = pygame.font.Font(None, 280)
    rpm_num_font = pygame.font.Font(None, 140)

# ── RPM Bar Settings ──
TOTAL_SEGMENTS = 50
MAX_RPM = 8000
REDLINE_RPM = 7500
BAR_RED_RPM = 6500

BAR_X = 100
BAR_Y_BOTTOM = CANVAS_HEIGHT - 100
BAR_RIGHT = CANVAS_WIDTH - 60   # Right edge of the tach (near screen edge)
BAR_WIDTH = BAR_RIGHT - BAR_X
SEGMENT_GAP = 5
SEGMENT_WIDTH = (BAR_WIDTH - (TOTAL_SEGMENTS - 1) * SEGMENT_GAP) / TOTAL_SEGMENTS

# ── Physics / Animation ──
current_rpm = 0.0
target_rpm = 0.0
LERP_FACTOR = 0.12
REV_RATE = 4000       # RPM/sec when holding throttle
DECAY_RATE = 1500     # RPM/sec natural engine braking
rev_hold_timer = 0.0  # Keeps revving briefly after SSH key tap
REV_HOLD_DURATION = 0.4

peak_rpm = 0.0
peak_hold_timer = 0.0
PEAK_HOLD_TIME = 1.0


def get_segment_height(index):
    """Z31 tach profile: rises, holds a ~5-bar plateau, then slopes down.

    ── TWEAK THESE VALUES TO TASTE ──
      min_h      : height of the shortest bar (far left)
      max_h      : height of the tallest bar (at the plateau)
      plat_start : where the plateau begins (0.0 = left, 1.0 = right)
      plat_end   : where the plateau ends and dropoff begins
      dropoff    : how much it drops after plateau (fraction of max_h)
    """
    progress = index / (TOTAL_SEGMENTS - 1)
    min_h = 200
    max_h = 600
    plat_start = 0.70   # Plateau begins here
    plat_end = 0.86     # Plateau ends here (~8 bars wide at 50 total)
    dropoff = max_h * 0.12

    if progress <= plat_start:
        t = progress / plat_start
        h = min_h + (max_h - min_h) * (t ** 1.4)
    elif progress <= plat_end:
        t = (progress - plat_start) / (plat_end - plat_start)
        ripple = math.sin(t * math.pi) * 4
        h = max_h - 2 + ripple
    else:
        t = (progress - plat_end) / (1.0 - plat_end)
        h = max_h - dropoff * (t ** 1.5)

    return h


def get_segment_color(index, is_glow=False, is_peak=False):
    rpm_value = (index / TOTAL_SEGMENTS) * MAX_RPM
    if is_peak:
        return VFD_PEAK
    elif rpm_value >= BAR_RED_RPM:
        return VFD_RED_GLOW if is_glow else VFD_RED
    else:
        return VFD_CYAN_GLOW if is_glow else VFD_CYAN


# ── Pre-build scanline overlay (done once) ──
scanline_surf = pygame.Surface((CANVAS_WIDTH, CANVAS_HEIGHT), pygame.SRCALPHA)
for _y in range(0, CANVAS_HEIGHT, 4):
    pygame.draw.line(scanline_surf, SCANLINE_COLOR, (0, _y), (CANVAS_WIDTH, _y), 1)

# ── Pre-build glow textures (keyed by width, height, color) ──
_glow_cache = {}
GLOW_SIZE = 12


def draw_glow_rect(surface, color, rect, glow_color=None):
    if glow_color is None:
        glow_color = color

    key = (int(rect.width), int(rect.height), glow_color)
    if key not in _glow_cache:
        w, h = int(rect.width), int(rect.height)
        gs = pygame.Surface((w + GLOW_SIZE * 2, h + GLOW_SIZE * 2), pygame.SRCALPHA)
        for step in range(5):
            alpha = int(100 * (1 - step / 5))
            inflate = int((step / 5) * GLOW_SIZE * 2)
            r = pygame.Rect(GLOW_SIZE - inflate // 2, GLOW_SIZE - inflate // 2,
                            w + inflate, h + inflate)
            pygame.draw.rect(gs, (*glow_color, alpha), r, border_radius=3)
        _glow_cache[key] = gs

    surface.blit(_glow_cache[key], (rect.x - GLOW_SIZE, rect.y - GLOW_SIZE))
    pygame.draw.rect(surface, color, rect, border_radius=2)


# ── Main Loop ──
clock = pygame.time.Clock()
running = True
shift_light_active = False
shift_light_flash_timer = 0.0

print("Z32 AMOLED Dash running")
print("  UP/DOWN  = rev / brake       Q = quit")
print("  <- / ->  = blinkers          D = door   S = seatbelt")
print("  F = low fuel   C = check eng O = oil    H = high beam")
print("  B = battery    K = brake     W = coolant P = parking")

try:
    while running:
        dt = clock.tick(60) / 1000.0

        # ── Events (pygame side, for physical keyboard on the Pi) ──
        revving = False
        braking = False

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.VIDEORESIZE:
                win_w, win_h = event.w, event.h
                screen = pygame.display.set_mode((win_w, win_h), pygame.RESIZABLE)
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False

        # Held-key continuous rev (physical keyboard attached to Pi)
        keys = pygame.key.get_pressed()
        if keys[pygame.K_UP]:
            revving = True
        elif keys[pygame.K_DOWN]:
            braking = True

        # ── Events (SSH terminal side) ──
        ssh_key = read_key_ssh()
        if ssh_key == "UP":
            revving = True
            rev_hold_timer = REV_HOLD_DURATION
        elif ssh_key == "DOWN":
            braking = True
            rev_hold_timer = 0.0
        elif ssh_key in ("ESC", "q"):
            running = False
        elif ssh_key == "LEFT":
            led_state["left_blinker"] = not led_state["left_blinker"]
            if led_state["left_blinker"]:
                led_state["right_blinker"] = False
        elif ssh_key == "RIGHT":
            led_state["right_blinker"] = not led_state["right_blinker"]
            if led_state["right_blinker"]:
                led_state["left_blinker"] = False
        elif ssh_key and ssh_key in KEY_MAP:
            name = KEY_MAP[ssh_key]
            led_state[name] = not led_state[name]
            if name in BLINKER_PAIR and led_state[name]:
                led_state[BLINKER_PAIR[name]] = False

        # SSH taps keep revving for a short duration so it feels smooth
        if rev_hold_timer > 0:
            revving = True
            rev_hold_timer -= dt

        # ── Physics ──
        if revving:
            target_rpm = min(target_rpm + REV_RATE * dt, MAX_RPM)
        elif braking:
            target_rpm = max(target_rpm - REV_RATE * dt, 0)
        else:
            target_rpm = max(target_rpm - DECAY_RATE * dt, 0)

        current_rpm += (target_rpm - current_rpm) * LERP_FACTOR

        if current_rpm > peak_rpm:
            peak_rpm = current_rpm
            peak_hold_timer = PEAK_HOLD_TIME
        else:
            peak_hold_timer -= dt
            if peak_hold_timer <= 0:
                peak_rpm = max(current_rpm, peak_rpm - 100)

        active_segments = int((current_rpm / MAX_RPM) * TOTAL_SEGMENTS)
        peak_segment = min(int((peak_rpm / MAX_RPM) * TOTAL_SEGMENTS), TOTAL_SEGMENTS - 1)

        # ── LED shift-light logic ──
        if current_rpm >= REDLINE_RPM:
            shift_light_active = True
            shift_light_flash_timer += dt
            if shift_light_flash_timer % 0.2 < 0.1:
                pixels.fill((255, 0, 0))
            else:
                pixels.fill((0, 0, 0))
            pixels.show()
        else:
            if shift_light_active:
                shift_light_active = False
                shift_light_flash_timer = 0.0
            pixels.fill((0, 0, 0))
            b_on = (int(time.time() * BLINK_HZ) % 2) == 0
            for name, info in INDICATORS.items():
                if not led_state[name]:
                    continue
                if info["flash"] and not b_on:
                    continue
                for led in info["leds"]:
                    pixels[led] = info["color"]
            pixels.show()

        # ── Drawing (all onto fixed-size canvas) ──
        canvas.fill(BLACK)

        # Speed (top-left, big digits)
        speed = int((current_rpm / MAX_RPM) * 140)
        speed_str = f"{speed}"

        speed_glow = speed_font.render(speed_str, True, VFD_CYAN_GLOW)
        speed_core = speed_font.render(speed_str, True, VFD_CYAN)
        sx = 120
        sy = 40
        canvas.blit(speed_glow, (sx + 2, sy + 2))
        canvas.blit(speed_core, (sx, sy))

        # Numeric RPM (below speed, smaller digits)
        num_rpm = int(current_rpm / 100)
        rpm_str = f"{num_rpm}"

        rpm_glow = rpm_num_font.render(rpm_str, True, VFD_CYAN_GLOW)
        rpm_core = rpm_num_font.render(rpm_str, True, VFD_CYAN)
        rx = 120
        ry = 420
        canvas.blit(rpm_glow, (rx + 2, ry + 2))
        canvas.blit(rpm_core, (rx, ry))

        # Bar tachometer
        for i in range(TOTAL_SEGMENTS):
            seg_x = BAR_X + i * (SEGMENT_WIDTH + SEGMENT_GAP)
            seg_h = get_segment_height(i)
            seg_y = BAR_Y_BOTTOM - seg_h
            rect = pygame.Rect(int(seg_x), int(seg_y), int(SEGMENT_WIDTH), int(seg_h))

            is_peak = (i == peak_segment and peak_segment > 0 and i >= active_segments)

            if i < active_segments or is_peak:
                core_color = get_segment_color(i, is_glow=False, is_peak=is_peak)
                glow_color = get_segment_color(i, is_glow=True, is_peak=is_peak)
                draw_glow_rect(canvas, core_color, rect, glow_color=glow_color)
            else:
                pygame.draw.rect(canvas, DIM_SEGMENT, rect, border_radius=2)

        # Scanlines
        canvas.blit(scanline_surf, (0, 0))

        # ── Scale canvas to window (letterboxed to maintain aspect ratio) ──
        scale = min(win_w / CANVAS_WIDTH, win_h / CANVAS_HEIGHT)
        scaled_w = int(CANVAS_WIDTH * scale)
        scaled_h = int(CANVAS_HEIGHT * scale)
        scaled = pygame.transform.smoothscale(canvas, (scaled_w, scaled_h))

        screen.fill(BLACK)
        screen.blit(scaled, ((win_w - scaled_w) // 2, (win_h - scaled_h) // 2))

        pygame.display.flip()

except KeyboardInterrupt:
    pass
except Exception as e:
    import traceback
    traceback.print_exc()
finally:
    try:
        pixels.fill((0, 0, 0))
        pixels.show()
        pixels.deinit()
    except Exception:
        pass
    if old_settings is not None and sys.stdin.isatty():
        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, old_settings)
    pygame.quit()
    os._exit(0)
