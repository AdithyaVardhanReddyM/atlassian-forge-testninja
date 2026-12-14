// A small, safe renderer for the Markdown the agent writes in its findings.
//
// Supports paragraphs, "- " and "1. " lists, `code`, **bold**, *italic*, [links](https://…),
// bare URLs, and "quoted page text" (shown as a highlighted chip, because quoting what was on
// the page is how the agent proves what it saw). It builds React elements directly and never
// injects HTML, so text from the page under test cannot run script in the panel.
import React from 'react';
import { router } from '@forge/bridge';

// Order matters: code first (its contents are literal), then links, bold, italic, quotes.
const INLINE_SOURCE = [
  '`([^`]+)`',                                   // 1 code
  '\\[([^\\]]+)\\]\\((https?://[^)\\s]+)\\)',    // 2,3 markdown link
  '\\*\\*([^*]+)\\*\\*',                         // 4 bold
  '(?<![\\w*])\\*([^*\\n]+)\\*(?![\\w*])',       // 5 italic
  '(https?://[^\\s<>()"\'`]+[^\\s<>()"\'`.,;:!?])', // 6 bare url
  '[“"]([^”"\\n]{1,160})[”"]',                   // 7 quoted page text
].join('|');

function openLink(e, href) {
  e.preventDefault();
  router.open(href).catch(() => {});
}

export function inline(text, keyPrefix = 'i') {
  if (!text) return null;
  const out = [];
  let last = 0;
  // A fresh matcher per call: bold and italic recurse into inline(), and a shared global
  // regex would have its position reset by the inner call, looping forever.
  const re = new RegExp(INLINE_SOURCE, 'g');
  let m;
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const k = `${keyPrefix}-${m.index}`;
    if (m[1] !== undefined) out.push(<code key={k} className="rt-code">{m[1]}</code>);
    else if (m[2] !== undefined) out.push(<a key={k} href={m[3]} onClick={(e) => openLink(e, m[3])}>{m[2]}</a>);
    else if (m[4] !== undefined) out.push(<strong key={k}>{inline(m[4], k)}</strong>);
    else if (m[5] !== undefined) out.push(<em key={k}>{inline(m[5], k)}</em>);
    else if (m[6] !== undefined) out.push(<a key={k} href={m[6]} onClick={(e) => openLink(e, m[6])}>{shortUrl(m[6])}</a>);
    else if (m[7] !== undefined) out.push(<q key={k} className="rt-quote">{m[7]}</q>);
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

const LIST_ITEM = /^\s*(?:[-*•]|(\d+)[.)])\s+(.*)$/;

export default function RichText({ text, className = '' }) {
  if (!text) return null;
  // Group lines into paragraphs and lists.
  const blocks = [];
  for (const raw of String(text).replace(/\r/g, '').split('\n')) {
    const line = raw.trimEnd();
    const item = line.match(LIST_ITEM);
    const prev = blocks[blocks.length - 1];
    if (!line.trim()) {
      blocks.push({ type: 'gap' });
    } else if (item) {
      const ordered = item[1] !== undefined;
      if (prev && prev.type === 'list' && prev.ordered === ordered) prev.items.push(item[2]);
      else blocks.push({ type: 'list', ordered, items: [item[2]] });
    } else if (prev && prev.type === 'p') {
      prev.lines.push(line.trim());
    } else {
      blocks.push({ type: 'p', lines: [line.trim()] });
    }
  }
  return (
    <div className={`rt ${className}`}>
      {blocks.filter((b) => b.type !== 'gap').map((b, i) => {
        if (b.type === 'list') {
          const Tag = b.ordered ? 'ol' : 'ul';
          return <Tag key={i}>{b.items.map((it, j) => <li key={j}>{inline(it, `${i}-${j}`)}</li>)}</Tag>;
        }
        return <p key={i}>{inline(b.lines.join(' '), `${i}`)}</p>;
      })}
    </div>
  );
}

export function shortUrl(url, max = 48) {
  try {
    const u = new URL(url);
    const s = u.host.replace(/^www\./, '') + (u.pathname === '/' ? '' : u.pathname.replace(/\/$/, ''));
    return s.length > max ? `${s.slice(0, max - 1)}…` : s;
  } catch {
    return url;
  }
}
