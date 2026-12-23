import { afterEach, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import PlayerEditor from "../src/players/PlayerEditor.vue";
import SkillRecord from "../src/skills/SkillRecord.vue";
import { createAdmin } from "../src/context.js";

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("withdraws only the displayed deletion request", async () => {
  const admin = createAdmin();
  admin.request = vi.fn().mockResolvedValue({user_id: "one", deletion_deadline: 123456, items: [], mail: []});
  admin.post = vi.fn().mockResolvedValue({updated: 1});
  const wrapper = mount(PlayerEditor, {props: {id: "one"}, global: {
    provide: {admin}, stubs: {PlayerState: true, PlayerInstances: true, PlayerFormation: true, PlayerTutorial: true},
  }});
  await flushPromises();
  await wrapper.get(".alert button").trigger("click");
  await flushPromises();
  expect(admin.post).toHaveBeenCalledWith("/admin/api/player-withdraw-deletion", {user_id: "one", expected: 123456});
  expect(wrapper.find(".alert").exists()).toBe(false);
  wrapper.unmount();
});

it("persists player wallet and item changes without touching other records", async () => {
  vi.useFakeTimers();
  const player = {user_id: "one", character_id: 1, wallet: {money: 2, anitama: 1},
    items: [{id: 7, name: "Item", quantity: 3}], mail: [], draws: []};
  const writes = [];
  vi.stubGlobal("fetch", vi.fn(async (path, options) => {
    if (!options) return {ok: true, json: async () => path.includes("player-state")
      ? {home: null, progress: null, preferences: null, restaurant: null} : structuredClone(player)};
    const body = JSON.parse(options.body); writes.push(body);
    if (body.changes?.wallet) {
      expect(body.changes.wallet.expected).toEqual(player.wallet);
      player.wallet = {money: body.changes.wallet.money, anitama: body.changes.wallet.anitama};
    }
    if (body.changes?.items) player.items[0].quantity = body.changes.items[0].quantity;
    return {ok: true, json: async () => ({})};
  }));
  const admin = createAdmin();
  const global = {provide: {admin}, stubs: {PlayerInstances: true, PlayerFormation: true, PlayerTutorial: true}};
  const wrapper = mount(PlayerEditor, {props: {id: "one"}, global});
  await flushPromises();
  expect(wrapper.text()).not.toContain("刷新玩家状态");
  const tabs = wrapper.findAll("nav button");
  expect(tabs).toHaveLength(6);
  await tabs[1].trigger("click");
  await flushPromises();
  expect(tabs[1].classes()).toContain("active");
  const inputs = wrapper.findAll("input");
  await inputs[0].setValue("12");
  await inputs[2].setValue("8");
  await tabs[5].trigger("click");
  expect(tabs[1].classes()).toContain("active");
  await vi.advanceTimersByTimeAsync(5000);
  await flushPromises();
  expect(tabs[5].classes()).toContain("active");
  expect(wrapper.text()).not.toMatch(/发送邮件|确认投递/);
  expect(writes).toHaveLength(2);
  expect(player.wallet).toEqual({money: 12, anitama: 1});
  expect(player.items[0].quantity).toBe(8);
  wrapper.unmount();
  const reopened = mount(PlayerEditor, {props: {id: "one"}, global});
  await flushPromises();
  expect(reopened.findAll("input")[0].element.value).toBe("12");
  reopened.unmount();
});

it("saves skill text with the original value as its conflict check", async () => {
  vi.useFakeTimers();
  let payload;
  vi.stubGlobal("fetch", vi.fn(async (_path, options) => {
    payload = JSON.parse(options.body);
    return {ok: true, json: async () => ({updated: 1})};
  }));
  const admin = createAdmin();
  const wrapper = mount(SkillRecord, {props: {record: {id: 2000, kind: "skill", name: "A",
    description: "B", param: {em_cnattypeid: 56}}}, global: {provide: {admin}}});
  await wrapper.find("input").setValue("New");
  await vi.advanceTimersByTimeAsync(5000);
  expect(payload.expected).toEqual({name: "A", description: "B"});
  expect(payload.name).toBe("New");
  wrapper.unmount();
});
