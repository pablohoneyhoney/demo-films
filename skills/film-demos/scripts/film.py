#!/usr/bin/env python3
"""Films a demo script: a web page or a Mac app, played by its driver and
filmed by the Demo Films helper, cut to the take, the whole window or page
kept, encoded at 1080p, with a contact sheet to check it by.

  film.py <script> [--out DIR] [--name NAME] [--max-mb N] [--keep-master]
  film.py doctor          builds the helper and asks for its two grants
  film.py names <bundle id>   what an open app's window and menus are named
  film.py sheet <film.mp4> [--frames 12]

The Mac must be left alone while it films: the app driver moves the real
pointer, and keys go to the window in front.
"""
import argparse
import glob
import hashlib
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
SUPPORT = os.path.expanduser("~/Library/Application Support/demo-films")
HELPER = os.path.join(SUPPORT, "Demo Films.app")
NODE = os.path.expanduser("~/Library/Caches/demo-films/node")
MAX_SECONDS = 600


def say(s):
    print(s, flush=True)


def die(s, code=1):
    say(s)
    sys.exit(code)


def need(tool):
    if not shutil.which(tool):
        die(f"{tool} is missing: brew install {'node' if tool == 'node' else 'ffmpeg'}")


# The helper

def build_helper():
    """The helper app, built again only when its source changes: a new
    build is a new app to macOS, and its grants would have to be given
    again."""
    src = os.path.join(SKILL, "helper", "DemoFilms.swift")
    digest = hashlib.sha256(open(src, "rb").read()).hexdigest()[:16]
    stamp = os.path.join(HELPER, "Contents", "Resources", "source.sha")
    if os.path.exists(stamp) and open(stamp).read().strip() == digest:
        return
    say("building the Demo Films helper (its grants must be given again after a rebuild)")
    macos = os.path.join(HELPER, "Contents", "MacOS")
    os.makedirs(macos, exist_ok=True)
    os.makedirs(os.path.dirname(stamp), exist_ok=True)
    r = subprocess.run(["swiftc", "-O", "-swift-version", "5", "-suppress-warnings", src, "-o", os.path.join(macos, "demofilms")],
                       capture_output=True, text=True)
    if r.returncode:
        die("the helper did not build:\n" + r.stderr[-4000:])
    with open(os.path.join(HELPER, "Contents", "Info.plist"), "wb") as f:
        plistlib.dump({
            "CFBundleExecutable": "demofilms",
            "CFBundleIdentifier": "dev.demo-films.helper",
            "CFBundleName": "Demo Films",
            "CFBundlePackageType": "APPL",
            "CFBundleShortVersionString": "1.0",
            "LSUIElement": True,
            "NSScreenCaptureUsageDescription": "Films the window a demo script plays in.",
        }, f)
    subprocess.run(["codesign", "--force", "--sign", "-", HELPER], capture_output=True)
    open(stamp, "w").write(digest)


def helper(*args):
    """The helper started as an app of its own, so the grants are its own
    and not the terminal's."""
    subprocess.run(["open", "-n", "-g", HELPER, "--args", *args], check=True)


def node_ready():
    need("node")
    if os.path.exists(os.path.join(NODE, "node_modules", "playwright-core")):
        return
    say("installing playwright-core for the web driver")
    os.makedirs(NODE, exist_ok=True)
    if not os.path.exists(os.path.join(NODE, "package.json")):
        open(os.path.join(NODE, "package.json"), "w").write('{"private": true}\n')
    r = subprocess.run(["npm", "install", "--silent", "--prefix", NODE, "playwright-core"], capture_output=True, text=True)
    if r.returncode:
        die("npm could not install playwright-core:\n" + r.stderr[-2000:])


# Logs

def read(path):
    try:
        return open(path).read()
    except OSError:
        return ""


def wait_for(path, pattern, seconds, also=None):
    """The first line of a log matching `pattern`, waiting for it; a line
    matching `also` (a failure) ends the wait too."""
    end = time.time() + seconds
    while time.time() < end:
        text = read(path)
        for line in text.splitlines():
            if re.match(pattern, line) or (also and re.match(also, line)):
                return line
        time.sleep(0.1)
    return None


