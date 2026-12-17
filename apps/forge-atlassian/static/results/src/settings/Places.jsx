// Places: the countries a run can test from. TestNinja's own exit points (a small machine in
// each Google Cloud region, started for a run and stopped when idle) and a team's own proxies
// for any other country or for residential addresses.
import React, { useEffect, useMemo, useState } from 'react';
import { Clock3, Globe2, KeyRound, Languages, Pencil, Plus, Trash2 } from 'lucide-react';
import { deletePlace, listPlaces, savePlace } from '../api.js';
import { Button } from '@/components/ui/button';
import { Card, Field, Input } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { Message, Skeleton } from '@/components/kit';
import { Flag } from '@/components/places';
import { CardHead, InlineConfirm, SectionHead } from './parts.jsx';

const CODES = ('AD AE AF AG AL AM AO AR AT AU AZ BA BB BD BE BF BG BH BI BJ BN BO BR BS BT BW BY BZ CA CD CF CG CH CI CL CM CN CO CR '
  + 'CU CV CY CZ DE DJ DK DM DO DZ EC EE EG ER ES ET FI FJ FM FR GA GB GD GE GH GM GN GQ GR GT GW GY HK HN HR HT HU ID IE IL IN IQ '
  + 'IR IS IT JM JO JP KE KG KH KI KM KN KP KR KW KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MG MH MK ML MM MN MO MR MT MU MV '
  + 'MW MX MY MZ NA NE NG NI NL NO NP NR NZ OM PA PE PG PH PK PL PR PS PT PW PY QA RO RS RU RW SA SB SC SD SE SG SI SK SL SM SN SO '
  + 'SR SS ST SV SY SZ TD TG TH TJ TL TM TN TO TR TT TV TW TZ UA UG US UY UZ VA VC VE VN VU WS YE ZA ZM ZW').split(' ');
const regionName = (() => {
  try {
    const names = new Intl.DisplayNames(['en'], { type: 'region' });
    return (c) => names.of(c) || c;
  } catch {
    return (c) => c;
  }
})();
const BLANK = { name: '', country: '', city: '', locale: '', timezone: '', proxy: '' };

