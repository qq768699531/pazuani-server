<script setup>
import { computed, inject, onDeactivated, onMounted, ref, watch } from "vue";
import TextAtlas from "./shared/TextAtlas.vue";
import PreviewImage from "./shared/PreviewImage.vue";
import { modelImage } from "./shared/resources.js";
import { useDraftPrompt } from "./shared/useDraftPrompt.js";
const admin = inject("admin");

defineEmits(["open"]);
const items = ref([]), actors = ref({});
const busy = ref(false), error = ref(""), selected = ref(), detail = ref();
const slots = {start_event_id: "开场", end_event_id: "战后", top_event_id: "入口", home_event_id: "首页"};
const kinds = ["入口", "开场", "战后", "首页"];
const speaker = line => line.label || (line.speaker === -1 ? "旁白" : actors.value[line.speaker]?.name || "#" + line.speaker);
const fields = computed(() => ({
  id: {label: "事件 ID", short: "ID", number: true},
  name: {label: "名称"},
  group: {label: "剧情分组", filterOnly: true,
    choices: Object.fromEntries(items.value.filter(row => row.group).map(row => [row.group, row.group]))},
  actors: {label: "出场角色", filterOnly: true,
    choices: Object.fromEntries(Object.entries(actors.value).map(([id, actor]) => [id, id + " · " + actor.name]))},
  count: {label: "对白数量", short: "对白", number: true},
  frames: {label: "帧数", number: true},
}));
const entries = computed(() => items.value.map(row => ({
  ...row, name: row.stages[0]?.stage || "物語 " + row.id, count: row.dialogue.length,
  searchText: [...row.stages.map(stage => stage.stage), ...row.actors.flatMap(key => [key, actors.value[key]?.name]),
    ...row.dialogue.flatMap(line => [speaker(line), line.text])].join(" "),
})));
const current = computed(() => items.value.find(row => row.id === selected.value));
const tabs = ["基本信息", "出场角色", "剧情对白", "前置条件"];
const tab = ref(tabs[0]), revision = ref(0), draft = ref(), original = ref("");
const dirty = computed(() => !!draft.value && JSON.stringify(draft.value) !== original.value);
useDraftPrompt(dirty, "放弃未保存的剧情修改？");
function reset() {
  const row = current.value;
  const data = row && {
    stages: [...new Map(row.stages.map(s => [s.part, {part: s.part, name: s.stage, requires: s.requires}])).values()],
    actors: Object.fromEntries(row.actors.map(id => {
      const {model_id, star_id} = actors.value[id];
      return [id, {model_id, star_id}];
    })),
    dialogue: Object.fromEntries(row.dialogue.map(line => [line.line, line.text])),
  };
  original.value = JSON.stringify(data);
  draft.value = data && JSON.parse(original.value);
}
watch(current, () => { reset(); if (detail.value) detail.value.scrollTop = 0; });
onDeactivated(reset);
const choices = computed(() => items.value.flatMap(row => row.stages.map(s => ({
  part: s.part, kind: Object.keys(slots).indexOf(s.slot), label: row.id + " · " + s.stage + " · " + slots[s.slot],
}))));
function available(stage) {
  return choices.value.filter(c => c.part !== stage.part &&
    !stage.requires.some(([id, kind]) => id === c.part && kind === c.kind));
}
function add(stage, select) {
  if (!select.value) return;
  const {part, kind} = available(stage)[Number(select.value)];
  stage.requires.push([part, kind]);
  select.value = "";
}
function receive(data) {
  revision.value = data.revision;
  actors.value = data.actors;
  items.value = data.items;
}
async function save() {
  if (busy.value || !dirty.value) return;
  const before = JSON.parse(original.value);
  const changes = key => Object.fromEntries(Object.entries(draft.value[key]).filter(([id, value]) =>
    JSON.stringify(value) !== JSON.stringify(before[key][id])));
  admin.definitionBusy.value = busy.value = true;
  try {
    receive(await admin.post("/admin/api/stories", {
      event: selected.value, expected: revision.value, stages: draft.value.stages,
      actors: changes("actors"), dialogue: changes("dialogue"),
    }));
    reset();
    admin.status.value = "剧情已保存";
  } catch (e) { admin.status.value = e.message; }
  finally { admin.definitionBusy.value = busy.value = false; }
}
async function load() {
  busy.value = true;
  error.value = "";
  try {
    const data = await admin.request("/admin/api/stories");
    receive(data);
  } catch (e) { error.value = e.message; }
  finally { busy.value = false; }
}
onMounted(load);
</script>

