<script setup>
defineProps({
  copy: { type: Object, required: true },
  busy: Boolean,
});
const emit = defineEmits(["copy", "delete"]);
</script>

<template>
  <fieldset class="choice-group">
    <legend>复制武将定义</legend>
    <p class="form-hint">复制已保存的定义，沿用模型、技能及其余参数；不会创建资源或玩家实例。</p>
    <div class="row g-3">
      <label class="col-12 col-md-6">新武将 ID
        <input v-model="copy.id" class="form-control" type="number" min="0" max="2147483647">
      </label>
      <label class="col-12 col-md-6">新图鉴 ID
        <input v-model="copy.collection" class="form-control" type="number" min="0" max="2147483647">
      </label>
    </div>
    <button class="btn btn-outline-primary btn-sm mt-2" type="button" :disabled="busy" @click="emit('copy')">确认新增</button>
  </fieldset>

  <fieldset class="choice-group danger-zone">
    <legend>删除武将定义</legend>
    <p class="form-hint">存在玩家数据或抽卡历史时暂不支持删除；教程、换装、觉醒素材规则或剧情模型引用也会阻止删除。</p>
    <button class="btn btn-outline-danger btn-sm" type="button" :disabled="busy" @click="emit('delete')">删除武将</button>
  </fieldset>
</template>
