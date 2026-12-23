import { chooseResource } from "./filters.js";
import { expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import { createAdmin } from "../src/context.js";
import CharaBoost from "../src/CharaBoost.vue";

it("validates, protects and saves the full boost schedule with its revision", async () => {
  const admin = createAdmin(() => {});
  const data = {rows: [], revision: "a", characters: [{id: 41, name: "火丸"}], now: 100};
  admin.request = async () => data;
  admin.post = vi.fn().mockRejectedValueOnce(new Error("配置已变更"))
    .mockImplementation(async (_, body) => ({...data, rows: body.rows, revision: "b"}));
  const view = mount(CharaBoost, {global: {provide: {admin}}});
  await flushPromises();
  const click = async label => {
    await view.findAll("button").find(b => b.text() === label).trigger("click");
    await flushPromises();
  };
  await click("新增");
  expect(admin.unsavedPrompt.value).toBeTruthy();
  await chooseResource(view.get(".resource-picker"), 41);
  const dates = view.findAll('[type="datetime-local"]');
  await dates[0].setValue("2027-01-01T00:00");
  await dates[1].setValue("2027-01-02T00:00");
  await view.get('[type="number"]').setValue("1.25");
  await click("保存全部");
  expect(view.text()).toContain("至少选择一种玩法");
  await view.get('[type="checkbox"]').setValue(true);
  await click("保存全部");
  expect(view.text()).toContain("配置已变更");
  expect(admin.unsavedPrompt.value).toBeTruthy();
  await click("保存全部");
  expect(admin.post).toHaveBeenLastCalledWith("/admin/api/chara-boost", {expected: "a", rows: [{
    chara_id: 41, start_date: 1798761600, end_date: 1798848000, atk_rate: 1.25,
    normal_stage: true, bigboss_stage: false, survival_stage: false, tough_enemy_stage: false,
  }]});
  expect(admin.unsavedPrompt.value).toBe("");
  await click("删除此项");
  await click("保存全部");
  expect(admin.post).toHaveBeenLastCalledWith("/admin/api/chara-boost", {rows: [], expected: "b"});
  view.unmount();
});
