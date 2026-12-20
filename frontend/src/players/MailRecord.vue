<script setup>
import StateIcon from "../shared/StateIcon.vue";
import { api } from "./api.js";
import { computed } from "vue";
import EditableFields from "../shared/EditableFields.vue";
const props = defineProps({userId: {type: String, required: true}, record: {type: Object, required: true}});
const fields = computed(() => [
  {key: "subject", label: "主题", maxlength: 100},
  {key: "body", label: "正文", type: "textarea", maxlength: 4000},
  {key: "received_at", label: "接收时间（UTC ISO，末尾 Z）", maxlength: 32},
  {key: "is_html", label: "HTML 邮件", type: "checkbox"},
  {key: "opened", label: "已读", type: "checkbox"},
  ...(props.record.claimed === false ? [
    {key: "money", label: "金币附件", type: "number"},
    {key: "anitama", label: "安魂玉附件", type: "number"},
  ] : []),
]);
</script>
<template>
  <details>
    <summary>{{ record.uid }} · {{ record.subject }}
      <StateIcon :label="record.claimed === null ? '无附件记录' : record.claimed ? '附件已领取（不可重复发放）' : '附件未领取'"
        :icon="record.claimed ? 'done' : undefined" /></summary>
    <EditableFields :record="{values: record, revision: record.revision}" :fields="fields"
      :queue-key="`mail:${userId}:${record.uid}`" :endpoint="api.mailEdit" :identity="{user_id: userId, uid: record.uid}" />
  </details>
</template>
