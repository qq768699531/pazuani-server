import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import InstanceRecord from "../src/components/InstanceRecord.vue";
import PlayerInstances from "../src/components/PlayerInstances.vue";
import PlayerFormation from "../src/components/PlayerFormation.vue";
import PlayerTutorial from "../src/components/PlayerTutorial.vue";
import { createAdmin, discardAndReload } from "../src/context.js";

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });
const instance = id => ({char_id: id, serial_no: 0, name: `Character ${id}`, max_level: 120,
  values: {lv: 1, exp: 0, favorites: 0, new_flag: true}, revision: `initial-${id}`});

it("reconciles server-derived XP without overwriting an edit made during the slow request", async () => {
  vi.useFakeTimers();
  const record = instance(1), writes = [];
  let release;
  vi.stubGlobal("fetch", vi.fn(async (_path, options) => {
    const body = JSON.parse(options.body); writes.push(body);
    await new Promise(resolve => { release = resolve; });
    Object.assign(record.values, body.changes);
    if ("lv" in body.changes) record.values.exp = 100;
    record.revision = `saved-${writes.length}`;
    return {ok: true, json: async () => structuredClone(record)};
  }));
  const admin = createAdmin();
  const wrapper = mount(InstanceRecord, {props: {userId: "one", record}, global: {provide: {admin}}});
  await vi.advanceTimersByTimeAsync(5000);
  expect(writes).toHaveLength(0);
  await wrapper.findAll("input")[0].setValue("2");
  await vi.advanceTimersByTimeAsync(5000);
  await wrapper.findAll("input")[2].setValue("1");
  await vi.advanceTimersByTimeAsync(10000);
  expect(writes).toHaveLength(1);
  release(); await flushPromises();
  expect(wrapper.findAll("input")[1].element.value).toBe("100");
  expect(wrapper.findAll("input")[2].element.value).toBe("1");
  await vi.advanceTimersByTimeAsync(5000);
  expect(writes[1].changes).toEqual({favorites: 1});
  expect(writes[1].expected).toBe("saved-1");
  release(); await flushPromises();
  expect(admin.queue.pending()).toBe(false);
  wrapper.unmount();
  const reopened = mount(InstanceRecord, {props: {userId: "one", record}, global: {provide: {admin}}});
  expect(reopened.findAll("input")[1].element.value).toBe("100");
  reopened.unmount();
});

it("discards only the confirmed domain and waits for unrelated dirty data before reloading", async () => {
  vi.useFakeTimers();
  vi.stubGlobal("confirm", vi.fn(() => false));
  const admin = createAdmin(), reload = vi.fn(), save = vi.fn(async () => null);
  admin.queue.stage("formation:one", {id: 0}, {id: 1}, null, save);
  admin.queue.stage("wallet:other", {money: 0}, {money: 2}, null, save);
  discardAndReload(admin, ["formation:one"], reload);
  expect(admin.queue.entries.size).toBe(2);
  vi.mocked(confirm).mockReturnValue(true);
  discardAndReload(admin, ["formation:one"], reload);
  expect(admin.queue.entries.has("formation:one")).toBe(false);
  expect(admin.queue.entries.has("wallet:other")).toBe(true);
  expect(reload).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(5000);
  expect(save).toHaveBeenCalledTimes(1);
  expect(reload).toHaveBeenCalledTimes(1);
});

it("saves selected instances in one batch and reuses their new revisions on the next cycle", async () => {
  vi.useFakeTimers();
  const records = [instance(1), instance(2)], writes = [];
  vi.stubGlobal("fetch", vi.fn(async (_path, options) => {
    if (!options) return {ok: true, json: async () => ({instances: records, total: 2, page_size: 50})};
    const body = JSON.parse(options.body); writes.push(body);
    for (const edit of body.changes) {
      const row = records.find(record => record.char_id === edit.char_id);
      expect(edit.expected).toBe(row.revision);
      Object.assign(row.values, edit.changes); row.revision = `saved-${writes.length}-${row.char_id}`;
    }
    return {ok: true, json: async () => ({instances: structuredClone(records)})};
  }));
  const admin = createAdmin();
  const wrapper = mount(PlayerInstances, {props: {userId: "one"},
    global: {provide: {admin}, stubs: {InstanceRecord: true}}});
  await flushPromises();
  const checks = wrapper.findAll('input[type="checkbox"]');
  await checks[0].setValue(true); await checks[1].setValue(true);
  await wrapper.find('input[type="number"]').setValue("5");
  await checks[2].setValue(true);
  await vi.advanceTimersByTimeAsync(5000);
  expect(writes).toHaveLength(1);
  expect(writes[0].changes.map(row => row.changes)).toEqual([{lv: 5}, {lv: 5}]);
  await wrapper.find('input[type="number"]').setValue("6");
  await vi.advanceTimersByTimeAsync(5000);
  expect(writes).toHaveLength(2);
  expect(records.map(row => row.values.lv)).toEqual([6, 6]);
  wrapper.unmount();
});

