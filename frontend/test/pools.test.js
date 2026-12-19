import { expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import PoolEditor from "../src/players/PoolEditor.vue";

it("edits a weighted pool separately from the active selection and publishes explicitly", async () => {
  const admin = {request: async () => ({pools: [], revision: 2, active: null,
    characters: [{id: 7, name: "A", star: 1}, {id: 9, name: "B", star: 2}]}),
    status: {}, post: vi.fn(async (_, data) => ({...data, revision: 3}))};
  const wrapper = mount(PoolEditor, {global: {provide: {admin}, stubs: {GachaConfig: true}}});
  await flushPromises();
  const click = text => wrapper.findAll("button").find(b => b.text().includes(text)).trigger("click");
  await click("新建方案");
  await wrapper.get("input[maxlength]").setValue("Demo");
  await click("添加全部匹配项");
  await wrapper.get('input[type="number"]').setValue("3");
  expect(wrapper.text()).toContain("75.0000%");
  expect(admin.post).not.toHaveBeenCalled();
  await wrapper.get("select").setValue("0");
  await click("保存全部方案");
  await flushPromises();
  expect(admin.post).toHaveBeenCalledWith("/admin/api/gacha-pools", {active: "Demo", expected: 2,
    pools: [{name: "Demo", entries: [{id: 7, weight: 3}, {id: 9, weight: 1}]}]});
  expect(wrapper.text()).toContain("当前生效 · Demo");
  wrapper.unmount();
});
