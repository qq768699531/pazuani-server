import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import EditableFields from "../src/components/EditableFields.vue";
import MailRecord from "../src/components/MailRecord.vue";
import GachaConfig from "../src/components/GachaConfig.vue";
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
  const record = {values: {enabled: true, title: "Local", description: "", max_inventory: 500}, revision: "a"};
  const writes = [];
  vi.stubGlobal("fetch", vi.fn(async (_path, options) => {
    if (!options) return {ok: true, json: async () => record};
    const body = JSON.parse(options.body); writes.push(body);
    Object.assign(record.values, body.changes); record.revision = "b";
    return {ok: true, json: async () => record};
  }));
  const admin = createAdmin();
  const wrapper = mount(GachaConfig, {global: {provide: {admin}}});
  await flushPromises();
  await wrapper.find('input[type="checkbox"]').setValue(false);
  await vi.advanceTimersByTimeAsync(5000);
  expect(writes).toEqual([{changes: {enabled: false}, expected: "a"}]);
  expect(record.values.enabled).toBe(false);
  wrapper.unmount();
});
