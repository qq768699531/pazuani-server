import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import EditableFields from "../src/shared/EditableFields.vue";
import MailRecord from "../src/players/MailRecord.vue";
import GachaConfig from "../src/players/GachaConfig.vue";
import { createAdmin } from "../src/context.js";

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("keeps failed and in-flight edits dirty and retries only changed fields on the global cadence", async () => {
  vi.useFakeTimers();
  const writes = [];
  let release, fail = true;
  vi.stubGlobal("fetch", vi.fn(async (_path, options) => {
    const body = JSON.parse(options.body); writes.push(body);
    if (fail) return {ok: false, status: 400, json: async () => ({error: "revision conflict"})};
    await new Promise(resolve => { release = resolve; });
    return {ok: true, json: async () => ({revision: "next"})};
  }));
  const admin = createAdmin();
  const wrapper = mount(EditableFields, {props: {
    queueKey: "settings", record: {values: {title: "Original", enabled: true}, revision: "start"},
    fields: [{key: "title", label: "Title"}, {key: "enabled", type: "checkbox"}],
    endpoint: "/settings", identity: {user_id: "one"},
  }, global: {provide: {admin}}});
  await vi.advanceTimersByTimeAsync(5000);
  expect(writes).toHaveLength(0);
  await wrapper.find("input").setValue("First");
  await vi.advanceTimersByTimeAsync(4999);
  expect(writes).toHaveLength(0);
  await vi.advanceTimersByTimeAsync(1);
  expect(writes[0]).toEqual({user_id: "one", changes: {title: "First"}, expected: "start"});
  expect(admin.queue.pending()).toBe(true);
  expect(admin.status.value).toContain("revision conflict");
  fail = false;
  await vi.advanceTimersByTimeAsync(5000);
  await wrapper.find("input").setValue("Second");
  await vi.advanceTimersByTimeAsync(10000);
  expect(writes).toHaveLength(2);
  release(); await flushPromises();
  expect(admin.queue.pending()).toBe(true);
  expect(wrapper.find("input").element.value).toBe("Second");
  await vi.advanceTimersByTimeAsync(5000);
  expect(writes[2]).toEqual({user_id: "one", changes: {title: "Second"}, expected: "next"});
  release(); await flushPromises();
  expect(admin.queue.pending()).toBe(false);
  wrapper.unmount();
});

it("automatically persists existing mail content while leaving unchanged attachment fields out", async () => {
  vi.useFakeTimers();
  const record = {uid: "mail", subject: "Old", body: "Body", received_at: "2026-01-01T00:00:00Z",
    is_html: false, opened: false, money: 5, anitama: 0, claimed: false, revision: "one"};
  const writes = [];
  vi.stubGlobal("fetch", vi.fn(async (_path, options) => {
    const payload = JSON.parse(options.body); writes.push(payload);
    Object.assign(record, payload.changes, {revision: "two"});
    return {ok: true, json: async () => structuredClone(record)};
  }));
  const admin = createAdmin();
  const options = {props: {userId: "player", record}, global: {provide: {admin}}};
  const wrapper = mount(MailRecord, options);
  await wrapper.find("input").setValue("New");
  await vi.advanceTimersByTimeAsync(5000);
  expect(writes).toEqual([{user_id: "player", uid: "mail", expected: "one", changes: {subject: "New"}}]);
  wrapper.unmount();
  const reopened = mount(MailRecord, options);
  expect(reopened.find("input").element.value).toBe("New");
  reopened.unmount();
});

