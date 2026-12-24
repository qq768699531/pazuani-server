import { expect, test, vi } from "vitest";
import { mount } from "@vue/test-utils";
import { nextTick } from "vue";
import PreviewImage from "../src/shared/PreviewImage.vue";
import { imageURL, loadImageVersions, setCharacterModel } from "../src/shared/imageVersions.js";

test("uses per-image versions and updates a model association without reloading", async () => {
  document.head.innerHTML = '<link id="image-versions" href="/admin/api/image-versions?v=123">';
  vi.stubGlobal("fetch", vi.fn(async () => ({ok: true, json: async () => ({
    characters: {1: 7}, avatar: {7: "aaa", 8: "bbb"}, portrait: {7: "ccc"},
    attribute: {0: "ddd"}, special: {"1:2": "eee"},
  })})));
  await loadImageVersions();
  const src = "/admin/api/characters/1/avatar";
  const wrapper = mount(PreviewImage, {props: {src, alt: "avatar"}});
  expect(wrapper.get("img").attributes("src")).toBe(src + "?v=aaa");
  setCharacterModel(1, 8);
  await nextTick();
  expect(wrapper.get("img").attributes("src")).toBe(src + "?v=bbb");
  expect(imageURL("/admin/api/resources/model/7/portrait")).toMatch(/portrait\?v=ccc$/);
  expect(imageURL("/admin/api/attribute-icons/0")).toMatch(/0\?v=ddd$/);
  expect(imageURL("/admin/api/special-types/1/icon?attribute=2")).toMatch(/attribute=2&v=eee$/);
  expect(fetch).toHaveBeenCalledTimes(1);
  wrapper.unmount();
  vi.unstubAllGlobals();
});
