// Accessibility: an axe-core audit of every page the tester visited, against the team's WCAG level
// (settings), on the preview and on the address it is compared with.
//
//   the headline   how many issues, on how many pages and elements; by severity; the share of the
//                  level's rules the pages pass; how many issues this change brings in
//   per page       the rules each page breaks, worst first, with the WCAG criteria they map to
//   per rule       each element (selector and HTML), what to fix, a link to the rule's guide,
//                  a Jira bug prefilled with all of it, and a prompt for a coding agent
import React, { useMemo, useState } from 'react';
import { ChevronDown, ExternalLink, Monitor, Plus, Smartphone, Tablet } from 'lucide-react';
import { a11yBug, a11yDraft } from '../api.js';
import { cn, openLink, plural } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Badge, Card, Field, Input, Segmented } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { CopyButton, StatusMark } from '@/components/kit';

const SCREEN_ICON = { desktop: Monitor, tablet: Tablet, phone: Smartphone };
const SCREEN_NAME = { desktop: 'Desktop', laptop: 'Laptop', tablet: 'Tablet', phone: 'Phone' };

export const SEVERITY = {
  critical: { label: 'Critical', color: 'var(--tn-sev-critical)', shape: 'triangle' },
  serious: { label: 'Serious', color: 'var(--tn-sev-serious)', shape: 'square' },
  moderate: { label: 'Moderate', color: 'var(--tn-sev-moderate)', shape: 'circle' },
  minor: { label: 'Minor', color: 'var(--tn-sev-minor)', shape: 'diamond' },
};
// The WCAG success criteria axe's rules map to most often, by number.
const SC = {
  '1.1.1': 'Non-text content', '1.3.1': 'Info and relationships', '1.3.5': 'Identify input purpose', '1.4.1': 'Use of colour',
  '1.4.3': 'Contrast (minimum)', '1.4.4': 'Resize text', '1.4.10': 'Reflow', '1.4.11': 'Non-text contrast', '1.4.12': 'Text spacing',
  '2.1.1': 'Keyboard', '2.2.1': 'Timing adjustable', '2.4.1': 'Bypass blocks', '2.4.2': 'Page titled', '2.4.4': 'Link purpose',
  '2.4.7': 'Focus visible', '2.5.3': 'Label in name', '2.5.8': 'Target size (minimum)', '3.1.1': 'Language of page', '3.3.2': 'Labels or instructions',
  '4.1.1': 'Parsing', '4.1.2': 'Name, role, value',
};

// The severity's mark: a shape as well as a colour, so it never rests on colour alone.
export function SeverityMark({ impact, size = 11 }) {
  const s = SEVERITY[impact] || SEVERITY.minor;
  const h = size;
  return (
    <svg width={h} height={h} viewBox="0 0 12 12" aria-hidden="true" className="shrink-0">
      {s.shape === 'triangle' && <path d="M6 1 11.2 10.5H.8Z" fill={s.color} />}
      {s.shape === 'square' && <rect x="1.5" y="1.5" width="9" height="9" rx="1.5" fill={s.color} />}
      {s.shape === 'circle' && <circle cx="6" cy="6" r="4.8" fill={s.color} />}
      {s.shape === 'diamond' && <path d="M6 .8 11.2 6 6 11.2.8 6Z" fill={s.color} />}
    </svg>
  );
}

