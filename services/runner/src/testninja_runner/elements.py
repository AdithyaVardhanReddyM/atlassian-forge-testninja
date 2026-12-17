"""What is on a screen, element by element, for comparing it with a design or another platform.

Web pages: one script reads every visible element that shows text or that a person can use, with
its place on the page (CSS pixels, page coordinates), its font, size, weight and colour, and its
state (a box ticked or not). Phones: agent-device's JSON snapshot gives each element's label,
kind, state and place on the screen, measured in the box it reports as the viewport.

Both come out the same shape: {"w", "h", "items": [{"text", "role", "box": {x, y, w, h}, ...}]},
with boxes in the pixels of the screenshot taken at the same moment.
"""

from __future__ import annotations

import json
import re

# Runs in the page. Own text only (the text nodes directly inside an element), so a card's text
# is its title and its lines, each once, not the card's whole contents again.
DOM_JS = r"""(() => {
const out = [];
const ROLE = {button:'button', a:'link', select:'combobox', textarea:'textbox', img:'img',
  h1:'heading', h2:'heading', h3:'heading', h4:'heading', h5:'heading', h6:'heading', label:'label'};
const hidden = (s) => s.visibility === 'hidden' || s.display === 'none' || +s.opacity < 0.05;
const walker = document.createTreeWalker(document.body || document.documentElement, NodeFilter.SHOW_ELEMENT);
let n = 0;
for (let el = walker.currentNode; el && n < 400; el = walker.nextNode()) {
  const tag = (el.tagName || '').toLowerCase();
  if (['script','style','noscript','template','svg','path','head','meta','link'].includes(tag)) continue;
  const r = el.getBoundingClientRect();
  if (r.width < 2 || r.height < 2) continue;
  const s = getComputedStyle(el);
  if (hidden(s)) continue;
  let own = '';
  for (const c of el.childNodes) if (c.nodeType === 3) own += c.textContent;
  own = own.replace(/\s+/g, ' ').trim();
  let role = el.getAttribute('role') || ROLE[tag] || '';
  if (tag === 'input') role = ['checkbox','radio'].includes(el.type) ? el.type : (el.type === 'range' ? 'slider' : (['submit','button'].includes(el.type) ? 'button' : 'textbox'));
  const usable = ['button','input','select','textarea','a'].includes(tag) || ['switch','checkbox','button','tab','link','menuitem'].includes(role);
  let text = own;
  if (!text && usable) text = (el.getAttribute('aria-label') || el.getAttribute('placeholder') || (tag === 'input' && ['submit','button'].includes(el.type) ? el.value : '') || el.getAttribute('title') || '').trim();
  if (!text && tag === 'img') text = (el.getAttribute('alt') || '').trim();
  if (!text && !usable) continue;
  out.push({text: text.slice(0, 300), role, tag,
    box: {x: Math.round(r.left + scrollX), y: Math.round(r.top + scrollY), w: Math.round(r.width), h: Math.round(r.height)},
    font: {size: parseFloat(s.fontSize) || null, weight: parseInt(s.fontWeight) || 400, family: (s.fontFamily || '').split(',')[0].replace(/["']/g, '').trim()},
    transform: s.textTransform, color: s.color, bg: s.backgroundColor,
    checked: (el.checked === true || el.getAttribute('aria-checked') === 'true') ? true : ((el.checked === false || el.getAttribute('aria-checked') === 'false') ? false : null)});
  n++;
}
const d = document.documentElement;
return JSON.stringify({w: innerWidth, h: innerHeight, sw: d.scrollWidth, sh: d.scrollHeight, items: out});
})()"""

_RGB = re.compile(r"rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:\s*[,/]\s*([\d.]+%?))?\s*\)")


def css_hex(value: str | None) -> str | None:
    """rgb(51, 51, 51) -> #333333; fully transparent colours -> None."""
    m = _RGB.match(value or "")
    if not m:
        return value if (value or "").startswith("#") else None
    alpha = m.group(4)
    if alpha is not None:
        a = float(alpha[:-1]) / 100 if alpha.endswith("%") else float(alpha)
        if a < 0.05:
            return None
    return "#" + "".join(f"{min(255, round(float(m.group(i)))):02x}" for i in (1, 2, 3))


def _result(raw: str):
    """agent-browser `eval --json` wraps the value: {"success", "data": {"result": ...}}."""
    text = (raw or "").strip()
    if "{" not in text:
        return None
    try:
        data = json.loads(text[text.find("{"):])
    except ValueError:
        return None
    value = (data.get("data") or {}).get("result") if isinstance(data, dict) else None
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value if isinstance(value, dict) else (data if "items" in data else None)


