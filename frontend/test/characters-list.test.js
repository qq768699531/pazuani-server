import { applyFilters } from "./filters.js";
import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import Characters from "../src/characters/Characters.vue";
import { createAdmin } from "../src/context.js";

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("keeps the same tab and detail viewport, ignores stale loads and saves to the displayed character", async () => {
  const admin = createAdmin(() => {});
  const pending = [];
  const characters = characterFixture().slice(0, 3);
  const detail = i => ({...characters[i - 1], model_id: i, stars: [], skill_ids: {}, skill_choices: [],
    special_types: [], special: {}, statistics: {em_hpmini: String(i)}, statistics_revision: "s" + i});
  admin.request = vi.fn((path, options) => path.includes("?")
    ? Promise.resolve({characters, page: 1, total: 3, page_size: 10})
    : new Promise((resolve, reject) => pending.push({resolve, reject, signal: options.signal})));
  admin.post = vi.fn(async () => ({values: {em_hpmini: "40"}, revision: "s4"}));
  const wrapper = mount(Characters, {global: {provide: {admin}}});
  await flushPromises();
  async function choose(n) {
    await wrapper.findAll(".atlas-choice")[n - 1].trigger("click");
    await flushPromises();
  }
  await choose(1);
  pending[0].resolve(detail(1));
  await flushPromises();
  await wrapper.get("#detail-tab-growth").trigger("click");
  const viewport = wrapper.get('[aria-label="武将详情"]').element;
  viewport.scrollTop = 77;
  await choose(2);
  expect(wrapper.get(".detail-form").element.disabled).toBe(true);
  expect(wrapper.get(".atlas-actions .btn-outline-danger").element.disabled).toBe(true);
  expect(wrapper.get("#avatar img").attributes("src")).toContain("/characters/1/");
  await choose(3);
  await choose(2);
  expect(pending[1].signal.aborted).toBe(true);
  pending[3].resolve(detail(2));
  await flushPromises();
  pending[1].resolve({...detail(2), name: "过期"});
  pending[2].reject(new Error("过期错误"));
  await flushPromises();
  expect(wrapper.get('[aria-label="武将详情"]').element).toBe(viewport);
  expect(viewport.scrollTop).toBe(77);
  expect(wrapper.get(".character-identity h2").text()).toBe("武将 2");
  expect(wrapper.get("#detail-tab-growth").attributes("aria-selected")).toBe("true");
  expect(wrapper.get("#detail-panel-growth input").element.value).toBe("2");
  expect(admin.status.value).toBe("");
  await wrapper.get("#detail-panel-growth input").setValue("40");
  await choose(1);
  expect(pending).toHaveLength(4);
  await wrapper.get(".atlas-actions .btn-primary").trigger("click");
  await flushPromises();
  expect(admin.post).toHaveBeenCalledWith("/admin/api/character-statistics", {
    id: 2, expected: "s2", changes: {em_hpmini: "40"},
  });
  pending[4].reject(new Error("网络中断"));
  await flushPromises();
  expect(wrapper.get('[aria-label="武将详情"] [role="alert"]').text()).toContain("网络中断");
  await wrapper.get('[aria-label="武将详情"] button').trigger("click");
  pending[5].resolve(detail(1));
  await flushPromises();
  expect(wrapper.get("#detail-panel-growth input").element.value).toBe("1");
  expect(wrapper.get("#detail-tab-growth").attributes("aria-selected")).toBe("true");
  wrapper.unmount();
});

