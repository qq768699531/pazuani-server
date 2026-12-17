import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, expect, it, vi } from "vitest";
import BundleEditor from "../src/BundleEditor.vue";

afterEach(() => vi.unstubAllGlobals());

it("exports the selected object with its exact identifier and source revision", async () => {
  const file = "UI/demo.assetbundle", id = "18014398509481985";
  const replies = [{files: [file]}, {objects: [{id, type: "TextAsset", name: "demo"}], revision: "rev"},
    {text: "before"}, {error: "原包已变化"}];
  const fetch = vi.fn(async () => ({ok: replies.length > 1, json: async () => replies.shift()}));
  vi.stubGlobal("fetch", fetch);
  const wrapper = mount(BundleEditor);
  await flushPromises();
  await wrapper.get("select").setValue(file);
  await flushPromises();
  await wrapper.findAll("select")[1].setValue(id);
  await flushPromises();
  expect(wrapper.get("textarea").element.value).toBe("before");
  await wrapper.get("textarea").setValue("after");
  await wrapper.get("button").trigger("click");
  await flushPromises();
  expect(JSON.parse(fetch.mock.lastCall[1].body)).toEqual({
    action: "export", file, id, type: "TextAsset", revision: "rev", replacement: "after",
  });
  expect(wrapper.text()).toContain("原包已变化");
  wrapper.unmount();
});