def parse_dom(raw: str) -> dict | None:
    data = _result(raw)
    if not data or not isinstance(data.get("items"), list):
        return None
    items = []
    for it in data["items"]:
        box = it.get("box") or {}
        if not all(isinstance(box.get(k), (int, float)) for k in ("x", "y", "w", "h")):
            continue
        text = " ".join(str(it.get("text") or "").split())
        t = it.get("transform")
        if t == "uppercase":
            text = text.upper()
        elif t == "lowercase":
            text = text.lower()
        elif t == "capitalize":
            text = " ".join(w[:1].upper() + w[1:] for w in text.split(" "))
        items.append({"text": text, "role": it.get("role") or "", "tag": it.get("tag") or "",
                      "box": {k: float(box[k]) for k in ("x", "y", "w", "h")},
                      "font": it.get("font") or {}, "color": css_hex(it.get("color")),
                      "bg": css_hex(it.get("bg")), "checked": it.get("checked")})
    return {"w": data.get("w"), "h": data.get("h"), "pageWidth": data.get("sw"),
            "pageHeight": data.get("sh"), "items": items}


# agent-device kinds that mean "a control that takes a tap or a value".
PHONE_KIND = {"button": "button", "switch": "switch", "toggle": "switch", "checkbox": "checkbox",
              "textfield": "textbox", "text-field": "textbox", "textbox": "textbox",
              "searchfield": "textbox", "link": "link", "tab": "tab", "slider": "slider",
              "statictext": "text", "static-text": "text", "text": "text", "image": "img",
              "cell": "row", "heading": "heading", "header": "heading", "navigationbar": "nav",
              "menuitem": "menuitem", "radio": "radio"}


def parse_phone(raw: str) -> dict | None:
    """agent-device `snapshot --json`: {data: {nodes: [...], viewport: {width, height}}}, or the
    nodes at the top. Boxes stay in the viewport's units; `w` and `h` say what they are."""
    text = (raw or "").strip()
    if "{" not in text:
        return None
    try:
        data = json.loads(text[text.find("{"):])
    except ValueError:
        return None
    root = data.get("data") if isinstance(data.get("data"), dict) else data
    nodes = root.get("nodes") or []
    vp = root.get("viewport") or {}
    items = []
    for n in nodes:
        r = n.get("rect") or {}
        if not all(isinstance(r.get(k), (int, float)) for k in ("x", "y", "width", "height")):
            continue
        if r["width"] < 2 or r["height"] < 2:
            continue
        label = " ".join(str(n.get("label") or n.get("text") or n.get("value") or "").split())
        kind = str(n.get("kind") or n.get("role") or n.get("type") or "").lower()
        kind = kind.split(".")[-1].replace("xcuielementtype", "")
        role = PHONE_KIND.get(kind, kind[:20])
        if not label and role not in ("switch", "checkbox", "textbox", "slider", "button"):
            continue
        items.append({"text": label[:300], "role": role,
                      "box": {"x": float(r["x"]), "y": float(r["y"]),
                              "w": float(r["width"]), "h": float(r["height"])},
                      "checked": n.get("checked") if isinstance(n.get("checked"), bool) else None,
                      "value": (str(n.get("value"))[:80] if n.get("value") not in (None, label)
                                else None)})
    width = vp.get("width") or max((i["box"]["x"] + i["box"]["w"] for i in items), default=0)
    height = vp.get("height") or max((i["box"]["y"] + i["box"]["h"] for i in items), default=0)
    if not items or not width or not height:
        return None
    return {"w": float(width), "h": float(height), "items": items[:300]}


def scaled(snapshot: dict | None, image_w: int, image_h: int) -> dict | None:
    """Boxes moved into the screenshot's own pixels (a phone's snapshot is in points; its
    screenshot is two or three times that)."""
    if not snapshot or not snapshot.get("w") or not snapshot.get("h"):
        return snapshot
    sx, sy = image_w / snapshot["w"], image_h / snapshot["h"]
    if abs(sx - 1) < 0.01 and abs(sy - 1) < 0.01:
        return snapshot
    items = [{**i, "box": {"x": i["box"]["x"] * sx, "y": i["box"]["y"] * sy,
                           "w": i["box"]["w"] * sx, "h": i["box"]["h"] * sy}}
             for i in snapshot["items"]]
    return {**snapshot, "w": image_w, "h": image_h, "items": items}


def compact(snapshot: dict | None, limit: int = 160) -> list[dict] | None:
    """The elements as the backend keeps them with a picture of the screen."""
    if not snapshot:
        return None
    out = []
    for i in snapshot["items"][:limit]:
        b = i["box"]
        out.append({"t": i["text"][:120], "r": i["role"],
                    "b": [round(b["x"]), round(b["y"]), round(b["w"]), round(b["h"])],
                    **({"c": i["checked"]} if i.get("checked") is not None else {})})
    return out
