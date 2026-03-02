import board
import neopixel
import time
import sys
import tty
import termios
import select

NUM_PIXELS = 14
pixels = neopixel.NeoPixel(board.D18, NUM_PIXELS, brightness=0.2, auto_write=False)

state = {
    "left_blinker": False,
    "right_blinker": False,
    "door_open": False,
    "seatbelt": False,
    "low_fuel": False,
    "check_engine": False,
    "oil_pressure": False,
    "high_beam": False,
    "battery": False,
    "brake": False,
    "coolant_temp": False,
    "parking": False,
}

# Matches the real Z31 warning bar order (left to right):
#   0,1   Left turn signal   Green  flash
#   2     Door open          Amber  solid
#   3     Seatbelt           Red    solid
#   4     Low fuel           Amber  solid
#   5     Check engine       Amber  solid
#   6     Oil pressure       Red    solid
#   7     High beam          Blue   solid
#   8     Battery / charge   Red    solid
#   9     Brake              Red    solid
#   10    Coolant temp       Red    solid
#   11    Parking lights     Green  solid
#   12,13 Right turn signal  Green  flash

INDICATORS = {
    "left_blinker":  {"leds": [0, 1],   "color": (0, 255, 0),   "flash": True},
    "door_open":     {"leds": [2],      "color": (255, 80, 0),  "flash": False},
    "seatbelt":      {"leds": [3],      "color": (255, 0, 0),   "flash": False},
    "low_fuel":      {"leds": [4],      "color": (255, 80, 0),  "flash": False},
    "check_engine":  {"leds": [5],      "color": (255, 80, 0),  "flash": False},
    "oil_pressure":  {"leds": [6],      "color": (255, 0, 0),   "flash": False},
    "high_beam":     {"leds": [7],      "color": (0, 0, 255),   "flash": False},
    "battery":       {"leds": [8],      "color": (255, 0, 0),   "flash": False},
    "brake":         {"leds": [9],      "color": (255, 0, 0),   "flash": False},
    "coolant_temp":  {"leds": [10],     "color": (255, 0, 0),   "flash": False},
    "parking":       {"leds": [11],     "color": (0, 255, 0),   "flash": False},
    "right_blinker": {"leds": [12, 13], "color": (0, 255, 0),   "flash": True},
}

BLINK_HZ = 2

KEY_MAP = {
    "LEFT":  "left_blinker",
    "RIGHT": "right_blinker",
    "d":     "door_open",
    "s":     "seatbelt",
    "f":     "low_fuel",
    "c":     "check_engine",
    "o":     "oil_pressure",
    "h":     "high_beam",
    "b":     "battery",
    "k":     "brake",
    "w":     "coolant_temp",
    "p":     "parking",
}

BLINKER_PAIR = {"left_blinker": "right_blinker", "right_blinker": "left_blinker"}


def read_key():
    """Non-blocking key read from the terminal (no X11 required)."""
    if select.select([sys.stdin], [], [], 0)[0]:
        ch = sys.stdin.read(1)
        if ch == "\x1b":
            seq = sys.stdin.read(2)
            if seq == "[D":
                return "LEFT"
            if seq == "[C":
                return "RIGHT"
            return None
        return ch.lower()
    return None


if __name__ == "__main__":
    old_settings = termios.tcgetattr(sys.stdin)

    print("Z31 DIGITAL DASH WARNING BAR — SIMULATION")
    print("  <- / ->  Blinkers        B  Battery")
    print("  D  Door open             K  Brake")
    print("  S  Seatbelt              W  Coolant temp")
    print("  F  Low fuel              P  Parking lights")
    print("  C  Check engine          H  High beam")
    print("  O  Oil pressure          Ctrl-C  Quit\n")

    try:
        tty.setcbreak(sys.stdin.fileno())

        while True:
            key = read_key()
            if key and key in KEY_MAP:
                name = KEY_MAP[key]
                state[name] = not state[name]
                if name in BLINKER_PAIR and state[name]:
                    state[BLINKER_PAIR[name]] = False

            pixels.fill((0, 0, 0))
            blinker_on = (int(time.time() * BLINK_HZ) % 2) == 0

            for name, info in INDICATORS.items():
                if not state[name]:
                    continue
                if info["flash"] and not blinker_on:
                    continue
                for led in info["leds"]:
                    pixels[led] = info["color"]

            pixels.show()
            time.sleep(0.05)
    finally:
        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, old_settings)
        pixels.fill((0, 0, 0))
        pixels.show()
        print("\nLEDs off — exiting cleanly.")
