// Design drift on a run's results: each Figma frame the run compared with the built screen
// (backend design.py, runner design.py).
//
// A frame is shown over the built screen with a slider (or side by side), the differences boxed
// and numbered on both, and the list of differences: wording and letter case, sizes, weights,
// colours, spacing, missing texts, and what the model saw beyond the texts. Differences that are
// only placeholder content (sample names, numbers, dates) sit apart, quieter. A person accepts
// the differences as intended or rejects them for the developer; with the merge rule on, an
// unreviewed drift needs a reason to approve.
import React, { useState } from 'react';
import { Check, ChevronDown, ExternalLink, X } from 'lucide-react';
import { reviewDesign } from '../api.js';
import { ago, cn, openLink, plural } from '@/lib/utils';
import { useUserNames } from '@/lib/users';
import { Button } from '@/components/ui/button';
import { Badge, Card, Textarea } from '@/components/ui/controls';
import { FigmaLogo } from '@/components/brands';
import { StatusMark } from '@/components/kit';
import { Compare, DiffList, toFrac } from '@/components/compare';

const KIND = { wording: 'Wording', size: 'Text size', weight: 'Weight', colour: 'Colour', spacing: 'Spacing', position: 'Position', missing: 'Missing', extra: 'Not in the design', icon: 'Icon', image: 'Image', border: 'Border', layout: 'Layout' };

export function designBoxes(check) {
  const left = [];
  const right = [];
  for (const d of check.differences || []) {
    const tone = d.content ? 'muted' : 'diff';
    const a = toFrac(d.design, check.width, check.height);
    const b = toFrac(d.built, check.width, check.builtHeight || check.height);
    if (a) left.push({ n: d.n, tone, ...a });
    if (b) right.push({ n: d.n, tone, ...b });
  }
  return { left, right };
}

export default function Design({ checks: initial, me, readOnly, onChange }) {
  const [checks, setChecks] = useState(initial);
  React.useEffect(() => setChecks(initial), [initial]);
  if (!checks?.length) return null;
  const drift = checks.filter((c) => c.state === 'drift');
  const total = drift.reduce((a, c) => a + (c.counts?.drift || 0), 0);
  const review = async (id, decision, note) => {
    const res = await reviewDesign(id, decision, note);
    if (res?.checks) setChecks(res.checks);
    onChange?.();
  };
  return (
    <section className="flex flex-col gap-3" aria-label="Design">
      <div className="mt-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
        <h3 className="m-0 flex items-center gap-2 text-[17px] font-bold leading-6 tracking-[-0.01em]"><FigmaLogo className="size-4" />Design</h3>
        <span className="text-[13px] text-muted">
          {plural(checks.length, 'design')} compared with the built screen
          {total > 0 ? <>, <strong className="font-semibold text-danger-text">{plural(total, 'difference')}</strong></> : ', no drift'}
        </span>
      </div>
      {checks.map((c) => <DesignCheck key={c.id} check={c} me={me} readOnly={readOnly} onReview={review} />)}
    </section>
  );
}

