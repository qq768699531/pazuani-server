import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import Characters from "../src/characters/Characters.vue";
import { createAdmin } from "../src/context.js";

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("pages ten characters at a time through backend pages and keeps search and empty states clear", async () => {
  const requests = [];
  const all = Array.from({length: 23}, (_, index) => ({
    id: index + 1, name: `武将 ${index + 1}`, revision: `r${index + 1}`,
    star_level: 3, rarity: 2, attribute: 0, collection_no: index + 1, collection_visible: true,
  }));
  vi.stubGlobal("fetch", vi.fn(async path => {
    requests.push(path);
    if (path.endsWith("/stars")) return {ok: true, json: async () => ({stars: []})};
    const url = new URL(path, "http://localhost");
    const search = url.searchParams.get("search") || "";
    const page = Number(url.searchParams.get("page") || "1");
    const matched = all.filter(row => !search || row.name.includes(search) || String(row.id) === search);
    const pageSize = 10;
    return {ok: true, json: async () => ({
      characters: matched.slice((page - 1) * pageSize, page * pageSize),
      total: matched.length, page, page_size: pageSize,
    })};
  }));
  const wrapper = mount(Characters, {global: {provide: {admin: createAdmin()}, stubs: {CharacterEditor: true}}});
  await flushPromises();
  expect(requests[0]).toBe("/admin/api/characters?search=&page=1");
  expect(wrapper.findAll(".character-card")).toHaveLength(10);
  expect(wrapper.text()).toContain("共 23 个武将");
  expect(wrapper.text()).toContain("第 1 / 3 页");
  expect(wrapper.find(".character-card img").attributes("src")).toBe("/admin/api/characters/1/avatar");
  expect(wrapper.find(".character-card").text()).toContain("武将 1");
  expect(wrapper.find(".character-card").text()).toContain("3星");
  expect(wrapper.find(".character-card").text()).toContain("稀有度 2");

  await wrapper.findAll("button").find(button => button.text() === "下一页").trigger("click");
  await flushPromises();
  expect(requests.at(-1)).toBe("/admin/api/characters?search=&page=2");
  expect(wrapper.findAll(".character-card")).toHaveLength(10);
  expect(wrapper.find(".character-card").text()).toContain("武将 11");
  expect(wrapper.text()).toContain("第 2 / 3 页");

  await wrapper.find("#character-search").setValue("不存在");
  await wrapper.find('form[role="search"]').trigger("submit");
  await flushPromises();
  expect(requests.at(-1)).toBe(`/admin/api/characters?search=${encodeURIComponent("不存在")}&page=1`);
  expect(wrapper.findAll(".character-card")).toHaveLength(0);
  expect(wrapper.find(".empty-state").text()).toContain("未找到匹配的武将");

  await wrapper.findAll("button").find(button => button.text() === "清除筛选").trigger("click");
  await flushPromises();
  expect(requests.at(-1)).toBe("/admin/api/characters?search=&page=1");
  expect(wrapper.findAll(".character-card")).toHaveLength(10);
  wrapper.unmount();
});