export default function Accessibility({ data, readOnly }) {
  const pages = data.pages.filter((p) => p.a11y);
  const a = data.summary?.a11y;
  const [filter, setFilter] = useState('all');
  if (!a || !pages.length) return null;
  const knowNew = a.new != null;
  const showPages = pages.map((p) => ({
    ...p,
    rules: (p.a11y.rules || []).filter((r) => (filter === 'new' ? r.newElements > 0 : filter === 'serious' ? ['critical', 'serious'].includes(r.impact) : true)),
  }));
  return (
    <section className="flex flex-col gap-3" aria-label="Accessibility">
      <div className="mt-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
        <h3 className="m-0 text-[17px] font-bold leading-6 tracking-[-0.01em]">Accessibility</h3>
        <span className="text-[13px] text-muted">Audited against {a.standard || 'WCAG'} with axe-core</span>
      </div>
      <Card className="overflow-hidden">
        <div className="grid gap-5 px-5 py-4 @xl:grid-cols-[minmax(0,1fr)_auto]">
          <div className="min-w-0">
            <div className="flex items-baseline gap-3">
              <span className="text-[44px] font-extrabold leading-[48px] tracking-[-0.03em] text-fg tabular-nums">{a.issues}</span>
              <span className="text-[15px] text-muted">{a.issues ? `${a.issues === 1 ? 'issue' : 'issues'} found on ${plural(a.audited, 'page')} and ${plural(a.elements, 'element')}` : `issues found on ${plural(a.audited, 'page')}`}</span>
            </div>
            <ul className="m-0 mt-3 flex list-none flex-wrap gap-x-5 gap-y-1.5 p-0">
              {Object.entries(SEVERITY).map(([k, s]) => (
                <li key={k} className="flex items-center gap-2 text-[15px]">
                  <SeverityMark impact={k} size={12} />
                  <span className="font-bold tabular-nums text-fg">{a.bySeverity?.[k] || 0}</span>
                  <span className="text-fg-2">{s.label}</span>
                </li>
              ))}
            </ul>
          </div>
          <div className="flex flex-col items-start gap-2 @xl:items-end">
            {a.score != null && (
              <div className="flex items-center gap-3 rounded-2xl border border-line px-4 py-2.5" title="The share of this level's rules the pages pass">
                <span className={cn('text-[26px] font-extrabold leading-8 tabular-nums', a.score >= 90 ? 'text-success-text' : a.score >= 75 ? 'text-warning-text' : 'text-danger-text')}>{a.score}%</span>
                <Badge tone="information">{a.standard || 'WCAG'}</Badge>
              </div>
            )}
            {knowNew && (
              <span className="text-[13px] text-fg-2">
                {a.new ? <strong className="font-semibold text-danger-text">{a.new} new in this change</strong> : <strong className="font-semibold text-success-text">No new issues</strong>}
                {data.summary?.compareLabel ? `, ${a.before ?? 0} already on ${data.summary.compareLabel}` : ''}
              </span>
            )}
          </div>
        </div>
        {a.issues > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-5 py-2.5">
            <Segmented size="sm" label="Show" value={filter} onChange={setFilter}
              options={[{ value: 'all', label: <>All<span className="hidden @md:inline">&nbsp;issues</span></> }, ...(knowNew ? [{ value: 'new', label: <>New<span className="hidden @md:inline">&nbsp;in this change</span></> }] : []), { value: 'serious', label: 'Critical and serious' }]} />
          </div>
        )}
        <ul className="m-0 list-none divide-y divide-line border-t border-line p-0">
          {showPages.map((p) => <PageRow key={p.id} page={p} readOnly={readOnly} knowNew={knowNew} />)}
        </ul>
      </Card>
    </section>
  );
}

