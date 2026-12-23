<script setup>
import { computed } from "vue";

const props = defineProps({
  label: {type: String, required: true},
  icon: String,
  pressed: {type: Boolean, default: undefined},
  disabled: Boolean,
});
const paths = {
  on: "M9 5h6a7 7 0 0 1 0 14H9A7 7 0 0 1 9 5ZM15 9a3 3 0 1 0 0 6 3 3 0 1 0 0-6ZM15 11v2",
  off: "M9 5h6a7 7 0 0 1 0 14H9A7 7 0 0 1 9 5ZM9 9a3 3 0 1 0 0 6 3 3 0 1 0 0-6Z",
  done: "M4 12l5 5L20 6",
  stop: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM6 6l12 12",
  empty: "M3 13l4-9h10l4 9v7H3ZM3 13h6l1 3h4l1-3h6",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 7v5l4 2",
  expired: "M5 3h14M5 21h14M7 3v4l10 10v4M17 3v4L7 17v4M8 19h8",
  list: "M4 6h1m4 0h11M4 12h1m4 0h11M4 18h1m4 0h11",
  weight: "M4 20h16l-3-12H7ZM12 2a3 3 0 1 1 0 6 3 3 0 1 1 0-6Z",
  link: "M9 15l6-6M8 10l-4 4a4 4 0 0 0 6 6l4-4M10 8l4-4a4 4 0 0 1 6 6l-4 4",
  unlink: "M7 11l-3 3a4 4 0 0 0 6 6l3-3M11 7l3-3a4 4 0 0 1 6 6l-3 3M3 3l18 18",
  photo: "M3 4h18v16H3ZM3 16l6-6 6 6 3-3 3 3M15 8h1",
  avatar: "M12 3a4 4 0 1 1 0 8 4 4 0 1 1 0-8ZM4 21a8 7 0 0 1 16 0Z",
  generated: "M9 4a4 4 0 1 1 0 8 4 4 0 1 1 0-8ZM2 21a7 6 0 0 1 14 0ZM19 3v6m-3-3h6",
  preview: "M2 12Q12-3 22 12Q12 27 2 12ZM12 9a3 3 0 1 1 0 6 3 3 0 1 1 0-6Z",
  edit: "M4 16 17 3l4 4L8 20l-5 1ZM14 6l4 4",
  busy: "M21 12a9 9 0 1 1-9-9",
  gift: "M3 8h18v4H3ZM5 12v9h14v-9M12 8v13M12 8Q2 8 6 3Q10 1 12 8Q14 1 18 3Q22 8 12 8",
  shirt: "M8 3Q12 10 16 3l6 4-3 5-2-1v10H7V11l-2 1-3-5Z",
};
const states = {
  已启用: "on", 已关闭: "off", 已禁用: "off", 空池已关闭: "empty", 未开始: "clock",
  已到期: "expired", 开放中: "done", 权重: "weight", 名单: "list",
  已关联: "link", 未关联: "unlink", 完整: "done", 立绘和头像: "done", 仅立绘: "photo",
  仅头像: "avatar", 补制头像: "generated", 无资源: "empty", 缺图: "stop", 资源不完整: "stop",
  不可选: "stop", 仅预览: "preview", 无附件记录: "empty", 附件未领取: "gift",
  未保存: "edit", 待保存: "edit", 保存中: "busy", 保存后切换: "clock",
};
const glyph = computed(() => props.icon ?? states[props.label]);
</script>

<template>
  <component :is="pressed === undefined ? 'span' : 'button'" class="state-icon"
    :role="pressed === undefined ? 'img' : undefined" :type="pressed === undefined ? undefined : 'button'"
    :aria-pressed="pressed" :disabled="disabled" :aria-label="label" :title="label" :data-icon="glyph">
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path :d="paths[glyph]" />
    </svg>
    <span class="visually-hidden">{{ label }}</span>
  </component>
</template>

<style scoped>
.state-icon {
  display: inline-grid; place-items: center; vertical-align: middle; padding: 0;
  width: 1.75rem; height: 1.75rem; border-radius: .45rem; border: 1px solid transparent;
  background: var(--bs-secondary-bg); color: var(--bs-secondary-text-emphasis);
}
:is([data-icon="on"], [data-icon="done"], [data-icon="link"]) {
  background: var(--bs-success-bg-subtle); color: var(--bs-success-text-emphasis);
}
:is([data-icon="expired"], [data-icon="edit"], [data-icon="unlink"], [data-icon="clock"]) {
  background: var(--bs-warning-bg-subtle); color: var(--bs-warning-text-emphasis);
}
button.state-icon { width: 2.375rem; height: 2.375rem; border-color: var(--bs-border-color); }
button[aria-pressed="true"] { background: var(--bs-primary); color: white; }
button:enabled:is(:hover, :focus-visible) { outline: 2px solid var(--bs-primary); outline-offset: 2px; }
button:disabled { opacity: .55; cursor: not-allowed; }
@media (prefers-reduced-motion: no-preference) {
  [data-icon="busy"] svg { animation: spin 1s linear infinite; }
}
@keyframes spin { to { transform: rotate(360deg); } }
</style>
