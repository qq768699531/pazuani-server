<script setup>
import ResourcePicker from "./shared/ResourcePicker.vue";
import { computed, ref, watch } from "vue";

const props = defineProps({script: Object, actors: Object, dialogue: Boolean});
const kinds = {0: "角色", 1: "背景", 2: "对白窗口", 4: "背景音乐", 5: "音效", 6: "等待", 9: "特效", 11: "淡入淡出"};
const fields = {ID: "资源 ID", SpriteID: "图像 ID", PositionType: "定位方式", CharaID: "目标角色 ID",
  Time: "持续时间", WaitTime: "等待时间", Param1: "参数 1", Volume: "音量"};
// 编辑器默认值。动画等未见实例的参数保留原始编号。
const tracks = {
  0: ["位置", "(0.00, 250.00)"], 1: ["缩放", "(1.00, 1.00)"], 2: ["旋转", "0"],
  3: ["颜色", "(1, 1, 1, 1)"], 6: ["动画编号", "0"], 8: ["等待", "10"],
  9: ["透明度", "1"], 11: ["音乐音量", "(0, 0, 0)"], 12: ["隐藏部件", "0"],
  13: ["动画循环", "0"], 16: ["淡化方式", "0"], 18: ["背景 ID", "132"], 19: ["背景名称", ""],
};
const options = {
  0: [0, 1, 9, 6, 13, 12, 2, 3], 1: [18, 19, 0, 1, 2, 3], 2: [0, 1, 2, 3],
  4: [11], 5: [], 6: [8], 9: [0, 1, 2], 11: [16],
};
const index = ref(0), kind = ref("0");
watch(() => props.script, () => { index.value = 0; });
const layer = computed(() => props.script.layers[index.value]);
const actorIds = computed(() => Object.keys(props.actors));
const cast = computed(() => [...new Set([...props.script.layers.filter(l => l.kind === "0").map(l => Number(l.params.ID)),
  ...props.script.lines.map(l => l.speaker).filter(id => id > 0)])]);
const actorsList = computed(() => actorIds.value.map(id => ({id, name: props.actors[id].name})));
const speakers = computed(() => [{value: -1, name: "旁白"}, {value: 0, name: "自定义"},
  ...cast.value.map(id => ({id, name: props.actors[id]?.name || "原脚本署名"}))]);
const layers = computed(() => props.script.layers.map((l,i) => ({
  value: i, name: [i+1, kinds[l.kind], l.kind === "0" ? props.actors[l.params.ID]?.name : l.text,
    l.params.ID ? "#" + l.params.ID : ""].join(" "),
  detail: "帧 " + l.start + "–" + l.end + " · " + l.keys.length + " 个关键帧",
})));
function insert(i) {
  const {lines, layers} = props.script;
  const frame = i ? lines[i - 1].frame + 1 : 0;
  if (lines.some(l => l.frame === frame)) {
    for (const l of lines) if (l.frame >= frame) l.frame++;
    for (const l of layers) {
      if (l.start >= frame && l.kind !== "2") l.start++;
      if (l.end >= frame) l.end++;
      for (const k of l.keys) if (k.frame >= frame) k.frame++;
    }
    props.script.frames++;
  }
  props.script.frames = Math.max(props.script.frames, frame + 1);
  lines.splice(i, 0, {frame, speaker: -1, label: null, style: null, text: ""});
}
function swap(i, j) {
  const {lines} = props.script;
  [lines[i].frame, lines[j].frame] = [lines[j].frame, lines[i].frame];
  [lines[i], lines[j]] = [lines[j], lines[i]];
}
function addLayer() {
  const params = ["6", "11"].includes(kind.value) ? {} : {ID: "0"};
  if (kind.value === "0") params.ID = actorIds.value[0];
  if (kind.value === "1") params.ID = "132";
  if (kind.value === "5") Object.assign(params, {ID: "2", Volume: "1"});
  if (kind.value === "9") Object.assign(params,
    {SpriteID: "0", PositionType: "0", CharaID: "-1", Time: "1", WaitTime: "0", Param1: "0"});
  const item = {kind: kind.value, text: "", start: 0, end: props.script.frames, expanded: true, params, keys: []};
  index.value = props.script.layers.push(item) - 1;
  if (["6", "11"].includes(item.kind)) addKey(options[item.kind][0]);
}
function addKey(id) {
  const {keys, start} = layer.value;
  let frame = start;
  const used = new Set(keys.filter(k => k.track === String(id)).map(k => k.frame));
  while (used.has(frame)) frame++;
  keys.push({track: String(id), frame, value: tracks[id][1]});
}
function removeLayer() {
  props.script.layers.splice(index.value, 1);
  index.value = Math.max(0, index.value - 1);
}
</script>

