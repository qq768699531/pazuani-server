import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import Stars from "../src/stars/Stars.vue";
import App from "../src/App.vue";
import { createAdmin } from "../src/context.js";

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("exposes star definitions as a standalone navigation tab", async () => {
  vi.useFakeTimers();
  const wrapper = mount(App, { global: { stubs: {
    Characters: true, Stars: true, Skills: true, Players: true, BundleEditor: true,
  } } });
  const tabs = wrapper.findAll("nav .nav-link");
  expect(tabs.map(tab => tab.text())).toEqual([
    "武将图鉴", "星级定义", "技能与必杀", "玩家 / 实例 / 编队 / 教程 / 邮件", "资源包编辑",
  ]);
  const starsTab = tabs.find(tab => tab.text() === "星级定义");
  await starsTab.trigger("click");
  await flushPromises();
  expect(starsTab.classes()).toContain("active");
  wrapper.unmount();
});

function listResponse(rows, path) {
  const url = new URL(path, "http://localhost");
  const search = url.searchParams.get("search") || "";
  const page = Number(url.searchParams.get("page") || "1");
  const matched = rows.filter(row => !search ||
    String(row.star_id) === search || String(row.star_level) === search);
  const pageSize = 50;
  return {
    stars: matched.slice((page - 1) * pageSize, page * pageSize),
    total: matched.length, page, page_size: pageSize,
  };
}

it("lists, searches, pages and reads a star definition through the backend", async () => {
  const rows = Array.from({ length: 55 }, (_, index) => ({
    star_id: index + 1, star_level: index + 1,
  }));
  const requests = [];
  vi.stubGlobal("fetch", vi.fn(async path => {
    requests.push(path);
    const detail = path.match(/^\/admin\/api\/stars\/(\d+)$/);
    if (detail) return { ok: true, json: async () => rows.find(row => row.star_id === Number(detail[1])) };
    return { ok: true, json: async () => listResponse(rows, path) };
  }));
  const admin = createAdmin(() => {});
  const wrapper = mount(Stars, { global: { provide: { admin } } });
  await flushPromises();
  expect(requests[0]).toBe("/admin/api/stars?search=&page=1");
  expect(wrapper.findAll(".star-definition")).toHaveLength(50);
  expect(wrapper.text()).toContain("共 55 条星级定义");
  expect(wrapper.text()).toContain("第 1 / 2 页");
  expect(wrapper.text()).not.toContain("稀有度");
  expect(wrapper.find(".star-definition").text()).toContain("星级 ID 1");
  expect(wrapper.find(".star-definition").text()).toContain("当前已保存：1 星");

  await wrapper.findAll("button").find(button => button.text() === "下一页").trigger("click");
  await flushPromises();
  expect(requests.at(-1)).toBe("/admin/api/stars?search=&page=2");
  expect(wrapper.findAll(".star-definition")).toHaveLength(5);
  expect(wrapper.text()).toContain("第 2 / 2 页");

  await wrapper.find("#star-search").setValue("42");
  await wrapper.find('form[role="search"]').trigger("submit");
  await flushPromises();
  expect(requests.at(-1)).toBe(`/admin/api/stars?search=42&page=1`);
  expect(wrapper.findAll(".star-definition")).toHaveLength(1);
  expect(wrapper.find(".star-definition").text()).toContain("星级 ID 42");

  await wrapper.find("#star-search").setValue("不存在");
  await wrapper.find('form[role="search"]').trigger("submit");
  await flushPromises();
  expect(wrapper.find(".empty-state").text()).toContain("未找到匹配的星级定义");
  await wrapper.findAll("button").find(button => button.text() === "清除筛选").trigger("click");
  await flushPromises();
  expect(wrapper.findAll(".star-definition")).toHaveLength(50);

  await wrapper.find(".star-definition button").trigger("click");
  await flushPromises();
  expect(requests.at(-1)).toBe("/admin/api/stars/1");
  expect(admin.status.value).toContain("已读取星级 ID 1 的最新星级定义");
  wrapper.unmount();
});

