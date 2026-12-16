// TestNinja live relay, run inside a run's Daytona sandbox:  node relay.js <streamPort> <port> [recordDir]
//
// agent-browser streams the page it drives over a WebSocket on localhost (`stream enable`); that
// socket also accepts mouse and keyboard input. This relay is the only thing reachable from
// outside the sandbox (through a signed Daytona link), and it only ever sends: viewers get the
// frames and the page address, and nothing they send reaches the browser.
//
//   GET /events     server-sent events: {type:"frame",seq,data,w,h} and {type:"url",url,title}
//   GET /frame.jpg  the latest frame (for viewers that poll)
//   GET /status     {url, title, seq, w, h, at}
//
// With a recordDir, frames are also written there as <epoch ms>.jpg while <recordDir>/on exists:
// the recording for browsers agent-browser cannot record itself (Firefox).
const http = require('http');
const fs = require('fs');

const [streamPort, port, recordDir] = process.argv.slice(2);
let latest = null;          // Buffer of the newest JPEG
let latestB64 = null;
let meta = { w: 0, h: 0 };
let page = { url: null, title: null };
let seq = 0;
let lastAt = 0;
const clients = new Set();

function send(res, obj) {
  // A slow viewer skips frames instead of queueing them.
  if (obj.type === 'frame' && res.writableLength > 2_000_000) return;
  res.write(`data: ${JSON.stringify(obj)}\n\n`);
}
function broadcast(obj) { for (const res of clients) send(res, obj); }

function connect() {
  let ws;
  try {
    ws = new WebSocket(`ws://127.0.0.1:${streamPort}/?maxFps=8`);
  } catch (e) {
    setTimeout(connect, 1000);
    return;
  }
  ws.onmessage = (ev) => {
    let d;
    try { d = JSON.parse(typeof ev.data === 'string' ? ev.data : Buffer.from(ev.data).toString()); } catch { return; }
    if (d.type === 'frame' && d.data) {
      latestB64 = d.data;
      latest = Buffer.from(d.data, 'base64');
      seq += 1;
      lastAt = Date.now();
      meta = { w: Math.round(d.metadata?.deviceWidth || 0), h: Math.round(d.metadata?.deviceHeight || 0) };
      if (recordDir && fs.existsSync(`${recordDir}/on`)) {
        fs.writeFile(`${recordDir}/${lastAt}.jpg`, latest, () => {});
      }
      broadcast({ type: 'frame', seq, data: d.data, ...meta });
    } else if (d.type === 'url' && d.url) {
      page = { ...page, url: d.url };
      broadcast({ type: 'url', ...page });
    } else if (d.type === 'tabs' && Array.isArray(d.tabs)) {
      const active = d.tabs.find((t) => t.active);
      if (active) {
        page = { url: active.url, title: active.title };
        broadcast({ type: 'url', ...page });
      }
    }
  };
  ws.onclose = () => setTimeout(connect, 1000);
  ws.onerror = () => {};
}

const server = http.createServer((req, res) => {
  const cors = {
    'Access-Control-Allow-Origin': '*',
    'Access-Control-Allow-Methods': 'GET, OPTIONS',
    'Cache-Control': 'no-store',
  };
  if (req.method === 'OPTIONS') { res.writeHead(204, cors); res.end(); return; }
  if (req.method !== 'GET') { res.writeHead(405, cors); res.end(); return; }
  const path = (req.url || '/').split('?')[0];
  if (path === '/events') {
    res.writeHead(200, { ...cors, 'Content-Type': 'text/event-stream', Connection: 'keep-alive', 'X-Accel-Buffering': 'no' });
    res.write('retry: 1500\n\n');
    if (page.url) send(res, { type: 'url', ...page });
    if (latestB64) send(res, { type: 'frame', seq, data: latestB64, ...meta });
    clients.add(res);
    const ping = setInterval(() => res.write(': ping\n\n'), 15000);
    req.on('close', () => { clearInterval(ping); clients.delete(res); });
    return;
  }
  if (path === '/frame.jpg') {
    if (!latest) { res.writeHead(204, cors); res.end(); return; }
    res.writeHead(200, { ...cors, 'Content-Type': 'image/jpeg', 'X-Frame-Seq': String(seq) });
    res.end(latest);
    return;
  }
  if (path === '/status' || path === '/') {
    res.writeHead(200, { ...cors, 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ ...page, seq, ...meta, at: lastAt, viewers: clients.size }));
    return;
  }
  res.writeHead(404, cors);
  res.end();
});

server.listen(Number(port), '0.0.0.0', connect);
