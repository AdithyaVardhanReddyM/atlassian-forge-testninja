// A criterion's API evidence: each call the tester made (or a request the page sent that it
// checked), the exact checks with their actual values, and values it saved for later steps.
// Checks are evaluated by TestNinja in code, so a failed check is shown as plainly as a failure.
import React, { useState } from 'react';
import { ArrowLeftRight, Bookmark, ChevronDown, ChevronRight } from 'lucide-react';
import { StatusMark } from '@/components/kit';
import { cn } from '@/lib/utils';
import { shortUrl } from '../RichText.jsx';

export const statusTone = (status) => (!status ? 'text-danger-text' : status >= 400 ? 'text-danger-text' : status >= 300 ? 'text-warning-text' : 'text-success-text');
const OPS = {
  equals: 'is', not_equals: 'is not', contains: 'contains', not_contains: 'does not contain', exists: 'exists', not_exists: 'does not exist',
  greater_than: 'is more than', less_than: 'is less than', at_least: 'is at least', at_most: 'is at most', matches: 'matches', is_type: 'is a', length_equals: 'has length',
};

export function pretty(text) {
  if (text == null) return '';
  try { return JSON.stringify(JSON.parse(text), null, 2); } catch { return String(text); }
}

export function CodeBlock({ label, text }) {
  if (!text) return null;
  return (
    <div className="min-w-0">
      <div className="mb-1 text-[11px] font-semibold uppercase tracking-[0.04em] text-muted">{label}</div>
      <pre className="m-0 max-h-[260px] overflow-auto whitespace-pre-wrap break-all rounded-lg border border-line bg-sunken px-3 py-2 font-mono text-[12px] leading-[18px] text-fg">{pretty(text)}</pre>
    </div>
  );
}

export function Headers({ label, headers }) {
  const rows = Object.entries(headers || {});
  if (!rows.length) return null;
  return (
    <div className="min-w-0">
      <div className="mb-1 text-[11px] font-semibold uppercase tracking-[0.04em] text-muted">{label}</div>
      <dl className="m-0 grid grid-cols-[minmax(0,auto)_minmax(0,1fr)] gap-x-3 gap-y-0.5 font-mono text-[12px] leading-[18px]">
        {rows.map(([k, v]) => <React.Fragment key={k}><dt className="text-muted">{k}</dt><dd className="m-0 break-all text-fg">{v}</dd></React.Fragment>)}
      </dl>
    </div>
  );
}

function Call({ call, checks }) {
  const [open, setOpen] = useState(checks.some((c) => !c.passed));
  return (
    <li className="overflow-hidden rounded-[10px] border border-line">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
        className="flex w-full flex-wrap items-center gap-x-2.5 gap-y-0.5 border-0 bg-transparent px-3 py-2 text-left hover:bg-muted-bg @md:flex-nowrap">
        {open ? <ChevronDown className="size-3.5 shrink-0 text-muted" aria-hidden="true" /> : <ChevronRight className="size-3.5 shrink-0 text-muted" aria-hidden="true" />}
        <span className="shrink-0 font-mono text-[11px] font-semibold text-fg-2 @md:w-[52px]">{call.method}</span>
        {/* On a narrow panel the address takes its own line, so it is not cut to a few letters. */}
        <span className="order-last basis-full truncate pl-6 font-mono text-[12px] text-fg @md:order-none @md:min-w-0 @md:flex-1 @md:basis-auto @md:pl-0" title={call.url}>{shortUrl(call.url, 70)}</span>
        {call.source === 'page' && <span className="shrink-0 text-xs text-muted">sent by the page</span>}
        <span className={cn('ml-auto shrink-0 font-mono text-[12px] font-semibold @md:ml-0', statusTone(call.status))}>{call.status || 'no answer'}</span>
        {call.ms != null && <span className="shrink-0 text-right font-mono text-[12px] text-muted @md:w-[52px]">{call.ms} ms</span>}
      </button>
      {checks.length > 0 && (
        <ul className="m-0 flex list-none flex-col gap-1 border-t border-line px-3 py-2 pl-[38px]">
          {checks.map((c, i) => (
            <li key={i} className="flex items-start gap-2 text-[13px] leading-5">
              <StatusMark tone={c.passed ? 'success' : 'danger'} size={15} className="mt-0.5" label={c.passed ? 'Check passed' : 'Check failed'} />
              <span className="min-w-0">
                <code className="font-mono text-[12px]">{c.path}</code> {OPS[c.operator] || c.operator}{' '}
                {!['exists', 'not_exists'].includes(c.operator) && <code className="font-mono text-[12px] font-semibold">{c.expected}</code>}
                {!c.passed && <span className="text-danger-text">; it was <code className="font-mono text-[12px]">{c.actual}</code></span>}
              </span>
            </li>
          ))}
        </ul>
      )}
      {open && (
        <div className="grid gap-3 border-t border-line px-3 py-3 @2xl:grid-cols-2">
          {call.error && <p className="m-0 text-[13px] text-danger-text @2xl:col-span-2">{call.error}</p>}
          <div className="flex min-w-0 flex-col gap-3">
            <Headers label="Request headers" headers={call.requestHeaders} />
            <CodeBlock label="Request body" text={call.requestBody} />
          </div>
          <div className="flex min-w-0 flex-col gap-3">
            <Headers label="Response headers" headers={call.responseHeaders} />
            <CodeBlock label="Response body" text={call.responseBody} />
          </div>
        </div>
      )}
    </li>
  );
}

export default function ApiEvidence({ api }) {
  if (!api || !(api.calls?.length || api.checks?.length || api.values?.length)) return null;
  const checks = api.checks || [];
  const failed = checks.filter((c) => !c.passed).length;
  return (
    <div className="rounded-[10px] border border-line px-3.5 py-3">
      <div className="mb-2 flex items-center gap-1.5 text-xs font-bold leading-4 text-fg-2 [&_svg]:size-3.5">
        <ArrowLeftRight aria-hidden="true" />API calls and checks
        {checks.length > 0 && <span className={cn('ml-auto font-semibold', failed ? 'text-danger-text' : 'text-success-text')}>{failed ? `${failed} of ${checks.length} checks failed` : `${checks.length} checks passed`}</span>}
      </div>
      <ul className="m-0 flex list-none flex-col gap-2 p-0">
        {(api.calls || []).map((call) => <Call key={call.id} call={call} checks={checks.filter((c) => c.call === call.id)} />)}
      </ul>
      {(api.values || []).length > 0 && (
        <ul className="m-0 mt-2 flex list-none flex-col gap-1 p-0">
          {api.values.map((v, i) => (
            <li key={i} className="flex items-center gap-2 text-[13px] text-fg-2">
              <Bookmark className="size-3.5 shrink-0 text-faint" aria-hidden="true" />
              Saved <code className="font-mono text-[12px] font-semibold text-fg">{v.name}</code> = <code className="font-mono text-[12px]">{v.value}</code>
              <span className="text-xs text-muted">from {v.from}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
