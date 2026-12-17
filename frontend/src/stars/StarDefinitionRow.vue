<script setup>
import { computed, inject, reactive, ref, watch } from "vue";
import { unsigned } from "../context.js";
import { api } from "./api.js";

const props = defineProps({
  row: { type: Object, required: true },
  disabled: { type: Boolean, default: false },
});
const emit = defineEmits(["delete", "saved", "reloaded"]);
const admin = inject("admin");
const rarityId = computed(() => props.row.rarity_id);
const queueKey = computed(() => `star-definition:${rarityId.value}`);
const savedLevel = ref(String(props.row.star_level));
const queued = ref(false);
let base = { star_level: savedLevel.value, confirmed: true };
const form = reactive({ star_level: savedLevel.value, confirmed: false });

watch(() => props.row.star_level, level => {
  if (admin.queue.entries.has(queueKey.value) || form.star_level !== base.star_level) return;
  const next = String(level);
  savedLevel.value = next;
  form.star_level = next;
  base = { star_level: next, confirmed: true };
});

async function save(previous, next) {
  const rarity = rarityId.value;
  if (!next.confirmed) throw new Error(`请确认稀有度 ${rarity} 的修改`);
  try {
    const level = unsigned(next.star_level, "星数");
    if (!level) throw new Error("星数必须大于零");
    const expected = unsigned(previous.star_level, "当前星数");
    await admin.post(api.stars, { rarity_id: rarity, star_level: level, expected });
    return { star_level: String(level), confirmed: true };
  } catch (error) {
    throw new Error(`稀有度 ${rarity}：${error.message}`);
  }
}

function committed(saved, result) {
  base = { ...result };
  savedLevel.value = result.star_level;
  if (form.star_level === saved.star_level) form.star_level = result.star_level;
  queued.value = String(form.star_level) !== result.star_level || !form.confirmed;
  emit("saved", { rarity_id: rarityId.value, star_level: Number(result.star_level) });
  return result;
}

function stage() {
  const desired = { star_level: String(form.star_level), confirmed: form.confirmed };
  const entry = admin.queue.entries.get(queueKey.value);
  if (!desired.confirmed) {
    if (!entry) return;
    if (entry.inFlight) {
      form.confirmed = true;
      admin.status.value = `稀有度 ${rarityId.value} 正在自动保存，请等待完成后更改确认状态`;
      return;
    }
    admin.queue.discard(queueKey.value);
    queued.value = false;
    return;
  }
  if (!entry && desired.star_level === base.star_level) return;
  admin.queue.stage(queueKey.value, base, desired, null, save, committed);
  queued.value = admin.queue.entries.has(queueKey.value);
}

function reload() {
  const entry = admin.queue.entries.get(queueKey.value);
  if (entry?.inFlight) {
    admin.status.value = `稀有度 ${rarityId.value} 正在自动保存，请等待请求结束后重读`;
    return;
  }
  if (entry && !confirm(`确认放弃稀有度 ${rarityId.value} 未保存的修改并重新读取？`)) return;
  if (entry) admin.queue.discard(queueKey.value);
  queued.value = false;
  admin.status.value = `正在读取稀有度 ${rarityId.value} 的最新星级定义…`;
  admin.request(`${api.stars}/${rarityId.value}`).then(result => {
    const level = String(result.star_level);
    savedLevel.value = level;
    form.star_level = level;
    form.confirmed = false;
    base = { star_level: level, confirmed: true };
    emit("reloaded", result);
    admin.status.value = `已读取稀有度 ${rarityId.value} 的最新星级定义`;
  }).catch(error => {
    admin.status.value = `重读稀有度 ${rarityId.value} 失败：${error.message}`;
  });
}

function remove() {
  emit("delete", { rarity_id: rarityId.value, star_level: Number(savedLevel.value) });
}
</script>

<template>
  <article class="card card-body star-definition" role="listitem">
    <div class="d-flex flex-wrap justify-content-between align-items-start gap-2 mb-2">
      <div>
        <h3 class="h6 mb-1">稀有度 {{ row.rarity_id }}</h3>
        <p class="small text-body-secondary mb-0">当前已保存：{{ savedLevel }} 星</p>
      </div>
      <span v-if="queued" class="badge text-bg-warning">有未保存修改</span>
    </div>
    <div class="row g-3 align-items-end">
      <label class="col-12 col-sm-6 col-md-4">星数
        <input v-model="form.star_level" class="form-control" type="number" min="1" max="2147483647"
          :disabled="disabled" required @input="stage">
      </label>
      <div class="col-12 col-sm-6 col-md-8">
        <div class="form-check mb-2">
          <input :id="`star-confirmed-${row.rarity_id}`" v-model="form.confirmed" class="form-check-input"
            type="checkbox" :disabled="disabled" @change="stage">
          <label class="form-check-label" :for="`star-confirmed-${row.rarity_id}`">确认自动保存已有星级定义的修改</label>
        </div>
        <p class="form-hint mb-0">修改会影响使用该稀有度的武将与剧情角色；每 5 秒自动保存，失败时保留输入。</p>
      </div>
    </div>
    <div class="d-flex flex-wrap gap-2 mt-3">
      <button class="btn btn-outline-secondary btn-sm" type="button" :disabled="disabled" @click="reload">重读最新值（未保存修改需确认放弃）</button>
      <button class="btn btn-outline-danger btn-sm" type="button" :disabled="disabled" @click="remove">删除</button>
    </div>
  </article>
</template>