it("reloads instances from its visible reload button", async () => {
  const fetcher = vi.fn(async () => ({ok: true, json: async () => ({
    instances: [instance(1)], total: 1, page_size: 50,
  })}));
  vi.stubGlobal("fetch", fetcher);
  const admin = createAdmin();
  const wrapper = mount(PlayerInstances, {props: {userId: "one"},
    global: {provide: {admin}, stubs: {InstanceRecord: true}}});
  await flushPromises();
  await wrapper.find("button").trigger("click");
  await flushPromises();
  expect(fetcher).toHaveBeenCalledTimes(2);
  wrapper.unmount();
});

it("persists one five-slot formation table and selection with a revision check", async () => {
  vi.useFakeTimers();
  const current = {values: {equip_tbl_id: 0, tables: [
    {tblId: 0, slotList: [{id: 1, sn: 0}, null, null, null, null]},
  ]}, revision: "start", choices: [{id: 1, sn: 0, name: "One"}, {id: 2, sn: 0, name: "Two"}]};
  const writes = [];
  vi.stubGlobal("fetch", vi.fn(async (_path, options) => {
    if (!options) return {ok: true, json: async () => structuredClone(current)};
    const body = JSON.parse(options.body); writes.push(body);
    Object.assign(current.values, body.changes); current.revision = "next";
    return {ok: true, json: async () => structuredClone(current)};
  }));
  const admin = createAdmin();
  const wrapper = mount(PlayerFormation, {props: {userId: "one"}, global: {provide: {admin}}});
  await flushPromises();
  await wrapper.findAll("select")[2].setValue("2:0");
  await vi.advanceTimersByTimeAsync(5000);
  expect(writes).toHaveLength(1);
  expect(writes[0].expected).toBe("start");
  expect(writes[0].changes.tables[0].slotList).toEqual([{id: 1, sn: 0}, {id: 2, sn: 0}, null, null, null]);
  wrapper.unmount();
  const reopened = mount(PlayerFormation, {props: {userId: "one"}, global: {provide: {admin}}});
  await flushPromises();
  expect(reopened.findAll("select")[2].element.value).toBe("2:0");
  reopened.unmount();
});

it("requires confirmation for tutorial completion and saves it on the global cadence", async () => {
  vi.useFakeTimers();
  const writes = [];
  vi.stubGlobal("confirm", vi.fn(() => false));
  vi.stubGlobal("fetch", vi.fn(async (_path, options) => {
    if (!options) return {ok: true, json: async () => ({values: {progress: 3, topics: 0}, revision: "a", completed: false})};
    writes.push(JSON.parse(options.body));
    return {ok: true, json: async () => ({revision: "b"})};
  }));
  const admin = createAdmin();
  const wrapper = mount(PlayerTutorial, {props: {userId: "one"}, global: {provide: {admin}}});
  await flushPromises();
  const progress = wrapper.findAll("input")[0];
  await progress.setValue("9");
  await vi.advanceTimersByTimeAsync(5000);
  expect(writes).toHaveLength(0);
  expect(progress.element.value).toBe("3");
  vi.mocked(confirm).mockReturnValue(true);
  await progress.setValue("9");
  await vi.advanceTimersByTimeAsync(4999);
  expect(writes).toHaveLength(0);
  await vi.advanceTimersByTimeAsync(1);
  expect(writes).toEqual([{user_id: "one", changes: {progress: 9}, expected: "a", confirmed_complete: true}]);
  expect(progress.element.disabled).toBe(true);
  wrapper.unmount();
});
