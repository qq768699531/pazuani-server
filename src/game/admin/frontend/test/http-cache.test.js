import {afterEach, expect, it, vi} from "vitest";
import {createClient} from "../src/http.js";

const detail = "/admin/api/characters/1";
const list = "/admin/api/characters?page=1";
const reply = value => ({ok: true, json: async () => ({value})});
afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });

it("shares list reads and keeps isolated copies until the version changes", async () => {
  vi.useFakeTimers();
  const client = createClient();
  vi.stubGlobal("fetch", vi.fn(async () => reply(1)));
  const [a, b] = await Promise.all([client.request(list), client.request(list)]);
  a.value = 2;
  expect(b.value).toBe(1);
  expect((await client.request(list)).value).toBe(1);
  expect(fetch).toHaveBeenCalledTimes(1);
  vi.advanceTimersByTime(86400000);
  await client.request(list);
  await client.request("/admin/api/players");
  await client.request("/admin/api/players");
  expect(fetch).toHaveBeenCalledTimes(3);
});

it("versions list and individual details independently and ignores unrelated saves", async () => {
  const initial = {list: "first", detail: "base", ids: {}};
  const client = createClient(initial);
  const second = "/admin/api/characters/2";
  let versions = {...initial, ids: {"1": "edited"}};
  vi.stubGlobal("fetch", vi.fn(async (url, options) => options?.method === "POST"
    ? {ok: true, json: async () => ({character_versions: versions})} : reply(url)));
  const read = () => Promise.all([list, detail, second].map(path => client.request(path)));
  expect((await read()).map(x => x.value)).toEqual([list + "&v=first", detail + "?v=base", second + "?v=base"]);
  await client.post("/admin/api/player", {});
  await read();
  expect(fetch).toHaveBeenCalledTimes(4);
  await client.post("/admin/api/character-statistics", {});
  expect((await read())[1].value).toBe(detail + "?v=edited");
  expect(fetch).toHaveBeenCalledTimes(6);
  versions = {list: "next", detail: "library", ids: {}};
  await client.post("/admin/api/skills", {});
  expect((await read()).map(x => x.value)).toEqual([list + "&v=next", detail + "?v=library", second + "?v=library"]);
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
