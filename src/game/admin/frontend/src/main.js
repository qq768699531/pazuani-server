import { createApp } from "vue";
import App from "./App.vue";
import { loadImageVersions } from "./shared/imageVersions.js";
import "bootstrap/dist/css/bootstrap.min.css";
import "./style.css";

loadImageVersions().catch(error => console.warn("图片版本清单加载失败", error))
  .finally(() => createApp(App).mount("#app"));
