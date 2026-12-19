<script setup>
import { onMounted, ref, watch } from "vue";
const props = defineProps({listClass: String, label: String, busy: Boolean, page: Number, selection: [String, Number]});
const panel = ref(null);
function reveal() {
  const list = panel.value.querySelector(".atlas-list");
  if (!list) return;
  const active = list.querySelector('[aria-pressed="true"], [aria-selected="true"], .table-active');
  if (!active) { list.scrollTop = 0; return; }
  const bounds = list.getBoundingClientRect(), row = active.getBoundingClientRect();
  if (row.bottom > bounds.bottom || row.top < bounds.top + (list.querySelector("thead")?.offsetHeight || 0))
    list.scrollTop += row.top - bounds.top - (bounds.height - row.height) / 2;
}
onMounted(reveal);
watch(() => [props.page, props.selection], reveal, {flush: "post"});
</script>

<template>
  <div class="layout character-workspace">
    <section ref="panel" class="list-panel" :class="listClass" :aria-label="label" :aria-busy="busy">
      <slot name="list" />
    </section>
    <slot />
  </div>
</template>
