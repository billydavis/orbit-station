"""Fetches a soak test's record from the board and says who holds internal RAM.

    python scripts/soak_report.py orbit-station-xx.local
    python scripts/soak_report.py --saved soak/20261201-070000

Needs the s3-soak build on the board (src/soak/Soak.h). The raw record is kept
in soak/<time>/ (gitignored), so it can be read again later with --saved. Call
stacks are decoded with the ELF in builds/ that matches the board's.
"""
import argparse
import json
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

project = Path(__file__).resolve().parent.parent
ADDR2LINE = Path.home() / ".platformio/packages/toolchain-xtensa-esp32s3/bin/xtensa-esp32s3-elf-addr2line"
PARTS = {
    "soak.json": "/api/v1/soak",
    "system.json": "/api/v1/system",
    "log.json": "/api/v1/log",
    "samples.txt": "/api/v1/soak/samples",
    "sites.txt": "/api/v1/soak/sites",
    "blocks.txt": "/api/v1/soak/blocks",
}


def fetch(host):
    folder = project / "soak" / time.strftime("%Y%m%d-%H%M%S")
    folder.mkdir(parents=True)
    for name, path in PARTS.items():
        with urllib.request.urlopen(f"http://{host}{path}", timeout=60) as r:
            (folder / name).write_bytes(r.read())
    return folder


def find_elf(sha, folder):
    """The ELF the board runs, kept with the record in case builds/ is pruned."""
    kept = folder / "firmware.elf"
    if kept.exists():
        return kept
    for z in sorted((project / "builds").glob("*.zip"), reverse=True):
        with zipfile.ZipFile(z) as f:
            meta = json.loads(f.read("build.json"))
            if (meta.get("elfSha256") or "").startswith(sha):
                kept.write_bytes(f.read("firmware.elf"))
                return kept
    return None


def decode(addresses, elf):
    """{address: "function (file:line)"}"""
    tool = next((p for p in (ADDR2LINE, ADDR2LINE.with_suffix(".exe")) if p.exists()), None)
    if not elf or not tool or not addresses:
        return {}
    out = {}
    addresses = sorted(addresses)
    for i in range(0, len(addresses), 300):
        part = addresses[i : i + 300]
        lines = subprocess.run(
            [str(tool), "-fCe", str(elf), *[hex(a) for a in part]], capture_output=True, text=True, check=True
        ).stdout.splitlines()
        for a, fn, at in zip(part, lines[0::2], lines[1::2]):
            place = at.replace("\\", "/").rsplit("/", 1)[-1].split(" (")[0]
            out[a] = fn.split("(")[0] + (f" ({place})" if not place.startswith("?") else "")
    return out


# The heap's own functions: in every stack, and they say nothing.
PLUMBING = ("heap_caps_", "malloc", "calloc", "realloc", "_malloc_r", "_calloc_r", "_realloc_r", "operator new",
            "__wrap_multi_heap", "multi_heap", "pvPortMalloc", "soak::")


def stack(pcs, names):
    out = [names.get(a, hex(a)) for a in pcs]
    while len(out) > 1 and out[0].startswith(PLUMBING):
        out.pop(0)
    return " < ".join(out[:6])


def rows(path):
    return [line.split() for line in path.read_text().splitlines()[1:] if line.strip()]


def site_rows(path):
    for r in rows(path):
        # A task name can have spaces in it; the stack starts at the first 0x.
        at = next((i for i, x in enumerate(r) if x.startswith("0x")), len(r))
        yield [int(x) for x in r[:4]], " ".join(r[4:at]), [int(x, 16) for x in r[at:]]


def report(folder):
    status = json.loads((folder / "soak.json").read_text())
    system = json.loads((folder / "system.json").read_text())
    samples = [[int(x) for x in r] for r in rows(folder / "samples.txt")]
    sites = list(site_rows(folder / "sites.txt"))
    before = status.get("beforeRestart", {})

    wanted = {a for _, _, pcs in sites for a in pcs}
    for s in status["steps"] + before.get("steps", []):
        wanted |= {a for i in s["items"] for a in i["stack"]}
    wanted |= {a for i in before.get("sites", []) for a in i["stack"]}
    elf = find_elf(status["elfSha"], folder)
    if not elf:
        print(f"No build in builds/ matches {status['elfSha']}: addresses aren't decoded\n")
    names = decode(wanted, elf)

    print(f"Up {status['uptimeSeconds'] / 3600:.1f} h; last restart: {system.get('lastRestart')} {system.get('lastRestartDetail', '')}")
    print(f"{status['samples']} samples, {status['traced']} internal allocations traced, {status['missed']} missed\n")

    print("  hours    free  largest  lowest-largest  allocations  art shown")
    every = max(1, len(samples) // 24)
    for i in range(0, len(samples), every):
        part = samples[i : i + every]
        low = [s[4] for s in part if s[4] >= 0]
        mid = lambda k: sorted(s[k] for s in part)[len(part) // 2]
        print(f"{part[0][0] / 3600:7.2f} {mid(1):7} {mid(2):8} {min(low) if low else 0:15} {mid(6):12} {part[-1][7]:10}")

    def show_steps(steps):
        for s in steps:
            print(f"  at {s['uptime'] / 3600:.2f} h: {s['from']} -> {s['to']}")
            for i in s["items"]:
                when = f", held since {i['allocatedAt'] / 3600:.2f} h" if "allocatedAt" in i else ""
                print(f"    {i['size']:6} bytes by {i['task']}{when}: {stack(i['stack'], names)}")

    print("\nWhat sat where the largest block was, each time it shrank:")
    show_steps(status["steps"])
    if not status["steps"]:
        print("  (it never did)")

    print("\nInternal RAM held, by who asked for it (bytes, count, newest):")
    for (count, size, _, newest), task, pcs in sites[:30]:
        print(f"  {size:7} {count:5}  {newest / 3600:6.2f} h  {task}: {stack(pcs, names)}")

    if before:
        print("\nBefore the restart:")
        for s in before["samples"]:
            print(f"  {s[0] / 3600:6.2f} h  free {s[1]}  largest {s[2]}")
        show_steps(before["steps"])
        for i in before["sites"]:
            print(f"  {i['size']:7} {i['count']:5}  {i['task']}: {stack(i['stack'], names)}")


p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("host", nargs="?")
p.add_argument("--saved", type=Path, help="read a record fetched earlier")
args = p.parse_args()
if not args.host and not args.saved:
    p.error("give the board's address, or --saved")
sys.stdout.reconfigure(encoding="utf-8")
where = args.saved or fetch(args.host)
print(f"Record: {where}\n")
report(where)
