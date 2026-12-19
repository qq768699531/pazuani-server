<script setup>
import { libraries } from "./api.js";
import ResourcePicker from "../shared/ResourcePicker.vue";
import { inject, reactive, watch } from "vue";

const props = defineProps({name: String, effect: {type: Object, required: true}, disabled: Boolean});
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
    <summary v-if="effect.kind === 'skill'">{{ name || '技能 ' + effect.id }}</summary>
    <summary v-else>必杀效果 #{{ effect.id }}（{{ effect.references.length }} 条记录共用）</summary>
    <p v-if="effect.kind === 'skill'">修改只影响本技能及使用它的武将。参数组合尚未验证。</p>
    <p v-else>修改影响所有引用此必杀效果的记录和武将。参数组合尚未验证。</p>
    <label v-for="(_, key) in effect.values" :key="key">{{ key }}
      <input v-model="form[key]" inputmode="decimal" maxlength="64" required :disabled="disabled" @input="stage">
    </label>
    <ResourcePicker v-if="effect.kind === 'special'" kind="special" :disabled="disabled"
      @choose="form.em_geo = $event; stage()" />
  </details>
</template>
