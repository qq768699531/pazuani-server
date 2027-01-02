import { h, inject, watch, resolveComponent, ref, onMounted, onBeforeUnmount } from 'vue';
import { useApi } from '@directus/extensions-sdk';

const characterForms = {
  characters:'武将图鉴', character_models:'武将模型', character_parameters:'武将属性', character_skills:'武将技能'
};

const Avatar = {
  props:['id'],
  setup(props) {
    const api = useApi(), src = ref(''), failed = ref(false);
    const controller = new AbortController();
    onMounted(async () => {
      try {
        const {data} = await api.get('/pazuani/api/characters/'+props.id+'/avatar',
          {responseType:'blob', signal:controller.signal});
        if (!controller.signal.aborted) src.value = URL.createObjectURL(data);
      } catch { failed.value = true; }
    });
    onBeforeUnmount(() => {
      controller.abort();
      if (src.value) URL.revokeObjectURL(src.value);
    });
    return () => src.value ? h('img',{src:src.value,alt:'武将头像',width:56,height:56,style:'object-fit:contain'})
      : h('small',failed.value ? '头像不可用' : '加载中…');
  }
};

function characterHeader(collection, row) {
  const link = resolveComponent('router-link');
  return h('div',{style:'display:flex;align-items:center;gap:12px;flex-wrap:wrap'},[
    h(Avatar,{key:row.id+'/'+row.form_revision,id:row.id}),
    h('div',[
      h('strong','No.'+row.collection_no+' · '+row.name+' · ID '+row.id),
      h('nav',{style:'display:flex;gap:12px;flex-wrap:wrap;color:var(--theme--primary)'},
        Object.entries(characterForms).filter(([table])=>table!==collection).map(([table,title])=>
          h(link,{to:'/content/'+table+'/'+row.id},()=>title)))
    ])
  ]);
}

// Studio saves through its own client. Carry the snapshot in the form's edit
// payload, scoped to this tab. The hook consumes it before Directus writes.
function snapshotFields(collection, row) {
  if (characterForms[collection] || collection === 'story_schedule') return Object.keys(row).filter(k => k !== '_original');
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
        const id = row.kind ?? row.part_id ?? row.item_id ?? row.type_index ?? row.id;
        if (id == null || String(id) !== String(props.primaryKey) || (characterForms[props.collection] && !row.form_revision)) {
          original = undefined;
          return;
        }
        // Save-and-stay and discard both clear Studio's pending edits.
        const fields = snapshotFields(props.collection, row);
        const formKey = props.collection + '/' + id;
        if (!original || key !== formKey || (previous?._original && !row._original)
            || (characterForms[props.collection] && original.form_revision !== row.form_revision)) {
          key = formKey;
          original = Object.fromEntries(fields.map(field => [field, row[field]]));
        } else if (!row._original && fields.some(field => row[field] !== original[field])) {
          emit('setFieldValue', { field: '_original', value: original.form_revision ?? original });
        }
      }, { immediate: true });
      return () => {
        if (characterForms[props.collection]) {
          const row = values.value;
          return row.form_revision && String(row.id)===String(props.primaryKey) ? characterHeader(props.collection,row) : null;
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
