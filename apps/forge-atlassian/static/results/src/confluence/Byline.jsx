// The TestNinja byline on Confluence pages ("4 of 6 passed" under the title): opens a list of the
// work items the page mentions (or, on a TestNinja report page, the ones it reports on), each with
// its latest result and approval, and the sentence checks made from this page.
import React, { useEffect, useState } from 'react';
import { listChecks, pageStatus } from '../api.js';
import { ago, openLink } from '@/lib/utils';
import { Message, NinjaMark, Skeleton } from '@/components/kit';
import { Empty, ItemStatus, ListCard, Row } from '../jira/common.jsx';

export default function Byline({ context }) {
  const pageId = context?.extension?.content?.id;
  const [data, setData] = useState(null);
  const [checks, setChecks] = useState([]);
  const [error, setError] = useState(null);
  useEffect(() => {
    if (!pageId) return;
    pageStatus(String(pageId)).then(setData).catch((e) => setError(e.message));
    listChecks(String(pageId)).then((r) => setChecks(r.checks)).catch(() => {});
  }, [pageId]);
  const site = (data?.site || '').replace(/\/$/, '');
  return (
    <div className="flex w-[380px] max-w-full flex-col gap-3 bg-surface p-4 text-fg">
      <header className="flex items-center gap-2.5">
        <NinjaMark size={26} />
        <div className="min-w-0">
          <h1 className="m-0 text-[15px] font-semibold">{data?.report ? 'Report page results' : 'Test results on this page'}</h1>
          <p className="m-0 text-xs text-muted">Latest TestNinja run of each work item{data?.report ? ' in this report' : ' the page mentions'}</p>
        </div>
      </header>
      {error && <Message tone="danger" title="TestNinja could not load">{error}</Message>}
      {!data && !error && <div className="flex flex-col gap-2"><Skeleton className="h-8" /><Skeleton className="h-8" /></div>}
      {data && (
        <ListCard>
          {data.items.length === 0 && <Empty>This page does not mention any work items yet. Paste a work item’s link to see its results here.</Empty>}
          {data.items.map((i) => {
            const url = `${site}/browse/${i.key}`;
            return (
              <Row key={i.key}>
                <a href={url} onClick={(e) => openLink(e, url)} className="w-[72px] shrink-0 font-semibold">{i.key}</a>
                <span className="min-w-0 flex-1 truncate text-fg-2" title={i.statusLine || undefined}>{i.title || i.statusLine || 'Not tested yet'}</span>
                <ItemStatus status={i.status} />
              </Row>
            );
          })}
        </ListCard>
      )}
      {checks.length > 0 && (
        <>
          <h2 className="m-0 text-xs font-semibold text-muted">Sentences checked from this page</h2>
          <ListCard>
            {checks.slice(0, 5).map((c) => (
              <Row key={c.runId} className="items-start">
                <span className="min-w-0 flex-1 text-fg-2">“{c.text}”<span className="block text-xs text-muted">{ago(c.at)} on {c.address.replace(/^https?:\/\//, '')}</span></span>
                <ItemStatus status={{ passed: 'Passed', failed: 'Failed', could_not_verify: 'Not verified', pending: 'Testing' }[c.status] || 'Not tested'} />
              </Row>
            ))}
          </ListCard>
        </>
      )}
    </div>
  );
}