it("uses full rows below the header and keeps the selected character on resize", async () => {
  let resize;
  const disconnect = vi.fn();
  vi.stubGlobal("ResizeObserver", class {
    constructor(callback) { resize = callback; }
    observe() {}
    disconnect = disconnect;
  });
  const admin = createAdmin();
  admin.request = vi.fn(async path => {
    const query = new URL(path, "http://localhost").searchParams;
    const page_size = Number(query.get("page_size") || 10), page = Number(query.get("page"));
    const characters = Array.from({length: page_size}, (_, i) => ({
      id: (page - 1) * page_size + i + 1, name: "武将", attribute: 0, star_level: 3,
    }));
    return {total: 120, page_size, page, characters};
  });
  const wrapper = mount(Characters, {props: {focus: 9},
    global: {provide: {admin}, stubs: {CharacterEditor: true}}});
  await flushPromises();
  vi.useFakeTimers();
  const list = wrapper.get(".atlas-list").element;
  Object.defineProperty(list, "clientHeight", {value: 279, configurable: true});
  wrapper.get("thead").element.getBoundingClientRect = () => ({height: 40});
  wrapper.get("tbody tr").element.getBoundingClientRect = () => ({height: 50});
  resize();
  await vi.advanceTimersByTimeAsync(120);
  expect(wrapper.findAll("tbody tr")).toHaveLength(4);
  expect(wrapper.get("tbody td").text()).toBe("9");
  Object.defineProperty(list, "clientHeight", {value: 640});
  wrapper.get("tbody tr").element.getBoundingClientRect = () => ({height: 50});
  resize();
  await vi.advanceTimersByTimeAsync(120);
  expect(wrapper.findAll("tbody tr")).toHaveLength(12);
  expect(wrapper.get("tbody td").text()).toBe("1");
  wrapper.unmount();
  expect(disconnect).toHaveBeenCalled();
});