<template>
  <TextAtlas title="剧情图鉴" unit="剧情" prefix="story" placeholder="事件 ID、角色 ID、角色名或台词"
    empty="暂无剧情记录" :fields="fields" :entries="entries" :selection="selected" :busy="busy || dirty"
    auto-select @select="selected = $event">
    <template #actions>
      <button class="btn btn-primary" :disabled="busy || !dirty" @click="save">保存</button>
      <button class="btn btn-outline-secondary" :disabled="busy || !dirty" @click="reset">取消</button>
    </template>
    <p v-if="error" role="alert" class="text-danger">{{ error }}</p>
    <p v-else-if="busy && !items.length" role="status">正在读取剧情…</p>
    <section v-else-if="current" ref="detail" aria-label="剧情详情">
      <h2 class="h5">{{ current.stages[0]?.stage || "物語 " + current.id }} <small class="text-secondary">{{ current.group }}</small></h2>
      <nav class="nav nav-tabs detail-tabs mb-3" aria-label="剧情内容">
        <button v-for="name in tabs" :key="name" type="button" class="nav-link"
          :class="{active: tab === name}" :aria-current="tab === name ? 'page' : undefined" @click="tab = name">{{ name }}</button>
      </nav>
      <p v-if="current.error" class="text-danger" role="alert">{{ current.error }}</p>
      <fieldset v-if="draft" :disabled="busy" class="border-0 p-0">
        <template v-if="tab === tabs[0]">
          <p>{{ current.frames || 0 }} 帧 · {{ current.actors.length }} 个角色 · {{ current.dialogue.length }} 条对白</p>
          <div v-for="stage in draft.stages" :key="stage.part" class="mb-3">
            <label class="w-100">剧情名称 · {{ stage.part }}
              <input class="form-control my-2" v-model="stage.name" maxlength="100" required>
            </label>
            <small>{{ stage.requires.length ? "需完成 " + stage.requires.map(([id, kind]) => id + " " + kinds[kind]).join("、") : "教程完成后开放" }}</small>
          </div>
          <p v-if="!draft.stages.length">未配置关卡</p>
        </template>
        <template v-else-if="tab === tabs[1]">
          <p class="small text-secondary">同一角色 ID 的立绘和星级由所有剧情共用。修改不会变更武将图鉴。</p>
          <div v-for="id in current.actors" :key="id" class="row g-2 align-items-end border-bottom pb-2 mb-2">
            <button class="col-auto btn btn-outline-secondary model" :disabled="dirty"
              @click="$emit('open', 'models', actors[id].model_id)">
              <PreviewImage compact :src="modelImage(actors[id].model_id)" :alt="actors[id].name" />
              <small class="d-block">模型详情</small>
            </button>
            <div class="col">{{ actors[id].name }}<small class="d-block text-secondary">角色 ID {{ id }}</small></div>
            <label class="col-3">模型 ID<input class="form-control" type="number" min="1" v-model.number="draft.actors[id].model_id"></label>
            <label class="col-2">星级<input class="form-control" type="number" min="0" max="7" v-model.number="draft.actors[id].star_id"></label>
          </div>
        </template>
        <table v-else-if="tab === tabs[2]" class="table align-middle">
          <thead><tr><th>帧</th><th>说话人</th><th>台词</th></tr></thead>
          <tbody><tr v-for="line in current.dialogue" :key="line.frame + '-' + line.line">
            <td class="text-secondary small">{{ line.frame }}</td>
            <td>{{ speaker(line) }}</td>
            <td class="line"><textarea class="form-control" lang="ja" rows="3" maxlength="2000"
              :aria-label="'第 ' + line.frame + ' 帧台词'" v-model="draft.dialogue[line.line]"></textarea></td>
          </tr></tbody>
        </table>
        <template v-else>
          <p class="small text-secondary">全部条件满足后开放。移除所有条件后，完成教程即可开放。</p>
          <div v-for="stage in draft.stages" :key="stage.part">
            <h3>{{ stage.name }}</h3>
            <div v-for="([id, kind], index) in stage.requires" :key="id + '-' + kind" class="d-flex align-items-center gap-3 mb-2">
              <span>剧情 {{ id }} · {{ kinds[kind] }}</span>
              <button class="btn btn-outline-danger" @click="stage.requires.splice(index, 1)">移除</button>
            </div>
            <select class="form-select" aria-label="添加前置条件" @change="add(stage, $event.target)">
              <option value="">添加前置条件</option>
              <option v-for="(c, index) in available(stage)" :key="c.label" :value="index">{{ c.label }}</option>
            </select>
          </div>
          <p v-if="!draft.stages.length">未配置关卡</p>
        </template>
      </fieldset>
    </section>
  </TextAtlas>
</template>

<style scoped>
.model :deep(.preview-image) { width: 3.5rem; height: 3.5rem; object-fit: contain; }
.line { white-space: pre-line; overflow-wrap: anywhere; width: 64%; }
</style>
