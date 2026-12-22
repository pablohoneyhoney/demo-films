#!/usr/bin/env python3
"""Films a demo script: a web page or a Mac app, played by its driver and
filmed by the Demo Films helper, cut to the take, the whole window or page
kept, encoded at 1080p, with a contact sheet to check it by.

  film.py <script> [--out DIR] [--name NAME] [--max-mb N] [--keep-master]
  film.py doctor [--app <bundle id>]
                          builds the helper and asks for its grants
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

def signing_identity():
    """The Mac's developer identity, if it has one. Signed with it, the
    helper keeps its grants when it is built again; signed ad hoc, every
    build is a new app to macOS and asks again."""
    out = subprocess.run(["security", "find-identity", "-v", "-p", "codesigning"], capture_output=True, text=True).stdout
    for kind in ("Developer ID Application", "Apple Development"):
        m = re.search(r"\) ([0-9A-F]{40}) \"" + kind, out)
        if m:
            return m.group(1)
    return None


def build_helper():
    """The helper app, built again only when its source or signing
    changes."""
    src = os.path.join(SKILL, "helper", "DemoFilms.swift")
    identity = signing_identity()
    digest = hashlib.sha256(open(src, "rb").read() + (identity or "adhoc").encode()).hexdigest()[:16]
    stamp = os.path.join(HELPER, "Contents", "Resources", "source.sha")
    if os.path.exists(stamp) and open(stamp).read().strip() == digest:
        return
    say("building the Demo Films helper, signed " + ("with this Mac's developer identity" if identity else
        "ad hoc (no developer identity: its grants must be given again after any rebuild)"))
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
    signed = identity and subprocess.run(["codesign", "--force", "--sign", identity, HELPER], capture_output=True).returncode == 0
    if not signed:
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


def wait_for(path, pattern, seconds, also=None, tell=None):
    """The first line of a log matching `pattern`, waiting for it; a line
    matching `also` (a failure) ends the wait too, and lines matching
    `tell` are passed on as they come."""
    end = time.time() + seconds
    told = set()
    while time.time() < end:
        text = read(path)
        for line in text.splitlines():
            if tell and re.match(tell, line) and line not in told:
                told.add(line)
                say(line)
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

def encode(work, out_mp4, frame_mode, fill, max_mb, tail, zoom=0):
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
    # The window through the take: the rect it had at roll, then each
    # change until the end. A window that changes size (a sidebar opened, a
    # mode switched) is filmed in the box that holds every size it took.
    windows = [tuple(map(float, l.split()[1:])) for l in rec.splitlines() if l.startswith("window ")]
    if not windows:
        die("the recorder never saw the window")
    at_roll = [w for w in windows if w[0] <= t_roll] or windows[:1]
    rects = [(max(t_roll, at_roll[-1][0]),) + at_roll[-1][1:]] + [w for w in windows if t_roll < w[0] <= t_end]
    rects = rects[:24]   # capped: a window that keeps moving is filmed in its first 24 places
    _, wx, wy, ww, wh = rects[0]
    page = re.search(r"inner=(\d+) (\d+)", play)
    # Where the hand's own points start, in screen points: the page's top
    # left for web scripts (they log page points), the screen's for apps.
    hx, hy = (wx + (ww - int(page.group(1))) / 2, wy + wh - int(page.group(2))) if page else (0.0, 0.0)
    if frame_mode == "page":
        r = re.search(r"inner=(\d+) (\d+) outer=(\d+) (\d+)", play)
        iw, ih, ow, oh = map(int, r.groups())
        # The page sits at the foot of the window, under the browser's bar.
        rects = [(t, x + (w - iw) / 2, y + h - ih, iw, ih) for t, x, y, w, h in rects]
    px = [(t, round(x * scale), round(y * scale), round(w * scale), round(h * scale)) for t, x, y, w, h in rects]
    ux0, uy0 = max(min(p[1] for p in px), 0), max(min(p[2] for p in px), 0)
    ux1, uy1 = min(max(p[1] + p[3] for p in px), dw), min(max(p[2] + p[4] for p in px), dh)
    cx, cy = ux0, uy0
    cw, ch = (ux1 - ux0) // 2 * 2, (uy1 - uy0) // 2 * 2
    start, stop = max(t_roll - t0, 0), t_end - t0 + tail
    _, fx, fy, fw, fh = px[0]
    radius = corner_radius(mov, start + 0.2, fx, fy, fw // 2 * 2, fh // 2 * 2)
    if not fill:
        # The colour just inside the bottom left corner, where the window's
        # own background usually shows.
        inset = max(radius, 6)
        fill = frame_rgb(mov, start + 0.2, fx + inset, fy + fh - 1 - inset)
    f = min(1920 / cw, 1080 / ch)
    sw, sh = round(cw * f) // 2 * 2, round(ch * f) // 2 * 2
    r_out = radius * f
    # Outside its main window an app may still draw: a menu, a sheet, a
    # popover. Those show through the mask; only what filmed black (nothing
    # there) takes the fill. A page has nothing of its own outside it.
    through = frame_mode == "window"
    graph = f"[0:v]crop={cw}:{ch}:{cx}:{cy},scale={sw}:{sh}:flags=lanczos"
    graph += ",format=gbrp,split=3[v0][vorig][vlum]" if through else "[v0]"
    inputs = ["-ss", f"{start:.3f}", "-to", f"{stop:.3f}", "-i", mov]
    # Over each stretch of the take, a mask of the fill colour on all that
    # is not the window: the box around a smaller size, and what lies
    # outside the rounded corners (filmed black). For half a second after a
    # change the mask leaves room for both sizes, while the window resizes.
    # A page's top corners are square (the browser's bar is above them).
    stretches = []   # (from, to, x, y, w, h), seconds into the film
    for i, (t, x, y, w, h) in enumerate(px):
        a_t = 0 if not i else t - t_roll
        b_t = px[i + 1][0] - t_roll if i + 1 < len(px) else 1e9
        if i:
            _, x0, y0, w0, h0 = px[i - 1]
            bx, by = min(x, x0), min(y, y0)
            both = (bx, by, max(x + w, x0 + w0) - bx, max(y + h, y0 + h0) - by)
            settle = min(a_t + 0.5, b_t)
            stretches.append((a_t, settle) + both)
            a_t = settle
        stretches.append((a_t, b_t, x, y, w, h))
    rgb = [int(fill[i:i + 2], 16) for i in (0, 2, 4)]
    label = "v0"
    for i, (a_t, b_t, x, y, w, h) in enumerate(stretches):
        L, T = (x - cx) * f, (y - cy) * f
        Rr, B = L + w * f - 1, T + h * f - 1
        R = r_out
        outside = f"lt(X,{L:.2f})+gt(X,{Rr:.2f})+lt(Y,{T:.2f})+gt(Y,{B:.2f})"
        if R:
            top = f"clip(Y,{T + R:.2f},{B - R:.2f})" if frame_mode == "window" else f"clip(Y,{T:.2f},{B - R:.2f})"
            alpha = f"if({outside},255,clip((hypot(X-clip(X,{L + R:.2f},{Rr - R:.2f}),Y-{top})-{R:.2f}+0.5)*255,0,255))"
        else:
            alpha = f"if({outside},255,0)"
        mask = os.path.join(work, f"mask{i}.png")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x{fill}:s={sw}x{sh},format=rgba",
                        "-vf", f"geq=r={rgb[0]}:g={rgb[1]}:b={rgb[2]}:a='{alpha}'", "-frames:v", "1", mask], check=True)
        inputs += ["-i", mask]
        when = "" if len(stretches) == 1 else f":enable='between(t,{a_t:.3f},{b_t - 0.001:.3f})'"
        if through:
            graph += f";[{i + 1}:v]split[m{i}][n{i}];[n{i}]alphaextract[g{i}]"
            if i:
                graph += f";[{'g0' if i == 1 else f'r{i - 1}'}][g{i}]overlay=0:0{when}[r{i}]"
        graph += f";[{label}][{f'm{i}' if through else f'{i + 1}:v'}]overlay=0:0{when}[v{i + 1}]"
        label = f"v{i + 1}"
    if through:
        # Where the mask is (alpha of the masks) and something was filmed
        # (brighter than black), the film shows through.
        n = len(stretches)
        region = "[g0]" if n == 1 else f"[r{n - 1}]"
        graph += (f";[vlum]format=gray,lut=y='if(gt(val,6),255,0)'[lit]"
                  f";{region}format=gray[reg];[reg][lit]blend=all_mode=multiply,format=gbrp[mk]"
                  f";[{label}]format=gbrp[base];[base][vorig][mk]maskedmerge[vt]")
        label = "vt"
    graph += f";[{label}]pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x{fill},fps=60"
    keys = []
    if zoom:
        # The hand's presses in the film's own points (1920x1080, from roll).
        ox, oy = (1920 - sw) / 2, (1080 - sh) / 2
        def film_point(x, y):
            return (((hx + x) * scale - cx) * f + ox, ((hy + y) * scale - cy) * f + oy)
        presses = [(float(l.split()[1]) - t_roll,) + film_point(float(l.split()[2]), float(l.split()[3]))
                   for l in play.splitlines() if l.startswith("press ")]
        typings = [(float(l.split()[1]) - t_roll, float(l.split()[2]) - t_roll)
                   for l in play.splitlines() if l.startswith("typing ")]
        keys = camera(presses, typings, stop - start, zoom)
        graph += camera_filter(keys) if keys else ""
    graph += ",format=yuv420p"
    for crf in (12, 15, 18, 21, 24):
        subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, "-c:v", "libx264", "-crf", str(crf),
                        "-preset", "slow", "-tune", "stillimage", "-profile:v", "high", "-level", "4.2",
                        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
                        "-movflags", "+faststart", "-an", out_mp4], check=True)
        mb = os.path.getsize(out_mp4) / 1e6
        if not max_mb or mb <= max_mb:
            break
        say(f"{mb:.1f} MB at crf {crf}, over {max_mb} MB: again, smaller")
    sizes = "" if len(px) == 1 else f", {len(px)} window sizes"
    if zoom:
        n = sum(1 for i, k in enumerate(keys[1:], 1) if k[1] > 1 and keys[i - 1][1] == 1)
        sizes += f", {n} zoom{'' if n == 1 else 's'}"
    say(f"cut {start:.2f}s to {stop:.2f}s, {cw}x{ch} px from the window{sizes}, corner {radius} px, fill #{fill}")
    return crf


# The camera

def camera(presses, typings, length, zoom):
    """Zooms that follow the hand, as keyframes (t, z, x, y) in the
    1920x1080 film: in on a press, held while the hand works nearby (more
    presses, typing), panning from one press to the next, and out once it
    has been still a while. The film starts and ends out."""
    W, H = 1920, 1080
    mid = (W / 2, H / 2)
    presses = [p for p in presses if 0 <= p[0] <= length][:80]   # capped
    if not presses or zoom <= 1:
        return []
    # Every moment of work: a press, held 1.4 s; typing, at the last press.
    work = [(t, t + 1.4, (x, y)) for t, x, y in presses]
    for a, b in typings[:200]:   # capped
        before = [p for p in presses if p[0] <= a + 0.05]
        if before and b > 0 and a < length:
            work.append((max(a, 0), b + 0.6, before[-1][1:]))
    work.sort()
    # Moments closer than 1.6 s are one stay of the camera.
    stays = []
    for a, b, pt in work:
        if stays and a - stays[-1]["to"] < 1.6:
            st = stays[-1]
            st["to"] = max(st["to"], b)
            if pt != st["points"][-1][1]:
                st["points"].append((a, pt))
        else:
            stays.append({"from": a, "to": b, "points": [(a, pt)]})
    keys = [(0.0, 1.0) + mid]
    for st in stays:
        a = max(st["from"], keys[-1][0] + 0.8)
        b = min(st["to"], length - 1.0)
        if b <= a:
            continue
        keys.append((a - 0.7, 1.0) + mid)
        keys.append((a, zoom) + st["points"][0][1])
        for t, pt in st["points"][1:]:
            if t >= b:
                break
            if t - 0.5 > keys[-1][0]:
                keys.append((t - 0.5, zoom) + keys[-1][2:])
            keys.append((max(t, keys[-1][0] + 0.2), zoom) + pt)
        if b > keys[-1][0]:
            keys.append((b, zoom) + keys[-1][2:])
        keys.append((keys[-1][0] + 0.8, 1.0) + mid)
    keys = [k for i, k in enumerate(keys) if i == 0 or k[0] > keys[i - 1][0]][:160]   # capped
    return keys if len(keys) > 1 else []


def camera_filter(keys):
    """The keyframes as a scale and a crop that run on the film's clock,
    eased between keys."""
    def curve(i):
        expr = f"{keys[-1][i]:.4f}"
        for (t0, *v0), (t1, *v1) in reversed(list(zip(keys, keys[1:]))):
            a, b = v0[i - 1], v1[i - 1]
            u = f"clip((t-{t0:.3f})/{t1 - t0:.3f},0,1)"
            ease = f"({u}*{u}*{u}*({u}*(6*{u}-15)+10))"
            seg = f"{a:.4f}" if abs(b - a) < 1e-4 else f"({a:.4f}+{b - a:.4f}*{ease})"
            expr = f"if(lt(t,{t1:.3f}),{seg},{expr})"
        return expr
    z, x, y = curve(1), curve(2), curve(3)
    return (f",scale=w='trunc(1920*{z}/2)*2':h='trunc(1080*{z}/2)*2':eval=frame:flags=lanczos"
            f",crop=1920:1080:x='clip(({x})*iw/1920-960,0,iw-1920)':y='clip(({y})*ih/1080-540,0,ih-1080)'")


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
    ready = wait_for(playlog, r"ready ", 150, also=r"failed", tell=r"waiting: |note: ")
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

    # `#! zoom` or `#! zoom on`: in by 1.6 on each press; `#! zoom 1.4`: by that.
    z = ((h.get("zoom") or ["off"])[0].split() or ["on"])[0]
    zoom = 0.0 if z in ("off", "no") else 1.6 if z == "on" else min(max(float(z), 1.0), 3.0)
    crf = encode(work, out_mp4, frame_mode, fill, a.max_mb, tail, zoom)
    png = sheet(out_mp4)
    mb = os.path.getsize(out_mp4) / 1e6
    say(f"done: {out_mp4} ({mb:.1f} MB, crf {crf})")
    say(f"sheet: {png}")
    if a.keep_master:
        say(f"master: {mov}")
    else:
        os.remove(mov)


def doctor(app=None):
    need("ffmpeg")
    build_helper()
    log = os.path.join(tempfile.gettempdir(), "demo-films-check.log")
    if os.path.exists(log):
        os.remove(log)
    helper("check", "--ask", "--log", log, *(["--app", app] if app else []))
    line = wait_for(log, r"screen=", 20) or "no answer from the helper"
    say(f"helper: {HELPER}\n{line}")
    if "=no" in line:
        say("If Demo Films is already on in System Settings, that switch may belong to an earlier build of the helper:\n"
            "select it, remove it with the minus button, run doctor again, and turn on the new one.")
    if "screen=no" in line:
        say("Screen Recording: System Settings > Privacy & Security > Screen & System Audio Recording, turn on Demo Films")
        subprocess.run(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"])
    if "events=no" in line or "control=no" in line:
        say("App scripts: System Settings > Privacy & Security > System & App Protection Override > Demo Films\n"
            "(add it with + > Recently Requested if it is not listed), then Choose Apps and set "
            + (app or "each app a script drives") + " to Allow. macOS asks only once; after that it is set there.\n"
            "Before macOS 27.3: Privacy & Security > Accessibility, turn on Demo Films.")
        subprocess.run(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"])
    say("node: " + (shutil.which("node") or "missing (web scripts need it: brew install node)"))


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "doctor":
        return doctor(sys.argv[3] if len(sys.argv) > 3 and sys.argv[2] == "--app" else None)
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
