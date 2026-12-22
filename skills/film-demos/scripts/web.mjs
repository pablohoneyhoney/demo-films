// Plays a web script (references/web.md) in a real browser window, with a
// drawn pointer that glides and presses, for the recorder to film.
//
//   node web.mjs <script> --log <file>
//
// Writes "ready pid=N inner=W H outer=W H" once the page is up, waits for
// <file>.go, plays, writes "end", waits for <file>.close, closes the browser.
import { createRequire } from 'node:module';
import { existsSync, readFileSync, appendFileSync, writeFileSync, readdirSync, mkdtempSync, rmSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { homedir, tmpdir } from 'node:os';
import { join } from 'node:path';

const cache = join(homedir(), 'Library/Caches/demo-films/node');
const require = createRequire(join(cache, 'package.json'));
const { chromium } = require('playwright-core');

const [scriptPath] = process.argv.slice(2);
const logPath = process.argv[process.argv.indexOf('--log') + 1];
writeFileSync(logPath, '');
const log = (s) => appendFileSync(logPath, s + '\n');
const now = () => (Date.now() / 1000).toFixed(3);
const sleep = (s) => new Promise((r) => setTimeout(r, s * 1000));
const fail = async (s, browser) => {
  log(`failed: ${s}`);
  if (browser) await browser.close().catch(() => {});
  process.exit(1);
};
const waitFor = async (path, seconds) => {
  for (let i = 0; i < seconds * 20; i++) {
    if (existsSync(path)) return true;
    await sleep(0.05);
  }
  return false;
};

// A line split into words: quotes keep spaces, \n and \t in quotes are a
// return and a tab, # outside quotes starts a comment.
function words(line) {
  const out = [];
  let cur = '', quoted = false, inWord = false;
  for (let i = 0; i < line.length; i++) {
    const c = line[i];
    if (quoted) {
      if (c === '\\' && i + 1 < line.length) {
        const n = line[++i];
        cur += n === 'n' ? '\n' : n === 't' ? '\t' : n;
      } else if (c === '"') quoted = false;
      else cur += c;
    } else if (c === '"') { quoted = true; inWord = true; }
    else if (c === '#') break;
    else if (c === ' ' || c === '\t') { if (inWord) { out.push(cur); cur = ''; inWord = false; } }
    else { cur += c; inWord = true; }
  }
  if (inWord) out.push(cur);
  return out;
}

const headers = {};
const steps = [];
readFileSync(scriptPath, 'utf8').split('\n').slice(0, 5000).forEach((raw, n) => {
  const line = raw.trim();
  if (line.startsWith('#!')) {
    // A css line is taken as written: its # are selectors, not comments.
    const css = line.slice(2).trim().match(/^css\s+(.*)$/);
    const w = css ? ['css', css[1]] : words(line.slice(2));
    if (w.length) (headers[w[0]] ??= []).push(w.slice(1));
  } else {
    const w = words(line);
    if (w.length) steps.push({ n: n + 1, w });
  }
});
const header = (k) => headers[k]?.[0];

const url = header('url')?.[0];
if (!url) await fail('no `#! url` line');
const [vw, vh] = (header('viewport') ?? ['1280', '720']).map(Number);
const dark = header('dark') !== undefined;

// Chrome when the Mac has it, else the newest Chromium Playwright keeps.
let launch = { channel: 'chrome' };
if (!existsSync('/Applications/Google Chrome.app')) {
  const dir = join(homedir(), 'Library/Caches/ms-playwright');
  const found = existsSync(dir) ? readdirSync(dir).filter((d) => /^chromium-\d+$/.test(d)).sort() : [];
  const exe = found.length && join(dir, found.at(-1), 'chrome-mac/Chromium.app/Contents/MacOS/Chromium');
  const arm = found.length && join(dir, found.at(-1), 'chrome-mac-arm64/Chromium.app/Contents/MacOS/Chromium');
  launch = { executablePath: [arm, exe].find((p) => p && existsSync(p)) };
  if (!launch.executablePath) await fail('no Chrome or Playwright Chromium on this Mac');
}

// A profile of its own, made new for the take and removed after: no
// sign-ins, history or extensions of the user's own browser in the film.
const profile = mkdtempSync(join(tmpdir(), 'demo-films-profile.'));
const context = await chromium.launchPersistentContext(profile, {
  ...launch,
  viewport: null,
  colorScheme: dark ? 'dark' : 'light',
  headless: false,
  ignoreDefaultArgs: ['--enable-automation'],
  args: ['--window-position=80,80', `--window-size=${vw},${vh + 120}`, '--no-first-run', '--no-default-browser-check',
    '--disable-features=Translate,MediaRouter', '--hide-crash-restore-bubble'],
}).catch((e) => fail(`the browser did not open: ${e.message}`));
const browser = { close: async () => { await context.close(); rmSync(profile, { recursive: true, force: true }); } };
// The browser's own process, the one that owns its windows: the one with
// this profile and no --type.
const pid = execFileSync('ps', ['-axo', 'pid=,args='], { encoding: 'utf8' }).split('\n')
  .filter((l) => l.includes(profile) && !l.includes('--type=')).map((l) => parseInt(l)).find((n) => n > 0) ?? 0;

// The drawn pointer: an arrow above everything, following the page's own
// mouse events, with a ring as it presses.
await context.addInitScript(() => {
  const draw = () => {
    if (document.getElementById('__demo_pointer')) return;
    const p = document.createElement('div');
    p.id = '__demo_pointer';
    p.innerHTML = '<svg width="26" height="30" viewBox="0 0 26 30"><path d="M3 2 L3 24 L9 18.5 L13 27.5 L16.8 25.8 L12.9 17 L21 17 Z" fill="#111" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg><div></div>';
    Object.assign(p.style, { position: 'fixed', left: '0', top: '0', zIndex: 2147483647, pointerEvents: 'none',
      transform: `translate(${window.__demoX ?? -100}px, ${window.__demoY ?? -100}px)`, filter: 'drop-shadow(0 1px 1.5px rgba(0,0,0,.35))' });
    const ring = p.lastChild;
    Object.assign(ring.style, { position: 'absolute', left: '-13px', top: '-13px', width: '30px', height: '30px', borderRadius: '50%',
      background: 'rgba(0,0,0,.18)', transform: 'scale(0)', transition: 'transform .12s ease-out, opacity .25s', opacity: '0' });
    document.documentElement.appendChild(p);
    addEventListener('mousemove', (e) => { window.__demoX = e.clientX; window.__demoY = e.clientY; p.style.transform = `translate(${e.clientX - 3}px, ${e.clientY - 2}px)`; }, true);
    addEventListener('mousedown', () => { ring.style.transform = 'scale(1)'; ring.style.opacity = '1'; }, true);
    addEventListener('mouseup', () => { ring.style.transform = 'scale(1.4)'; ring.style.opacity = '0'; }, true);
  };
  if (document.documentElement) draw();
  addEventListener('DOMContentLoaded', draw);
});

// Style for every page of the take: `#! css` lines, to hide banners and
// pop-ups a fresh profile meets.
const css = (headers.css ?? []).map((w) => w.join(' ')).join('\n');
if (css) {
  await context.addInitScript((text) => {
    const add = () => {
      const st = document.createElement('style');
      st.textContent = text;
      (document.head ?? document.documentElement).appendChild(st);
    };
    if (document.documentElement) add(); else addEventListener('DOMContentLoaded', add);
  }, css);
}

const page = context.pages()[0] ?? await context.newPage();
// The window grown or shrunk until the page inside it is the size asked.
const cdp = await context.newCDPSession(page);
const { windowId } = await cdp.send('Browser.getWindowForTarget');
for (let i = 0; i < 4; i++) {
  const inner = await page.evaluate(() => [innerWidth, innerHeight]);
  if (inner[0] === vw && inner[1] === vh) break;
  const { bounds } = await cdp.send('Browser.getWindowBounds', { windowId });
  await cdp.send('Browser.setWindowBounds', { windowId, bounds: { width: bounds.width + vw - inner[0], height: bounds.height + vh - inner[1] } });
  await sleep(0.3);
}
await page.goto(url, { waitUntil: 'load', timeout: 60000 }).catch((e) => fail(`could not load ${url}: ${e.message}`, browser));
await sleep(0.5);
const inner = await page.evaluate(() => [innerWidth, innerHeight]);
const outer = await page.evaluate(() => [outerWidth, outerHeight]);
if (inner[0] !== vw || inner[1] !== vh) await fail(`the page is ${inner.join('x')}, not ${vw}x${vh}: is the screen big enough?`, browser);

let x = vw / 2, y = vh / 2, pace = 0.07, glide = 0.6, held = false;
await page.mouse.move(x, y);
log(`ready pid=${pid} inner=${inner.join(' ')} outer=${outer.join(' ')}`);
if (!(await waitFor(logPath + '.go', 120))) await fail('never told to go', browser);
await page.bringToFront();

// The pointer carried to (tx, ty), eased along a slight curve, sixty
// moves a second.
async function move(tx, ty, seconds) {
  const d = Math.hypot(tx - x, ty - y);
  if (d < 1) return;
  const t = seconds ?? Math.min(Math.max(glide * (0.6 + d / 1200), 0.25), 1.6);
  const n = Math.max(Math.round(t * 60), 2);
  const bow = Math.min(d * 0.08, 40) * (Math.random() < 0.5 ? 1 : -1);
  const nx = -(ty - y) / d, ny = (tx - x) / d, fx = x, fy = y;
  for (let i = 1; i <= n; i++) {
    const u = i / n;
    const e = u < 0.5 ? 4 * u * u * u : 1 - (-2 * u + 2) ** 3 / 2;
    const arc = Math.sin(u * Math.PI) * bow;
    const started = Date.now();
    await page.mouse.move(fx + (tx - fx) * e + nx * arc, fy + (ty - fy) * e + ny * arc);
    await sleep(Math.max(t / n - (Date.now() - started) / 1000, 0));
  }
  x = tx; y = ty;
}

// A place from words: two shares of the page (0.5 0.3) or a Playwright
// selector ("text=Sign in", "#search", "role=button[name='Save']"),
// scrolled into view smoothly first. Returns the point and the words used.
async function place(w) {
  if (w.length >= 2 && !isNaN(+w[0]) && !isNaN(+w[1])) return [[vw * +w[0], vh * +w[1]], 2];
  if (!w.length) throw new Error('no place given');
  const el = page.locator(w[0]).first();
  await el.waitFor({ state: 'visible', timeout: 10000 }).catch(() => { throw new Error(`nothing matches ${w[0]}`); });
  // Scrolled to only when some of it is out of view, and only while the
  // page still moves (a bar fixed at the top never comes further in).
  let box = await el.boundingBox();
  for (let i = 0; i < 8 && box && (box.y < 0 || box.y + box.height > vh); i++) {
    const before = await page.evaluate(() => scrollY);
    await scroll(box.y - vh / 3, 0.7);
    box = await el.boundingBox();
    if ((await page.evaluate(() => scrollY)) === before) break;
  }
  if (!box) throw new Error(`${w[0]} has no box`);
  return [[box.x + box.width / 2, box.y + box.height / 2], 1];
}

async function scroll(dy, seconds) {
  dy = Math.max(Math.min(dy, 20000), -20000);
  const n = Math.max(Math.round(seconds * 60), 1);
  let done = 0;
  for (let i = 1; i <= n; i++) {
    const u = i / n;
    const e = u < 0.5 ? 2 * u * u : 1 - (-2 * u + 2) ** 2 / 2;
    const step = Math.round(dy * e - done);
    done += step;
    await page.mouse.wheel(0, step);
    await sleep(seconds / n);
  }
  await sleep(0.2);
}

// Where the pointer presses and when keys go in, for the camera's zooms:
// `press <epoch> x y` in page points, `typing <from> <to>`.
async function press(count = 1, button = 'left') {
  await sleep(0.08);
  log(`press ${now()} ${x.toFixed(1)} ${y.toFixed(1)}`);
  for (let c = 1; c <= count; c++) {
    await page.mouse.down({ button, clickCount: c });
    await sleep(0.06);
    await page.mouse.up({ button, clickCount: c });
    await sleep(0.05);
  }
}

const keyNames = { cmd: 'Meta', command: 'Meta', meta: 'Meta', ctrl: 'Control', control: 'Control', opt: 'Alt', option: 'Alt', alt: 'Alt',
  shift: 'Shift', return: 'Enter', enter: 'Enter', esc: 'Escape', escape: 'Escape', delete: 'Backspace', backspace: 'Backspace',
  tab: 'Tab', space: 'Space', left: 'ArrowLeft', right: 'ArrowRight', up: 'ArrowUp', down: 'ArrowDown', home: 'Home', end: 'End',
  pageup: 'PageUp', pagedown: 'PageDown' };
const chord = (spec) => spec.split('+').map((k) => keyNames[k.toLowerCase()] ?? (k.length === 1 ? k.toLowerCase() : k)).join('+');

async function type(text) {
  for (const ch of [...text].slice(0, 20000)) {
    if (ch === '\n') await page.keyboard.press('Enter');
    else if (ch === '\t') await page.keyboard.press('Tab');
    else await page.keyboard.type(ch);
    let wait = pace * (0.55 + Math.random() * 0.95);
    if (ch === ' ') wait *= 1.4;
    if ('.!?\n'.includes(ch)) wait *= 3;
    await sleep(wait);
  }
}

const num = (w, i, d) => (i < w.length && !isNaN(+w[i]) ? +w[i] : d);
let rolled = steps.some((s) => s.w[0] === 'roll');
if (!rolled) log(`roll ${now()}`);
for (const { n, w } of steps) {
  const rest = w.slice(1);
  try {
    switch (w[0]) {
      case 'roll': log(`roll ${now()}`); break;
      case 'end': break;
      case 'wait':
        if (w[1] === 'for') await page.locator(w[2]).first().waitFor({ state: 'visible', timeout: 30000 });
        else await sleep(Math.min(num(w, 1, 1), 60));
        break;
      case 'pace': pace = Math.min(Math.max(num(w, 1, 0.07), 0.005), 1); break;
      case 'glide': glide = Math.min(Math.max(num(w, 1, 0.6), 0.05), 3); break;
      case 'goto':
        await page.goto(w[1], { waitUntil: 'load', timeout: 60000 });
        await page.mouse.move(x, y);
        break;
      case 'move': case 'hover': { const [[px, py]] = await place(rest); await move(px, py); break; }
      case 'click': { const [[px, py]] = await place(rest); await move(px, py); await press(); break; }
      case 'double': { const [[px, py]] = await place(rest); await move(px, py); await press(2); break; }
      case 'rightclick': { const [[px, py]] = await place(rest); await move(px, py); await press(1, 'right'); break; }
      case 'drag': {
        const [[ax, ay], k] = await place(rest);
        await move(ax, ay);
        log(`press ${now()} ${x.toFixed(1)} ${y.toFixed(1)}`);
        await page.mouse.down(); held = true;
        await sleep(0.2);
        const [[bx, by], m] = await place(rest.slice(k));
        await move(bx, by, Math.min(num(rest, k + m, 1.2), 10));
        await sleep(0.15);
        log(`press ${now()} ${x.toFixed(1)} ${y.toFixed(1)}`);
        await page.mouse.up(); held = false;
        break;
      }
      case 'scroll':
        if (w[1] === 'to') { await place(w.slice(2)); break; }
        if (!['up', 'down'].includes(w[1]) || isNaN(+w[2])) throw new Error('scroll up|down <pixels> [seconds] or scroll to "selector"');
        await scroll((w[1] === 'down' ? 1 : -1) * Math.abs(+w[2]), Math.min(num(w, 3, 0.8), 10));
        break;
      case 'type': { const t0 = now(); await type(rest.join(' ')); log(`typing ${t0} ${now()}`); break; }
      case 'key': { const t0 = now(); for (const k of rest) { await page.keyboard.press(chord(k)); await sleep(0.15); } log(`typing ${t0} ${now()}`); break; }
      case 'js': await page.evaluate(rest.join(' ')); break;
      default: throw new Error(`no step "${w[0]}"`);
    }
  } catch (e) {
    if (held) await page.mouse.up().catch(() => {});
    await fail(`line ${n}: ${e.message.split('\n')[0]}`, browser);
  }
  if (w[0] === 'end') break;
}
log(`end ${now()}`);
await waitFor(logPath + '.close', 60);
await browser.close().catch(() => {});
log('done');
process.exit(0);
