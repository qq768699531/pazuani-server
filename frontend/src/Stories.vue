<script setup>
import { computed, onMounted, ref, watch } from "vue";
import AtlasLayout from "./shared/AtlasLayout.vue";
import AtlasHeader from "./shared/AtlasHeader.vue";
import PreviewImage from "./shared/PreviewImage.vue";
import { modelImage } from "./shared/resources.js";
import { request } from "./http.js";

defineEmits(["open"]);
const items = ref([]), actors = ref({}), query = ref(""), group = ref("");
const busy = ref(false), error = ref(""), selected = ref(), detail = ref();
const slots = {start_event_id: "开场", end_event_id: "战后", top_event_id: "入口", home_event_id: "首页"};
const kinds = ["入口", "开场", "战后", "首页"];
const groups = computed(() => [...new Set(items.value.map(row => row.group).filter(Boolean))]);
const speaker = line => line.label || (line.speaker === -1 ? "旁白" : actors.value[line.speaker]?.name || "#" + line.speaker);
const results = computed(() => {
  const word = query.value.trim().toLowerCase();
  return items.value.filter(row => (!group.value || row.group === group.value) &&
    (!word || String(row.id).includes(word) || row.actors.some(key =>
      String(key) === word || actors.value[key]?.name.toLowerCase().includes(word)) ||
      row.dialogue.some(line => (speaker(line) + line.text).toLowerCase().includes(word))));
});
const current = computed(() => results.value.find(row => row.id === selected.value) || results.value[0]);
watch(current, () => { if (detail.value) detail.value.scrollTop = 0; });
async function load() {
  busy.value = true;
  error.value = "";
  try {
    const data = await request("/admin/api/stories");
    actors.value = data.actors;
    items.value = data.items;
  } catch (e) { error.value = e.message; }
  finally { busy.value = false; }
}
onMounted(load);
</script>

<template>
  <AtlasLayout label="剧情图鉴" :selection="current?.id" :busy="busy">
    <template #list>
      <AtlasHeader title="剧情图鉴" unit="剧情" :total="results.length">
        <button class="btn btn-outline-secondary" :disabled="busy" @click="load">刷新</button>
      </AtlasHeader>
      <input v-model="query" type="search" class="form-control mb-2" aria-label="搜索剧情" placeholder="事件 ID、角色 ID、角色名或台词">
      <select v-model="group" class="form-select mb-2" aria-label="剧情分组">
        <option value="">全部分组</option>
        <option v-for="name in groups" :key="name">{{ name }}</option>
      </select>
      <p v-if="error" role="alert" class="text-danger">{{ error }}</p>
      <p v-else-if="busy" role="status">正在读取剧情…</p>
      <p v-else-if="!results.length">没有匹配的剧情</p>
      <div class="atlas-list">
        <table class="table table-hover align-middle">
          <thead><tr><th>事件 ID</th><th>开场台词</th><th>对白</th></tr></thead>
          <tbody>
            <tr v-for="row in results" :key="row.id" :class="{'table-active': row === current}" @click="selected = row.id">
              <td><button class="atlas-choice fw-bold" :aria-pressed="row === current" @click="selected = row.id">{{ row.id }}</button></td>
              <td><div class="opening">{{ row.error || row.dialogue[0]?.text }}</div></td>
              <td>{{ row.dialogue.length }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
    <section v-if="current" ref="detail" aria-label="剧情详情">
      <h2 class="h5">物語 {{ current.id }} <small class="text-secondary">{{ current.group }}</small></h2>
      <p v-for="stage in current.stages" :key="stage.part + stage.slot" class="small mb-1">
        {{ stage.stage }} · {{ slots[stage.slot] }} ·
        {{ stage.requires.length ? "需完成 " + stage.requires.map(([id, kind]) => id + " " + kinds[kind]).join("、") : "教程完成后开放" }}
      </p>
      <p v-if="!current.stages">未配置关卡</p>
      <p v-if="current.error" class="text-danger" role="alert">{{ current.error }}</p>
      <template v-else>
        <h3>出场角色 · {{ current.actors.length }}</h3>
        <div class="cast">
          <button v-for="id in current.actors" :key="id" class="btn btn-outline-secondary text-start d-flex align-items-center gap-2"
            :disabled="!actors[id]" @click="$emit('open', 'models', actors[id].model_id)">
            <PreviewImage v-if="actors[id]" compact :src="modelImage(actors[id].model_id)" :alt="actors[id].name" />
            <span>{{ actors[id]?.name || "未映射" }}<small class="d-block">角色 {{ id }} · 模型 {{ actors[id]?.model_id }}</small></span>
          </button>
        </div>
        <h3>剧情对白 · {{ current.dialogue.length }} 条 · {{ current.frames }} 帧</h3>
        <table class="table align-middle">
          <thead><tr><th>帧</th><th>说话人</th><th>台词</th></tr></thead>
          <tbody><tr v-for="line in current.dialogue" :key="line.frame + '-' + line.line">
            <td class="text-secondary small">{{ line.frame }}</td>
            <td>{{ speaker(line) }}</td><td class="line" lang="ja">{{ line.text }}</td>
          </tr></tbody>
        </table>
      </template>
    </section>
  </AtlasLayout>
</template>

<style scoped>
.opening { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; font-size: .875rem; }
.cast { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(15rem, 100%), 1fr)); gap: .5rem; }
.cast :deep(.preview-image) { width: 3.5rem; height: 3.5rem; object-fit: contain; }
.line { white-space: pre-line; overflow-wrap: anywhere; width: 64%; }
</style>
