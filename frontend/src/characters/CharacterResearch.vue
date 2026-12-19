<script setup>
import { computed, ref, watch } from "vue";
import Fc2Record from "./Fc2Record.vue";
import ResearchRecord from "./ResearchRecord.vue";
import { describe, pending } from "./research.js";

const props = defineProps({ collectionNo: [Number, String] });
const expanded = ref(false);
const query = ref("");
// The shortcut follows the current character. A typed search stays independent.
const search = computed({
  get: () => query.value ?? (props.collectionNo == null ? "" : `No.${props.collectionNo}`),
  set: value => { query.value = value; },
});
const currentPending = computed(() => pending.some(row => row.number === Number(props.collectionNo)));
const normalize = text => text.normalize("NFKC").toLowerCase().replace(/\s/g, "");
const term = computed(() => normalize(search.value));
const results = computed(() => {
  if (!term.value) return pending;
  if (/^no[.]\d+$/.test(term.value)) return pending.filter(row => Number(row.number) === Number(term.value.slice(3)));
  return pending.filter(row => normalize([
    row.number, row.name, row.reportedName, row.nameFragment, row.appearance, row.attribute, row.stars ? row.stars + "星" : "", describe(row.skill),
    ...(row.awake ?? []).map(describe), row.detail, row.alias, row.special, row.skillEffect,
    ...(row.nameOptions ?? []), ...(row.skillReports ?? []).flatMap(item => item.skills),
    ...(row.skills ?? []), row.previous, row.next, ...(row.materials ?? []), ...(row.pages ?? []),
  ].join(" ")).includes(term.value));
});
const pageSize = 30;
const limit = ref(pageSize);
watch(term, () => { limit.value = pageSize; });
const numbered = computed(() => results.value.filter(row => row.number).length);
</script>

<template>
  <details @toggle="expanded = $event.target.open">
    <summary>
      武将资料 · 仅未匹配 · 已编号 {{ numbered }} 条 · 原文未编号 {{ results.length - numbered }} 条
    </summary>
    <p class="form-hint">仅列出尚未匹配立绘的资料和待核冲突。方括号内为觉醒门槛。</p>
    <input v-model="search" type="search" class="form-control" aria-label="查询武将资料" placeholder="图鉴号、武将名、技能或进化素材">
    <button v-if="currentPending" type="button" class="btn btn-sm btn-outline-primary my-2"
      @click="query = null">查看当前图鉴号 No.{{ collectionNo }}</button>
    <div v-if="expanded">
      <p v-if="!results.length" class="my-2">没有符合条件的未匹配资料</p>
      <template v-for="row in results.slice(0, limit)" :key="row.source + row.name + row.number">
        <Fc2Record v-if="row.source === 'fc2'" :row="row" />
        <ResearchRecord v-else :row="row" />
      </template>
      <button v-if="limit < results.length" type="button" class="btn btn-sm btn-outline-primary my-2"
        @click="limit += pageSize">查看更多（剩余 {{ results.length - limit }} 条）</button>
    </div>
  </details>
</template>
