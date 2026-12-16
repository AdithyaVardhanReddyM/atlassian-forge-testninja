// Small pieces shared by TestNinja's views outside the work item: gadgets, the bulk run dialog,
// the TestNinja page in Jira, and the Confluence byline and macro.
import React from 'react';
import { Badge } from '@/components/ui/controls';
import { cn, openLink } from '@/lib/utils';

export const ITEM_TONE = {
  Passed: 'success', Failed: 'danger', 'Not verified': 'warning', Testing: 'information', 'Not tested': 'neutral',
  Approved: 'success', 'Awaiting approval': 'warning', 'Changes requested': 'danger', Merged: 'neutral', 'No pull request': 'outline',
};

export function ItemStatus({ status, size = 'sm' }) {
  return <Badge tone={ITEM_TONE[status] || 'neutral'} size={size}>{status}</Badge>;
}

export function IssueLink({ site, issueKey, className }) {
  const url = site ? `${site.replace(/\/$/, '')}/browse/${issueKey}` : null;
  return (
    <a href={url || '#'} onClick={(e) => openLink(e, url)} className={cn('shrink-0 font-semibold', className)}>{issueKey}</a>
  );
}

export function Empty({ children }) {
  return <p className="m-0 px-4 py-6 text-center text-[13px] text-muted">{children}</p>;
}

export function ListCard({ children, className }) {
  return <ul className={cn('m-0 list-none divide-y divide-line overflow-hidden rounded-[14px] border border-line bg-surface p-0', className)}>{children}</ul>;
}

export function Row({ children, className }) {
  return <li className={cn('flex min-w-0 items-center gap-3 px-4 py-2.5 text-[13px] leading-5', className)}>{children}</li>;
}
