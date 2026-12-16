<script setup>
import { inject, reactive, ref, watch } from "vue";
import { signed, unsigned } from "../context.js";
import PreviewImage from "./PreviewImage.vue";

const props = defineProps({ id: { type: Number, required: true } });
const emit = defineEmits(["saved", "choices"]);
const admin = inject("admin");
const data = ref(null);
const form = reactive({});
let base = null;
const attributes = ["FLAME", "ICE", "STORM", "HOLY", "MAGIC"];
const skillFields = ["em_cnat", "em_cnat2", "em_cnat3", "em_cnat4"];
const specialFields = ["em_geo", "em_spattribute", "em_spaticonid", "em_spateffectid"];
const snapshot = () => Object.fromEntries(Object.entries(form).map(([key, value]) => [key, String(value)]));

watch(() => props.id, async id => {
  try {
    const result = await admin.request(`/admin/api/characters/${id}`);
    data.value = result;
    Object.assign(form, {name: result.name, rarity: result.rarity, attribute: result.attribute,
      collection_no: result.collection_no, collection_visible: result.collection_visible,
      grace_max: result.grace_max ?? "",
      ...Object.fromEntries(skillFields.map((field, index) => [`skill_${index + 1}`, result.skill_ids[field]])),
      ...Object.fromEntries(specialFields.map(field => [field, result.special[field]]))});
    base = snapshot();
    emit("choices", result.skill_choices);
  } catch (error) { data.value = null; admin.status.value = error.message; }
}, { immediate: true });

function stage() {
  if (!data.value) return;
  const record = data.value, desired = snapshot(), id = record.id;
  admin.queue.stage(`character:${id}`, base, desired, record.revision, async (previous, next, revision) => {
    const change = {id, expected: revision}, special = {};
    if (next.name !== previous.name) change.name = next.name;
    for (const key of ["rarity", "attribute", "skill_1", "skill_2", "skill_3", "skill_4"])
      if (next[key] !== previous[key]) change[key] = unsigned(next[key], key);
    if (next.collection_no !== previous.collection_no) change.collection_no = unsigned(next.collection_no, "图鉴 ID");
    if (next.collection_visible !== previous.collection_visible) change.collection_visible = next.collection_visible === "true";
    if (next.grace_max !== previous.grace_max) change.grace_max = next.grace_max === "" ? null : unsigned(next.grace_max, "加护槽上限");
    for (const key of specialFields)
      if (next[key] !== previous[key]) special[key] = signed(next[key], key);
    if (Object.keys(special).length) change.special = special;
    return (await admin.post("/admin/api/characters", {changes: [change]})).revisions[String(id)];
  }, (saved, revision) => {
    base = saved;
    record.revision = revision;
    emit("saved", id, revision);
  });
}
</script>

<template>
  <section aria-labelledby="detail-title">
    <h2 id="detail-title">武将详情</h2>
    <form v-if="data" @submit.prevent>
      <div class="previews">
        <figure><PreviewImage :src="`/admin/api/characters/${id}/portrait`" alt="角色大立绘" /><figcaption>大立绘</figcaption></figure>
        <figure id="avatar"><PreviewImage :src="`/admin/api/characters/${id}/avatar`" alt="角色小头像" /><figcaption>小头像</figcaption></figure>
        <figure id="special-icon">
          <PreviewImage :src="Number(form.em_geo) >= 1 && Number(form.em_geo) <= 20 ? `/admin/api/special-types/${Number(form.em_geo) - 1}/icon?attribute=${form.attribute}` : ''" alt="当前必杀图标" />
          <figcaption>必杀图标</figcaption>
        </figure>
      </div>
      <p>ID {{ data.id }} · 模型 {{ data.model_id }} · {{ data.star_level }}星（稀有度 {{ data.rarity }}）</p>
      <label>图鉴 ID <input v-model="form.collection_no" type="number" min="0" max="2147483647" required @input="stage"></label>
      <label><input v-model="form.collection_visible" type="checkbox" @change="stage"> 显示在图鉴中</label>
      <label>名称 <input v-model="form.name" required maxlength="100" @input="stage"></label>
      <label>星级 <select v-model="form.rarity" @change="stage">
        <option v-for="star in data.stars" :key="star.rarity_id" :value="star.rarity_id">{{ star.star_level }}星（稀有度 {{ star.rarity_id }}）</option>
      </select></label>
      <fieldset><legend>属性</legend>
        <label v-for="(name, index) in attributes" :key="index" class="choice">
          <input v-model="form.attribute" type="radio" name="attribute" :value="index" @change="stage"> {{ name }}
        </label>
      </fieldset>
      <label v-for="number in 4" :key="number">普通技能 {{ number }}
        <select v-model="form[`skill_${number}`]" @change="stage">
          <option v-for="choice in data.skill_choices" :key="choice.id" :value="choice.id" :disabled="!choice.selectable">
            {{ choice.name }}（类型 {{ choice.type_index }}，记录 {{ choice.id }}）{{ choice.selectable ? '' : ' 不可选' }}
          </option>
        </select>
      </label>
      <p>可选普通技能仅包含已配置的本地记录；角色配招并非原版映射。</p>
      <fieldset><legend>必杀类型</legend>
        <label v-for="index in data.special_types" :key="index" class="choice">
          <input v-model="form.em_geo" type="radio" name="special" :value="index + 1" @change="stage">
          <PreviewImage :src="`/admin/api/special-types/${index}/icon?attribute=${form.attribute}`" :alt="`类型 ${index} 图标`" />
          类型 {{ index }}
        </label>
      </fieldset>
      <p>当前必杀：{{ data.special.em_spatname }}，网络值 {{ form.em_geo }}</p>
      <p>图标按角色属性着色。以下必杀参数的原版含义及有效组合尚在核实，类型切换保留未修改的值；旧占位不代表原版配招。</p>
      <label>必杀属性参数 <input v-model="form.em_spattribute" type="number" min="-2147483648" max="2147483647" required @input="stage"></label>
      <label>必杀图标参数 <input v-model="form.em_spaticonid" type="number" min="-2147483648" max="2147483647" required @input="stage"></label>
      <label>必杀特效参数 <input v-model="form.em_spateffectid" type="number" min="-2147483648" max="2147483647" required @input="stage"></label>
      <label>加护槽上限 <input v-model="form.grace_max" type="number" min="0" max="2147483647" placeholder="未配置" @input="stage"></label>
      <p>空值表示资格未知并暂不开放；0 为明确不开放，正数为允许开孔的上限。此配置不代表原版权限。</p>
    </form>
  </section>
</template>
