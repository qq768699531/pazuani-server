import { DOMWrapper, flushPromises } from "@vue/test-utils";

// jsdom does not implement native modal dialogs.
if (!HTMLDialogElement.prototype.showModal) {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
    this.dispatchEvent(new Event("close"));
  };
}

export async function filterDialog(wrapper, label = "关键词") {
  await wrapper.get(`thead [aria-label="筛选${label}"]`).trigger("click");
  await flushPromises();
  return new DOMWrapper(document.querySelector("dialog.atlas-filters[open]"));
}

export async function applyFilters(wrapper, values, label) {
  const dialog = await filterDialog(wrapper, label);
  for (const [name, value] of Object.entries(values)) {
    await dialog.get(`[name="${name}"]`).setValue(value);
  }
  await dialog.get("form").trigger("submit");
  await flushPromises();
}
