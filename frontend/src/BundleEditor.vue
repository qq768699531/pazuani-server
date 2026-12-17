<script setup>
import { onMounted, ref } from "vue";
import { post } from "./http.js";

const url = "/admin/api/bundle-editor";
const files = ref([]), file = ref(""), objects = ref([]), asset = ref(null);
const busy = ref(false), message = ref(""), ready = ref(false);
const canvas = ref(null), text = ref(""), png = ref("");
let revision;

async function run(task) {
  busy.value = true;
  message.value = "处理中…";
  try {
    message.value = await task();
  } catch (error) {
    message.value = error.message;
  } finally {
    busy.value = false;
  }
}

onMounted(() => run(async () => {
  files.value = (await post(url, {action: "list"})).files;
  return `清单中有 ${files.value.length} 个资源包`;
}));

function inspect(event) {
  file.value = event.target.value;
  ready.value = false;
  asset.value = null;
  objects.value = [];
  run(async () => {
    const data = await post(url, {action: "inspect", file: file.value});
    revision = data.revision;
    objects.value = data.objects;
    return data.objects.length ? "请选择对象" : "没有可预览的图片或文本";
  });
}

function selection(action) {
  const {id, type} = asset.value;
  return {action, file: file.value, revision, id, type};
}

function preview(event) {
  asset.value = objects.value.find(item => item.id === event.target.value);
  ready.value = false;
  png.value = "";
  run(async () => {
    const data = await post(url, selection("preview"));
    if (data.png) {
      const bytes = Uint8Array.from(atob(data.png), c => c.charCodeAt(0));
      const image = await createImageBitmap(new Blob([bytes], {type: "image/png"}));
      canvas.value.width = image.width;
      canvas.value.height = image.height;
      canvas.value.getContext("2d").drawImage(image, 0, 0);
      image.close();
    } else {
      text.value = data.text;
    }
    ready.value = true;
    return data.png ? `原图 ${canvas.value.width} × ${canvas.value.height}，请选择同尺寸 PNG` : "可直接编辑 UTF-8 文本";
  });
}

function replace(event) {
  png.value = "";
  const input = event.target.files[0];
  if (!input) return;
  run(async () => {
    if (!input.size || input.size > 4194304) throw new Error("请选择不超过 4 MiB 的非空 PNG");
    const reader = new FileReader();
    png.value = await new Promise((resolve, reject) => {
      reader.onload = () => resolve(reader.result.split(",")[1]);
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(input);
    });
    return "已选择替换图片，导出时将校验格式和尺寸";
  });
}

function download() {
  run(async () => {
    const replacement = asset.value.type === "TextAsset" ? text.value : png.value;
    const body = JSON.stringify({...selection("export"), replacement});
    if (new Blob([body]).size > 6291456) throw new Error("请求超过 6 MiB");
    const response = await fetch(url, {method: "POST", headers: {"Content-Type": "application/json"}, body});
    if (!response.ok) throw new Error((await response.json()).error);
    if (response.headers.get("Content-Type") !== "application/octet-stream") throw new Error("导出格式错误");
    const link = document.createElement("a");
    link.download = `edited-${Date.now()}.assetbundle`;
    link.href = URL.createObjectURL(await response.blob());
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    return `已请求下载 ${link.download}`;
  });
}
</script>

<template>
  <fieldset :disabled="busy" class="card card-body gap-3">
    <h2 class="h5">资源包编辑 · 另存为新文件</h2>
    <p class="mb-0">每次只替换原包中的一个对象。切换包或对象会丢弃编辑。下载普通 UnityFS，不覆盖原包、不更新数据库，也不保证原客户端能读取（不是 type-7）。</p>
    <label>资源包（最大 16 MiB）
      <select :value="file" class="form-select" @change="inspect">
        <option disabled value="">请选择资源包</option>
        <option v-for="name in files" :key="name">{{ name }}</option>
      </select>
    </label>
    <label v-if="objects.length">包内对象
      <select :value="asset?.id ?? ''" class="form-select" @change="preview">
        <option disabled value="">请选择对象</option>
        <option v-for="item in objects" :key="item.id" :value="item.id">{{ item.type }} · {{ item.name }} · {{ item.id }}</option>
      </select>
    </label>
    <div role="status">{{ message }}</div>
    <canvas v-show="ready && asset?.type === 'Texture2D'" ref="canvas" class="img-fluid align-self-start"></canvas>
    <template v-if="ready">
      <label v-if="asset.type === 'TextAsset'">替换文本（最大 4 MiB）
        <textarea v-model="text" rows="12" class="form-control font-monospace"></textarea>
      </label>
      <label v-else>替换 PNG（最大 4 MiB，仅独立内嵌单纹理，不支持图集、Sprite 或 mipmap）
        <input type="file" accept="image/png" class="form-control" @change="replace">
      </label>
      <button class="btn btn-primary align-self-start" :disabled="asset.type === 'Texture2D' && !png" @click="download">另存为新文件并下载</button>
    </template>
  </fieldset>
</template>
