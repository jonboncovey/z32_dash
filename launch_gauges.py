"""Launch the gauge windows: 3-gauge cluster + fuel gauge.

Usage:
    python launch_gauges.py          # both windows
    python launch_gauges.py trio     # just the 3-gauge cluster
    python launch_gauges.py fuel     # just the fuel gauge
"""
import subprocess
import sys
import os

DIR = os.path.dirname(__file__)
PYTHON = os.path.join(DIR, "venv", "bin", "python")

env = os.environ.copy()
env.setdefault("DISPLAY", ":0")

targets = sys.argv[1:] if len(sys.argv) > 1 else ["trio", "fuel"]

procs = []

if "trio" in targets:
    p = subprocess.Popen([PYTHON, os.path.join(DIR, "gauge_trio.py")], env=env)
    procs.append(("OIL/TEMP/VOLT", p))
    print(f"  Launched OIL/TEMP/VOLT cluster (PID {p.pid})")

if "fuel" in targets:
    p = subprocess.Popen([PYTHON, os.path.join(DIR, "gauge.py"), "fuel"], env=env)
    procs.append(("FUEL", p))
    print(f"  Launched FUEL gauge (PID {p.pid})")

print(f"\n{len(procs)} gauge window(s) launched. Press Ctrl+C to kill all.")

try:
    for _, p in procs:
        p.wait()
except KeyboardInterrupt:
    print("\nShutting down all gauges...")
    for name, p in procs:
        p.terminate()
    for _, p in procs:
        p.wait()
    print("All gauges closed.")
