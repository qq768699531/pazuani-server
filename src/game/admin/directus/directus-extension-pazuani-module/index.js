import { h, ref, computed, onMounted, onBeforeUnmount, resolveComponent } from 'vue';
import { useApi } from '@directus/extensions-sdk';

const library = {atlas:'模型资源', stars:'星级'};
const native = {story_schedule:'剧情资料', characters:'武将资料', item_master:'道具', skill_type_labels:'技能类型', skills:'技能', skill_effects:'技能效果',
  specials:'必杀', special_effects:'必杀效果'};
const operations = {chara_boost:'武将加成',login_rewards:'登录奖励',gift_campaigns:'礼包管理',draw_pool_config:'卡池管理',player_saves:'玩家管理'};
const button = (text, action, cls='', disabled=false) => h('button',{type:'button',class:cls,disabled,onClick:action},text);
const line = (...children) => h('div',{class:'pz-line'},children);
const hint = text => h('p',{class:'pz-hint'},text);
const input = (value,change,extra={}) => h('input',{value,onInput:e=>change(e.target.value),...extra});
const css = `
.pz{--ink:var(--theme--foreground,#26384c);color:var(--ink);font-size:14px;padding:0 24px 50px}
.pz *{box-sizing:border-box}.pz h2{font-size:19px;font-weight:650}.pz h3{font-size:15px;font-weight:650;margin:8px 0}
.pz a{color:var(--theme--primary,#6644ff)}.pz button,.pz input,.pz select,.pz textarea{font:inherit;color:inherit;background:var(--theme--background,#fff);border:1px solid var(--theme--border-color,#dce2eb);border-radius:6px;padding:8px 11px;max-width:100%;min-width:0}
.pz button{cursor:pointer}.pz button:hover,.pz button.active{border-color:var(--theme--primary,#6644ff);color:var(--theme--primary,#6644ff)}
.pz button.primary{background:var(--theme--primary,#6644ff);color:white;border-color:transparent}.pz button:disabled{opacity:.48;cursor:default}
.pz .danger,.pz .error{color:#d34654}.pz .pz-line{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:8px 0}
.pz .pz-line>h2,.pz .pz-line>h3{margin-right:auto}.pz .pz-grid{display:grid;grid-template-columns:minmax(245px,30%) minmax(0,1fr);gap:20px}
.pz .pz-list,.pz .pz-main{max-height:calc(100dvh - 265px);overflow:auto;min-height:320px;padding:1px 7px 24px 1px}
.pz .pz-list button{display:flex;align-items:center;gap:10px;width:100%;text-align:left;padding:10px;margin:4px 0}
.pz small,.pz .pz-hint{color:var(--theme--foreground-subdued,#718197);font-size:13px}.pz small{display:block}
.pz section{border:1px solid var(--theme--border-color,#dce2eb);padding:12px 16px;margin:0 0 12px;border-radius:9px}
.pz .pz-fields{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(165px,100%),1fr));gap:10px;margin:10px 0}
.pz label{display:flex;flex-direction:column;gap:5px;font-size:13px;min-width:0}.pz label.wide{grid-column:1/-1}
.pz textarea{min-height:72px;resize:vertical}.pz img{object-fit:contain}.pz summary{cursor:pointer;padding:8px 0}.pz .pz-nav{display:flex;gap:5px;flex-wrap:wrap}.pz .pz-nav button{border:0;font-weight:550}.pz .pz-nav .active{background:var(--theme--background-accent,#edf0fa)}
.pz .pz-state{padding:8px 0;min-height:36px}.pz .pz-main>h2{margin-bottom:10px}.pz .pz-row{border-top:1px solid var(--theme--border-color,#dce2eb);padding:6px 0}
@media(max-width:850px){.pz{padding:0 10px}.pz .pz-grid{display:block}.pz .pz-list{min-height:0;max-height:240px}.pz .pz-main{max-height:none}}
`;