function PageRow({ page, readOnly, knowNew }) {
  const total = page.rules.reduce((n, r) => n + r.elements, 0);
  const fresh = page.rules.reduce((n, r) => n + (r.newElements || 0), 0);
  const [open, setOpen] = useState(fresh > 0);
  const Icon = SCREEN_ICON[page.screen] || Monitor;
  return (
    <li>
      <button type="button" onClick={() => total && setOpen(!open)} aria-expanded={total ? open : undefined}
        className={cn('flex w-full items-center gap-3 border-0 bg-transparent px-5 py-3 text-left', total ? 'cursor-pointer hover:bg-muted-bg' : 'cursor-default')}>
        {total ? <ChevronDown className={cn('size-4 shrink-0 text-muted transition-transform', !open && '-rotate-90')} aria-hidden="true" /> : <StatusMark tone="success" size={16} />}
        <span className="min-w-0 flex-1">
          <span className="block truncate font-mono text-[13px] text-fg" title={page.url}>{page.path || page.url}</span>
          <span className="flex flex-wrap items-center gap-x-3 text-xs text-muted">
            <span className="inline-flex items-center gap-1.5"><Icon className="size-3" aria-hidden="true" />{SCREEN_NAME[page.screen] || page.screen}</span>
            {page.title && <span className="truncate">{page.title}</span>}
            {page.a11y.score != null && <span>{page.a11y.score}% of rules pass</span>}
          </span>
        </span>
        {knowNew && fresh > 0 && <Badge tone="danger" size="sm">{fresh} new</Badge>}
        <span className="shrink-0 text-[13px] text-muted">{total ? plural(total, 'issue') : 'No issues'}</span>
      </button>
      {open && total > 0 && (
        <ul className="m-0 flex list-none flex-col gap-2 px-5 pb-4 pt-0.5">
          {page.rules.map((r) => <Rule key={r.id} rule={r} page={page} readOnly={readOnly} knowNew={knowNew} />)}
        </ul>
      )}
    </li>
  );
}

function Rule({ rule, page, readOnly, knowNew }) {
  const [open, setOpen] = useState(false);
  const [filing, setFiling] = useState(false);
  const sev = SEVERITY[rule.impact] || SEVERITY.minor;
  const prompt = useMemo(() => fixPrompt(rule, page), [rule, page]);
  return (
    <li className="overflow-hidden rounded-[12px] border border-line">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
        className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 border-0 bg-transparent px-3.5 py-2.5 text-left hover:bg-muted-bg">
        <span className="flex min-w-[13rem] flex-1 items-center gap-2.5">
          <SeverityMark impact={rule.impact} />
          <span className="min-w-0">
            <span className="block text-[13px] font-semibold leading-5 text-fg">{rule.help}</span>
            <span className="block text-xs leading-4 text-muted">
              {sev.label}, {rule.wcag?.length ? `WCAG ${rule.wcag.map((c) => `${c}${SC[c] ? ` ${SC[c]}` : ''}`).join(', ')}` : 'best practice'}{rule.level ? ` (level ${rule.level})` : ''}
            </span>
          </span>
        </span>
        <span className="flex shrink-0 items-center gap-2 pl-[22px] @md:pl-0">
          {knowNew && rule.newElements > 0 && <Badge tone="danger" size="sm">New</Badge>}
          <span className="text-xs text-muted">{plural(rule.elements, 'element')}</span>
          <ChevronDown className={cn('size-4 text-muted transition-transform', open && 'rotate-180')} aria-hidden="true" />
        </span>
      </button>
      {open && (
        <div className="flex flex-col gap-3 border-t border-line px-3.5 py-3">
          {rule.description && <p className="m-0 text-[13px] leading-5 text-fg-2">{rule.description}.</p>}
          <ol className="m-0 flex list-none flex-col gap-2 p-0">
            {rule.nodes.map((n, i) => (
              <li key={i} className="flex flex-col gap-1.5 rounded-[10px] border border-line px-3 py-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <code className="min-w-0 truncate font-mono text-xs text-fg">{n.target}</code>
                  {knowNew && n.new && <Badge tone="danger" size="sm">New in this change</Badge>}
                </div>
                <pre className="m-0 overflow-x-auto whitespace-pre-wrap break-all rounded-md bg-sunken px-2.5 py-1.5 font-mono text-[11.5px] leading-[18px] text-fg-2">{n.html}</pre>
                {n.summary && <p className="m-0 whitespace-pre-line text-xs leading-[18px] text-fg-2">{n.summary.replace(/^Fix any of the following:\s*/i, 'What axe looked for and did not find (any one of these fixes it):\n• ').replace(/^Fix all of the following:\s*/i, 'What axe found wrong (fix all of these):\n• ').replace(/\n\s+/g, '\n• ')}</p>}
              </li>
            ))}
          </ol>
          {rule.elements > rule.nodes.length && <p className="m-0 text-xs text-muted">And {plural(rule.elements - rule.nodes.length, 'more element')} like these.</p>}
          {filing ? <FileBug pageId={page.id} ruleId={rule.id} onClose={() => setFiling(false)} /> : (
            <div className="flex flex-wrap items-center gap-2">
              {!readOnly && <Button size="sm" onClick={() => setFiling(true)}><Plus aria-hidden="true" />Create work item</Button>}
              <CopyButton text={prompt} label="Copy fix prompt" />
              {rule.helpUrl && (
                <Button variant="subtle" size="sm" onClick={(e) => openLink(e, rule.helpUrl)}><ExternalLink aria-hidden="true" />How to fix it</Button>
              )}
            </div>
          )}
        </div>
      )}
    </li>
  );
}