it("loads and saves real gacha configuration rather than mutating its read-only history", async () => {
  vi.useFakeTimers();
  const record = {server_time: 100, values: {enabled: true, title: "Box", description: "Pool", starts_at: null, ends_at: null}, revision: "a"};
  const writes = [];
  vi.stubGlobal("fetch", vi.fn(async (_path, options) => {
    if (!options) return {ok: true, json: async () => record};
    const body = JSON.parse(options.body); writes.push(body);
    Object.assign(record.values, body.changes); record.revision = "b";
    return {ok: true, json: async () => record};
  }));
  const admin = createAdmin();
  const wrapper = mount(GachaConfig, {props: {kind: "box"}, global: {provide: {admin}}});
  await flushPromises();
  expect(fetch.mock.calls[0][0]).toContain("?kind=box");
  const toggle = wrapper.get("button");
  expect(toggle.text()).toBe("关闭卡池");
  expect(wrapper.text()).not.toContain("库存");
  const start = wrapper.get('input[type="datetime-local"]');
  await start.setValue("2030-05-06T10:30");
  await vi.advanceTimersByTimeAsync(5000);
  expect(writes).toEqual([{kind: "box", changes: {starts_at: new Date(2030, 4, 6, 10, 30).getTime() / 1000}, expected: "a"}]);
  await start.setValue("");
  await vi.advanceTimersByTimeAsync(5000);
  expect(writes[1]).toEqual({kind: "box", changes: {starts_at: null}, expected: "b"});
  await toggle.trigger("click");
  await vi.advanceTimersByTimeAsync(5000);
  expect(toggle.attributes("aria-pressed")).toBe("false");
  expect(toggle.attributes("title")).toBe("启用卡池");
  expect(toggle.get("svg path").attributes("d")).toBeTruthy();
  expect(writes[2]).toEqual({kind: "box", changes: {enabled: false}, expected: "b"});
  await toggle.trigger("click");
  await vi.advanceTimersByTimeAsync(5000);
  expect(toggle.text()).toBe("关闭卡池");
  expect(writes[3]).toEqual({kind: "box", changes: {enabled: true}, expected: "b"});
  wrapper.unmount();
});

it("edits daily free singles without editing the material cost", async () => {
  vi.useFakeTimers();
  const admin = createAdmin();
  const record = {server_time: 100, revision: "a", cost: "神符 ×100", material: "神符",
    values: {enabled: true, daily_free: 0, title: "神符", description: "Test"}};
  admin.request = async () => record;
  admin.post = vi.fn(async (_, body) => ({...record, values: {...record.values, ...body.changes}, revision: "b"}));
  const wrapper = mount(GachaConfig, {props: {kind: "wonder"}, global: {provide: {admin}}});
  await flushPromises();
  expect(wrapper.text()).toContain("每日免费单抽次数");
  expect(wrapper.findAll('input[type="number"]')).toHaveLength(1);
  await wrapper.get('input[type="number"]').setValue("2");
  await vi.advanceTimersByTimeAsync(5000);
  expect(admin.post).toHaveBeenCalledWith("/admin/api/gacha-config", {
    kind: "wonder", changes: {daily_free: 2}, expected: "a",
  });
  expect(wrapper.text()).toContain("神符 ×100");
  wrapper.unmount();
});

it("keeps an empty pool closed until an available roster has been saved", async () => {
  const admin = createAdmin();
  admin.request = async () => ({server_time: 100, revision: "a", empty: true,
    values: {enabled: false, title: "Box", description: "Pool", starts_at: null, ends_at: null}});
  const wrapper = mount(GachaConfig, {props: {kind: "box"}, global: {provide: {admin}}});
  await flushPromises();
  expect(wrapper.text()).toContain("空池已关闭");
  expect(wrapper.get("button").element.disabled).toBe(true);
  wrapper.unmount();
});

it("turns off an expired pool without writing from the browser", async () => {
  vi.useFakeTimers();
  const admin = createAdmin();
  admin.request = vi.fn(async () => ({server_time: 100, revision: "a",
    values: {enabled: true, title: "Pool", description: "Test", starts_at: 101, ends_at: 102}}));
  admin.post = vi.fn();
  const wrapper = mount(GachaConfig, {props: {kind: "friend"}, global: {provide: {admin}}});
  await flushPromises();
  expect(wrapper.text()).toContain("未开始");
  await vi.advanceTimersByTimeAsync(1000);
  expect(wrapper.text()).toContain("开放中");
  await vi.advanceTimersByTimeAsync(1000);
  expect(wrapper.text()).toContain("已到期");
  expect(wrapper.get("button").text()).toBe("启用卡池");
  expect(wrapper.get("button").element.disabled).toBe(true);
  expect(admin.post).not.toHaveBeenCalled();
  wrapper.unmount();
});
