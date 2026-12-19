<script setup>
import { libraries } from "./api.js";
import ResourcePicker from "../shared/ResourcePicker.vue";
import { inject, reactive, watch } from "vue";

const props = defineProps({effect: {type: Object, required: true}, disabled: Boolean});
const emit = defineEmits(["saved"]);
const admin = inject("admin");
const form = reactive({});
let base, revision;
watch(() => props.effect, effect => {
  Object.assign(form, effect.values);
  base = {...effect.values};
  revision = effect.revision;
}, {immediate: true});

function stage() {
  const {id, kind} = props.effect;
  admin.queue.stage(`skill-effect:${kind}:${id}`, base, {...form}, revision, async (previous, next, expected) => {
    const changes = Object.fromEntries(Object.entries(next).filter(([key, value]) => value !== previous[key]));
    return admin.post(libraries[kind].effect, {
      id, kind, changes, expected: typeof expected === "string" ? expected : expected.revision,
    });
  }, (saved, result) => {
    for (const key of Object.keys(saved))
      if (form[key] === saved[key]) form[key] = result.values[key];
    base = result.values;
    revision = result.revision;
    emit("saved", props.effect, result);
    return result.values;
  });
}
</script>

<template>
  <details>
    <summary>{{ effect.kind === "skill" ? "普通技能" : "必杀" }}效果 #{{ effect.id }}
      （{{ effect.references.length }} 条记录共用）</summary>
    <p>原始协议值；游戏效果及有效组合尚未验证。修改影响所有引用此效果的记录和武将。</p>
    <label v-for="(_, key) in effect.values" :key="key">{{ key }}
      <input v-model="form[key]" inputmode="decimal" maxlength="64" required :disabled="disabled" @input="stage">
    </label>
    <ResourcePicker v-if="effect.kind === 'special'" kind="special" :disabled="disabled"
      @choose="form.em_geo = $event; stage()" />
    <p v-else>普通技能没有已核实的图片映射，不提供资源替换。</p>
  </details>
</template>
