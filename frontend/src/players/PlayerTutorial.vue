<script setup>
import { api } from "./api.js";
import { inject, onMounted, reactive, ref } from "vue";
import { discardAndReload, integer } from "../context.js";
const props = defineProps({userId: String});
const admin = inject("admin"), data = ref(null), error = ref("");
const form = reactive({progress: "", topics: ""});
let base, revision, accepted = "", confirmed = false;
async function load() {
  data.value = await admin.request(`${api.playerTutorial}?id=${encodeURIComponent(props.userId)}`);
  error.value = "";
  Object.assign(form, Object.fromEntries(Object.entries(data.value.values).map(([key, value]) => [key, String(value)])));
  base = {...form}; accepted = form.progress; revision = data.value.revision;
  confirmed = false;
}
onMounted(() => load().catch(failure => { error.value = failure.message; }));
function stage() {
  if (String(form.progress) === "9" && !data.value.completed && !confirmed) {
    if (!confirm("确认永久完成教程？不会发奖，不会重置或重放任何奖励记录。")) { form.progress = accepted; return; }
    confirmed = true;
  }
  accepted = String(form.progress);
  const desired = Object.fromEntries(Object.entries(form).map(([key, value]) => [key, String(value)]));
  admin.queue.stage(`tutorial:${encodeURIComponent(props.userId)}`, base, desired, revision, async (previous, next, expected) => {
    const changes = {};
    if (previous.progress !== next.progress) changes.progress = integer(next.progress, 0, 9, "教程进度");
    if (previous.topics !== next.topics) changes.topics = integer(next.topics, 0, 4294967295, "提示位");
    return (await admin.post(api.playerTutorial, {user_id: props.userId,
      changes, expected, confirmed_complete: confirmed})).revision;
  }, (saved, token) => {
    base = saved; revision = token;
    if (saved.progress === "9") data.value.completed = true;
  });
}
</script>
<template>
  <fieldset><legend>教程进度</legend>
    <button class="btn btn-outline-primary btn-sm" type="button" @click="discardAndReload(admin, [`tutorial:${encodeURIComponent(userId)}`], load)">重读教程（未保存修改需确认放弃）</button>
    <p v-if="error">{{ error }}</p>
    <div v-if="data">
      <p>进度只能前进，已读提示位只增不减；完成需确认，不发奖、不改剧情/奖励幂等凭据。</p>
      <label>进度（0–9，9 为完成）<input v-model="form.progress" type="number" :min="Number(base.progress)" max="9" :disabled="data.completed" @input="stage"></label>
      <label>已读提示位（uint32）<input v-model="form.topics" type="number" min="0" max="4294967295" @input="stage"></label>
    </div>
  </fieldset>
</template>
