import {h,ref,computed,onBeforeUnmount,onMounted,getCurrentInstance} from 'vue';
import {useApi,useStores} from '@directus/extensions-sdk';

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
    onBeforeUnmount(()=>controller.abort());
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

const path='/pazuani/pools';
const css=`
.pz-pools{padding:0 var(--content-padding,24px) 40px;max-width:1100px}
.pz-pools fieldset{min-width:0}
.pz-pools :is(input:not([type=checkbox]),textarea,select,button){padding:8px 12px;border:1px solid var(--theme--border-color);border-radius:7px;max-width:100%;color:inherit;background:var(--theme--background)}
.pz-pools button{cursor:pointer;color:var(--theme--primary)}
.pz-pools button:disabled{opacity:.45;cursor:default}
.pz-pools nav{display:flex;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:16px}
.pz-pools .settings{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(250px,100%),1fr));gap:14px;margin:16px 0}
.pz-pools .settings label{display:grid;gap:6px}
.pz-pools [role=alert]{color:var(--theme--danger)}
`;
const button=(title,onClick,disabled=false)=>h('button',{type:'button',disabled,onClick},title);

export default {
  setup(){
    const api=useApi(),fields=useStores().useFieldsStore();
    const list=ref([]),row=ref(null),original=ref(null),busy=ref(false),error=ref(''),status=ref('');
    const creating=computed(()=>row.value!==null && !original.value);
    const changes=computed(()=>Object.fromEntries(Object.entries(row.value||{}).filter(([key,value])=>
      value!==undefined && JSON.stringify(value)!==JSON.stringify(original.value?.[key]))));
    const dirty=()=>!!row.value && (creating.value || Object.keys(changes.value).length>0);
    const discard=()=>!dirty() || confirm('放弃未保存的卡池修改？');
    const leave=getCurrentInstance().proxy.$router.beforeEach(()=>!busy.value && discard());
    const prevent=e=>{if(dirty()){e.preventDefault();e.returnValue='';}};
    onBeforeUnmount(()=>{leave();window.removeEventListener('beforeunload',prevent);});
    async function run(work){
      if(busy.value)return;
      busy.value=true;error.value=status.value='';
      try{await work();}
      catch(e){error.value=e.response?.data?.errors?.[0]?.message || e.message;}
      finally{busy.value=false;}
    }
    function load(data){
      original.value=data;
      row.value=data?{...data}:null;
    }
    async function refresh(){
      list.value=(await api.get(path)).data.data;
    }
    async function read(kind){
      const {data}=await api.get(path+'/'+kind);
      if(data.data?.kind!==kind || !data.data.form_revision)throw Error('卡池版本缺失，请重新读取');
      load(data.data);
    }
    function open(kind){
      if(!discard())return;
      return run(async()=>{
        if(kind)await read(kind);
        else {load(null);await refresh();}
      });
    }
    onMounted(()=>{window.addEventListener('beforeunload',prevent);return open();});
    function create(){
      if(!discard())return;
      const options=fields.getField('draw_pool_config','kind')?.meta?.options?.choices;
      if(!options?.length){error.value='无法读取可创建的卡池入口';return;}
      load(null);
      status.value=error.value='';
      row.value={kind:'',title:''};
    }
    function save(){
      if(!dirty())return;
      return run(async()=>{
        if(creating.value){
          const {kind,title}=row.value;
          if(!kind || !title.trim())throw Error('请选择入口并填写卡池名称');
          const created=(await api.post(path,{kind,title})).data.data;
          load(null);
          status.value='已创建，默认关闭';
          await read(created.kind);
        }else{
          const {kind,form_revision}=original.value;
          if(changes.value.entries?.length===0 && !confirm('清空名单会关闭关联卡池，确认保存？'))return;
          const saved=await api.patch(path+'/'+kind,{...changes.value,_original:form_revision});
          if(saved.data.data?.kind!==kind || !saved.data.data.form_revision)throw Error('未确认保存结果，请重新读取');
          load(saved.data.data);
          status.value='已保存';
        }
        await refresh();
      });
    }
    function remove(){
      const {kind,title,form_revision}=original.value;
      if(dirty() || !confirm(`确认删除「${title}」(${kind})？`))return;
      return run(async()=>{
        await api.delete(path+'/'+kind,{headers:{'X-Pazuani-Revision':form_revision}});
        load(null);status.value='已删除';
        await refresh();
      });
    }
    function form(data){
      function input(label,key,type='number',attrs={}){
        return h('label',{'data-field':key},[label,h(type==='textarea'?'textarea':'input',{
          type,value:data[key]??'',min:0,step:1,...attrs,onInput:e=>{
            const value=e.target.value;
            data[key]=type==='number'?(value===''?null:Number(value)):value;
          }})]);
      }
      const choices=fields.getField('draw_pool_config','kind')?.meta?.options?.choices;
      return [
        h('nav',null,[
          button(creating.value?'创建卡池':'保存修改',save,!dirty()),
          creating.value?button('取消创建',()=>open()):button('重新读取',()=>open(data.kind)),
          !creating.value && button('删除卡池',remove,dirty())
        ]),
        creating.value?h('p','新建卡池默认关闭，创建后再配置名单。')
          :h('p',`入口：${data.kind} · 消耗：${data.cost} · 时间为 Unix 秒，留空不限。`),
        h('div',{class:'settings'},[
          creating.value&&h('label',null,['入口',h('select',{value:data.kind,onChange:e=>data.kind=e.target.value},[
            h('option',{value:''},'请选择入口'),...choices.map(c=>h('option',{value:c.value},c.text))])]),
          input('卡池名称','title','text',{maxlength:100}),
          !creating.value&&[
            input('说明','description','textarea',{maxlength:1000}),
            input('开始时间','starts_at'),input('结束时间','ends_at'),
            original.value.daily_free!=null&&input('每日免费单抽次数','daily_free'),
            data.kind==='boss'&&[input('首领价格','price'),input('首领库存','stock')],
            h('label',null,['开放状态',h('select',{value:Number(data.enabled),onChange:e=>data.enabled=Number(e.target.value)},
              [h('option',{value:0},'关闭'),h('option',{value:1},'启用')])])
          ]
        ]),
        !creating.value&&h(Roster,{key:data.kind,row:data,onChange:({field,value})=>{data[field]=value;}})
      ];
    }
    return ()=>h('div',{class:'pz-pools'},[h('style',css),h('fieldset',{disabled:busy.value},[
      h('nav',null,[
        h('select',{'aria-label':'选择卡池',value:original.value?.kind||'',onChange:async e=>{
          await open(e.target.value);
          e.target.value=original.value?.kind||'';
        }},[h('option',{value:''},'选择卡池'),...list.value.map(p=>h('option',{value:p.kind},
          `${p.title} · ${p.kind} · ${p.enabled?'已开放':'未开放'}`))]),
        button('新建卡池',create),button('刷新列表',()=>run(refresh)),
        h('span',{role:error.value?'alert':'status'},busy.value?'处理中…':error.value||(dirty()?'待保存':status.value))
      ]),
      row.value && form(row.value)
    ])]);
  }
};
