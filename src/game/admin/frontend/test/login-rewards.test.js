import { expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import { createAdmin } from "../src/context.js";
import LoginRewards from "../src/LoginRewards.vue";
import { chooseResource } from "./filters.js";

it("uses reward cards and saves an entire leap month without a dropdown", async () => {
  const admin = createAdmin();
  admin.request = async () => ({month: "2028-02", revision: "", rows: []});
  admin.post = vi.fn(async (_, data) => ({...data, revision: "new"}));
  const view = mount(LoginRewards, {global: {provide: {admin}}});
  await flushPromises();
  async function click(text) {
    await view.findAll("button").find(b => b.text() === text).trigger("click");
    await flushPromises();
  }
  await click("配置 29 天");
  expect(view.find("select").exists()).toBe(false);
  expect(view.findAll(".resource-trigger")).toHaveLength(29);
  await chooseResource(view.get(".resource-picker"), "friend");
  await view.get("input[type=number]").setValue(18);
  await click("用首项填充空白");
  await chooseResource(view.findAll(".resource-picker")[28], "anitama");
  await click("保存整月");
  const body = admin.post.mock.calls[0][1];
  expect(body.rows).toHaveLength(29);
  expect(body.rows[0]).toEqual({kind:"friend", amount:18});
  expect(body.rows[28]).toEqual({kind:"anitama", amount:18});
  expect(admin.unsavedPrompt.value).toBe("");
  view.unmount();
});
