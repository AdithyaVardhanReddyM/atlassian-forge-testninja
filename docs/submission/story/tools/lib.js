// Helpers that build raw Excalidraw elements: thin strokes, roughness 0, Nunito, elbow arrows.
window.D = (() => {
  const C = {
    ink: '#1f1f1f', sub: '#5f5f5f', faint: '#8a8a8a', line: '#cfcac6', arrow: '#9a9a9a',
    orange: '#f94e1c', orangeDark: '#c4420a', white: '#ffffff', lane: '#e7e3e0',
  };
  let els = [], files = {}, logos = {};
  const rid = () => Math.random().toString(36).slice(2, 12);
  const seed = () => Math.floor(Math.random() * 2 ** 31);
  const base = (o) => ({
    id: rid(), angle: 0, strokeColor: C.line, backgroundColor: 'transparent', fillStyle: 'solid',
    strokeWidth: 1, strokeStyle: 'solid', roughness: 0, opacity: 100, groupIds: [], frameId: null,
    roundness: null, seed: seed(), version: 1, versionNonce: seed(), isDeleted: false,
    boundElements: [], updated: 1, link: null, locked: false, ...o,
  });
  const ctx = document.createElement('canvas').getContext('2d');
  const measure = (s, size) => { ctx.font = `${size}px Nunito`; return ctx.measureText(s).width; };
  const wrap = (s, size, maxW) => {
    const out = [];
    for (const para of String(s).split('\n')) {
      let line = '';
      for (const w of para.split(' ')) {
        const t = line ? line + ' ' + w : w;
        if (measure(t, size) > maxW && line) { out.push(line); line = w; } else line = t;
      }
      out.push(line);
    }
    return out;
  };
  function reset(logoMap) { els = []; files = {}; logos = logoMap; }
  // text at (x, y); align left|center|right relative to x
  function text(x, y, s, o = {}) {
    const size = o.size || 16, lh = o.lh || 1.3;
    const lines = o.maxW ? wrap(s, size, o.maxW) : String(s).split('\n');
    const w = Math.max(...lines.map((l) => measure(l, size))) + 1;
    const h = lines.length * size * lh;
    const align = o.align || 'left';
    const left = align === 'center' ? x - w / 2 : align === 'right' ? x - w : x;
    const t = lines.join('\n');
    els.push(base({
      type: 'text', x: left, y, width: w, height: h, strokeColor: o.color || C.ink, text: t, originalText: t,
      fontSize: size, fontFamily: 6, textAlign: align, verticalAlign: 'top', containerId: null,
      lineHeight: lh, autoResize: true, baseline: size,
    }));
    return { w, h, lines: lines.length };
  }
  function rect(x, y, w, h, o = {}) {
    els.push(base({
      type: 'rectangle', x, y, width: w, height: h, strokeColor: o.stroke || C.line,
      backgroundColor: o.fill || C.white, strokeStyle: o.dash ? 'dashed' : 'solid',
      strokeWidth: o.sw || 1, roundness: { type: 3, value: o.r ?? 12 },
    }));
  }
  // logo by name, height h, returns width used
  function logo(name, x, y, h) {
    const L = logos[name]; if (!L) { console.log('missing logo ' + name); return 0; }
    const w = h * (L.w / L.h);
    if (!files[name]) files[name] = { id: name, mimeType: L.mime, dataURL: L.url, created: Date.now() };
    els.push(base({ type: 'image', x, y, width: w, height: h, strokeColor: 'transparent', fileId: name, status: 'saved', scale: [1, 1], crop: null }));
    return w;
  }
  function logoRow(names, x, y, h, gap = 8) {
    let cx = x;
    for (const n of names) { cx += logo(n, cx, y, h) + gap; }
    return names.length ? cx - x - gap : 0;
  }
  // card: logos + title on one row, sub text below
  function card(x, y, w, h, o = {}) {
    rect(x, y, w, h, { stroke: o.accent ? C.orange : C.line, sw: o.sw, dash: o.dash, fill: o.fill });
    const pad = o.pad ?? 18, lh = o.logoH ?? 24;
    let tx = x + pad;
    const lw = logoRow(o.logos || [], x + pad, y + pad, lh);
    if (lw) tx += lw + 10;
    const ts = o.titleSize || 19;
    if (o.eyebrow) text(x + pad, y + pad - 2, o.eyebrow, { size: 12, color: C.orange });
    const ty = y + pad + (o.eyebrow ? 18 : 0) + (lw ? (lh - ts * 1.25) / 2 : 0);
    text(tx, ty, o.title || '', { size: ts, color: o.accent ? C.orangeDark : C.ink, maxW: x + w - pad - tx });
    if (o.sub) text(x + pad, y + pad + Math.max(lh, ts * 1.25) + (o.eyebrow ? 18 : 0) + 8, o.sub, { size: o.subSize || 15, color: C.sub, maxW: w - pad * 2, lh: 1.4 });
  }
  // elbow arrow through absolute points
  function arrow(pts, o = {}) {
    const [x0, y0] = pts[0];
    const rel = pts.map(([x, y]) => [x - x0, y - y0]);
    const xs = rel.map((p) => p[0]), ys = rel.map((p) => p[1]);
    els.push(base({
      type: 'arrow', x: x0, y: y0, width: Math.max(...xs) - Math.min(...xs), height: Math.max(...ys) - Math.min(...ys),
      strokeColor: o.color || C.arrow, strokeStyle: o.dash ? 'dashed' : 'solid', strokeWidth: 1,
      points: rel, lastCommittedPoint: null, startBinding: null, endBinding: null,
      startArrowhead: o.both ? 'triangle' : null, endArrowhead: o.none ? null : 'triangle',
      elbowed: pts.length > 2 || !!o.elbow, fixedSegments: null, startIsSpecial: null, endIsSpecial: null,
      roundness: null,
    }));
  }
  // label sitting on a line: white chip behind small text
  function chip(cx, cy, s, o = {}) {
    const size = o.size || 13;
    const w = measure(s, size) + 16, h = size * 1.3 + 8;
    els.push(base({ type: 'rectangle', x: cx - w / 2, y: cy - h / 2, width: w, height: h, strokeColor: 'transparent', backgroundColor: C.white, roundness: { type: 3, value: 6 } }));
    text(cx, cy - (size * 1.3) / 2, s, { size, color: o.color || C.faint, align: 'center' });
  }
  function eyebrow(x, y, s, o = {}) { return text(x, y, s.toUpperCase(), { size: o.size || 13, color: C.orange, align: o.align }); }
  function lane(x, y, w, h, label) {
    rect(x, y, w, h, { stroke: C.lane, fill: 'transparent', r: 16 });
    eyebrow(x + 20, y + 16, label);
  }
  return { C, reset, text, rect, logo, logoRow, card, arrow, chip, eyebrow, lane, measure, get: () => ({ els, files }) };
})();