it("keeps failed autosave edits and conflicts until an explicit reload", async () => {
  vi.useFakeTimers();
  const rows = [{ star_id: 1, star_level: 1 }, { star_id: 2, star_level: 2 }];
  const writes = [];
  let fail = true;
  vi.stubGlobal("confirm", vi.fn().mockReturnValue(true));
  vi.stubGlobal("fetch", vi.fn(async (path, options) => {
    if (options) {
      const payload = JSON.parse(options.body);
      writes.push({ path, payload });
      if (fail) return { ok: false, json: async () => ({ error: "star definition changed since it was loaded" }) };
      rows[0].star_level = payload.star_level;
      return { ok: true, json: async () => ({ updated: 1 }) };
    }
    const detail = path.match(/^\/admin\/api\/stars\/(\d+)$/);
    if (detail) {
      const row = rows.find(item => item.star_id === Number(detail[1]));
      return { ok: true, json: async () => fail ? { ...row, star_level: 5 } : { ...row } };
    }
    return { ok: true, json: async () => listResponse(rows, path) };
  }));
  const admin = createAdmin();
  const wrapper = mount(Stars, { global: { provide: { admin } } });
  await flushPromises();
  const first = () => wrapper.findAll(".star-definition")[0];
  await first().find('input[type="number"]').setValue("4");
  await vi.advanceTimersByTimeAsync(5000);
  expect(writes).toHaveLength(0);

  await first().find('input[type="checkbox"]').setValue(true);
  await vi.advanceTimersByTimeAsync(5000);
  await flushPromises();
  expect(writes).toEqual([{ path: "/admin/api/stars", payload: { star_id: 1, star_level: 4, expected: 1 } }]);
  expect(admin.status.value).toContain("保存失败：星级 ID 1：star definition changed since it was loaded");
  expect(first().find('input[type="number"]').element.value).toBe("4");
  expect(first().find('input[type="checkbox"]').element.checked).toBe(true);
  expect(first().text()).toContain("有未保存修改");
  expect(admin.queue.pending()).toBe(true);

  await wrapper.findAll("button").find(button => button.text() === "重读最新值（未保存修改需确认放弃）").trigger("click");
  await flushPromises();
  expect(confirm).toHaveBeenCalledTimes(1);
  expect(first().find('input[type="number"]').element.value).toBe("5");
  expect(first().text()).toContain("当前已保存：5 星");
  expect(admin.queue.pending()).toBe(false);

  fail = false;
  await first().find('input[type="number"]').setValue("6");
  await first().find('input[type="checkbox"]').setValue(true);
  await vi.advanceTimersByTimeAsync(5000);
  await flushPromises();
  expect(writes[1]).toEqual({ path: "/admin/api/stars", payload: { star_id: 1, star_level: 6, expected: 5 } });
  expect(first().find('input[type="number"]').element.value).toBe("6");
  expect(first().text()).toContain("当前已保存：6 星");
  wrapper.unmount();
});

it("creates and deletes only after explicit confirmation", async () => {
  const rows = [{ star_id: 1, star_level: 1 }];
  const writes = [];
  vi.stubGlobal("confirm", vi.fn().mockReturnValue(true));
  vi.stubGlobal("fetch", vi.fn(async (path, options) => {
    if (options) {
      const payload = JSON.parse(options.body);
      writes.push({ path, payload });
      if (path.endsWith("star-delete")) rows.splice(0, rows.length, ...rows.filter(row => row.star_id !== payload.star_id));
      else rows.push({ star_id: payload.star_id, star_level: payload.star_level });
      return { ok: true, json: async () => ({}) };
    }
    return { ok: true, json: async () => listResponse(rows, path) };
  }));
  const wrapper = mount(Stars, { global: { provide: { admin: createAdmin(() => {}) } } });
  await flushPromises();
  const create = wrapper.find(".star-create");
  const inputs = create.findAll('input[type="number"]');
  await inputs[0].setValue("99");
  await inputs[1].setValue("3");
  expect(writes).toHaveLength(0);
  await create.trigger("submit");
  await flushPromises();
  expect(writes[0]).toEqual({ path: "/admin/api/stars", payload: { star_id: 99, star_level: 3, expected: null } });
  expect(wrapper.text()).toContain("星级 ID 99");

  const card = wrapper.findAll(".star-definition").find(item => item.text().includes("星级 ID 99"));
  await card.findAll("button").find(button => button.text() === "删除").trigger("click");
  await flushPromises();
  expect(writes[1]).toEqual({ path: "/admin/api/star-delete", payload: { star_id: 99, expected: 3 } });
  expect(confirm).toHaveBeenCalledTimes(2);
  expect(wrapper.text()).not.toContain("星级 ID 99");
  wrapper.unmount();
});
