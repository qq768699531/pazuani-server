<script setup>
import { computed } from "vue";
import references from "./famitsu.json";
import AttributeIcon from "./AttributeIcon.vue";

const props = defineProps({
  creating: Boolean,
  form: { type: Object, required: true },
  data: { type: Object, required: true },
  attributes: { type: Array, required: true },
});
const emit = defineEmits(["stage"]);
// 报道配图 No_ 与模型资源同名，库内图鉴号可能是连续序号。
const reference = computed(() => references[props.data.model_id]);
</script>

<template>
  <div class="row g-3">
    <label class="col-12 col-md-6">图鉴 ID
      <input v-model="form.collection_no" class="form-control" type="number" min="0" max="2147483647" required @input="emit('stage')">
    </label>
    <label v-if="creating" class="col-12 col-md-6">模型 ID
      <input v-model="form.model_id" class="form-control" type="number" min="1" max="2147483647" required>
    </label>
    <div v-else class="col-12 col-md-6 d-flex align-items-end">
      <div class="form-check mb-2">
        <input id="collection-visible" v-model="form.collection_visible" class="form-check-input" type="checkbox" @change="emit('stage')">
        <label class="form-check-label" for="collection-visible">显示在图鉴中</label>
      </div>
    </div>
    <label class="col-12 col-md-6">名称
      <input v-model="form.name" class="form-control" required maxlength="100" @input="emit('stage')">
    </label>
    <label class="col-12 col-md-6">星级
      <select v-model="form.star_id" class="form-select" @change="emit('stage')">
        <option v-for="star in data.stars" :key="star.star_id" :value="star.star_id">{{ star.star_level }}星</option>
      </select>
    </label>
  </div>

  <fieldset class="choice-group">
    <legend>属性</legend>
    <div class="d-flex flex-wrap align-items-center gap-2">
      <label v-for="(name, index) in attributes" :key="index" class="choice attribute-choice" :title="name">
        <input v-model="form.attribute" type="radio" name="attribute" :value="index" :aria-label="name" @change="emit('stage')">
        <AttributeIcon :attribute="index" :label="name" />
      </label>
    </div>
  </fieldset>

  <aside v-if="reference" class="small rounded bg-body-tertiary p-3" aria-label="报道参考">
    <a href="https://app.famitsu.com/20130219_131331/" target="_blank" rel="noopener noreferrer">ファミ通App · Ver.2.10</a>
    <strong class="d-block my-1">No.{{ data.model_id }} {{ reference.name }}</strong>
    {{ reference.attribute }} · {{ reference.stars }}星 · Cost {{ reference.cost }} · 等级上限 {{ reference.maxLevel }}
    <div>初始 HP {{ reference.hp }} · 攻击 {{ reference.attack }} · 回复 {{ reference.recovery }}</div>
  </aside>
</template>
