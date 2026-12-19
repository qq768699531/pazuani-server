<script setup>
import { onMounted, onUpdated, onBeforeUnmount, ref, watch } from "vue";
const props = defineProps({listClass: String, label: String, busy: Boolean, page: Number, pageSize: Number, selection: [String, Number]});
const panel = ref(null);
function reveal() {
  const list = panel.value.querySelector(".atlas-list");
  if (!list) return;
  const active = list.querySelector('[aria-pressed="true"], [aria-selected="true"], .table-active');
  if (!active) { list.scrollTop = 0; return; }
  const bounds = list.getBoundingClientRect(), row = active.getBoundingClientRect();
  // Keep the viewport still when selecting a partially visible row.
  if (!bounds.height) return;
  if (row.top >= bounds.bottom || row.bottom <= bounds.top + (list.querySelector("thead")?.offsetHeight || 0))
    list.scrollTop += row.top - bounds.top - (bounds.height - row.height) / 2;
}
const emit = defineEmits(["resizePage"]);
let observer, timer, lastSize;
function measure() {
  if (props.busy) return;
  const list = panel.value.querySelector(".atlas-list");
  const rows = list?.querySelectorAll("tbody tr, :scope > .atlas-entry");
  if (!rows?.length) return;
  const height = rows[0].getBoundingClientRect().height;
  const available = list.clientHeight - (list.querySelector("thead")?.getBoundingClientRect().height || 0);
  if (!height || available <= 0) return;
  const size = Math.max(1, Math.min(200, Math.floor(available / height)));
  if (size === lastSize) return;
  lastSize = size;
  if (size === props.pageSize) return;
  const active = Array.from(rows).findIndex(row =>
    row.matches('[aria-pressed="true"]') || row.querySelector('[aria-pressed="true"]'));
  const offset = (props.page - 1) * props.pageSize + Math.max(0, active);
  emit("resizePage", size, Math.floor(offset / size) + 1);
}
function schedule() {
  clearTimeout(timer);
  timer = setTimeout(measure, 100);
}
function observeList() {
  if (!observer) return;
  observer.disconnect();
  const list = panel.value.querySelector(".atlas-list");
  if (!list) return;
  observer.observe(list);
  for (const el of list.querySelectorAll("thead, tbody tr:first-child, :scope > .atlas-entry:first-child"))
    observer.observe(el);
}
onMounted(() => {
  reveal();
  if (props.pageSize && typeof ResizeObserver !== "undefined") {
    observer = new ResizeObserver(schedule);
    observeList();
  }
});
onUpdated(observeList);
onBeforeUnmount(() => {
  clearTimeout(timer);
  observer?.disconnect();
});
watch(() => [props.page, props.pageSize, props.selection], reveal, {flush: "post"});
</script>

<template>
  <div class="layout character-workspace" :class="{'adaptive-atlas': pageSize}">
    <section ref="panel" class="list-panel" :class="listClass" :aria-label="label" :aria-busy="busy">
      <slot name="list" />
    </section>
    <slot />
  </div>
</template>
