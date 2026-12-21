// node render.mjs <outdir> [names...]
import { chromium } from 'playwright-core';
import fs from 'fs'; import path from 'path';
const T = path.dirname(new URL(import.meta.url).pathname);
const R = '/Users/maduriadithyavardhanreddy/Developer/atlassian-forge';
const out = process.argv[2]; const only = process.argv.slice(3);
const logos = {};
const sized = (s) => { const { w, h } = vb(s); const k = 512 / Math.max(w, h); return s.replace(/<svg\b([^>]*?)\s(width|height)="[^"]*"/g, '<svg$1').replace(/<svg\b([^>]*?)\s(width|height)="[^"]*"/g, '<svg$1').replace('<svg', `<svg width="${Math.round(w * k)}" height="${Math.round(h * k)}"`); };
const svgUrl = (s) => 'data:image/svg+xml;base64,' + Buffer.from(sized(s)).toString('base64');
const vb = (s) => { const m = s.match(/viewBox="([^"]+)"/); const [, , w, h] = m[1].split(/[ ,]+/).map(Number); return { w, h }; };
for (const [k, v] of Object.entries(JSON.parse(fs.readFileSync(T + '/iconify.json')))) logos[k] = { url: svgUrl(v.svg), mime: 'image/svg+xml', w: v.w, h: v.h };
const addSvg = (k, f) => { const s = fs.readFileSync(f, 'utf8'); logos[k] = { url: svgUrl(s), mime: 'image/svg+xml', ...vb(s) }; };
for (const k of ['jira', 'confluence', 'bitbucket', 'loom', 'rovo']) addSvg(k, `${R}/docs/submission/thumbnail-source/logos/${k}-icon.svg`);
addSvg('testninja', `${R}/apps/forge-atlassian/static/icon/testninja-icon.svg`);
addSvg('adk', T + '/../dl-logos/adk.svg');
addSvg('limrun', T + '/../dl-logos/limrun.svg');
logos.daytona = { url: 'data:image/png;base64,' + fs.readFileSync(T + '/../dl-logos/daytona.png').toString('base64'), mime: 'image/png', w: 4140, h: 920 };
const exe = process.env.HOME + '/Library/Caches/ms-playwright/chromium-1260/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing';
const b = await chromium.launch({ executablePath: exe, args: ['--allow-file-access-from-files'] });
const p = await b.newPage();
p.on('console', (m) => console.log('page:', m.text()));
p.on('pageerror', (e) => console.log('err:', e.message));
await p.goto('file://' + T + '/render.html');
await p.addScriptTag({ path: T + '/diagrams.js' });
await p.waitForFunction(() => window.ready, null, { timeout: 120000 });
const names = only.length ? only : await p.evaluate(() => Object.keys(DIAGRAMS));
fs.mkdirSync(out, { recursive: true });
for (const n of names) {
  const res = await p.evaluate(async ([n, logos]) => {
    D.reset(logos); DIAGRAMS[n]();
    const { els, files } = D.get();
    const appState = { exportBackground: true, viewBackgroundColor: '#ffffff', exportWithDarkMode: false };
    const svg = await EX.exportToSvg({ elements: els, appState, files, exportPadding: 48 });
    const blob = await EX.exportToBlob({ elements: els, appState, files, exportPadding: 48, mimeType: 'image/png', getDimensions: (w, h) => ({ width: w * 2, height: h * 2, scale: 2 }) });
    const buf = new Uint8Array(await blob.arrayBuffer()); let s = ''; for (const c of buf) s += String.fromCharCode(c);
    const scene = { type: 'excalidraw', version: 2, source: 'https://excalidraw.com', elements: els, appState: { viewBackgroundColor: '#ffffff', gridSize: null }, files };
    return { svg: svg.outerHTML, png: btoa(s), scene: JSON.stringify(scene) };
  }, [n, logos]);
  fs.writeFileSync(`${out}/${n}.svg`, res.svg);
  fs.writeFileSync(`${out}/${n}.png`, Buffer.from(res.png, 'base64'));
  fs.writeFileSync(`${out}/${n}.excalidraw`, res.scene);
  console.log('wrote', n);
}
await b.close();
