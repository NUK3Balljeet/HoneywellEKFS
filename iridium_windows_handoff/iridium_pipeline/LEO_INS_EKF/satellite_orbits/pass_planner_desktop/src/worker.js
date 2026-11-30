/* Web Worker wrapper for non-blocking 48 h 1 s SGP4 propagation */
importScripts('./sgp4_planner.js');

self.onmessage = function (ev) {
  const { id, rawText, sourceName, config } = ev.data;
  try {
    const catalog = self.IridiumPassPlanner.parseCatalogText(rawText, sourceName);
    const result = self.IridiumPassPlanner.planPasses(catalog, config, (fraction, message) => {
      self.postMessage({ type: 'progress', id, fraction, message });
    });
    self.postMessage({ type: 'result', id, result });
  } catch (err) {
    self.postMessage({
      type: 'error',
      id,
      error: err && err.message ? err.message : String(err),
    });
  }
};
