async function decode(response) {
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || `HTTP ${response.status}`);
  return payload;
}
export async function request(path, options) {
  return decode(await fetch(path, options));
}
export function post(path, payload) {
  const headers = {"Content-Type": "application/json"};
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content;
  if (csrf) headers["X-CSRFToken"] = csrf;
  return request(path, {method: "POST", headers, body: JSON.stringify(payload)});
}

const characterWrites = /^\/admin\/api\/(characters|character-statistics|character-initial-values|skill-type|skills|specials|skill-effect|special-effect)$/;

export function createClient(initial = JSON.parse(document.querySelector('meta[name="character-versions"]')?.content || "null")) {
  let versions = initial;
  const cache = new Map();
  const pending = new Map();
  let generation = 0;
  let channel;
  function update(next) {
    generation++;
    versions = next;
    if (!next) cache.clear();
    pending.clear();
  }
  async function refresh() {
    const previous = generation;
    try {
      const next = await request("/admin/api/character-versions");
      if (previous === generation) update(next);
    } catch {
      if (previous === generation) update(null);
    }
  }
  function watchVersions() {
    const visible = () => { if (!document.hidden) void refresh(); };
    document.addEventListener("visibilitychange", visible);
    if (typeof BroadcastChannel !== "undefined") {
      channel = new BroadcastChannel("admin-character-versions");
      channel.onmessage = refresh;
    }
    return () => {
      document.removeEventListener("visibilitychange", visible);
      channel?.close();
    };
  }
  async function read(path, options) {
    const match = path.match(/^\/admin\/api\/characters(?:\?.*|\/(\d+))?$/);
    if (!match ||
        (options && Object.keys(options).some(key => key !== "signal"))) {
      return request(path, options);
    }
    const signal = options?.signal;
    signal?.throwIfAborted();
    const token = match[1] ? versions?.ids[match[1]] ?? versions?.detail : versions?.list;
    const url = token ? path + (path.includes("?") ? "&" : "?") + "v=" + token : path;
    if (cache.has(url)) return structuredClone(cache.get(url));
    // Requests with an AbortSignal must remain independently cancellable.
    if (!signal && pending.has(url)) return structuredClone(await pending.get(url));
    const version = generation;
    const response = fetch(url, options).then(async result => {
      const data = await decode(result);
      if (version === generation && !signal?.aborted) {
        if (result.headers?.get("Cache-Control")?.includes("no-store")) {
          if (token) void refresh();
        } else {
          cache.set(url, structuredClone(data));
          if (cache.size > 12) cache.delete(cache.keys().next().value);
        }
      }
      return data;
    });
    if (!signal) pending.set(url, response);
    try {
      return await response;
    } finally {
      if (pending.get(url) === response) pending.delete(url);
    }
  }
  async function write(path, payload) {
    if (!characterWrites.test(path)) return post(path, payload);
    try {
      const result = await post(path, payload);
      update(result.character_versions ?? null);
      channel?.postMessage("changed");
      return result;
    } catch (error) {
      update(null);
      void refresh();
      throw error;
    }
  }
  return {request: read, post: write, watchVersions};
}
