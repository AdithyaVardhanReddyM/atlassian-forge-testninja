// AI model: which model TestNinja thinks with. TestNinja's own by default (nothing to set up);
// or the team's own provider, model and key, so screens and work items stay under the company's
// own AI agreement and on its own bill. Saving makes one small call first, so a key or model the
// provider refuses is never saved. The key never comes back here: only its last four characters.
import React, { useEffect, useState } from 'react';
import { Cpu, Plug } from 'lucide-react';
import { AnthropicLogo, GeminiLogo, OpenAILogo, OpenRouterLogo } from '@/components/brands';
import { getModelSettings, saveModelSettings } from '../api.js';
import { Button } from '@/components/ui/button';
import { Card, Field, Input, Segmented } from '@/components/ui/controls';
import { Message, Skeleton } from '@/components/kit';
import { CardHead, SectionHead } from './parts.jsx';

const CHOICES = [
  { value: 'testninja', label: 'TestNinja’s model' },
  { value: 'own', label: 'Your own provider' },
];
const PROVIDERS = [
  { value: 'openai', label: 'OpenAI', icon: <OpenAILogo />, example: 'the model id from OpenAI’s model list' },
  { value: 'anthropic', label: 'Anthropic', icon: <AnthropicLogo />, example: 'the model id from Anthropic’s model list' },
  { value: 'gemini', label: 'Google Gemini', icon: <GeminiLogo />, example: 'the model id from Google’s model list' },
  { value: 'openrouter', label: 'OpenRouter', icon: <OpenRouterLogo />, example: 'provider/model, as OpenRouter lists it' },
  { value: 'compatible', label: 'Other endpoint', icon: <Plug aria-hidden="true" />, example: 'the model id your endpoint expects' },
];
const when = (iso) => new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });

export default function AiModel() {
  const [saved, setSaved] = useState(null);
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const load = (s) => {
    setSaved(s);
    setDraft({ provider: s.provider === 'testninja' ? 'openai' : s.provider, own: s.provider !== 'testninja', model: s.model, baseUrl: s.baseUrl, apiKey: '' });
  };
  useEffect(() => { getModelSettings().then(load).catch((e) => setError(e.message)); }, []);
  if (!draft) return error ? <Message tone="danger" title="That didn’t work">{error}</Message> : <Skeleton className="h-[260px] rounded-[18px]" />;

  const set = (k) => (v) => setDraft((d) => ({ ...d, [k]: v?.target ? v.target.value : v }));
  const usingOwn = saved.provider !== 'testninja';
  const sameProvider = usingOwn && draft.provider === saved.provider;
  const changed = draft.own !== usingOwn || (draft.own && (draft.apiKey.trim() || draft.provider !== saved.provider
    || draft.model.trim() !== saved.model || (draft.provider === 'compatible' && draft.baseUrl.trim() !== saved.baseUrl)));
  const ready = !draft.own || (draft.model.trim() && (draft.apiKey.trim() || sameProvider) && (draft.provider !== 'compatible' || draft.baseUrl.trim()));
  const provider = PROVIDERS.find((p) => p.value === draft.provider);

  const save = async () => {
    setBusy(true);
    try {
      load(await saveModelSettings(draft.own
        ? { provider: draft.provider, model: draft.model.trim(), apiKey: draft.apiKey.trim(), baseUrl: draft.baseUrl.trim() }
        : { provider: 'testninja' }));
      setError(null);
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  };

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title="AI model" action={<Button variant="primary" disabled={!changed || !ready} loading={busy} onClick={save}>{draft.own ? 'Check and save' : 'Save'}</Button>}>
        The model TestNinja thinks with: the tester and explorers, page and design checks, Rovo answers and drafted checks. TestNinja’s own model needs no setup. Use your own provider to keep screens and work items under your company’s AI agreement and on your own bill.
      </SectionHead>
      {error && <Message tone="danger" title="That didn’t work" onClose={() => setError(null)}>{error}</Message>}
      <Card className="rounded-[18px] p-5">
        <CardHead title={<span className="flex items-center gap-2"><Cpu className="size-4 text-muted" aria-hidden="true" />Model</span>}>
          {usingOwn
            ? `In use: ${saved.providerName}, ${saved.model}${saved.checkedAt ? `, checked ${when(saved.checkedAt)}` : ''}.`
            : 'In use: TestNinja’s model.'}
        </CardHead>
        <div className="mt-5 flex flex-col gap-5">
          <Segmented label="Which model" value={draft.own ? 'own' : 'testninja'} onChange={(v) => set('own')(v === 'own')} options={CHOICES} />
          {!draft.own ? (
            <p className="text-sm leading-6 text-fg-2">Nothing to set up. TestNinja pays for it, and only uses providers that neither keep nor train on your screens.</p>
          ) : (
            <>
              <Segmented label="Provider" value={draft.provider} onChange={set('provider')} options={PROVIDERS} />
              <div className="grid gap-5 @3xl:grid-cols-2">
                {draft.provider === 'compatible' && (
                  <Field wide label="Endpoint address" hint="An OpenAI-compatible address, such as Azure OpenAI, your AI gateway or a model you host. It must be reachable from the internet over https.">
                    <Input mono value={draft.baseUrl} onChange={set('baseUrl')} placeholder="https://ai.example.com/v1" />
                  </Field>
                )}
                <Field label="Model" hint="TestNinja reads screenshots and calls tools, so pick a model that does both.">
                  <Input mono value={draft.model} onChange={set('model')} placeholder={provider?.example} />
                </Field>
                <Field label="API key" hint={sameProvider && saved.keyHint ? 'Leave empty to keep the saved key.' : 'Kept encrypted. It never comes back to this page.'}>
                  <Input mono type="password" autoComplete="off" value={draft.apiKey} onChange={set('apiKey')}
                    placeholder={sameProvider && saved.keyHint ? `Saved key ending in ${saved.keyHint}` : 'Paste the key'} />
                </Field>
              </div>
              <p className="text-sm leading-6 text-fg-2">Saving asks {provider?.label === 'Other endpoint' ? 'your endpoint' : provider?.label} one short question first. If your provider stops answering later, runs stop and say why; TestNinja never switches back to its own model behind your back.</p>
            </>
          )}
        </div>
      </Card>
    </div>
  );
}
