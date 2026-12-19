<script setup>
import { inject, onMounted, reactive, ref } from "vue";
import { api } from "./api.js";
import { ATTRIBUTES } from "./attributes.js";
import CharacterBasicPanel from "./CharacterBasicPanel.vue";
import { useDraftPrompt } from "../shared/useDraftPrompt.js";

const emit = defineEmits(["cancel", "created"]);
const admin = inject("admin");
const form = reactive({id: "", name: "", model_id: "", collection_no: "", attribute: 0, star_id: 0});
const stars = ref([]), error = ref(""), busy = admin.definitionBusy;
const initial = JSON.stringify(form);
useDraftPrompt(() => JSON.stringify(form) !== initial, "放弃未保存的新武将？");
onMounted(async () => {
  try { stars.value = (await admin.request("/admin/api/stars")).stars; }
  catch (reason) { error.value = reason.message; }
});
async function submit() {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    const result = await admin.post(api.characterCreate, {...form});
    admin.status.value = "已新增武将，请核对初始数值和技能";
    emit("created", result.id);
  } catch (reason) { error.value = reason.message; }
  finally { busy.value = false; }
}
</script>

<template>
  <section aria-label="新增武将">
    <h2>新增武将</h2>
    <form @submit.prevent="submit">
      <fieldset :disabled="busy">
        <label>武将 ID
          <input v-model="form.id" class="form-control" type="number" min="1" max="2147483647" required>
        </label>
        <CharacterBasicPanel creating :form="form" :attributes="ATTRIBUTES" :data="{stars, model_id: form.model_id}" />
        <p class="small text-secondary">模型需具备立绘和头像。创建后可调整初始数值和技能。</p>
        <p v-if="error" role="alert" class="alert alert-danger">{{ error }}</p>
        <button class="btn btn-primary" :disabled="!stars.length">创建武将</button>
        <button class="btn btn-outline-secondary ms-2" type="button" @click="admin.navigate(() => emit('cancel'))">取消</button>
      </fieldset>
    </form>
  </section>
</template>
