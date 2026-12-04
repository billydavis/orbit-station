"""Soak test, fast phase: sends a new Claude reading to one screen over and over.

    python scripts/soak_readings.py orbit-station-xx.local --go
    python scripts/soak_readings.py orbit-station-xx.local --restore soak/readings-<time>/screen.json

Every 10 s for 4 hours (--every, --hours) it changes the four live readings of
the claudeUsage screen (screen 4, counting from 1). The screen's settings are
sent back exactly as they were, so nothing should be saved to flash. What the
screen showed first is kept in soak/readings-<time>/ (gitignored) and put back
at the end, on Ctrl+C or on a failure.

It stops without writing again if the screen isn't what it last sent: someone
else (Command Center, the web page) wrote to it, or the board restarted. Close
Command Center first. The PC is kept awake while it runs.
"""
import argparse
import ctypes
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

project = Path(__file__).resolve().parent.parent
LIVE = ("session", "week", "sessionResetsAt", "weekResetsAt")
MAX_FAILURES = 6  # in a row


class Stop(Exception):
    pass


def call(url, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data, {"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def keep_awake(on):
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if on else 0x80000000)


def settings(slot):
    """What to send back: not `changing`, which the board only reports."""
    return {k: v for k, v in slot["params"].items() if k != "changing"}


def readings(i):
    """Reading i: whole numbers, walking through every digit and time format."""
    now = int(time.time())
    return {
        "session": i * 7 % 100,
        "week": i * 3 % 100,
        "sessionResetsAt": now + (1 + i * 7 % 299) * 60,
        "weekResetsAt": now + (1 + i * 53 % 10079) * 60,
    }


def shows(slot, params):
    return slot["control"] == "claudeUsage" and settings(slot) == params


def restore(url, saved, ours):
    """Puts the saved readings back, unless the screen is no longer ours."""
    for attempt in range(5):
        try:
            slot = call(url)
            if ours is not None and not any(shows(slot, p) for p in ours):
                print("Not restored: the screen was changed by something else, or the board restarted.")
                return False
            call(url, {"control": saved["control"], "params": settings(saved)})
            if shows(call(url), settings(saved)):
                print("Restored.")
                return True
        except OSError as e:
            print(f"Restore attempt {attempt + 1}: {e}")
        time.sleep(2)
    print("NOT RESTORED: run again with --restore and the saved screen.json.")
    return False


def run(args, url):
    saved = call(url)
    if saved["control"] != "claudeUsage":
        raise SystemExit(f"Screen {args.screen} shows {saved['control']}, not claudeUsage: nothing was changed.")
    folder = project / "soak" / time.strftime("readings-%Y%m%d-%H%M%S")
    folder.mkdir(parents=True)
    (folder / "screen.json").write_text(json.dumps(saved, indent=1))
    print(f"Saved what screen {args.screen} shows in {folder / 'screen.json'}")

    base = settings(saved)
    current, pending = base, None  # pending: sent, but the answer never came
    total = max(1, round(args.hours * 3600 / args.every))
    sent = failures = in_a_row = 0
    keep_awake(True)
    try:
        with (folder / "log.csv").open("w", buffering=1) as log:
            log.write("time,number,result,ms\n")
            started = time.monotonic()
            for i in range(total):
                time.sleep(max(0, started + i * args.every - time.monotonic()))
                at = time.monotonic()
                try:
                    slot = call(url)
                    if pending is not None and shows(slot, pending):
                        current, pending = pending, None
                    if not shows(slot, current):
                        raise Stop("the screen isn't what was last sent (another app wrote to it, or the board restarted)")
                    pending = {**base, **readings(i)}
                    answer = call(url, {"control": "claudeUsage", "params": pending})
                    if not shows(answer, pending):
                        raise Stop(f"the board didn't take the reading: {answer}")
                    current, pending = pending, None
                    sent += 1
                    in_a_row = 0
                    result = "ok"
                except urllib.error.HTTPError as e:
                    raise Stop(f"the board refused: HTTP {e.code} {e.read()[:200]!r}")
                except (OSError, ValueError) as e:
                    failures += 1
                    in_a_row += 1
                    result = str(e).replace(",", ";")
                log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')},{i},{result},{(time.monotonic() - at) * 1000:.0f}\n")
                if i % 60 == 0:
                    print(f"{time.strftime('%H:%M:%S')}  {sent} sent of {total}, {failures} failed", flush=True)
                if in_a_row >= MAX_FAILURES:
                    raise Stop(f"{MAX_FAILURES} failures in a row: {result}")
        print("Finished.")
        ok = True
    except Stop as e:
        print(f"Stopped: {e}")
        ok = False
    except KeyboardInterrupt:
        print("Stopped by Ctrl+C.")
        ok = False
    finally:
        print(f"{sent} sent, {failures} failed")
        # A write that timed out may still have landed: accept it as ours.
        restored = restore(url, saved, [current] + ([pending] if pending is not None else []))
        keep_awake(False)
    return ok and restored


p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("host")
p.add_argument("--screen", type=int, default=4, choices=range(1, 6), help="counting from 1")
p.add_argument("--every", type=float, default=10, help="seconds between readings")
p.add_argument("--hours", type=float, default=4)
p.add_argument("--restore", type=Path, help="only put back a saved screen.json")
p.add_argument("--go", action="store_true", help="really write to the board")
args = p.parse_args()
if args.every < 1:
    p.error("--every must be at least 1")
url = f"http://{args.host}/orbit/api/v1/screens/{args.screen - 1}"
if args.restore:
    sys.exit(0 if restore(url, json.loads(args.restore.read_text()), None) else 1)
if not args.go:
    print(f"Would send {round(args.hours * 3600 / args.every)} readings to screen {args.screen}, one every "
          f"{args.every:g} s for {args.hours:g} h, at {url}\nFor example:")
    for i in range(3):
        print(f"  {readings(i)}")
    print("Nothing was sent. Add --go to run it.")
    sys.exit()
sys.exit(0 if run(args, url) else 1)