const Studio = {
  setup() {
    const api = useApi();
    const access = ref('guest'), area = ref('atlas'), query = ref(''), page = ref(1);
    const rows = ref([]), total = ref(0), selected = ref(null), note = ref('');
    const busy = ref(false), error = ref('');
    const versions = ref({}), images = ref({}), previews = ref([]);
    const size = 30;
    const admin = computed(()=>access.value==='admin');
    const get = async (path,params) => (await api.get('/pazuani/api/'+path,{params})).data;
    async function run(fn) {
      if (busy.value) return;
      busy.value=true; error.value='';
      try { await fn(); }
      catch(e) { error.value=e.response?.data?.error || e.response?.data?.errors?.[0]?.message || e.message; }
      finally { busy.value=false; }
    }
    async function load() {
      selected.value=null;note.value='';previews.value=[];rows.value=[];total.value=0;
      const key=area.value, search=query.value.trim();
      let data, list;
      if(key==='atlas') {
        const args={search,page:page.value,page_size:size,kind:'models'};
        data=await get(key,args);
        total.value=data.total;
        list=data.items;
      } else {
        const source=await get(key);
        list=source[({stars:'stars'})[key]||'records'];
        list=list.filter(r=>[r.id,r.name,r.description,r.item_id,r.values?.name,r.kind,r.title,r.group]
          .some(v=>v!=null && String(v).toLowerCase().includes(search.toLowerCase())));
        total.value=list.length;
        list=list.slice((page.value-1)*size,page.value*size);
      }
      rows.value=list;
    }
    const id = r=>r.user_id??r.item_id??r.id??r.star_id??r.kind;
    const title = r=>r.name||r.title||r.values?.name||r.user_id||
      (area.value==='atlas'?'模型 '+r.id:library[area.value]+' '+id(r));
    async function reloadDetail() {
      const k=selected.value && id(selected.value);
      await load();
      const row=rows.value.find(r=>id(r)===k);
      if(row) await detail(row);
    }
    async function detail(r) {
      note.value='';previews.value=[];selected.value=r;
      const key=area.value;
      if(key==='atlas') {
        previews.value=[r.id];
        note.value=[...r.characters,...r.links].map(c=>'#'+c.id+' '+c.name+' '+(c.usage||'')).join(' · ') || '未关联武将';
      }
      if(key==='stars') note.value=Object.entries(await get('stars/'+r.star_id)).map(([k,v])=>k+' · '+JSON.stringify(v)).join('  ');
    }
    async function refresh() {
      versions.value=await get('studio-versions');
      const digest=versions.value.images;
      if(digest && images.value.version!==digest)
        images.value={...await get('image-versions',{v:digest}),version:digest};
    }
    const pager=(n,count,go)=>count>1?line(button('上一页',()=>go(n-1),'',n<=1),hint(n+' / '+count),
      button('下一页',()=>go(n+1),'',n>=count)):null;
    const search=()=>run(()=>{page.value=1;return load();});
    const Photo={
      props:['model','part','tag'],
      setup(p){
        const src=ref('');let live=true;
        onMounted(async()=>{
          try{
            const result=await api.get('/pazuani/api/resources/model/'+p.model+'/'+p.part,
              {params:p.tag?{v:p.tag}:undefined,responseType:'blob'});
            if(live) src.value=URL.createObjectURL(result.data);
          } catch { /* A missing preview must not block an edit. */ }
        });
        onBeforeUnmount(()=>{live=false;if(src.value) URL.revokeObjectURL(src.value);});
        return ()=>src.value?h('img',{src:src.value,width:p.part==='avatar'?48:168,height:p.part==='avatar'?48:168,alt:'模型 '+p.model}):null;
      }
    };
    const photo=(model,part)=>{
      const tag=images.value[part]?.[model];
      return model&&tag?h(Photo,{model,part,tag,key:model+part+tag}):null;
    };
    function list() {
      return h('div',{class:'pz-list'},[
        h('form',{class:'pz-line',onSubmit:e=>{e.preventDefault();search();}},[
          input(query.value,v=>query.value=v,{placeholder:'名称或编号',type:'search',style:'flex:1'}),
          h('button',{type:'submit'},'查询')]),
        hint('共 '+total.value+' 条'),
        pager(page.value,Math.ceil(total.value/size),n=>run(()=>{page.value=n;return load();})),
        ...rows.value.map(r=>button([
          area.value==='atlas'?photo(r.id,'avatar'):null,
          h('span',[title(r),h('small',['#'+id(r),r.star_level?'★ '+r.star_level:'',r.collection_no?'图鉴 '+r.collection_no:'',
            r.enabled===true?'已启用':r.enabled===false?'已关闭':'',r.character_id?'初始武将 '+r.character_id:''].filter(Boolean).join(' · '))])
        ],()=>run(()=>{return detail(r);}),selected.value===r?'active':''))]);
    }
    function main() {
      const r=selected.value;
      if(!r) return hint(rows.value.length?'选择左侧记录查看详情。':'没有匹配的记录');
      return h('div',{class:'pz-main',key:area.value+id(r||{})},[
        r&&line(h('h2',title(r)+' · '+id(r))),
        note.value&&hint(note.value),
        previews.value.length>0&&line(...previews.value.map(model=>h('div',[photo(model,'portrait'),hint('模型 '+model)]))),
      ]);
    }
    const activate=()=>{
      if(!document.hidden&&!busy.value&&access.value!=='guest') refresh().catch(()=>{});
    };
    onMounted(()=>run(async()=>{
      access.value=(await api.get('/pazuani/access')).data.access;
      if(access.value==='guest'){error.value='此账号未获得游戏管理权限。';return;}
      await refresh();
      await load();
      document.addEventListener('visibilitychange',activate);
    }));
    onBeforeUnmount(()=>{
      document.removeEventListener('visibilitychange',activate);
    });
    const nav=(name,links)=>line(h('small',name),...Object.entries(links).map(([k,label])=>
      button(label,()=>run(()=>{area.value=k;query.value='';page.value=1;return load();}),area.value===k?'active':'')));
    return ()=>h(resolveComponent('private-view'),{title:'游戏管理'},{
      default:()=>h('div',{class:'pz'},[
        h('style',css),
        h('fieldset',{disabled:busy.value},[
          h('div',{class:'pz-nav'},[nav('内容',library),...Object.entries(admin.value?{...native,...operations}:native).map(([collection,label])=>h(resolveComponent('router-link'),{to:'/content/'+collection},()=>label))]),
          line(h('h2',library[area.value]),
            h('a',{href:'/pazuani/catalog',target:'_blank',rel:'noopener'},'公开图鉴 ↗'),
            button('刷新',()=>run(async()=>{await refresh();await reloadDetail();}))),
          h('div',{class:'pz-state '+(error.value?'error':''),role:'status'},
            busy.value?'处理中…':error.value),
          h('div',{class:'pz-grid'},[list(),main()])
        ])
      ])
    });
  }
};
export default { id:'pazuani',name:'游戏管理',icon:'sports_esports',routes:[{path:'',component:Studio}] };
