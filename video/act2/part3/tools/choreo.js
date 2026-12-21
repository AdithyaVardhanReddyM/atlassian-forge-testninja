// Self-playing take (paste into javascript_tool, then stay idle). __play(steps) waits until the extension's
// "debugging" bar goes away (the viewport grows back), so the take has no bar, badge or orange frame.
// Steps: {jump:fn|y,off} instant scroll | {scroll:dy,ms} | {scrollTo:fn,off,ms} | {to:[x,y],ms} | {click:fn,ms,after}
// | {tap:true} | {wait:ms} | {js:fn}. SC = the page's scroller (Jira's work item column, else the document).
(() => {
  if (!window.__cur) {
    const d = document.createElement('div'); d.id = '__cur';
    d.innerHTML = '<svg width="26" height="30" viewBox="0 0 26 30"><path d="M3 2 L3 24 L9 18.5 L13 27.5 L17 25.8 L13 17 L21 17 Z" fill="#111" stroke="#fff" stroke-width="2" stroke-linejoin="round"/></svg>';
    Object.assign(d.style, {position: 'fixed', left: '0', top: '0', zIndex: 2147483647, pointerEvents: 'none', filter: 'drop-shadow(0 2px 3px rgba(0,0,0,.35))'});
    document.documentElement.appendChild(d);
    const r = document.createElement('div');
    Object.assign(r.style, {position: 'fixed', zIndex: 2147483646, pointerEvents: 'none', width: '34px', height: '34px', borderRadius: '50%', border: '3px solid rgba(232,108,32,.9)', opacity: 0});
    document.documentElement.appendChild(r);
    const p = JSON.parse(sessionStorage.__curp || '[1180,420]');
    d.style.transform = `translate(${p[0] - 3}px,${p[1] - 2}px)`;
    window.__cur = {p,
      to(x, y, ms = 700) { d.style.transition = `transform ${ms}ms cubic-bezier(.4,0,.2,1)`; d.style.transform = `translate(${x - 3}px,${y - 2}px)`; this.p = [x, y]; sessionStorage.__curp = JSON.stringify([x, y]); },
      tap() { const [x, y] = this.p; r.style.transition = 'none'; r.style.left = (x - 17) + 'px'; r.style.top = (y - 17) + 'px'; r.style.opacity = 1; r.style.transform = 'scale(.3)'; r.offsetWidth; r.style.transition = 'transform .4s ease-out, opacity .4s ease-out'; r.style.transform = 'scale(1.2)'; r.style.opacity = 0; }};
  }
  const sleep = (ms) => new Promise((res) => setTimeout(res, ms));
  const ease = (k) => (k < .5 ? 4 * k ** 3 : 1 - (-2 * k + 2) ** 3 / 2);
  window.SC = () => document.querySelector('[data-testid="work-item-layout.content-section"]') || document.scrollingElement;
  const scrollBy = async (el, dy, ms) => {
    const y0 = el.scrollTop, t0 = performance.now();
    while (true) { const k = Math.min(1, (performance.now() - t0) / ms); el.scrollTop = y0 + dy * ease(k); if (k >= 1) break; await new Promise(requestAnimationFrame); }
  };
  const el = (f) => (typeof f === 'function' ? f() : document.querySelector(f));
  window.__play = async (steps) => {
    window.__log = ['waiting']; const h0 = innerHeight; const t0 = Date.now();
    await sleep(4000);
    while (innerHeight < h0 + 30 && Date.now() - t0 < 150000) await sleep(150);
    window.__log.push('bar gone ' + (Date.now() - t0)); await sleep(1500);
    for (const s of steps) {
      window.__log.push(JSON.stringify(s).slice(0, 50));
      if (s.jump !== undefined) { const sc = SC(); sc.scrollTop = typeof s.jump === 'number' ? s.jump : sc.scrollTop + el(s.jump).getBoundingClientRect().top - (s.off || 120); }
      if (s.to) { __cur.to(s.to[0], s.to[1], s.ms || 800); await sleep((s.ms || 800) + 150); }
      if (s.click) {
        const e = el(s.click); const b = e.getBoundingClientRect();
        __cur.to(b.x + b.width / 2, b.y + b.height / 2, s.ms || 900); await sleep((s.ms || 900) + 350);
        __cur.tap(); await sleep(120); e.click(); await sleep(s.after || 400);
      }
      if (s.pclick) {
        const e = el(s.pclick); const b = e.getBoundingClientRect();
        const x = b.x + (s.dx ?? b.width / 2), y = b.y + (s.dy ?? b.height / 2);
        __cur.to(x, y, s.ms || 900); await sleep((s.ms || 900) + 350);
        __cur.tap(); await sleep(120);
        const t = document.elementFromPoint(x, y) || e;
        for (const type of ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click'])
          t.dispatchEvent(new (type.startsWith('pointer') ? PointerEvent : MouseEvent)(type, {bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0, view: window, pointerId: 1, isPrimary: true}));
        await sleep(s.after || 400);
      }
      if (s.tap) { const [x, y] = __cur.p; __cur.tap(); await sleep(120); const e = document.elementFromPoint(x, y); e && e.click(); await sleep(s.after || 400); }
      if (s.scroll) await scrollBy(SC(), s.scroll, s.ms || 2000);
      if (s.scrollTo) await scrollBy(SC(), el(s.scrollTo).getBoundingClientRect().top - (s.off || 120), s.ms || 2000);
      if (s.js) await s.js();
      if (s.wait) await sleep(s.wait);
    }
    window.__log.push('done');
  };
  return 'choreo ready';
})()
