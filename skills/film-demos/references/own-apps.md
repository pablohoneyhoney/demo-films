# Your own app, with a demo mode

When the app being filmed is the user's own, and its clips need things no outside driver can aim at (a word in the text, an object on a canvas, a state that takes many steps to reach), the app can play the script itself. A debug-only launch flag, say `MyApp --demo <script>`, reads the script and performs each step through the app's own event path, so the app answers it as it answers a person. That gives exact targets, steady timing, and no dependence on accessibility names.

Build the mode only when the app driver (references/apps.md) cannot do the job; it is code in the user's app, so agree on it with the user first, and keep it out of release builds.

## The driver protocol

`film.py` runs any driver named by `#! driver <command>`: a shell command, run in the script's folder, with the script's path in `FILM_SCRIPT`. It talks to the driver through one log file, whose path is in `FILM_LOG`:

1. The driver launches the app and gets its window ready, then writes `ready pid=<pid>`, the pid of the process that owns the window to film.
2. It waits for the file `$FILM_LOG.go` to exist, then plays.
3. It writes `roll <epoch seconds>` where the film begins and `end <epoch seconds>` where it ends (epoch seconds with decimals, the wall clock).
4. It waits for `$FILM_LOG.close`, then quits the app and writes `done`. On any failure it writes `failed: <reason>` and exits.
5. For `#! zoom`, it also writes `press <epoch> <x> <y>` at each click, in screen points from the top left of the main display, and `typing <from epoch> <to epoch>` around each run of keys. A driver that writes neither gets no zooms.

The recorder films the display showing only that pid's windows (and those of `#! keep` apps), so menus and popovers the app opens are in the film; the encoder crops to the app's largest window.

## What a good demo mode does

- **Steps as lines**, quoted words, `#` comments: the same shape as the web and app scripts, so one way of writing serves all three.
- **Its own pointer, or none.** The recorder leaves the Mac's pointer out by default for drivers (`#! cursor on` puts it back). A mode that moves no real pointer can warp the cursor off the window so hover effects do not fire by accident.
- **Real events.** Keys and clicks sent through the app's event queue, not by calling the handlers directly, so the film shows what a person would get, timing and animation included.
- **Fails loudly.** A step that cannot find its target writes `failed:` and stops; a silent skip makes a film that looks right and is not.
- **Leaves nothing behind.** It opens a copy of demo content, and puts back any preference it changed.