it("falls back to ten characters at a time through backend pages and keeps search and empty states clear", async () => {
  const requests = [];
  const all = Array.from({length: 23}, (_, index) => ({
    id: index + 1, name: `武将 ${index + 1}`, revision: `r${index + 1}`,
    star_level: 3, star_id: 2, attribute: 0, collection_no: index + 1,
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
  expect(wrapper.findAll(".atlas-list tbody tr.character-card")).toHaveLength(10);
  expect(wrapper.findAll(".atlas-list th").map(cell => cell.text())).toEqual(["ID", "名称", "图鉴号", "属性", "星级"]);
  expect(wrapper.text()).toContain("共 23 个武将");
  expect(wrapper.text()).not.toMatch(/批量操作|已勾选/);
  expect(wrapper.find('.character-card input[type="checkbox"]').exists()).toBe(false);
  expect(wrapper.text()).toContain("第 1 / 3 页");
  expect(wrapper.find(".character-card img").attributes("src")).toBe("/admin/api/characters/1/avatar");
  expect(wrapper.find(".character-card").text()).toContain("武将 1");
  expect(wrapper.find(".character-card").text()).toContain("3星");
  expect(wrapper.find(".character-card").text()).not.toContain("稀有度");
  expect(wrapper.find(".character-card .attribute-icon img").attributes("src")).toBe("/admin/api/attribute-icons/0");
  expect(wrapper.find(".character-card .attribute-icon img").attributes("alt")).toBe("属性 FLAME");
  expect(wrapper.find(".character-card .attribute-icon img").attributes("title")).toBe("属性 FLAME");
  const cells = wrapper.get(".character-card").findAll("td");
  expect(cells).toHaveLength(5);
  expect(cells[3].find(".attribute-icon").exists()).toBe(true);
  expect(cells[4].text()).toMatch(/^\d+星$/);
  expect(wrapper.find(".character-card .character-meta").text()).not.toContain("FLAME");

  await wrapper.findAll("button").find(button => button.text() === "下一页").trigger("click");
  await flushPromises();
  expect(requests.at(-1)).toBe("/admin/api/characters?search=&page=2");
  expect(wrapper.findAll(".character-card")).toHaveLength(10);
  expect(wrapper.find(".character-card").text()).toContain("武将 11");
  expect(wrapper.text()).toContain("第 2 / 3 页");

  const headings = wrapper.findAll("thead th").map(th => th.classes());
  await applyFilters(wrapper, {search: "不存在"});
  expect(wrapper.findAll("thead th").map(th => th.classes())).toEqual(headings);
  expect(wrapper.get('header [aria-label="筛选"]').classes()).toContain("btn-primary");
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

function characterFixture() {
  return Array.from({length: 23}, (_, index) => ({
    id: index + 1, name: `武将 ${index + 1}`, revision: `r${index + 1}`,
    star_level: 3, star_id: 2, attribute: 0, collection_no: index + 1,
  }));
}

function pagedResponse(path, all) {
  const url = new URL(path, "http://localhost");
  const search = url.searchParams.get("search") || "";
  const page = Number(url.searchParams.get("page") || "1");
  const matched = all.filter(row => !search || row.name.includes(search) || String(row.id) === search);
  const pageSize = 10;
  return {ok: true, json: async () => ({
    characters: matched.slice((page - 1) * pageSize, page * pageSize),
    total: matched.length, page, page_size: pageSize,
  })};
}

it("jumps to a valid page by submit or button with active filters and no success message", async () => {
  const requests = [];
  const all = characterFixture();
  vi.stubGlobal("fetch", vi.fn(async path => {
    requests.push(path);
    return path.endsWith("/stars") ? {ok: true, json: async () => ({stars: []})} : pagedResponse(path, all);
  }));
  const wrapper = mount(Characters, {global: {provide: {admin: createAdmin()}, stubs: {CharacterEditor: true}}});
  await flushPromises();

  await applyFilters(wrapper, {search: "武将 1"});
  await flushPromises();
  expect(requests.at(-1)).toBe(`/admin/api/characters?search=${encodeURIComponent("武将 1")}&page=1`);
  expect(wrapper.text()).toContain("第 1 / 2 页");

  const input = wrapper.find("#character-page-input");
  await input.setValue("2");
  await wrapper.find(".page-jump").trigger("submit");
  await flushPromises();
  expect(requests.at(-1)).toBe(`/admin/api/characters?search=${encodeURIComponent("武将 1")}&page=2`);
  expect(wrapper.findAll(".character-card")).toHaveLength(1);
  expect(wrapper.find(".character-card").text()).toContain("武将 19");
  expect(wrapper.text()).toContain("第 2 / 2 页");
  expect(wrapper.find("#character-page-feedback").text()).toBe("");
  expect(input.element.value).toBe("");

  await input.setValue("1");
  await wrapper.find(".page-jump button[type='submit']").trigger("click");
  await flushPromises();
  expect(requests.at(-1)).toBe(`/admin/api/characters?search=${encodeURIComponent("武将 1")}&page=1`);
  expect(wrapper.findAll(".character-card")).toHaveLength(10);
  expect(wrapper.find(".character-card").text()).toContain("武将 1");
  expect(wrapper.text()).toContain("第 1 / 2 页");
  expect(wrapper.find("#character-page-feedback").text()).toBe("");
  expect(input.element.value).toBe("");
  wrapper.unmount();
});

it("validates empty, non-positive, non-integer, and out-of-range page jumps without changing the list or autosave", async () => {
  const requests = [];
  const all = characterFixture();
  vi.stubGlobal("fetch", vi.fn(async path => {
    requests.push(path);
    return path.endsWith("/stars") ? {ok: true, json: async () => ({stars: []})} : pagedResponse(path, all);
  }));
  const admin = createAdmin();
  admin.queue.stage("draft", {value: 1}, {value: 2}, null, async () => 1);
  const wrapper = mount(Characters, {global: {provide: {admin}, stubs: {CharacterEditor: true}}});
  await flushPromises();
  const characterRequests = () => requests.filter(path => path.startsWith("/admin/api/characters?")).length;
  const initialRequests = characterRequests();

  const input = wrapper.find("#character-page-input");
  const feedback = wrapper.find("#character-page-feedback");
  await wrapper.find(".page-jump").trigger("submit");
  expect(feedback.text()).toBe("请输入要跳转的页码");
  expect(input.attributes("aria-invalid")).toBe("true");

  for (const value of ["0", "-1", "2.5", "abc"]) {
    await input.setValue(value);
    await wrapper.find(".page-jump").trigger("submit");
    expect(feedback.text()).toBe("页码必须是正整数");
  }

  await input.setValue("4");
  await wrapper.find(".page-jump").trigger("submit");
  expect(feedback.text()).toBe("页码超出范围，请输入 1–3 之间的页码");
  expect(feedback.classes()).toContain("text-danger");

  await input.setValue("1");
  await wrapper.find(".page-jump").trigger("submit");
  expect(feedback.text()).toBe("当前已在第 1 页");
  await flushPromises();

  expect(characterRequests()).toBe(initialRequests);
  expect(wrapper.findAll(".character-card")).toHaveLength(10);
  expect(wrapper.find(".character-card").text()).toContain("武将 1");
  expect(wrapper.text()).toContain("第 1 / 3 页");
  expect(admin.queue.pending()).toBe(true);
  expect(admin.queue.entries.get("draft").desired.value).toBe(2);
  await admin.queue.tick();
  wrapper.unmount();
});

it("shows loading while a jump is pending, ignores duplicate submits, and keeps the current page visible on failure", async () => {
  const all = characterFixture();
  let page2Calls = 0, pendingPage2;
  vi.stubGlobal("fetch", vi.fn(path => {
    if (path.endsWith("/stars")) return Promise.resolve({ok: true, json: async () => ({stars: []})});
    const page = Number(new URL(path, "http://localhost").searchParams.get("page") || "1");
    if (page === 2) {
      page2Calls++;
      return new Promise((resolve, reject) => { pendingPage2 = {resolve, reject}; });
    }
    return Promise.resolve(pagedResponse(path, all));
  }));
  const wrapper = mount(Characters, {global: {provide: {admin: createAdmin()}, stubs: {CharacterEditor: true}}});
  await flushPromises();

  await wrapper.find("#character-page-input").setValue("2");
  await wrapper.find(".page-jump").trigger("submit");
  await flushPromises();
  expect(page2Calls).toBe(1);
  expect(wrapper.text()).toContain("正在加载武将列表…");
  expect(wrapper.find(".character-list-panel").attributes("aria-busy")).toBe("true");
  expect(wrapper.find("#character-page-input").attributes("disabled")).toBeDefined();
  expect(wrapper.find(".page-jump button").attributes("disabled")).toBeDefined();

  await wrapper.find(".page-jump").trigger("submit");
  await flushPromises();
  expect(page2Calls).toBe(1);
  expect(wrapper.find(".character-card").text()).toContain("武将 1");

  pendingPage2.reject(new Error("网络中断"));
  await flushPromises();
  expect(wrapper.text()).toContain("加载武将列表失败：网络中断");
  expect(wrapper.text()).not.toContain("正在加载武将列表…");
  expect(wrapper.find(".character-list-panel").attributes("aria-busy")).toBe("false");
  expect(wrapper.findAll(".character-card")).toHaveLength(10);
  expect(wrapper.find(".character-card").text()).toContain("武将 1");
  expect(wrapper.text()).toContain("第 1 / 3 页");
  expect(wrapper.find("#character-page-input").element.value).toBe("2");
  wrapper.unmount();
});

it("creates a standalone definition from the list header and focuses its page", async () => {
  const admin = createAdmin();
  admin.request = vi.fn(async path => path.endsWith("/stars")
    ? {stars: [{star_id: 0, star_level: 1}]}
    : {characters: [], total: 11, page_size: 10, page: path.includes("focus=") ? 2 : 1});
  admin.post = vi.fn(async () => ({id: 99}));
  const wrapper = mount(Characters, {attachTo: document.body, global: {provide: {admin}, stubs: {CharacterEditor: true}}});
  await flushPromises();
  await wrapper.get(".atlas-actions .btn-outline-primary").trigger("click");
  await flushPromises();
  const form = wrapper.get('section[aria-label="新增武将"] form');
  const numbers = form.findAll('input[type="number"]');
  for (const [i, n] of [99, 101, 7].entries()) await numbers[i].setValue(String(n));
  await form.get("input[maxlength]").setValue("新武将");
  expect(admin.unsavedPrompt.value).toBeTruthy();
  await wrapper.get('.atlas-actions [form="new-character"]').trigger("click");
  await flushPromises();
  expect(admin.post).toHaveBeenCalledWith("/admin/api/character-create",
    {id: 99, collection_no: 101, model_id: 7, name: "新武将", attribute: 0, star_id: 0});
  expect(admin.request.mock.calls.at(-1)[0]).toContain("focus=99");
  expect(wrapper.text()).toContain("第 2 / 2 页");
  expect(admin.unsavedPrompt.value).toBe("");
  wrapper.unmount();
});