function fixPrompt(rule, page) {
  const lines = [
    `Fix this accessibility issue (${rule.impact}, ${rule.wcag?.length ? `WCAG ${rule.wcag.join(', ')}` : 'best practice'}) on ${page.url}:`,
    `${rule.help}. ${rule.description || ''}`.trim(),
    '', 'Elements:',
    ...rule.nodes.map((n) => `- ${n.target}\n  ${n.html}\n  ${(n.summary || '').replace(/\s+/g, ' ')}`),
  ];
  if (rule.helpUrl) lines.push('', `Guidance: ${rule.helpUrl}`);
  lines.push('', 'Keep the change small. When it is pushed, TestNinja audits the page again on the new commit.');
  return lines.join('\n');
}

// A Jira bug for one accessibility issue, prefilled by TestNinja.
function FileBug({ pageId, ruleId, onClose }) {
  const [draft, setDraft] = useState(null);
  const [summary, setSummary] = useState('');
  const [type, setType] = useState('');
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);
  const [error, setError] = useState(null);
  React.useEffect(() => {
    a11yDraft(pageId, ruleId).then((d) => { setDraft(d); setSummary(d.summary); setType(d.issueTypes[0]?.id || ''); }).catch((e) => setError(e.message));
  }, [pageId, ruleId]);
  const create = async () => {
    setBusy(true);
    try { setDone(await a11yBug(pageId, ruleId, summary.trim(), type)); setError(null); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  if (done) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-line px-3 py-2 text-[13px]">
        <span className="flex items-center gap-2"><StatusMark tone="success" size={16} />Created <a href={done.url} onClick={(e) => openLink(e, done.url)} className="font-semibold">{done.key}</a>, linked to this work item.</span>
        <Button variant="subtle" size="sm" onClick={onClose}>Close</Button>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-3 rounded-[10px] border border-line px-3 py-3">
      {draft?.existing?.length > 0 && (
        <p className="m-0 text-xs text-warning-text">Already filed from this issue: {draft.existing.map((x) => x.key).join(', ')}</p>
      )}
      <div className="grid gap-3 @lg:grid-cols-[minmax(0,1fr)_180px]">
        <Field label="Summary" error={error}>
          <Input value={summary} onChange={(e) => setSummary(e.target.value)} disabled={!draft} />
        </Field>
        <Field label="Type">
          <Select value={type} onValueChange={setType} options={(draft?.issueTypes || []).map((t) => ({ value: t.id, label: t.name }))} />
        </Field>
      </div>
      <p className="m-0 text-xs text-muted">The description lists every element, its HTML, what to fix and the WCAG criteria. Labelled accessibility.</p>
      <div className="flex justify-end gap-2">
        <Button variant="subtle" size="sm" onClick={onClose}>Cancel</Button>
        <Button variant="primary" size="sm" loading={busy} disabled={!draft || !summary.trim() || !type} onClick={create}>Create</Button>
      </div>
    </div>
  );
}
