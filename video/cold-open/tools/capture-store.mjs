// Capture the Easenook store's real screens, step by step, over the Chrome DevTools Protocol.
import { spawn } from 'node:child_process';
import { writeFileSync, mkdirSync } from 'node:fs';

const OUT = process.argv[2];
const BASE = 'http://localhost:5185';
mkdirSync(OUT, { recursive: true });
const chrome = spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', [
  '--headless=new', '--disable-gpu', '--hide-scrollbars', '--remote-debugging-port=9333',
  `--user-data-dir=${OUT}/../chrome-prof`, '--no-first-run', '--no-default-browser-check', 'about:blank',
], { stdio: 'ignore' });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let ver;
for (let i = 0; i < 50; i++) { try { ver = await (await fetch('http://127.0.0.1:9333/json/list')).json(); if (ver.length) break; } catch {} await sleep(200); }
const page = ver.find((t) => t.type === 'page');
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener('open', r));
let id = 0; const waits = new Map();
ws.addEventListener('message', (e) => { const m = JSON.parse(e.data); if (m.id && waits.has(m.id)) { waits.get(m.id)(m); waits.delete(m.id); } });
const send = (method, params = {}) => new Promise((r) => { const i = ++id; waits.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const evalJs = async (expr) => (await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true })).result?.result?.value;

await send('Page.enable'); await send('Runtime.enable');
await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 2, mobile: false });
const shot = async (name) => { const r = await send('Page.captureScreenshot', { format: 'png' }); writeFileSync(`${OUT}/${name}.png`, Buffer.from(r.result.data, 'base64')); console.log('shot', name); };
const go = async (url) => { await send('Page.navigate', { url }); await sleep(1400); await evalJs('document.fonts.ready.then(() => true)'); await evalJs(`Promise.all([...document.images].map(i => i.complete ? 1 : new Promise(r => { i.onload = i.onerror = r; })))`); await sleep(400); };
const rect = (sel) => evalJs(`(() => { const r = document.querySelector(${JSON.stringify(sel)}).getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; })()`);
const rectByText = (sel, text) => evalJs(`(() => { const el = [...document.querySelectorAll(${JSON.stringify(sel)})].find(e => e.textContent.includes(${JSON.stringify(text)})); const r = el.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; })()`);
const mouse = async (type, x, y) => send('Input.dispatchMouseEvent', { type, x, y, button: 'left', clickCount: 1 });
const rects = {};

// Thursday: the sale is coming. Friday: the sale is live.
await go(`${BASE}/`); await evalJs('localStorage.clear(); sessionStorage.clear(); true');
await go(`${BASE}/?sale=soon`); await shot('home-thu');
await go(`${BASE}/`); await shot('home-fri');
// Scroll to products for a second home frame.
await evalJs('window.scrollTo(0, 560); true'); await sleep(300); await shot('home-fri-grid');

// Checkout with two items in the bag.
await go(`${BASE}/checkout?seed=demo`);
await shot('co-00');
rects.input = await rect('.promo-row input');
rects.apply = await rect('.promo-row button');
rects.summary = await rect('.summary');
rects.totalRowBefore = await rect('.row-strong');
rects.payBefore = await rect('.pay');
await mouse('mouseMoved', rects.input.x + 60, rects.input.y + rects.input.h / 2);
await mouse('mousePressed', rects.input.x + 60, rects.input.y + rects.input.h / 2);
await mouse('mouseReleased', rects.input.x + 60, rects.input.y + rects.input.h / 2);
await sleep(200); await shot('co-01');
const code = 'WINTER20';
for (let i = 0; i < code.length; i++) {
  await send('Input.insertText', { text: code[i] });
  await sleep(120);
  await shot(`co-type-${String(i + 1).padStart(2, '0')}`);
}
await mouse('mouseMoved', rects.apply.x + rects.apply.w / 2, rects.apply.y + rects.apply.h / 2);
await sleep(150); await shot('co-apply-hover');
await mouse('mousePressed', rects.apply.x + rects.apply.w / 2, rects.apply.y + rects.apply.h / 2);
await mouse('mouseReleased', rects.apply.x + rects.apply.w / 2, rects.apply.y + rects.apply.h / 2);
await sleep(350);
await mouse('mouseMoved', 1300, 860);
await sleep(200); await shot('co-applied');
rects.applied = await rect('.promo-applied');
rects.discountRow = await rect('.row-discount');
rects.subtotalRow = await rectByText('.row', 'Subtotal');
rects.totalRow = await rect('.row-strong');
rects.pay = await rect('.pay');
await mouse('mouseMoved', rects.pay.x + rects.pay.w / 2, rects.pay.y + rects.pay.h / 2);
await sleep(200); await shot('co-pay-hover');
await mouse('mousePressed', rects.pay.x + rects.pay.w / 2, rects.pay.y + rects.pay.h / 2);
await mouse('mouseReleased', rects.pay.x + rects.pay.w / 2, rects.pay.y + rects.pay.h / 2);
await sleep(900); await evalJs('document.fonts.ready.then(() => true)');
await mouse('mouseMoved', 1400, 880);
await shot('confirm');
rects.charge = await rect('.confirm-charge');
rects.confirmCard = await rect('.confirm-card');
writeFileSync(`${OUT}/rects.json`, JSON.stringify({ viewport: { w: 1440, h: 900, dpr: 2 }, ...rects }, null, 2));
console.log(JSON.stringify(rects));
ws.close(); chrome.kill();
