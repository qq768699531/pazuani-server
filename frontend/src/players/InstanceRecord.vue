<script setup>
import { api } from "./api.js";
import { computed } from "vue";
import EditableFields from "../shared/EditableFields.vue";
const props = defineProps({userId: String, record: Object});
const emit = defineEmits(["saved"]);
const fields = computed(() => [
  {key: "lv", label: "等级", type: "number", min: 1, max: props.record.max_level ?? 2147483647},
  {key: "exp", label: "累计经验", type: "number"},
  ...("awake_lv" in props.record.values ? [{key: "awake_lv", label: "觉醒值", type: "number", max: 99}] : []),
  ...["hp_up", "atk_up", "rec_up"].filter(key => key in props.record.values).map(key =>
    ({key, label: `觉醒属性 ${key}`, type: "number"})),
  ...("grace_num" in props.record.values && props.record.grace_max != null
    ? [{key: "grace_num", label: "已开加护槽", type: "number", max: props.record.grace_max}] : []),
  ...("isGraceSynthesis" in props.record.values ? [{key: "isGraceSynthesis", label: "可作为加护素材", type: "checkbox"}] : []),
  ...("favorites" in props.record.values ? [{key: "favorites", label: "收藏（0/1）", type: "number", max: 1}] : []),
  ...("new_flag" in props.record.values ? [{key: "new_flag", label: "新获得标记", type: "checkbox"}] : []),
]);
</script>
<template>
  <details>
    <summary>{{ record.name || '定义缺失' }} · 武将 {{ record.char_id }} / 副本序号 {{ record.serial_no }} · UID {{ record.uid }} · 上限 {{ record.max_level ?? '未知' }}</summary>
    <EditableFields :record="record" :fields="fields" normalize-response
      :queue-key="`instance:${encodeURIComponent(userId)}:${record.char_id}:${record.serial_no}`"
      :endpoint="api.playerInstance"
      :identity="{user_id: userId, char_id: record.char_id, serial_no: record.serial_no}"
      @saved="emit('saved', $event)" />
  </details>
</template>
