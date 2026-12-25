import { h, ref, toRefs, resolveComponent, onMounted, onBeforeUnmount } from 'vue';
import { useApi, useItems } from '@directus/extensions-sdk';

const Avatar = {
  props: ['model','name'],
  setup(props) {
    const api = useApi(), image = ref(''), missing = ref(false);
    const controller = new AbortController();
    onMounted(async () => {
      try {
        const result = await api.get('/pazuani/api/resources/model/'+props.model+'/avatar',
          {responseType:'blob',signal:controller.signal});
        if (!controller.signal.aborted) image.value = URL.createObjectURL(result.data);
      } catch { missing.value = true; }
    });
    onBeforeUnmount(() => {
      controller.abort();
      if (image.value) URL.revokeObjectURL(image.value);
    });
    return () => h('div',{class:'pz-thumb'}, image.value
      ? h('img',{src:image.value,alt:props.name}) : missing.value ? '暂无头像' : '…');
  }
};

const css = `
.pz-gallery{padding:0 var(--content-padding,24px) 36px}
.pz-gallery nav{display:flex;align-items:center;gap:16px;margin:8px 0 20px}
.pz-gallery button{color:var(--theme--primary);font-weight:600}
.pz-gallery button:disabled{opacity:.4}
.pz-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(148px,1fr));gap:16px}
.pz-grid a{padding:10px;border:1px solid var(--theme--border-color);border-radius:10px;min-width:0}
.pz-grid a:hover,.pz-grid a:focus-visible{border-color:var(--theme--primary);background:var(--theme--background-accent)}
.pz-thumb{display:grid;place-items:center;background:var(--theme--background-subdued);aspect-ratio:1;border-radius:6px}
.pz-thumb img{width:100%;height:100%;object-fit:contain}
.pz-grid small{display:block;margin:9px 0 4px;color:var(--theme--foreground-subdued)}
.pz-grid strong{display:block;overflow-wrap:anywhere;font-weight:600}
`;

export default {
  id:'pazuani-gallery', name:'武将图鉴', icon:'grid_view',
  slots:{options:()=>null,sidebar:()=>null,actions:()=>null},
  setup(props) {
    const {collection,search,filter,filterSystem} = toRefs(props);
    if (collection.value !== 'characters') return {unsupported:true};
    const page = ref(1);
    const {items,loading,error,totalPages,itemCount,getItems,getItemCount} = useItems(collection,{
      fields:ref(['id','model_id','name','collection_no']),sort:ref(['collection_no']),
      limit:ref(30),page,search,filter,filterSystem
    });
    return {items,loading,error,totalPages,itemCount,page,
      toPage(value){ page.value=value; },
      refresh(){ getItems();getItemCount(); }};
  },
  component:{
    inheritAttrs:false,
    props:['items','loading','error','page','totalPages','itemCount','toPage','unsupported'],
    setup(p) {
      return () => {
        if (p.unsupported) return h('p','此布局仅适用于武将资料，请切换布局。');
        if (p.error) return h('p','无法读取武将资料，请刷新重试。');
        const link = resolveComponent('router-link');
        const pager = () => h('nav',[
          h('button',{type:'button',disabled:p.loading||p.page<=1,onClick:()=>p.toPage(p.page-1)},'上一页'),
          h('span',p.page+' / '+(p.totalPages||1)+' · 共 '+(p.itemCount??0)+' 名'),
          h('button',{type:'button',disabled:p.loading||!(p.page<p.totalPages),onClick:()=>p.toPage(p.page+1)},'下一页')
        ]);
        return h('div',{class:'pz-gallery'},[h('style',css),pager(),
          p.items?.length ? h('div',{class:'pz-grid'},p.items.map(row=>
            h(link,{key:row.id,to:'/content/characters/'+row.id},()=>[
              h(Avatar,{key:row.model_id,model:row.model_id,name:row.name}),
              h('small','图鉴 '+row.collection_no+' · ID '+row.id),h('strong',row.name)
            ]))) : p.loading ? '读取中…' : '未找到武将',
          p.totalPages>1 && pager()]);
      };
    }
  }
};