def headers(script):
    out = {}
    for line in open(script).read().splitlines()[:5000]:
        line = line.strip()
        if line.startswith("#!"):
            parts = line[2:].split(None, 1)
            if parts:
                out.setdefault(parts[0], []).append(parts[1].strip() if len(parts) > 1 else "")
    return out


# Frames

def frame_gray(mov, t, x, y, w, h):
    """One frame's region, in grey, as rows of bytes."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", mov, "-frames:v", "1",
                        "-vf", f"crop={w}:{h}:{x}:{y},format=gray", "-f", "rawvideo", "-"], capture_output=True)
    data = r.stdout
    return [data[i * w:(i + 1) * w] for i in range(h)] if len(data) >= w * h else None


def frame_rgb(mov, t, x, y):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", mov, "-frames:v", "1",
                        "-vf", f"crop=1:1:{x}:{y},format=rgb24", "-f", "rawvideo", "-"], capture_output=True)
    return r.stdout[:3].hex() if len(r.stdout) >= 3 else "000000"


def corner_radius(mov, t, cx, cy, cw, ch):
    """The window's corner radius in pixels, read off its bottom left
    corner: outside the window the film is black, and the black reaches in
    along the diagonal by 0.29 of the radius."""
    n = min(160, cw, ch)
    rows = frame_gray(mov, t, cx, cy + ch - n, n, n)
    if not rows:
        return 0
    k = 0
    while k < n and rows[n - 1 - k][k] < 12:
        k += 1
    return 0 if k == 0 else min(round(k / 0.2929) + 2, 140)


# The cut

def encode(work, out_mp4, frame_mode, fill, max_mb, tail):
    mov = os.path.join(work, "film.mov")
    rec = read(mov + ".log")
    play = read(os.path.join(work, "play.log"))
    m = re.search(r"^recording (\d+)x(\d+) scale ([0-9.]+)", rec, re.M)
    first = re.search(r"^first-frame ([0-9.]+)", rec, re.M)
    roll = re.search(r"^roll ([0-9.]+)", play, re.M)
    end = re.search(r"^end ([0-9.]+)", play, re.M)
    if not (m and first and roll and end):
        die("the take is missing its start or end; logs in " + work)
    dw, dh, scale = int(m.group(1)), int(m.group(2)), float(m.group(3))
    t0, t_roll, t_end = float(first.group(1)), float(roll.group(1)), float(end.group(1))
    # The window as it stood at the end of the take.
    windows = [tuple(map(float, l.split()[1:])) for l in rec.splitlines() if l.startswith("window ")]
    before = [w for w in windows if w[0] <= t_end] or windows
    if not before:
        die("the recorder never saw the window")
    _, x, y, w, h = before[-1]
    if frame_mode == "page":
        r = re.search(r"inner=(\d+) (\d+) outer=(\d+) (\d+)", play)
        iw, ih, ow, oh = map(int, r.groups())
        # The page sits at the foot of the window, under the browser's bar.
        x, y, w, h = x + (w - iw) / 2, y + h - ih, iw, ih
    cx, cy = max(round(x * scale), 0), max(round(y * scale), 0)
    cw, ch = min(round(w * scale), dw - cx) // 2 * 2, min(round(h * scale), dh - cy) // 2 * 2
    start, stop = max(t_roll - t0, 0), t_end - t0 + tail
    radius = corner_radius(mov, start + 0.2, cx, cy, cw, ch)
    if not fill:
        # The colour just inside the bottom left corner, where the window's
        # own background usually shows.
        inset = max(radius, 6)
        fill = frame_rgb(mov, start + 0.2, cx + inset, cy + ch - 1 - inset)
    f = min(1920 / cw, 1080 / ch)
    sw, sh = round(cw * f) // 2 * 2, round(ch * f) // 2 * 2
    r_out = radius * f
    graph = f"[0:v]crop={cw}:{ch}:{cx}:{cy},scale={sw}:{sh}:flags=lanczos"
    inputs = ["-ss", f"{start:.3f}", "-to", f"{stop:.3f}", "-i", mov]
    if radius:
        # What lies outside the rounded corners filmed black: a mask of the
        # fill colour over it. A page's top corners are square (the
        # browser's bar is above them).
        top = "clip(Y,R,H-1-R)" if frame_mode == "window" else "clip(Y,0,H-1-R)"
        alpha = f"clip((hypot(X-clip(X,R,W-1-R),Y-{top})-R+0.5)*255,0,255)".replace("R", f"{r_out:.2f}")
        rgb = [int(fill[i:i + 2], 16) for i in (0, 2, 4)]
        mask = os.path.join(work, "corners.png")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x{fill}:s={sw}x{sh},format=rgba",
                        "-vf", f"geq=r={rgb[0]}:g={rgb[1]}:b={rgb[2]}:a='{alpha}'", "-frames:v", "1", mask], check=True)
        inputs += ["-i", mask]
        graph += "[w];[w][1:v]overlay=0:0"
    graph += f",pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x{fill},fps=60,format=yuv420p"
    for crf in (12, 15, 18, 21, 24):
        subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, "-c:v", "libx264", "-crf", str(crf),
                        "-preset", "slow", "-tune", "stillimage", "-profile:v", "high", "-level", "4.2",
                        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
                        "-movflags", "+faststart", "-an", out_mp4], check=True)
        mb = os.path.getsize(out_mp4) / 1e6
        if not max_mb or mb <= max_mb:
            break
        say(f"{mb:.1f} MB at crf {crf}, over {max_mb} MB: again, smaller")
    say(f"cut {start:.2f}s to {stop:.2f}s, {cw}x{ch} px from the window, corner {radius} px, fill #{fill}")
    return crf


def sheet(mp4, frames=12):
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", mp4],
                               capture_output=True, text=True).stdout.strip() or 0)
    if dur <= 0:
        die(f"cannot read {mp4}")
    frames = max(4, min(frames, 24))
    cols = 4
    rows = -(-frames // cols)
    out = os.path.splitext(mp4)[0] + " sheet.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", mp4, "-vf",
                    f"fps={frames}/{dur:.3f},scale=480:-2,tile={cols}x{rows}:padding=4",
                    "-frames:v", "1", out], check=True)
    return out


# The take

def film(a):
    script = os.path.abspath(a.script)
    if not os.path.isfile(script):
        die(f"no script {script}", 2)
    need("ffmpeg")
    h = headers(script)
    kind = "web" if "url" in h else "app" if "app" in h else "driver" if "driver" in h else None
    if not kind:
        die("the script needs a `#! url`, `#! app` or `#! driver` line", 2)
    build_helper()
    if kind == "web":
        node_ready()
    seconds = min(float((h.get("max") or ["180"])[0]), MAX_SECONDS)
    tail = min(float((h.get("tail") or ["1.2"])[0]), 10)
    frame_mode = (h.get("frame") or ["page" if kind == "web" else "window"])[0]
    fill = (h.get("fill") or [""])[0].lstrip("#").lower() or None
    name = a.name or os.path.splitext(os.path.basename(script))[0]
    out_dir = os.path.expanduser(a.out or "~/Movies/Demo Films")
    os.makedirs(out_dir, exist_ok=True)
    out_mp4 = os.path.join(out_dir, name + ".mp4")

    # The last take's work folder goes (its master runs to gigabytes):
    # only this script's own, each marked by its take.txt.
    tmp = tempfile.gettempdir()
    for old in glob.glob(os.path.join(tmp, "demo-films.*")):
        if os.path.exists(os.path.join(old, "take.txt")):
            shutil.rmtree(old, ignore_errors=True)
    work = tempfile.mkdtemp(prefix="demo-films.", dir=tmp)
    open(os.path.join(work, "take.txt"), "w").write(script + "\n")
    playlog = os.path.join(work, "play.log")
    mov = os.path.join(work, "film.mov")

    say(f"filming {name} ({kind}); leave the Mac alone until it says done")
    proc = None
    if kind == "web":
        proc = subprocess.Popen(["node", os.path.join(HERE, "web.mjs"), script, "--log", playlog],
                                stdout=subprocess.DEVNULL, stderr=open(os.path.join(work, "web.err"), "w"))
    elif kind == "app":
        helper("play", script, "--log", playlog)
    else:
        env = dict(os.environ, FILM_LOG=playlog, FILM_SCRIPT=script)
        proc = subprocess.Popen(h["driver"][0], shell=True, env=env, cwd=os.path.dirname(script))
    ready = wait_for(playlog, r"ready ", 120, also=r"failed")
    if not ready or ready.startswith("failed"):
        err = read(os.path.join(work, "web.err"))[-1500:]
        die((ready or "the driver never got ready") + ("\n" + err if err else ""))
    pid = re.search(r"pid=(\d+)", ready).group(1)

    keep = []
    for k in (h.get("keep") or [])[:4]:
        keep += ["--keep", k]
    cursor = ["--cursor"] if (h.get("cursor") or ["on" if kind == "app" else "off"])[0] == "on" else []
    helper("record", "--out", mov, "--pid", pid, "--max", str(int(seconds) + 30), *keep, *cursor)
    started = wait_for(mov + ".log", r"first-frame ", 30, also=r"error")
    if not started or started.startswith("error"):
        open(playlog + ".go", "w").close()
        open(playlog + ".close", "w").close()
        die((started or "the recorder never started") + "\nIs Screen Recording granted to this build of Demo Films? Run: film.py doctor")
    time.sleep(0.5)
    open(playlog + ".go", "w").close()
    ended = wait_for(playlog, r"end ", seconds, also=r"failed")
    time.sleep(tail + 0.3)
    open(mov + ".stop", "w").close()
    wait_for(mov + ".log", r"frames ", 60, also=r"error")
    open(playlog + ".close", "w").close()
    if proc:
        try:
            proc.wait(30)
        except subprocess.TimeoutExpired:
            proc.kill()
    else:
        wait_for(playlog, r"done", 30, also=r"failed")
    if not ended or ended.startswith("failed"):
        die(ended or f"the take ran past {seconds:.0f} seconds (raise `#! max`)")

    crf = encode(work, out_mp4, frame_mode, fill, a.max_mb, tail)
    png = sheet(out_mp4)
    mb = os.path.getsize(out_mp4) / 1e6
    say(f"done: {out_mp4} ({mb:.1f} MB, crf {crf})")
    say(f"sheet: {png}")
    if a.keep_master:
        say(f"master: {mov}")
    else:
        os.remove(mov)


def doctor():
    need("ffmpeg")
    build_helper()
    log = os.path.join(tempfile.gettempdir(), "demo-films-check.log")
    if os.path.exists(log):
        os.remove(log)
    helper("check", "--ask", "--log", log)
    line = wait_for(log, r"screen=", 20) or "no answer from the helper"
    say(f"helper: {HELPER}\n{line}")
    if "=no" in line:
        say("If Demo Films is already on in System Settings, that switch belongs to an earlier build of the helper:\n"
            "select it, remove it with the minus button, run doctor again, and turn on the new one.")
    if "screen=no" in line:
        say("Screen Recording: System Settings > Privacy & Security > Screen & System Audio Recording, turn on Demo Films")
        subprocess.run(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"])
    if "accessibility=no" in line:
        say("Accessibility (app scripts only): System Settings > Privacy & Security > Accessibility, turn on Demo Films")
        subprocess.run(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"])
    say("node: " + (shutil.which("node") or "missing (web scripts need it: brew install node)"))


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "doctor":
        return doctor()
    if len(sys.argv) > 2 and sys.argv[1] == "names":
        build_helper()
        log = os.path.join(tempfile.gettempdir(), "demo-films-names.log")
        if os.path.exists(log):
            os.remove(log)
        helper("names", sys.argv[2], "--log", log)
        wait_for(log, r"done|failed", 30)
        return say(read(log))
    if len(sys.argv) > 1 and sys.argv[1] == "sheet":
        p = argparse.ArgumentParser(prog="film.py sheet")
        p.add_argument("cmd")
        p.add_argument("mp4")
        p.add_argument("--frames", type=int, default=12)
        a = p.parse_args()
        return say(sheet(os.path.abspath(a.mp4), a.frames))
    p = argparse.ArgumentParser(prog="film.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("script")
    p.add_argument("--out", help="folder for the film (default ~/Movies/Demo Films)")
    p.add_argument("--name", help="file name, without .mp4 (default: the script's)")
    p.add_argument("--max-mb", type=float, help="encode again, smaller, until the film is under this size")
    p.add_argument("--keep-master", action="store_true", help="keep the full-resolution ProRes master")
    film(p.parse_args())


if __name__ == "__main__":
    main()
