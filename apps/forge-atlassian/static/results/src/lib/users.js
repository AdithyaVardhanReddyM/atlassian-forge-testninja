// Names of Jira users by account id, read as the person viewing (so Jira's own privacy settings
// apply). Cached for the life of the frame; unknown ids show as "A teammate".
import { useEffect, useState } from 'react';
import { requestJira } from '@forge/bridge';

const cache = new Map();

async function load(id) {
  if (cache.has(id)) return cache.get(id);
  const p = (async () => {
    try {
      const res = await requestJira(`/rest/api/3/user?accountId=${encodeURIComponent(id)}`);
      if (!res.ok) return null;
      const u = await res.json();
      return u.displayName || null;
    } catch {
      return null;
    }
  })();
  cache.set(id, p);
  return p;
}

export function useUserNames(ids) {
  const key = [...new Set((ids || []).filter(Boolean))].sort().join(',');
  const [names, setNames] = useState({});
  useEffect(() => {
    if (!key) return;
    let live = true;
    Promise.all(key.split(',').map(async (id) => [id, await load(id)]))
      .then((pairs) => { if (live) setNames(Object.fromEntries(pairs)); });
    return () => { live = false; };
  }, [key]);
  return names;
}
