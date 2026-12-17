<script setup>
import { api } from "./api.js";
import { inject, onMounted, ref } from "vue";
import EditableFields from "../shared/EditableFields.vue";

const props = defineProps({userId: {type: String, required: true}});
const admin = inject("admin"), state = ref(null);
const sections = [
  {key: "home", title: "首页名称与设置", fields: [
    {key: "display_name", label: "玩家名称", maxlength: 100},
    {key: "msn", label: "任务显示编号", type: "number"},
    {key: "neko", label: "neko", type: "number", max: 1},
    {key: "bgno", label: "首页背景编号", type: "number", max: 9},
    {key: "fpno", label: "fpno", type: "number", max: 1},
    {key: "reduced_flag", label: "reduced_flag", type: "number", max: 1},
  ]},
  {key: "progress", title: "统帅进度与资源", fields: [
    {key: "experience", label: "统帅总经验（十进制整数）", maxlength: 4096},
    {key: "stamina", label: "士气", type: "number"},
    {key: "bp", label: "斗志", type: "number"},
  ]},
  {key: "preferences", title: "显示与通知偏好", fields: [
    "awake_picture", "rem_gacha", "rem_gacha_10", "rem_gacha_boss", "rem_battle", "rem_friend", "rem_help", "rem_evo",
  ].map(key => ({key, label: key, type: "checkbox"}))},
  {key: "restaurant", title: "食堂状态", fields: [
    {key: "manpuku_rate", label: "饱腹度（0–1）", type: "decimal", min: 0, max: 1},
    {key: "realtime_countdown_end", label: "实时倒计时已结束", type: "checkbox"},
  ]},
];
async function load() {
  state.value = await admin.request(`${api.playerState}?id=${encodeURIComponent(props.userId)}`);
}
onMounted(() => load().catch(error => { admin.status.value = error.message; }));
</script>
<template>
  <section v-if="state">
    <button class="btn btn-outline-primary btn-sm" type="button" @click="admin.navigate(load)">刷新玩家状态</button>
    <p>经验变化按现有规则重算士气上限，不发放升级奖励；修改资源会从保存时刻重新计时。超出新上限需一起调整。</p>
    <fieldset v-for="section in sections" :key="section.key"><legend>{{ section.title }}</legend>
      <EditableFields v-if="state[section.key]" :record="state[section.key]" :fields="section.fields"
        normalize-response
        :queue-key="`state:${userId}:${section.key}`" :endpoint="api.playerSection"
        :identity="{user_id: userId, section: section.key}" />
      <p v-else>该玩家尚未初始化此状态，不补造存档。</p>
    </fieldset>
  </section>
</template>
