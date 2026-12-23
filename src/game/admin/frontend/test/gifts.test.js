import { expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import { createAdmin } from "../src/context.js";
import Gifts from "../src/Gifts.vue";
import { chooseResource } from "./filters.js";

it("configures return items through the shared picker and submits the revision", async () => {
  const admin = createAdmin();
  const data = {rows:[], revision:"0", materials:[], characters:[], items:[{id:7, name:"薬"}]};
  admin.request = async () => data;
  admin.post = vi.fn(async (_, body) => ({...data, ...body, revision:"1"}));
  const view = mount(Gifts, {global:{provide:{admin}}});
  await flushPromises();
  async function click(text) {
    await view.findAll("button").find(b => b.text() === text).trigger("click");
    await flushPromises();
  }
  await click("新增回归礼包");
  expect(view.find("select").exists()).toBe(false);
  expect(view.text()).not.toContain("＋武将");
  await click("＋使用道具");
  await chooseResource(view.get(".resource-picker"), "7");
  const inputs = view.findAll("article input[type=number]");
  for (const [i,v] of [100,200,3,4].entries()) await inputs[i].setValue(v);
  await click("保存全部");
  expect(admin.post.mock.calls[0][1]).toMatchObject({expected:"0", rows:[{
    kind:"return", starts:100, ends:200, days:3, rewards:[{id:7, kind:"item", amount:4}]
  }]});
  expect(admin.unsavedPrompt.value).toBe("");
  view.unmount();
});
