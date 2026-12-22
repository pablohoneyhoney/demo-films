# Demo Films

Short, polished demo videos of web pages and Mac apps, made from small scripts, by any coding agent or by hand.

A script says what happens, one step a line. A driver plays it at a human pace while a recorder films the window at the screen's full resolution. The take is then cut, kept whole (never cropped into), encoded at 1080p60 and laid out as a contact sheet to check by.

```
#! url https://en.wikipedia.org/wiki/Main_Page
roll
click "#searchInput"
type "Sappho\n"
wait for "#firstHeading"
scroll down 700 1.2
```

- **Web pages and web apps** play in a real Chrome window with a fresh profile, with a drawn pointer that glides and presses.
- **Any Mac app** is driven with the real pointer and keys. Its buttons, fields and menus are found by name through accessibility.
- **Zooms that follow the clicks** (`#! zoom`), eased in and out, as an editor would add them.
- **Your own app** can play scripts itself through a small demo mode, and plug into the same recorder and finish.

## Install

Demo Films is a skill in the open [Agent Skills](https://agentskills.io) format plus plain command-line tools. Nothing in it calls one vendor's model or API, so it works with any coding agent that can run shell commands on a Mac and look at an image: Codex, Gemini CLI, Claude Code, Cursor, GitHub Copilot, OpenCode and others.

**With the `skills` installer**, which knows where each agent keeps its skills:

```
npx skills add pablohoneyhoney/demo-films -g
```

**By hand:** clone the repository and link the skill into your agent's skills folder:

```
git clone https://github.com/pablohoneyhoney/demo-films ~/demo-films
mkdir -p ~/.agents/skills
ln -s ~/demo-films/skills/film-demos ~/.agents/skills/film-demos
```

`~/.agents/skills` is the shared folder that Codex and Gemini CLI read. Some agents use their own folder instead:

| Agent | User skills folder |
|---|---|
| Codex, Gemini CLI | `~/.agents/skills` |
| Claude Code | `~/.claude/skills` |
| Cursor | `~/.cursor/skills` |
| GitHub Copilot | `~/.copilot/skills` |

Update with `git pull` in the clone. Agents load skills when a session starts, so open a new one after installing.

**Agents without skills:** open the agent in the clone, or point it at [AGENTS.md](AGENTS.md). Agents that read `AGENTS.md` pick it up by themselves.

**As a Claude Code plugin**, if you prefer plugins to a skills folder: `claude plugin marketplace add pablohoneyhoney/demo-films`, then `claude plugin install demo-films@demo-films`.

Then ask for a demo ("film a 20 second clip of signing up on our staging site"). The agent writes the script, asks before taking over the Mac, films it, checks the contact sheet, and refilms what is wrong.

## Needs

- macOS 14 or later, and the Swift toolchain (Xcode or its command line tools), to build the small helper app on first use.
- `ffmpeg` (`brew install ffmpeg`).
- `node` for web scripts (`brew install node`). The first web take installs `playwright-core` into `~/Library/Caches/demo-films/node`.
- Grants for the helper, **Demo Films**, in System Settings > Privacy & Security:
  - **Screen & System Audio Recording**, for every take.
  - For app scripts, **System & App Protection Override** > Demo Films > Choose Apps, each app a script drives set to Allow (macOS 27.3 and later; before that, **Accessibility**).

  `python3 skills/film-demos/scripts/film.py doctor [--app <bundle id>]` builds the helper and asks for them. With a developer identity on the Mac the helper is signed with it, and keeps its grants when rebuilt.

## By hand

```
python3 skills/film-demos/scripts/film.py my-clip.demo [--out DIR] [--max-mb 20]
python3 skills/film-demos/scripts/film.py names com.apple.TextEdit
python3 skills/film-demos/scripts/film.py sheet ~/Movies/Demo\ Films/my-clip.mp4
```

The script formats are in `skills/film-demos/references/`.

## License

MIT. See LICENSE.