export function DesignCheck({ check, me, readOnly, onReview, compact }) {
  const [hover, setHover] = useState(null);
  const [showContent, setShowContent] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const names = useUserNames(check.review?.by ? [check.review.by] : []);
  const failed = check.state === 'failed' || check.state === 'no_page';
  const diffs = check.differences || [];
  const drift = diffs.filter((d) => !d.content);
  const content = diffs.filter((d) => d.content);
  const { left, right } = designBoxes(check);
  const shown = showContent ? [...left, ...right] : [...left, ...right].filter((b) => b.tone !== 'muted');
  const act = async (decision, text) => {
    setBusy(decision);
    try { await onReview?.(check.id, decision, text); setRejecting(false); setNote(''); setError(null); } catch (e) { setError(e.message); } finally { setBusy(null); }
  };
  const row = (d) => ({ n: d.n, what: d.what, tone: d.content ? 'muted' : 'diff', quiet: d.content, sub: d.detail && d.detail !== d.what ? d.detail : null, kind: d.kind });
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3">
        <div className="min-w-[200px] flex-1">
          <span className="flex min-w-0 items-center gap-2">
            <FigmaLogo className="size-4 shrink-0" />
            <span className="truncate text-[15px] font-semibold">{check.frame || 'Figma frame'}</span>
          </span>
          <div className="mt-px flex flex-wrap items-center gap-x-3 text-xs text-muted">
            {check.path && <span className="font-mono">{check.path}</span>}
            {check.pageUrl && !check.path && <span className="truncate font-mono">{check.pageUrl.replace(/^https?:\/\/[^/]+/, '') || '/'}</span>}
            {check.width && <span>{check.width} px wide</span>}
            <span>{check.source === 'screen' ? 'Linked to this screen' : 'Linked from the work item'}</span>
          </div>
        </div>
        {failed ? <Badge tone="warning" size="sm">{check.state === 'no_page' ? 'No matching page' : 'Not compared'}</Badge>
          : drift.length ? <Badge tone="danger" size="sm">{plural(drift.length, 'difference')}</Badge>
            : <Badge tone="success" size="sm"><Check aria-hidden="true" />Matches the design</Badge>}
        {check.figmaUrl && !compact && <Button variant="subtle" size="sm" onClick={(e) => openLink(e, check.figmaUrl)}>Open in Figma<ExternalLink aria-hidden="true" /></Button>}
      </div>
      {failed ? (
        <p className="m-0 border-t border-line px-4 py-3 text-[13px] text-muted">{check.note || 'TestNinja could not compare this design.'}</p>
      ) : (
        <>
          <div className="border-t border-line px-4 py-3.5">
            <Compare left={{ src: check.designUrl, width: check.width, height: check.height, label: 'Figma', icon: <FigmaLogo /> }}
              right={{ src: check.builtUrl, width: check.width, height: check.builtHeight || check.height, label: 'Built' }}
              leftBoxes={shown.filter((b) => left.includes(b))} rightBoxes={shown.filter((b) => right.includes(b))}
              hover={hover} onHover={setHover} maxHeight={compact ? 380 : 480}
              toolbar={check.summary ? <p className="m-0 text-[13px] leading-5 text-fg-2">{check.summary}</p> : null} />
          </div>
          {diffs.length > 0 && (
            <div className="flex flex-col gap-2 border-t border-line px-4 py-3.5">
              <DiffList items={drift.map(row)} hover={hover} onHover={setHover}
                render={(d) => <Badge tone="outline" size="sm" className="hidden @md:inline-flex">{KIND[d.kind] || 'Difference'}</Badge>}
                empty={<p className="m-0 text-[13px] text-muted">Every text, size, colour and gap follows the design.</p>} />
              {content.length > 0 && (
                <div className="flex flex-col gap-1.5">
                  <button type="button" onClick={() => setShowContent((v) => !v)} aria-expanded={showContent}
                    className="inline-flex items-center gap-1 self-start border-0 bg-transparent p-0 text-xs font-medium text-muted hover:text-fg">
                    <ChevronDown className={cn('size-3.5 transition-transform duration-150', showContent && 'rotate-180')} aria-hidden="true" />
                    {plural(content.length, 'difference')} that {content.length === 1 ? 'is' : 'are'} only placeholder content
                  </button>
                  {showContent && <DiffList items={content.map(row)} hover={hover} onHover={setHover} />}
                </div>
              )}
            </div>
          )}
          {drift.length > 0 && onReview && (
            <div className="flex flex-col gap-3 border-t border-line px-4 py-3">
              {error && <p className="m-0 text-xs text-danger-text">{error}</p>}
              {check.review ? (
                <div className="flex flex-wrap items-center justify-between gap-3 text-[13px] text-fg-2">
                  <span className="flex items-center gap-2">
                    <StatusMark tone={check.review.decision === 'accepted' ? 'success' : 'danger'} size={16} />
                    <span>
                      <strong className="font-semibold text-fg">{check.review.decision === 'accepted' ? 'Accepted as intended' : 'Rejected'}</strong>
                      {' '}by {check.review.by === me ? 'you' : names[check.review.by] || 'a teammate'} {ago(check.review.at)}
                      {check.review.note && <>: {check.review.note}</>}
                    </span>
                  </span>
                  {!readOnly && <Button variant="subtle" size="sm" loading={busy === 'clear'} onClick={() => act('clear')}>Undo</Button>}
                </div>
              ) : rejecting ? (
                <div className="flex flex-col gap-2">
                  <Textarea rows={2} value={note} autoFocus onChange={(e) => setNote(e.target.value)} placeholder="What should match the design, for the developer" aria-label="What should match the design" />
                  <div className="flex justify-end gap-2">
                    <Button variant="subtle" size="sm" onClick={() => setRejecting(false)}>Cancel</Button>
                    <Button size="sm" loading={busy === 'rejected'} onClick={() => act('rejected', note.trim() || null)}>Reject</Button>
                  </div>
                </div>
              ) : !readOnly && (
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <span className="text-[13px] text-muted">Is this how it should look?</span>
                  <span className="flex gap-2">
                    <Button size="sm" onClick={() => setRejecting(true)}><X aria-hidden="true" />Reject</Button>
                    <Button size="sm" variant="secondary" loading={busy === 'accepted'} onClick={() => act('accepted')}><Check aria-hidden="true" />Accept as intended</Button>
                  </span>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </Card>
  );
}
