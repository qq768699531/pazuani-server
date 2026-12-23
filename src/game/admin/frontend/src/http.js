export async function request(path, options) {
  const response = await fetch(path, options);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || `HTTP ${response.status}`);
  return payload;
}
export function post(path, payload) {
  return request(path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)});
}
