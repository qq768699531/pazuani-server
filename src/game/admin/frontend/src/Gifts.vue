<script setup>
import { computed, inject, onMounted, ref } from "vue";
import ResourcePicker from "./shared/ResourcePicker.vue";
import { useDraftPrompt } from "./shared/useDraftPrompt.js";

const admin = inject("admin"), path = "/admin/api/gifts";
const rows = ref([]), materials = ref([]), items = ref([]), characters = ref([]);
const revision = ref(null), saved = ref(""), busy = ref(false), error = ref("");
const snapshot = computed(() => JSON.stringify([rows.value, materials.value]));
const dirty = computed(() => revision.value !== null && snapshot.value !== saved.value);
const prompt = "礼包管理有未保存的修改，放弃修改吗？";
useDraftPrompt(dirty, prompt);
const labels = {money:"两", anitama:"魂玉", friend:"友情点", character:"武将", material:"进化素材", item:"使用道具"};
const fields = {id:"素材 ID", category:"类别 ID", icon:"图标 ID", price:"出售价格", anitama:"魂玉"};
const choices = computed(() => ({
  character: characters.value, item: items.value,
  material: materials.value.filter(m => m.id && m.name).map(m => ({id:m.id, name:m.name, detail:m.description}))
}));
function add(kind) {
  rows.value.push({id:"", kind, title:"", msg:"", days:kind === "all" ? 0 : "", starts:"", ends:"", rewards:[]});
}
function reward(row, kind) {
  row.rewards.push({kind, id:choices.value[kind] ? "" : 0, amount:"", level:kind === "character" ? "" : 0});
}
function remove(list, index) {
  if (confirm("保存后删除此项，已发放的奖励不会收回。继续吗？")) list.splice(index, 1);
}
async function sync(save = false) {
  if (busy.value || (!save && dirty.value && !confirm(prompt))) return;
  busy.value = true;
  error.value = "";
  if (save) admin.definitionBusy.value = true;
  try {
    const data = save ? await admin.post(path, {rows:rows.value, materials:materials.value, expected:revision.value})
                      : await admin.request(path);
    rows.value = data.rows;
    materials.value = data.materials;
    items.value = data.items;
    characters.value = data.characters;
    revision.value = data.revision;
    saved.value = snapshot.value;
    if (save) admin.status.value = "礼包与素材已保存";
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
    if (save) admin.definitionBusy.value = false;
  }
}
onMounted(() => sync());
</script>

<template>
  <section class="gifts">
    <header class="d-flex align-items-center gap-2 flex-wrap mb-3">
      <h2 class="me-auto mb-0">礼包管理</h2>
      <span v-if="dirty" class="text-secondary">未保存</span>
      <button class="btn btn-outline-secondary" :disabled="busy" @click="sync()">重新读取</button>
      <button class="btn btn-primary" :disabled="busy || !dirty" @click="sync(true)">保存全部</button>
    </header>
    <p v-if="error" role="alert" class="alert alert-danger">{{ error }}</p>
    <fieldset :disabled="busy || revision === null">
      <details class="border rounded p-3 mb-3">
        <summary>进化素材定义 · {{ materials.length }}</summary>
        <div v-for="(m,i) in materials" :key="i" class="line border-bottom py-2">
          <label v-for="(title,key) in fields" :key="key">{{ title }}
            <input v-model.number="m[key]" type="number" class="form-control short" :min="key==='id'?1:0">
          </label>
          <label>名称<input v-model="m.name" class="form-control"></label>
          <label>说明<input v-model="m.description" class="form-control"></label>
          <button class="btn btn-outline-danger" @click="remove(materials,i)">删除素材</button>
        </div>
        <button class="btn btn-outline-primary mt-2" @click="materials.push({id:'',category:'',icon:'',price:'',anitama:'',name:'',description:''})">新增素材</button>
      </details>
      <div class="line">
        <button class="btn btn-outline-primary" @click="add('all')">新增全员礼包</button>
        <button class="btn btn-outline-primary" @click="add('return')">新增回归礼包</button>
      </div>
      <p class="small text-secondary mt-2">完成教程后可领。时间使用 Unix 秒，含开始、不含结束。全员礼包每人一次，修改不补发。回归按 UTC 登录日期差判断，首次登录不计。</p>
      <p class="small text-secondary">武将或素材超出存档容量时整包暂缓。两和魂玉超限转邮件，附件尚不能领取。友情点只发至上限。</p>
      <p v-if="!rows.length && revision !== null" class="border rounded p-4 text-center">尚未配置礼包</p>
      <article v-for="(row,i) in rows" :key="row.id || i" class="border rounded p-3 mb-3">
        <div class="line mb-2">
          <strong class="me-auto">{{ row.kind === "all" ? "全员礼包" : "回归礼包" }} · {{ i+1 }}</strong>
          <button class="btn btn-sm btn-outline-danger" @click="remove(rows,i)">删除活动</button>
        </div>
        <div class="line mb-3">
          <label>开始时间<input v-model.number="row.starts" type="number" min="0" class="form-control"></label>
          <label>结束时间<input v-model.number="row.ends" type="number" min="1" class="form-control"></label>
          <label v-if="row.kind==='return'">离线天数<input v-model.number="row.days" type="number" min="1" class="form-control short"></label>
          <template v-else>
            <label>标题<input v-model="row.title" placeholder="原版默认标题" class="form-control"></label>
            <label class="flex-grow-1">正文<input v-model="row.msg" placeholder="原版默认正文" class="form-control"></label>
          </template>
        </div>
        <div class="line">
          <button v-for="kind in row.kind==='all'?Object.keys(labels):['item']" :key="kind"
                  class="btn btn-sm btn-outline-primary" @click="reward(row, kind)">＋{{ labels[kind] }}</button>
        </div>
        <p v-if="!row.rewards.length" class="mt-2 text-secondary">请添加至少一项奖励</p>
        <div v-for="(r,j) in row.rewards" :key="j" class="line mt-2 pt-2 border-top">
          <strong>{{ labels[r.kind] }}</strong>
          <template v-if="choices[r.kind]">
            <ResourcePicker :kind="r.kind==='character'?'character':'item'" :label="labels[r.kind]"
                            :value="r.id" :choices="choices[r.kind]" @choose="r.id=Number($event)" />
            <span v-if="!choices[r.kind].length">请先配置{{ labels[r.kind] }}定义</span>
          </template>
          <label v-if="r.kind==='character'">等级<input v-model.number="r.level" type="number" min="1" class="form-control short"></label>
          <label>数量<input v-model.number="r.amount" type="number" min="1" class="form-control short"></label>
          <button class="btn btn-sm btn-outline-danger ms-auto" @click="row.rewards.splice(j,1)">移除奖励</button>
        </div>
      </article>
    </fieldset>
  </section>
</template>

<style scoped>
.gifts { padding: 1rem; overflow: auto; min-height: 0; }
.line { display: flex; gap: .75rem; flex-wrap: wrap; align-items: end; }
.short { width: 8rem; }
</style>
