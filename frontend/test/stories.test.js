import { expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import Stories from "../src/Stories.vue";
import { request } from "../src/http.js";

vi.mock("../src/http.js", () => ({request: vi.fn()}));

it("searches actor names and dialogue and opens the matched model", async () => {
  request.mockResolvedValue({actors: {475: {name: "牛若丸", model_id: 514}}, items: [
    {id: 101, group: "A", stages: [], actors: [], dialogue: [{speaker: -1, text: "開幕"}]},
    {id: 201, group: "B", stages: [{stage: "続編", slot: "start_event_id", requires: [[105, 1]]}],
      actors: [475], dialogue: [{speaker: 0, label: "全員", text: "集合"}]},
  ]});
  const page = mount(Stories);
  await flushPromises();
  expect(page.text()).toContain("旁白");
  for (const word of ["牛若丸", "集合", "475", "201"]) {
    await page.get("input").setValue(word);
    expect(page.text()).toContain("需完成 105 开场");
    expect(page.text()).toContain("全員");
  }
  await page.get(".cast button").trigger("click");
  expect(page.emitted("open")[0]).toEqual(["models", 514]);
  await page.get("select").setValue("A");
  expect(page.text()).toContain("没有匹配的剧情");
});
