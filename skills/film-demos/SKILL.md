---
name: film-demos
description: Films short, polished demo videos of web pages and Mac apps from small scripts. A real browser or app is driven at a human pace, filmed at the screen's full resolution, cut to the take with the whole window or page kept (never cropped into), encoded at 1080p60, and checked with a contact sheet; then optionally posted to a WordPress.com post. Use when asked to record, film, refilm or make a demo video, screencast, walkthrough or clip of a website, web app or Mac app.
---

# Film demos

A demo here is a script of one clip, played by a driver while the Demo Films helper films the window:

| The thing filmed | Driver | Script starts with | Read |
|---|---|---|---|
| A web page or web app | a real Chrome window, a drawn pointer | `#! url` | [references/web.md](references/web.md) |
| Any Mac app | the real pointer and keys, names found by accessibility | `#! app` | [references/apps.md](references/apps.md) |
| Your own app, with a demo mode built in | the app plays the script itself | `#! driver` | [references/own-apps.md](references/own-apps.md) |

Everything runs through `scripts/film.py` in this skill's folder. Read only the reference for the driver you need; read [references/posting.md](references/posting.md) only when the clips go into a post.

## Before the first take on a Mac

Run `python3 scripts/film.py doctor` (with `--app <bundle id>` before an app script). It builds the helper (`~/Library/Application Support/demo-films/Demo Films.app`) and asks macOS for what it needs:

- **Screen Recording**, for every take: Privacy & Security > Screen & System Audio Recording > Demo Films.
- **Control of each app an app script drives**, from macOS 27.3: Privacy & Security > System & App Protection Override > Demo Films (added with + > Recently Requested if missing) > Choose Apps, that app set to Allow. Set it per app; the global "Override System Protections" is far more than a demo needs. Before 27.3 it is the one Accessibility switch.

macOS shows each request once; after that it is set in System Settings only. Only the user can give these: tell them which, and wait. The helper is signed with the Mac's developer identity when there is one, so a rebuild keeps its grants; signed ad hoc (no identity), every rebuild means granting again. Web scripts also need `node`; the first web take installs `playwright-core` into `~/Library/Caches/demo-films/node`.

## The loop

1. **Agree on the clips.** For each one: what it shows, in what order, on what content, and roughly how long (10 to 40 seconds reads best). If the brief leaves the content open (which page, which document), ask before writing scripts.
2. **Write one script per clip** for its driver. Start from `examples/`. Put a `roll` where the film should begin, after anything that only sets the scene.
3. **Ask before filming.** A take takes over the Mac for its length: windows open, the app driver moves the real pointer, keys go to whatever is in front. Say how many takes and roughly how long, and that the Mac must be left alone. Never quit, close or rearrange the user's own apps or windows to make room: an app script refuses an app that is already open, and you ask the user to quit it.
4. **Film:** `python3 scripts/film.py <clip.demo> [--out DIR] [--max-mb N]`. Films go to `~/Movies/Demo Films/` unless `--out` says otherwise, each with a contact sheet beside it (`<name> sheet.png`).
5. **Prove the take.** Open the contact sheet and look at every frame before calling a clip done. Check that:
   - the whole window or page is in, with no edge, label or button cut;
   - the corners are clean (no black wedges);
   - every step happened in the right order: the menu opened, the text typed, the page scrolled;
   - nothing private or stray is in shot (another app's window, a notification, the user's own documents);
   - the take starts and ends on a calm frame.

   If a frame raises a doubt, pull it at full size (`ffmpeg -ss <t> -i film.mp4 -frames:v 1 frame.png`) and look. Report a clip as done only with its sheet looked at.
6. **Refilm** what is wrong by fixing the script, not the video. If the same clip fails three takes in a row for the same reason, stop and tell the user what you tried and what you think is wrong, rather than grinding on.
7. **Deliver** the paths, or post them (references/posting.md). Uploading and changing a post wait for the user's go-ahead.

## Headers every script can use

| Header | Meaning |
|---|---|
| `#! max 120` | longest the take may run, in seconds (default 180, at most 600) |
| `#! tail 1.2` | seconds kept after the last step (default 1.2) |
| `#! fill E9E9E7` | colour for the rounded corners and any bands (default: sampled from the window) |
| `#! keep com.apple.finder` | another app's windows kept in the film (up to 4) |
| `#! cursor on` / `off` | the Mac's own pointer in the film (on for apps, off for web, which draws its own) |
| `#! frame window` / `page` | web only: the whole browser window, or the page alone (default) |
| `#! zoom` / `#! zoom 1.4` | the camera zooms in on each click (by 1.6, or the number given), holds while the hand works nearby (typing, more clicks), pans between clicks, and eases out when it rests; the film starts and ends out. Off by default |

Zoom suits clips about one control or one field (a search, a form, a button and its result). Leave it off when the point is the whole window changing (a mode switch, a layout), and check the sheet that nothing the viewer needs is zoomed out of shot. Clicks on menus of the menu bar never zoom; hovers and scrolls do not either.

A film is the window fitted whole into 1920 by 1080: a 16:9 window (`#! window 1536 864` for apps, `#! viewport 1280 720` for web) fills it exactly; any other shape gets bands of the fill colour, never a crop.

## What goes wrong (watch for these as you work)

- **A grant that does not take.** macOS ties a grant to the helper's signature. If the user turned Demo Films on but `doctor` still says `no`, the switch belongs to an earlier build: they remove that entry with the minus button, you run `doctor` again, and they turn on the new one. Removing a grant is the user's to do, or yours only with their yes (`tccutil reset ScreenCapture dev.demo-films.helper`, and `Accessibility`).
- **The Mac was used during a take.** A click elsewhere, or another app coming to the front, sends the driver's keys astray. The symptom is a failed step or a film of the wrong thing. Ask the user to leave it, and film again.
- **A stray window in shot.** The film shows only the target app (and apps in `#! keep`). But a kept app shows all of its windows: close a kept Finder's other windows first (ask the user; they are theirs).
- **The wrong content.** App scripts open a fresh instance with no restored windows. Still, give the app demo content (`#! open <file>`) rather than letting it show the user's own documents. Web takes run in a fresh browser profile with no sign-ins.
- **Steps outrunning the app.** Animations, page loads and windows opening take time. Add `wait` after anything that animates, and prefer `wait for "<selector>"` on the web.
- **The drag that carries more than it should.** In apps where a selection persists, a drag moves everything selected. Click empty space first.
- **Edges cut, corners black.** This is the encoder's job and it handles it, but check the sheet. If the corners show black, the window has an unusual radius: set `#! fill` and look again.
- **Too big to upload.** Hosts cap uploads (WordPress.com sites often near 20 MB). Use `--max-mb`; it re-encodes a little softer until the film fits.
- **A stale editor overwriting a post.** See references/posting.md before touching a post that someone may have open.

## Files

- `scripts/film.py`: takes (`film.py clip.demo`), `doctor`, `names <bundle id>` (what an open app's controls are called), `sheet <film.mp4>`.
- `scripts/web.mjs`: the web driver. `helper/DemoFilms.swift`: the recorder and the app driver, in one app so the grants are given once.
- `examples/`: a web script and an app script to start from.
