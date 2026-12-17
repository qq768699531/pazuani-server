import { mount, flushPromises } from "@vue/test-utils";
import { afterEach, expect, test, vi } from "vitest";
import PreviewImage from "../src/characters/PreviewImage.vue";

afterEach(() => vi.unstubAllGlobals());

test("shows a safe actionable reason for a failed image", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
    ok: false, json: async () => ({ reason_code: "metadata_missing", error: "secret" }),
  }));
  const wrapper = mount(PreviewImage, { props: { src: "/admin/api/characters/1/portrait", alt: "portrait" } });
  await wrapper.get("img").trigger("error");
  await flushPromises();
  expect(wrapper.text()).toContain("runtime/preview-global-metadata.dat");
  expect(wrapper.text()).not.toContain("secret");
  await wrapper.setProps({ src: "/admin/api/characters/1/avatar" });
  expect(wrapper.find("img").exists()).toBe(true);
});

test("ignores an obsolete image error after the source changes", async () => {
  let finish;
  vi.stubGlobal("fetch", vi.fn().mockReturnValue(new Promise(resolve => { finish = resolve; })));
  const wrapper = mount(PreviewImage, { props: { src: "/old", alt: "portrait" } });
  await wrapper.get("img").trigger("error");
  await wrapper.setProps({ src: "/new" });
  finish({ ok: false, json: async () => ({ reason_code: "metadata_missing" }) });
  await flushPromises();
  expect(wrapper.get("img").attributes("src")).toBe("/new");
});
