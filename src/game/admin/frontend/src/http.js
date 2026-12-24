export async function request(path, options) {
  const response = await fetch(path, options);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || `HTTP ${response.status}`);
  return payload;
}
export function post(path, payload) {
  return request(path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)});
}

// Keep editor snapshots private to this tab. Writes may affect skills and multiple pages.
export function createClient() {
  const cache = new Map();
  const pending = new Map();
  let generation = 0;
  function invalidate() {
    generation++;
    cache.clear();
    pending.clear();
  }
  async function read(path, options) {
    if (!/^\/admin\/api\/characters(?:\?.*|\/\d+)$/.test(path) ||
        (options && Object.keys(options).some(key => key !== "signal"))) {
      return request(path, options);
    }
    const signal = options?.signal;
    signal?.throwIfAborted();
    const entry = cache.get(path);
    if (entry && entry.until > Date.now()) return structuredClone(entry.data);
    cache.delete(path);
    // Requests with an AbortSignal must remain independently cancellable.
    if (!signal && pending.has(path)) return structuredClone(await pending.get(path));
    const version = generation;
    const response = request(path, options);
    if (!signal) pending.set(path, response);
    try {
      const data = await response;
      if (version === generation && !signal?.aborted) {
        cache.set(path, {data: structuredClone(data), until: Date.now() + 15000});
        if (cache.size > 12) cache.delete(cache.keys().next().value);
      }
      return data;
    } finally {
      if (pending.get(path) === response) pending.delete(path);
    }
  }
  async function write(path, payload) {
    invalidate();
    try {
      return await post(path, payload);
    } finally {
      invalidate();
    }
  }
  return {request: read, post: write};
}
