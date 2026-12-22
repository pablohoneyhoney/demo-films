# Web scripts

A web script plays in a real Chrome window (or Playwright's Chromium when Chrome is not installed), in a fresh profile made for the take and removed after. A pointer is drawn into the page: it glides between targets along a slight curve and shows a soft ring when it presses. The Mac's own pointer is left out of the film.

```
#! url https://en.wikipedia.org/wiki/Main_Page
#! viewport 1280 720
wait 1
roll
click "#searchInput"
type "Sappho\n"
wait for "#firstHeading"
scroll down 700 1.2
hover "text=Lesbos"
wait 1.5
```

## Headers

| Header | Meaning |
|---|---|
| `#! url <address>` | the page the take opens on (required); `file://` and `http://localhost` work |
| `#! viewport 1280 720` | the page's size in points (default 1280 by 720). On a Retina screen 1280 by 720 films at 2560 by 1440 and comes down to a sharp 1080p; on a 1x screen use 1920 1080 |
| `#! frame page` / `window` | the page alone (default), or the whole browser window with its tabs and address bar |
| `#! dark` | the page asked for its dark appearance |
| `#! css <rules>` | style added to every page of the take (repeatable), to hide banners and pop-ups: `#! css #centralNotice { display: none !important }` |

Plus the headers every script can use (SKILL.md).

## Steps

A target is either a [Playwright selector](https://playwright.dev/docs/other-locators) in quotes, or two shares of the page (`0.5 0.3`: halfway across, a third down). A selector off screen is scrolled into view smoothly before the pointer goes to it.

| Step | Does |
|---|---|
| `roll` | the film begins here (without one it begins at the first step) |
| `end` | the film ends here; steps after it are not played |
| `wait 1.5` | a pause, in seconds |
| `wait for "<selector>"` | until it shows (up to 30 seconds) |
| `goto <address>` | another page |
| `move <target>` / `hover <target>` | the pointer to it |
| `click <target>` / `double <target>` / `rightclick <target>` | |
| `drag <target> <target> [seconds]` | a press carried from one to the other |
| `type "text"` | letters at a hand's pace into what has focus; `\n` is Return, `\t` is Tab |
| `key cmd+k` | a key with modifiers (`cmd`, `shift`, `alt`, `ctrl`; `return`, `escape`, `tab`, arrows) |
| `scroll down 600 [seconds]` / `scroll up 600` | the wheel, eased |
| `scroll to "<selector>"` | until it is in view |
| `pace 0.07` | mean seconds a letter from here |
| `glide 0.6` | how long the pointer takes to travel |
| `js "document.body.classList.add('x')"` | a line of JavaScript in the page, for setting the scene before `roll` |

Good selectors survive a redesign: `text=Sign in`, `role=button[name="Save"]`, `[data-testid=composer]`, then an id or class.

## Things to know

- **Sign-ins.** The profile is empty, so a take is signed out. For a signed-in app, film a local or staging copy with a demo account the user has set up. Never put a real password in a script.
- **Cookie banners and pop-ups** appear in a fresh profile. Hide them with `#! css` (it holds across pages), or dismiss them before `roll` (`click "text=Accept"`).
- **Animations** need a `wait` after the step that starts them, or the next step lands mid-transition.
- **Fonts and images loading late.** Add a `wait 1` before `roll` on heavy pages.