<template>
  <div class="toolbar">
    <label>总帧数 <input type="number" min="1" max="100000" v-model.number="script.frames"></label>
    <span>{{ script.lines.length }} 条对白 · {{ script.layers.length }} 条轨道</span>
  </div>
  <template v-if="dialogue">
    <div class="toolbar">
      <button class="btn btn-sm btn-primary" @click="insert(0)">开头插入对白</button>
      <button class="btn btn-sm btn-outline-secondary" @click="script.lines.sort((a,b) => a.frame-b.frame)">按帧排序</button>
    </div>
    <p class="small text-secondary">保存时按帧播放。插入位置已有对白时，后续对白和演出顺延一帧。删除保留原来的时间间隔。</p>
    <article v-for="(line, i) in script.lines" :key="i">
      <div class="toolbar">
        <strong>{{ i + 1 }} · {{ line.label || (line.speaker === -1 ? "旁白" : actors[line.speaker]?.name || "自定义") }}</strong>
        <button :disabled="!i" @click="swap(i,i-1)">上移</button>
        <button :disabled="i === script.lines.length-1" @click="swap(i,i+1)">下移</button>
        <button @click="insert(i+1)">下方插入</button>
        <button class="text-danger" @click="script.lines.splice(i,1)">删除对白</button>
      </div>
      <div class="toolbar">
        <label>帧 <input type="number" min="0" :max="script.frames-1" v-model.number="line.frame"></label>
        <ResourcePicker kind="story" label="说话人" :value="line.speaker" :choices="speakers"
                        @choose="line.speaker = $event; line.label = null" />
        <label>显示名 <input :value="line.label" placeholder="跟随角色" maxlength="200"
          @input="line.label = $event.target.value || null"></label>
        <ResourcePicker kind="story" label="窗口" :value="line.style ?? 'default'"
          :choices="[{value: 'default', name: '默认'}, ...[-1,0,1,2,3,4,5].map(value => ({value, name: '窗口 ' + value}))]"
          @choose="line.style = $event === 'default' ? null : $event" />
      </div>
      <textarea class="form-control" rows="2" maxlength="2000" placeholder="输入台词" required
        :aria-label="'第 ' + line.frame + ' 帧台词'" v-model="line.text"></textarea>
    </article>
    <button class="btn btn-outline-primary" @click="insert(script.lines.length)">末尾新增对白</button>
  </template>
  <template v-else>
    <div class="toolbar">
      <ResourcePicker kind="story" label="新增类型" :value="kind"
        :choices="Object.keys(kinds).filter(v => v !== '2').map(value => ({value, name: kinds[value]}))"
        @choose="kind = $event" />
      <button class="btn btn-sm btn-primary" @click="addLayer">新增轨道</button>
    </div>
    <ResourcePicker class="mb-2" kind="story" label="演出轨道" :value="index" :choices="layers" @choose="index = $event" />
    <article v-if="layer">
      <div class="toolbar">
        <strong>{{ kinds[layer.kind] }}</strong>
        <button v-if="layer.kind !== '2'" class="text-danger" @click="removeLayer">删除轨道</button>
      </div>
      <div class="toolbar">
        <label>开始帧 <input type="number" min="0" v-model.number="layer.start"></label>
        <label>结束帧 <input type="number" min="0" v-model.number="layer.end"></label>
        <label>名称 <input v-model="layer.text" maxlength="200"></label>
        <div v-for="(_,field) in layer.params" :key="field">
          <ResourcePicker v-if="field === 'ID' && layer.kind === '0'" kind="story" label="出演角色"
                          :choices="actorsList" :value="layer.params.ID" @choose="layer.params.ID = $event" />
          <label v-else>{{ fields[field] }} <input v-model="layer.params[field]"></label>
        </div>
      </div>
      <p class="small text-secondary">演出预览。资源编号须在客户端存在。动画编号、循环和隐藏部件尚无普通剧情实例，需实机核对。</p>
      <div class="toolbar">
        <button v-for="id in options[layer.kind]" :key="id" @click="addKey(id)">＋{{ tracks[id][0] }}</button>
      </div>
      <div v-for="(k,i) in layer.keys" :key="i" class="toolbar key-row">
        <label>帧 <input type="number" min="0" v-model.number="k.frame"></label>
        <label>{{ tracks[k.track][0] }} <input v-model="k.value" :placeholder="tracks[k.track][1]"></label>
        <button class="text-danger" @click="layer.keys.splice(i,1)">删除关键帧</button>
      </div>
    </article>
  </template>
</template>

<style scoped>
article { border: 1px solid var(--bs-border-color); border-radius: .6rem; padding: .8rem; margin-bottom: .8rem; }
.toolbar { display: flex; align-items: center; flex-wrap: wrap; gap: .5rem; margin-bottom: .65rem; font-size: .875rem; }
strong { margin-right: auto; }
input, button:not(.btn) { padding: .25rem .45rem; border: 1px solid var(--bs-border-color);
  border-radius: .35rem; background: var(--bs-body-bg); color: inherit; max-width: 100%; }
input { width: 10rem; }
input[type=number] { width: 5.5rem; }
button:not(.btn):enabled:hover { background: var(--bs-tertiary-bg); border-color: var(--bs-primary); }
button:disabled { opacity: .45; }
.key-row { padding-top: .6rem; border-top: 1px solid var(--bs-border-color); }
</style>
