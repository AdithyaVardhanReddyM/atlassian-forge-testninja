// Capture the grocery app's real screens at iPhone 16 Pro size (402 x 874 @3x) over the Chrome DevTools Protocol.
// Usage: node tools/capture-phone.mjs <out-dir>   (expects ~/Developer/grocery-app/dist built with `npm run build`)
import { spawn } from 'node:child_process';
import { writeFileSync, mkdirSync } from 'node:fs';
import { homedir } from 'node:os';

const OUT = process.argv[2];
const URL = `file://${homedir()}/Developer/grocery-app/dist/index.html`;
mkdirSync(OUT, { recursive: true });
const chrome = spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', [
  '--headless=new', '--disable-gpu', '--hide-scrollbars', '--remote-debugging-port=9334', '--allow-file-access-from-files',
  `--user-data-dir=${OUT}/../chrome-prof-phone`, '--no-first-run', '--no-default-browser-check', 'about:blank',
], { stdio: 'ignore' });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let ver;
for (let i = 0; i < 50; i++) { try { ver = await (await fetch('http://127.0.0.1:9334/json/list')).json(); if (ver.length) break; } catch {} await sleep(200); }
const page = ver.find((t) => t.type === 'page');
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener('open', r));
let id = 0; const waits = new Map();
ws.addEventListener('message', (e) => { const m = JSON.parse(e.data); if (m.id && waits.has(m.id)) { waits.get(m.id)(m); waits.delete(m.id); } });
const send = (method, params = {}) => new Promise((r) => { const i = ++id; waits.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const evalJs = async (expr) => (await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true })).result?.result?.value;

await send('Page.enable'); await send('Runtime.enable');
await send('Emulation.setDeviceMetricsOverride', { width: 402, height: 874, deviceScaleFactor: 3, mobile: true });
const shot = async (name) => { const r = await send('Page.captureScreenshot', { format: 'png' }); writeFileSync(`${OUT}/${name}.png`, Buffer.from(r.result.data, 'base64')); console.log('shot', name); };
const rect = (sel) => evalJs(`(() => { const r = document.querySelector(${JSON.stringify(sel)}).getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; })()`);
const tap = async (sel) => { const r = await rect(sel); const x = r.x + r.w / 2, y = r.y + r.h / 2; for (const type of ['mouseMoved', 'mousePressed', 'mouseReleased']) await send('Input.dispatchMouseEvent', { type, x, y, button: 'left', clickCount: 1 }); await sleep(250); };
const rects = {};

await send('Page.navigate', { url: URL }); await sleep(1200);
await evalJs('document.fonts.ready.then(() => Promise.all([...document.images].map(i => i.complete ? 1 : new Promise(r => { i.onload = i.onerror = r; }))))');
await sleep(300);
await shot('ph-checkout');
rects.deliver = await rect('[data-deliver]');
rects.change = await rect('[data-change]');
rects.place = await rect('[data-place]');

await tap('[data-change]'); await shot('ph-sheet');
rects.optWork = await rect('[data-addr="work"]');
rects.optHome = await rect('[data-addr="home"]');
rects.confirm = await rect('[data-confirm]');
await tap('[data-addr="home"]'); await shot('ph-sheet-home');
await tap('[data-confirm]'); await shot('ph-checkout-home');
rects.deliverHome = await rect('[data-deliver]');

await evalJs(`document.querySelector('[data-place]').classList.add('pressed'); true`); await sleep(80); await shot('ph-place-pressed');
await tap('[data-place]'); await sleep(200); await shot('ph-confirmed');
rects.confirmAddress = await rect('[data-confirm-address]');
writeFileSync(`${OUT}/rects.json`, JSON.stringify({ viewport: { w: 402, h: 874, dpr: 3 }, ...rects }, null, 2));
console.log(JSON.stringify(rects));
ws.close(); chrome.kill();
