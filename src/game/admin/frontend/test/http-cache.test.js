import {afterEach, expect, it, vi} from "vitest";
import {createClient} from "../src/http.js";

const detail = "/admin/api/characters/1";
const list = "/admin/api/characters?page=1";
const reply = value => ({ok: true, json: async () => ({value})});
afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });

it("shares pending list reads, isolates edited copies and expires character data", async () => {
  vi.useFakeTimers();
  const client = createClient();
  vi.stubGlobal("fetch", vi.fn(async () => reply(1)));
  const [a, b] = await Promise.all([client.request(list), client.request(list)]);
  a.value = 2;
  expect(b.value).toBe(1);
  expect((await client.request(list)).value).toBe(1);
  expect(fetch).toHaveBeenCalledTimes(1);
  vi.advanceTimersByTime(15001);
  await client.request(list);
  await client.request("/admin/api/players");
  await client.request("/admin/api/players");
  expect(fetch).toHaveBeenCalledTimes(4);
});

it("discards old in-flight data after writes and does not cache failures", async () => {
  const client = createClient();
  let finish;
  vi.stubGlobal("fetch", vi.fn(async () => reply(2))
    .mockImplementationOnce(() => new Promise(resolve => { finish = resolve; })));
  const stale = client.request(detail);
  await client.post("/admin/api/characters", {});
  finish(reply(1));
  await stale;
  fetch.mockRejectedValueOnce(new Error("offline"));
  await expect(client.request(detail)).rejects.toThrow("offline");
  expect((await client.request(detail)).value).toBe(2);
  await client.request(detail, {signal: new AbortController().signal});
  expect(fetch).toHaveBeenCalledTimes(4);
});
