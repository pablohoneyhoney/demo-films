# App scripts

An app script drives any Mac app the way a person would: the real pointer glides to things and clicks them, keys are typed at a hand's pace, and menus are opened from the menu bar. The pointer is in the film, so the cursor changes shape over text and links as it does for a person. It needs Demo Films allowed to control that app: `film.py doctor --app <bundle id>`, then System & App Protection Override in System Settings (SKILL.md).

```
#! app com.apple.calculator
#! max 60
wait 0.5
roll
type "1984*12"
wait 0.4
key return
wait 1
menu "View > Scientific"
wait 1.5
menu "View > Basic"
wait 1
```

## Headers

| Header | Meaning |
|---|---|
| `#! app <bundle id or path to .app>` | the app (required). A development build works by path: `#! app ~/Projects/MyApp/build/Debug/MyApp.app` |
| `#! window 1536 864` | its window sized and set in the middle of the main display; 1536 by 864 is 16:9 and fits a 1080p film exactly |
| `#! open <file>` | a document opened in it (up to 8): give the demo its own content |
| `#! args <arguments>` | launch arguments |
| `#! allow-running` | film a new instance even though the app is already open (for apps that run several copies, such as a development build beside the installed one) |

Plus the headers every script can use (SKILL.md).

The app is always a new instance, launched with its saved windows ignored, and it quits when the take ends. If it is already open, the take refuses rather than touch the user's copy: ask the user to quit it.

## Steps

A target is the name of something in the app in quotes, optionally with which one (`"Save"`, `"OK" 2`), or two shares of its window (`0.5 0.3`). Names are matched against the title, description, identifier, placeholder and value that accessibility gives: an exact match first, then one that starts with the text. To see what an open app's things are called: `python3 scripts/film.py names <bundle id>`.

| Step | Does |
|---|---|
| `roll` / `end` | where the film begins and ends |
| `wait 1.5` | a pause, in seconds |
| `move <target>` / `hover <target>` | the pointer to it |
| `click <target>` / `double <target>` / `rightclick <target>` | |
| `drag <target> <target> [seconds]` | a press carried from one to the other |
| `type "text"` | letters at a hand's pace; `\n` is Return, `\t` is Tab |
| `key cmd+shift+n` | a key with modifiers (`cmd`, `shift`, `opt`, `ctrl`, `fn`; `return`, `escape`, `tab`, `delete`, arrows, `home`, `end`, `pageup`, `pagedown`, `f1` to `f8`) |
| `menu "Format > Font > Bold"` | the menu opened with the pointer, through submenus, the last item clicked |
| `scroll down 400 [seconds]` / `scroll up 400` | two fingers on the trackpad, eased |
| `pace 0.07` / `glide 0.6` | letters' pace; the pointer's travel time |

## Things to know

- **Menus of the menu bar** drop from the top of the screen. The film holds the window and whatever the app draws beside it (a menu, a sheet, a popover), so the part of a menu that hangs over the window's box shows whole; a part above the window does not. A window placed near the top of the screen keeps a menu in view.
- **Windows that change size** (a mode switched, a sidebar opened) are filmed in a box that holds every size they take, with the window where it really is in that box. What the window does not cover takes the fill colour.
- **Apps remember their last state** (a display, a mode, a selection). Set the scene before `roll`: a `menu` or `key` step there is not filmed. The Calculator example clears its display and picks Basic first.
- **Documents and autosave.** An app that autosaves may keep what the take typed and show it to the user next time. Film on a copy of demo files in a scratch folder (`#! open`), and prefer apps or documents where that does not matter.
- **Apps with one instance only** (Finder, some system apps) cannot be launched fresh. Film them as a second app beside the one the script drives (`#! keep com.apple.finder`), with the user's go-ahead and their other windows closed.
- **Layouts with no names.** Canvases and custom views often have nothing for accessibility to name. Use shares of the window, measured off a frame of an earlier take. When a clip needs to hit app internals precisely (a word in a text, an object on a canvas), a demo mode inside the app is the better driver: references/own-apps.md.
