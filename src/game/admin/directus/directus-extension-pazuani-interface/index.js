import { h, inject, watch, resolveComponent, ref, onBeforeUnmount } from 'vue';
import { useApi } from '@directus/extensions-sdk';

// Studio authentication is carried by its API client, including image reads.
const Portrait = {
  props:['model'],
  setup(props) {
    const api = useApi(), image = ref(''), label = ref('查看立绘');
    let live = true;
    onBeforeUnmount(() => {
      live = false;
      if (image.value) URL.revokeObjectURL(image.value);
    });
    async function open() {
      label.value = '加载中';
      try {
        const result = await api.get('/pazuani/api/resources/model/'+props.model+'/portrait',{responseType:'blob'});
        if (live) image.value = URL.createObjectURL(result.data);
      } catch { label.value = '立绘不可用，点击重试'; }
    }
    open();
    return () => image.value
      ? h('img',{src:image.value,style:'width:260px;max-width:100%;height:auto',alt:'模型 '+props.model})
      : h('button',{type:'button',onClick:open,disabled:label.value==='加载中'},label.value+' #'+props.model);
  }
};

// Studio saves through its own client. Carry the snapshot in the form's edit
// payload, scoped to this tab. The hook consumes it before Directus writes.
function snapshotFields(collection, row) {
  if (collection === 'characters' || collection === 'story_schedule') return Object.keys(row).filter(k => k !== '_original');
  if (collection === 'item_master') return ['use_item_id', 'name', 'txt', 'ctgry_id', 'icon_id'];
  if (collection.endsWith('_effects')) return Object.keys(row).filter(key => key.startsWith('em_'));
  return ['name', 'description'];
}
export default {
  id: 'pazuani-item-identity',
  name: '游戏资料编号与保存版本',
  icon: 'lock',
  types: ['bigInteger', 'integer'],
  component: {
    props: ['value', 'primaryKey', 'collection'],
    emits: ['setFieldValue'],
    setup(props, { emit }) {
      const values = inject('values');
      let original, key;
      watch(values, (row, previous) => {
        const id = row.part_id ?? row.item_id ?? row.type_index ?? row.id;
        if (id == null || String(id) !== String(props.primaryKey)) {
          original = undefined;
          return;
        }
        // Save-and-stay and discard both clear Studio's pending edits.
        const fields = snapshotFields(props.collection, row);
        if (!original || key !== id || (previous?._original && !row._original)) {
          key = id;
          original = Object.fromEntries(fields.map(field => [field, row[field]]));
        } else if (!row._original && fields.some(field => row[field] !== original[field])) {
          emit('setFieldValue', { field: '_original', value: original.form_revision ?? original });
        }
      }, { immediate: true });
      return () => {
        if (props.collection === 'characters' && props.value != null) {
          const row = values.value;
          const models = [row.model_id, row.costume_model_id, row.awake_model_id]
            .filter(model => /^[1-9][0-9]{0,9}$/.test(String(model)));
          return h('div',{style:'display:flex;gap:12px;flex-wrap:wrap'},['#'+props.value,
            ...Array.from(new Set(models),model=>h(Portrait,{key:model,model}))]);
        }
        const effects = {skills:'skill_effects', specials:'special_effects'}[props.collection];
        if (effects && props.value != null)
          return h(resolveComponent('router-link'), {to:'/content/'+effects+'/'+props.value},
            () => '查看效果 #'+props.value);
        return h('span', String(props.value ?? ''));
      };
    }
  }
};
