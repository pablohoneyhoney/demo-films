# Demo Films, for coding agents

This repository is a skill for filming short demo videos of web pages and Mac apps. It belongs to no one agent: any agent that can run shell commands on a Mac and look at an image can use it, and so can a person, by hand.

To make a demo, read `skills/film-demos/SKILL.md` and follow it: it is the whole workflow (agree on the clips, write a script per clip, ask before filming, film, check the contact sheet, refilm). It points to one reference per driver in `skills/film-demos/references/`; read only the one you need.

Everything runs through one command, from any folder:

```
python3 skills/film-demos/scripts/film.py doctor                 # first time: builds the helper, asks for its grants
python3 skills/film-demos/scripts/film.py <clip.demo> --out DIR  # films one script
```

Scripts are plain text, one step a line; `skills/film-demos/examples/` has one for a web page and one for a Mac app.

Rules that hold whatever the agent:

- A take takes over the Mac for its length. Ask the person before filming, and never quit or move their own apps and windows.
- Only the person can give the helper its macOS grants. Say which, and wait.
- A clip is done only when you have looked at every frame of its contact sheet (`<name> sheet.png`, beside the film).
- Fix a bad take by changing the script and filming again, never by editing the video.
