<script setup>
import { api } from "./api.js";
import { inject, onMounted, ref } from "vue";
import InstanceRecord from "./InstanceRecord.vue";
import { discardAndReload } from "../context.js";
const props = defineProps({userId: String});
const admin = inject("admin"), page = ref(1), data = ref(null);
const key = row => `${row.char_id}:${row.serial_no}`;
async function load() {
  data.value = await admin.request(`${api.playerInstances}?id=${encodeURIComponent(props.userId)}&page=${page.value}`);
}
onMounted(() => load().catch(error => { admin.status.value = error.message; }));
function saved(record) {
  const current = data.value.instances.find(row => key(row) === key(record));
  if (current) Object.assign(current, record);
}
function reload() {
  const prefix = `instance:${encodeURIComponent(props.userId)}:`;
  const keys = [...admin.queue.entries.keys()].filter(value => value.startsWith(prefix));
  discardAndReload(admin, keys, load);
}
</script>
<template>
  <fieldset><legend>玩家角色实例</legend>
    <p>只改持有实例，不改技能、图鉴或模型定义。等级单独修改时按现有本地公式对齐累计经验；经验单独修改时推导等级。两项一起修改须一致，不发奖励、不扣材料。</p>
    <p>觉醒属性可独立调整；加护资格未配置时不开放开孔，不代表原版不能打孔。</p>
    <button class="btn btn-outline-primary btn-sm" type="button" @click="reload">重读实例（未保存修改需确认放弃）</button>
    <div v-if="data">
      <p>共 {{ data.total }} 个实例；本页 {{ data.instances.length }} 个。</p>
      <div v-for="record in data.instances" :key="key(record)">
        <InstanceRecord :record="record" :user-id="userId" @saved="saved" />
      </div>
      <div class="paging">
        <button class="btn btn-outline-primary btn-sm" type="button" :disabled="page <= 1" @click="admin.navigate(() => { page--; return load(); })">上一页实例</button>
        <span>{{ page }}</span>
        <button class="btn btn-outline-primary btn-sm" type="button" :disabled="page * data.page_size >= data.total" @click="admin.navigate(() => { page++; return load(); })">下一页实例</button>
      </div>
    </div>
  </fieldset>
</template>
