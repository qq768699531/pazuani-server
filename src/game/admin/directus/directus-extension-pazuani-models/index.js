import {h,ref,watch,onMounted,onBeforeUnmount,resolveComponent} from 'vue';
import {useApi} from '@directus/extensions-sdk';

const ImagePreview={
  props:['model','part','version'],
  setup(p){
    const api=useApi(),src=ref(''),failed=ref(false);
    const controller=new AbortController();
    onMounted(async()=>{
      try{
        const {data}=await api.get('/pazuani/api/resources/model/'+p.model+'/'+p.part,{
          params:{v:p.version},responseType:'blob',signal:controller.signal});
        if(!controller.signal.aborted)src.value=URL.createObjectURL(data);
      } catch {failed.value=true;}
    });
    onBeforeUnmount(()=>{
      controller.abort();
      if(src.value)URL.revokeObjectURL(src.value);
    });
    return ()=>src.value?h('img',{src:src.value,alt:'模型 '+p.model+(p.part==='avatar'?' 头像':' 立绘')}):
      h('span',failed.value?'预览不可用':'加载中…');
  }
};

const css=`
.pz-models{padding:0 var(--content-padding,24px) 36px}
.pz-models nav{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin:6px 0 18px}
.pz-models nav button,.pz-models select{color:var(--theme--primary);padding:7px 10px;border:1px solid var(--theme--border-color);border-radius:6px}
.pz-models button:disabled{opacity:.45}
.pz-models .model-columns{display:grid;grid-template-columns:minmax(0,1fr) minmax(260px,32%);gap:20px;align-items:start}
.pz-models .model-cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(132px,1fr));gap:12px}
.pz-models .model-cards button,.pz-models aside{border:1px solid var(--theme--border-color);border-radius:10px;padding:12px;display:grid;gap:7px}
.pz-models .model-cards button:hover,.pz-models .model-cards button[aria-pressed=true]{border-color:var(--theme--primary);background:var(--theme--background-accent)}
.pz-models .model-cards div{display:grid;place-items:center;aspect-ratio:1;background:var(--theme--background-subdued);border-radius:8px}
.pz-models img{object-fit:contain;width:100%;max-height:44vh}
.pz-models .model-cards img{aspect-ratio:1}
.pz-models small{color:var(--theme--foreground-subdued)}
.pz-models strong{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.pz-models aside{position:sticky;top:12px;max-height:75vh;overflow:auto}
.pz-models aside a{color:var(--theme--primary)}
@media(max-width:780px){.pz-models .model-columns{display:flex;flex-direction:column-reverse;align-items:stretch}.pz-models aside{position:static}}
`;

const modes={all:'全部模型',complete:'头像和立绘齐全',pending:'未关联可用武将',linked:'已关联',portrait:'仅有立绘',generated:'生成头像'};

export default {
  id:'pazuani-models', name:'立绘预览', icon:'photo_library',
  slots:{options:()=>null,sidebar:()=>null,actions:()=>null},
  setup(props){
    if(props.collection!=='character_models')return {unsupported:true};
    const api=useApi(),page=ref(1),mode=ref('all'),rows=ref([]),total=ref(0),selected=ref(null);
    const loading=ref(false),error=ref(''),images=ref({});
    const size=24;
    let controller,timer;
    async function refresh(){
      clearTimeout(timer);
      controller?.abort();
      controller=new AbortController();
      const {signal}=controller;
      loading.value=true;error.value='';
      const get=async(path,params)=>(await api.get('/pazuani/api/'+path,{params,signal})).data;
      try{
        const [version,result]=await Promise.all([get('studio-versions'),get('atlas',{
          kind:'models',page:page.value,page_size:size,resource_state:mode.value,search:props.search||''
        })]);
        const manifest=images.value.version===version.images?images.value:
          {...await get('image-versions',{v:version.images}),version:version.images};
        if(signal.aborted)return;
        images.value=manifest;
        rows.value=result.items;
        total.value=result.total;
        selected.value=result.items.find(r=>r.id===selected.value?.id)||result.items[0]||null;
      }catch(e){
        if(!signal.aborted)error.value=e.response?.data?.error||'模型读取失败，请重新加载';
      }finally{if(!signal.aborted)loading.value=false;}
    }
    function visible(){if(!document.hidden)refresh();}
    watch(()=>props.search,()=>{
      controller?.abort();clearTimeout(timer);page.value=1;timer=setTimeout(refresh,250);
    });
    onMounted(()=>{refresh();document.addEventListener('visibilitychange',visible);});
    onBeforeUnmount(()=>{
      clearTimeout(timer);controller?.abort();document.removeEventListener('visibilitychange',visible);
    });
    return {page,rows,total,selected,mode,loading,error,images,size,refresh,
      select(row){selected.value=row;},
      filterMode(value){mode.value=value;page.value=1;refresh();},
      go(value){page.value=value;refresh();}};
  },
  component:{
    inheritAttrs:false,
    props:['unsupported','page','rows','total','selected','mode','loading','error','images','size','refresh','select','filterMode','go'],
    setup(p){
      const picture=(row,part)=>{
        const version=p.images[part]?.[row.id];
        return row.images.includes(part)&&version?h(ImagePreview,{key:[row.id,part,version].join('/'),model:row.id,part,version}):
          h('small',part==='avatar'?'暂无头像':'暂无立绘');
      };
      function detail(row){
        const refs=[...row.characters,...row.links];
        return h('aside',[h('strong','模型 '+row.id),picture(row,'portrait'),
          row.generated_avatar&&h('small','生成头像'),
          refs.length?h('small','关联武将'):h('small','未关联武将'),
          ...refs.map(c=>h(resolveComponent('router-link'),{to:'/content/character_models/'+c.id},
            ()=>c.name+' #'+c.id+' · '+(c.usage||'基础模型')+(c.playable?'':' · 仅资源')))]);
      }
      return ()=>{
        if(p.unsupported)return h('p','请在武将模型集合中使用立绘预览布局。');
        const pages=Math.max(1,Math.ceil(p.total/p.size));
        return h('div',{class:'pz-models'},[h('style',css),
          h('nav',[h('select',{'aria-label':'资源状态',value:p.mode,onChange:e=>p.filterMode(e.target.value)},
            Object.entries(modes).map(([key,label])=>h('option',{value:key},label))),
            h('button',{disabled:p.loading||p.page<=1,onClick:()=>p.go(p.page-1)},'上一页'),
            h('span',p.page+' / '+pages+' · 共 '+p.total+' 个模型'),
            h('button',{disabled:p.loading||p.page>=pages,onClick:()=>p.go(p.page+1)},'下一页'),
            h('button',{disabled:p.loading,onClick:()=>p.refresh()},'刷新资源')]),
          p.error?h('p',{role:'alert'},p.error):p.rows.length?h('div',{class:'model-columns'},[
            h('div',{class:'model-cards'},p.rows.map(row=>h('button',{key:row.id,
              'aria-pressed':row.id===p.selected?.id,onClick:()=>p.select(row)},[
              h('div',picture(row,'avatar')),h('small','模型 '+row.id),
              h('strong',row.characters[0]?.name||row.links[0]?.name||'未关联武将')]))),
            p.selected&&detail(p.selected)]):h('p',p.loading?'加载中…':'没有匹配的模型')]);
      };
    }
  }
};
