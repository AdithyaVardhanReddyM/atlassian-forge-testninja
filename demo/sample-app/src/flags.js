// Feature flags for the demo. `bulk-archive` is deliberately off so TestNinja reports the
// bulk-archive ticket as "could not verify: feature flag off".
export const FLAGS = { 'bulk-archive': false };
export const isOn = (name) => Boolean(FLAGS[name]);
