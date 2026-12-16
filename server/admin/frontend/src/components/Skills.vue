<script setup>
import { inject, onMounted, ref } from "vue";
import SkillRecord from "./SkillRecord.vue";

const admin = inject("admin"), records = ref([]);
async function load() { records.value = (await admin.request("/admin/api/skills")).records; }
onMounted(() => load().catch(error => { admin.status.value = error.message; }));
</script>
<template>
  <section>
    <h2>技能与必杀记录</h2>
    <p>仅能修改本地名称和说明；效果参数及未确认类型不能在此更改。修改会影响所有引用该记录的武将。</p>
    <button class="btn btn-outline-primary btn-sm" type="button" @click="admin.navigate(load)">刷新</button>
    <SkillRecord v-for="record in records" :key="`${record.kind}:${record.id}`" :record="record" />
  </section>
</template>
