import { h, inject, watch, resolveComponent, ref, onMounted, onBeforeUnmount } from 'vue';
import { useApi } from '@directus/extensions-sdk';

// Keep the roster as one edit. A paged list avoids rendering thousands of
// inputs, and the picker only offers characters eligible for this pool.
const Roster = {
  props:['row'],emits:['change'],
  setup(props,{emit}) {
    const api=useApi(), choices=ref([]), search=ref(''), page=ref(0), error=ref('');
    const kind=props.row.kind;
    const change=(field,value)=>emit('change',{field,value});
    const update=entries=>change('entries',entries);
    const controller=new AbortController();
    api.get('/pazuani/api/gacha-pools',{params:{kind},signal:controller.signal})
      .then(r=>{choices.value=r.data.characters;})
      .catch(()=>{error.value='无法读取可用武将，请重新打开卡池';});
    // Studio 12.8 uses fetch directly for native DELETE, bypassing useApi.
    // Attach the open form's version only to its own same-origin item.
    const originalFetch=window.fetch;
    async function versionedFetch(input,init) {
      const request=input instanceof Request ? input : null;
      if ((init?.method ?? request?.method)?.toUpperCase()==='DELETE') {
        const url=new URL(request?.url ?? input,document.baseURI);
        if (!controller.signal.aborted && url.origin===location.origin && url.pathname==='/items/draw_pool_config/'+kind) {
          const headers=new Headers(init?.headers ?? request?.headers);
          headers.set('X-Pazuani-Revision',props.row.form_revision);
          init={...init,headers};
        }
      }
      return originalFetch.call(window,input,init);
    }
    window.fetch=versionedFetch;
    onBeforeUnmount(()=>{
      controller.abort();
      if (window.fetch===versionedFetch) window.fetch=originalFetch;
    });
    const button=(text,fn,disabled=false)=>h('button',{type:'button',disabled,onClick:fn,
      style:'color:var(--theme--primary);padding:4px 8px;opacity:'+(disabled?'.45':'1')},text);
    const inputStyle='border:1px solid var(--theme--border-color);padding:8px;border-radius:6px';
    return ()=>{
      const row=props.row, entries=row.entries||[], byId=new Map(choices.value.map(x=>[x.id,x]));
      const total=entries.reduce((sum,item)=>sum+Number(item.weight),0);
      const term=search.value.trim().toLowerCase(), used=new Set(entries.map(x=>x.id));
      const matches=x=>!term||String(x.id).includes(term)||x.name?.toLowerCase().includes(term);
      const found=choices.value.filter(x=>!used.has(x.id)&&matches(x)).slice(0,8);
      const visible=entries.map((item,index)=>({item,index})).filter(({item})=>matches(byId.get(item.id)||item));
      const last=Math.max(0,Math.ceil(visible.length/20)-1), current=Math.min(page.value,last);
      const shared=['rare','rare_10'].includes(kind);
      const conflicts=Object.values(row.conflicts||{});
      return h('div',{class:'pz-roster',style:'display:grid;gap:10px'},[
        h('strong',entries.length+' 名 · 总权重 '+total+(shared?' · 普通单抽与十连共用名单':'')),
        conflicts.length>0 && h('label',[
          h('input',{type:'checkbox',checked:!!row.confirm_switch,
            onChange:e=>change('confirm_switch',e.target.checked||undefined)}),
          ' 确认启用时关闭「'+conflicts.join('、')+'」。请单独保存开关。']),
        error.value && h('p',error.value),
        h('input',{placeholder:'按名称或 ID 搜索武将',style:inputStyle,value:search.value,
          onInput:e=>{search.value=e.target.value;page.value=0;},onKeydown:e=>{if(e.key==='Enter')e.preventDefault();}}),
        h('div',found.map(x=>button('+ '+x.name+' #'+x.id,()=>{
          update([{id:x.id,weight:1},...entries]);search.value='';page.value=0;
        }))),
        ...visible.slice(current*20,current*20+20).map(({item,index})=>h('div',{key:item.id,
          style:'display:flex;align-items:center;gap:10px;flex-wrap:wrap'},[
          h('span',{style:'flex:1;min-width:130px'},(byId.get(item.id)?.name||'不可用')+' #'+item.id),
          h('input',{type:'number',min:1,max:1000000,step:1,disabled:kind==='box',value:item.weight,
            'aria-label':'权重 '+item.id,style:inputStyle+';width:108px',
            onInput:e=>update(entries.map((x,i)=>i===index?{...x,weight:Number(e.target.value)}:x))}),
          h('span',{style:'min-width:85px'},total?(100*item.weight/total).toFixed(3)+'%':'—'),
          button('移除',()=>update(entries.filter((_,i)=>i!==index)))
        ])),
        last>0 && h('div',[button('上一页',()=>page.value=current-1,!current),current+1+' / '+(last+1),
          button('下一页',()=>page.value=current+1,current>=last)])
      ]);
    };
  }
};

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
  if (collection === 'draw_pool_config' || characterForms[collection] || collection === 'story_schedule') return Object.keys(row).filter(k => k !== '_original');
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
        if (props.collection === 'draw_pool_config') {
          const row=values.value;
          return row.form_revision ? h(Roster,{key:row.kind,row,onChange:event=>emit('setFieldValue',event)}) : null;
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