export default function Places() {
  const [places, setPlaces] = useState(null);
  const [editing, setEditing] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { listPlaces().then((r) => setPlaces(r.places)).catch((e) => setError(e.message)); }, []);
  const ours = (places || []).filter((p) => p.builtin);
  const own = (places || []).filter((p) => !p.builtin);

  const save = async (p) => {
    setBusy(true);
    try {
      setPlaces((await savePlace({ ...p, proxy: p.proxy || null, city: p.city || null, locale: p.locale || null, timezone: p.timezone || null })).places);
      setEditing(null);
      setError(null);
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const remove = async (id) => {
    setBusy(true);
    try { setPlaces((await deletePlace(id)).places); setConfirm(null); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title="Places" action={!editing && <Button variant="primary" onClick={() => setEditing(BLANK)}><Plus aria-hidden="true" />Add your proxy</Button>}>
        Test what visitors in other countries get: prices, language, what is on offer. A run from a place reaches the app from that country, with its language and time zone. Pick places when you start a run, in a preset, or for pull request runs on the Agent tab.
      </SectionHead>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      {editing && <PlaceForm initial={editing} busy={busy} onSave={save} onCancel={() => setEditing(null)} />}

      <Card className="flex flex-col gap-3 rounded-[18px] p-5">
        <CardHead title="Your proxies">For countries not listed below, or residential addresses on sites that turn away cloud traffic. The address and password stay sealed; only the host shows here.</CardHead>
        {!places ? <Skeleton className="h-[64px] rounded-xl" /> : own.length === 0 ? (
          <p className="m-0 text-[13px] text-muted">None yet. Any HTTP, HTTPS or SOCKS5 proxy works, including a country address from a proxy provider.</p>
        ) : (
          <ul className="m-0 flex list-none flex-col p-0">
            {own.map((p) => (
              <li key={p.id} className="flex flex-col gap-2 border-t border-line py-3 first:border-t-0 first:pt-0">
                <div className="flex items-center gap-3">
                  <Flag country={p.country} className="text-[18px]" />
                  <span className="flex min-w-0 flex-1 flex-col">
                    <span className="truncate text-[14px] font-semibold">{p.name}</span>
                    <span className="truncate text-[13px] text-muted">{[regionName(p.country), p.city, p.locale, p.timezone].filter(Boolean).join(', ')}</span>
                  </span>
                  {p.proxyHost && <span className="hidden shrink-0 font-mono text-xs text-muted @xl:inline">{p.proxyHost}</span>}
                  <Button size="icon-sm" variant="subtle" aria-label={`Edit ${p.name}`} onClick={() => setEditing({ ...BLANK, ...p, proxy: '' })}><Pencil /></Button>
                  <Button size="icon-sm" variant="subtle" aria-label={`Delete ${p.name}`} onClick={() => setConfirm(p.id)}><Trash2 /></Button>
                </div>
                {confirm === p.id && <InlineConfirm busy={busy} onConfirm={() => remove(p.id)} onCancel={() => setConfirm(null)}>Delete the place {p.name}? Presets and settings that use it stop using it.</InlineConfirm>}
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card className="flex flex-col gap-3 rounded-[18px] p-5">
        <CardHead title="TestNinja exit points">{ours.length ? `${ours.length} countries, ready for any run. Each is started when a run needs it and stops on its own after a few idle minutes.` : 'Loading…'}</CardHead>
        {!places ? <Skeleton className="h-[200px] rounded-xl" /> : (
          <ul className="m-0 grid list-none gap-x-6 p-0 @2xl:grid-cols-2 @4xl:grid-cols-3">
            {ours.map((p) => (
              <li key={p.id} className="flex items-center gap-3 border-t border-line py-2.5">
                <Flag country={p.country} className="text-[18px]" />
                <span className="flex min-w-0 flex-1 flex-col">
                  <span className="truncate text-[14px] font-medium">{p.name}</span>
                  <span className="truncate text-xs text-muted">{p.city} · {p.locale} · {p.timezone}</span>
                </span>
              </li>
            ))}
          </ul>
        )}
        <p className="m-0 flex items-start gap-2 text-[13px] text-muted">
          <Globe2 className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          Each run checks where websites see it and shows that next to the results. Exit points are Google Cloud addresses: a site that blocks cloud traffic needs your own proxy.
        </p>
      </Card>
    </div>
  );
}

function PlaceForm({ initial, busy, onSave, onCancel }) {
  const [p, setP] = useState({ ...BLANK, ...initial });
  const set = (k) => (v) => setP((x) => ({ ...x, [k]: v?.target ? v.target.value : v }));
  const countries = useMemo(() => CODES.map((c) => ({ value: c, label: regionName(c), icon: <Flag country={c} /> }))
    .sort((a, b) => a.label.localeCompare(b.label)), []);
  const editing = Boolean(initial.id);
  const ok = p.name.trim() && p.country && (editing || /^(https?|socks5h?):\/\/\S+:\d+/.test(p.proxy.trim()));
  return (
    <Card className="flex flex-col gap-4 rounded-[18px] p-5">
      <CardHead title={editing ? `Edit ${initial.name}` : 'Add your proxy'} />
      <div className="grid gap-4 @3xl:grid-cols-2">
        <Field label="Name"><Input value={p.name} onChange={set('name')} placeholder="Dubai office" autoFocus /></Field>
        <Field label="Country">
          <Select value={p.country} onValueChange={set('country')} options={countries} placeholder="Choose a country" aria-label="Country" />
        </Field>
        <Field label="Proxy" hint={editing ? 'Leave empty to keep the saved address.' : 'scheme://user:password@host:port with http, https or socks5'}>
          <span className="relative block">
            <KeyRound className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden="true" />
            <Input type="password" mono className="pl-9" value={p.proxy} onChange={set('proxy')} placeholder={editing ? '••••••••' : 'http://user:pass@proxy.example.com:3128'} autoComplete="off" />
          </span>
        </Field>
        <Field label="City" optional><Input value={p.city || ''} onChange={set('city')} placeholder="Dubai" /></Field>
        <Field label="Language" optional hint="The browser’s language, such as ar-AE. Empty: the country’s usual one.">
          <span className="relative block">
            <Languages className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden="true" />
            <Input className="pl-9" value={p.locale || ''} onChange={set('locale')} placeholder="ar-AE" />
          </span>
        </Field>
        <Field label="Time zone" optional hint="Such as Asia/Dubai.">
          <span className="relative block">
            <Clock3 className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden="true" />
            <Input className="pl-9" value={p.timezone || ''} onChange={set('timezone')} placeholder="Asia/Dubai" />
          </span>
        </Field>
      </div>
      <div className="flex justify-end gap-2">
        <Button variant="subtle" onClick={onCancel}>Cancel</Button>
        <Button variant="primary" loading={busy} disabled={!ok} onClick={() => onSave(p)}>Save place</Button>
      </div>
    </Card>
  );
}
