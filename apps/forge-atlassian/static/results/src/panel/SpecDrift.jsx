// Spec pages that no longer match the app (backend specdrift.py): sentences in this work item's
// linked Confluence pages that the tested, merged app now contradicts. Each has an inline
// comment on its page; the list here links to it. Checked by itself when a tested pull request
// merges, or from the run menu ("Check linked spec pages").
import React, { useState } from 'react';
import { BookOpenCheck, ExternalLink, MessageSquareText, X } from 'lucide-react';
import { dismissSpecFinding } from '../api.js';
import { ago, openLink } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/controls';

export default function SpecDrift({ findings = [], checking, readOnly, onChanged }) {
  const [hidden, setHidden] = useState([]);
  const shown = findings.filter((f) => f.state === 'open' && !hidden.includes(f.id));
  if (!shown.length && !checking) return null;
  const pages = [...new Set(shown.map((f) => f.pageTitle))];
  return (
    <section aria-label="Spec pages to update" className="flex flex-col gap-2.5">
      <div className="mt-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
        <h3 className="m-0 flex items-center gap-2 text-[17px] font-bold leading-6 tracking-[-0.01em]">
          <BookOpenCheck className="size-[18px] text-muted" aria-hidden="true" />Spec pages to update
        </h3>
        <span className="text-[13px] text-muted">
          {checking ? 'Reading the linked pages against this run…'
            : `${shown.length} ${shown.length === 1 ? 'line no longer matches' : 'lines no longer match'} the app, on ${pages.length === 1 ? `“${pages[0]}”` : `${pages.length} pages`}`}
        </span>
      </div>
      <ul className="m-0 flex list-none flex-col gap-2 p-0">
        {shown.map((f) => (
          <li key={f.id} className="flex flex-col gap-2 rounded-[14px] border border-line bg-surface px-4 py-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <a href={f.pageUrl || '#'} onClick={(e) => openLink(e, f.pageUrl)} className="inline-flex items-center gap-1.5 text-[13px] font-semibold">
                {f.pageTitle}<ExternalLink className="size-3" aria-hidden="true" />
              </a>
              <span className="flex items-center gap-2 text-xs text-muted">
                {f.position && <Badge tone="outline" size="sm">Criterion {f.position}</Badge>}{ago(f.createdAt)}
                {!readOnly && (
                  <Button variant="subtle" size="icon-sm" className="size-7" aria-label="Hide this" title="Hide this (the comment stays on the page)"
                    onClick={async () => { setHidden((h) => [...h, f.id]); try { await dismissSpecFinding(f.id); onChanged?.(); } catch { /* shown again on reload */ } }}>
                    <X />
                  </Button>
                )}
              </span>
            </div>
            <blockquote className="m-0 border-l-2 border-line-strong pl-3 text-[13px] leading-5 text-fg-2">{f.sentence}</blockquote>
            <p className="m-0 text-[13px] leading-5 text-fg"><strong className="font-semibold">The app now: </strong>{f.nowDoes}</p>
            {f.commentUrl ? (
              <a href={f.commentUrl} onClick={(e) => openLink(e, f.commentUrl)} className="inline-flex w-fit items-center gap-1.5 text-xs font-medium">
                <MessageSquareText className="size-3.5" aria-hidden="true" />Inline comment on the page
              </a>
            ) : f.commentError ? (
              <span className="text-xs text-warning-text">Confluence did not take the inline comment: {f.commentError}</span>
            ) : null}
          </li>
        ))}
      </ul>
    </section>
  );
}
