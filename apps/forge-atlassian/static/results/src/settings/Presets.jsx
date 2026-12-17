// Run presets: named settings for a run, picked in the panel ("Re-run with a preset"), in a bulk
// run or by an automation rule: dark mode, a language, the role to sign in as, screens, and extra
// instructions for the tester.
import React, { useEffect, useState } from 'react';
import { Languages, Moon, Palette, Pencil, Plus, Trash2, User } from 'lucide-react';
import { deletePreset, listAccounts, listPresets, savePreset } from '../api.js';
import { Button } from '@/components/ui/button';
import { Card, Field, Input, Segmented, Textarea } from '@/components/ui/controls';
import { Select } from '@/components/ui/select';
import { Message, Skeleton } from '@/components/kit';
import { CardHead, InlineConfirm, ScreenPicker, SectionHead, screenLabel } from './parts.jsx';
import { Flag, PlacePicker, placeIn } from '@/components/places';
import { listPlaces } from '../api.js';

const BLANK = { name: '', colorScheme: null, locale: null, testAccountId: null, screens: [], steering: '', places: [] };

export default function Presets() {
  const [data, setData] = useState(null);
  const [accounts, setAccounts] = useState([]);
  const [editing, setEditing] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [places, setPlaces] = useState([]);
  useEffect(() => {
    listPlaces().then((r) => setPlaces(r.places)).catch(() => {});
    listPresets().then(setData).catch((e) => setError(e.message));
    listAccounts().then((r) => setAccounts(r.accounts)).catch(() => {});
  }, []);

  const save = async (p) => {
    setBusy(true);
    try {
      setData(await savePreset({ ...p, steering: p.steering || null }));
      setEditing(null);
      setError(null);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  const remove = async (id) => {
    setBusy(true);
    try { setData(await deletePreset(id)); setConfirm(null); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const langName = (v) => data?.languages.find((l) => l.value === v)?.label || v;
  const accountName = (id) => accounts.find((a) => a.id === id)?.label;

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title="Run presets" action={!editing && <Button variant="primary" onClick={() => setEditing(BLANK)}><Plus aria-hidden="true" />New preset</Button>}>
        Ready-made run settings, such as dark mode, another language or signing in as an admin. Anyone can pick one in the panel with “Re-run with a preset”.
      </SectionHead>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      {editing && <PresetForm initial={editing} accounts={accounts} places={places} languages={data?.languages || []} busy={busy} onSave={save} onCancel={() => setEditing(null)} />}
      {!data ? <Skeleton className="h-[160px] rounded-[18px]" /> : data.presets.length === 0 && !editing ? (
        <Card className="flex flex-col items-start gap-2 rounded-[18px] p-5">
          <Palette className="size-5 text-muted" aria-hidden="true" />
          <span className="text-[15px] font-semibold">No presets yet</span>
          <span className="text-[13px] text-muted">Start with “Dark mode” or the language your customers use most.</span>
        </Card>
      ) : (
        <ul className="m-0 grid list-none gap-3 p-0 @3xl:grid-cols-2">
          {data.presets.map((p) => (
            <li key={p.id}>
              <Card className="flex h-full flex-col gap-3 rounded-[16px] p-4">
                <div className="flex items-center gap-2">
                  <Palette className="size-4 text-muted" aria-hidden="true" />
                  <span className="min-w-0 flex-1 truncate text-[15px] font-semibold">{p.name}</span>
                  <Button size="icon-sm" variant="subtle" aria-label={`Edit ${p.name}`} onClick={() => setEditing(p)}><Pencil /></Button>
                  <Button size="icon-sm" variant="subtle" aria-label={`Delete ${p.name}`} onClick={() => setConfirm(p.id)}><Trash2 /></Button>
                </div>
                <ul className="m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0 text-[13px] text-fg-2">
                  {p.colorScheme && <li className="inline-flex items-center gap-1.5"><Moon className="size-3.5 text-muted" aria-hidden="true" />{p.colorScheme === 'dark' ? 'Dark mode' : 'Light mode'}</li>}
                  {p.locale && <li className="inline-flex items-center gap-1.5"><Languages className="size-3.5 text-muted" aria-hidden="true" />{langName(p.locale)}</li>}
                  {p.testAccountId && <li className="inline-flex items-center gap-1.5"><User className="size-3.5 text-muted" aria-hidden="true" />Signs in as {accountName(p.testAccountId) || 'a saved account'}</li>}
                  {p.screens.length > 0 && <li>{p.screens.map(screenLabel).join(', ')}</li>}
                  {(p.places || []).map((id) => {
                    const pl = placeIn(places, id);
                    return <li key={id} className="inline-flex items-center gap-1.5"><Flag country={pl?.country} />From {pl?.name || 'a removed place'}</li>;
                  })}
                </ul>
                {p.steering && <p className="m-0 text-[13px] text-muted">{p.steering}</p>}
                {confirm === p.id && <InlineConfirm busy={busy} onConfirm={() => remove(p.id)} onCancel={() => setConfirm(null)}>Delete the preset {p.name}?</InlineConfirm>}
              </Card>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function PresetForm({ initial, accounts, places, languages, busy, onSave, onCancel }) {
  const [p, setP] = useState({ ...BLANK, ...initial, steering: initial.steering || '' });
  const set = (k) => (v) => setP((x) => ({ ...x, [k]: v?.target ? v.target.value : v }));
  return (
    <Card className="flex flex-col gap-4 rounded-[18px] p-5">
      <CardHead title={initial.id ? `Edit ${initial.name}` : 'New preset'} />
      <div className="grid gap-4 @3xl:grid-cols-2">
        <Field label="Name"><Input value={p.name} onChange={set('name')} placeholder="Dark mode" autoFocus /></Field>
        <Field label="Colour scheme">
          <Segmented value={p.colorScheme || 'default'} onChange={(v) => set('colorScheme')(v === 'default' ? null : v)} label="Colour scheme"
            options={[{ value: 'default', label: 'App default' }, { value: 'light', label: 'Light' }, { value: 'dark', label: 'Dark' }]} />
        </Field>
        <Field label="Language" hint="The browser’s language and Accept-Language header.">
          <Select value={p.locale || 'none'} onValueChange={(v) => set('locale')(v === 'none' ? null : v)} aria-label="Language"
            options={[{ value: 'none', label: 'English (default)' }, ...languages]} />
        </Field>
        <Field label="Sign in as" hint="A saved test account, so its role is tested.">
          <Select value={p.testAccountId || 'none'} onValueChange={(v) => set('testAccountId')(v === 'none' ? null : v)} aria-label="Sign in as"
            options={[{ value: 'none', label: 'The run’s usual account' }, ...accounts.map((a) => ({ value: a.id, label: a.label, hint: a.username }))]} />
        </Field>
        <Field label="Screens and browsers" wide optional hint="Leave all off to keep the run’s screens.">
          <ScreenPicker value={p.screens} onChange={set('screens')} />
        </Field>
        <Field label="Test from" optional hint="Countries the app sees; each brings its language and time zone unless the preset sets a language.">
          <PlacePicker places={places} value={p.places || []} onChange={set('places')} />
        </Field>
        <Field label="Instructions for the tester" optional>
          <Textarea rows={2} value={p.steering} onChange={set('steering')} placeholder="For example: check that prices show in euros" />
        </Field>
      </div>
      <div className="flex justify-end gap-2">
        <Button variant="subtle" onClick={onCancel}>Cancel</Button>
        <Button variant="primary" loading={busy} disabled={!p.name.trim()} onClick={() => onSave(p)}>Save preset</Button>
      </div>
    </Card>
  );
}
