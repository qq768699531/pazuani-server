import {h,ref,computed,onBeforeUnmount,onMounted,getCurrentInstance,resolveComponent} from 'vue';
import {useApi,useStores} from '@directus/extensions-sdk';

const routes={chara_boost:'chara-boost',login_rewards:'login-rewards',gift_campaigns:'gifts'};
const money={money:'金币',anitama:'魂玉',friend:'友情点'};
const rewards={...money,item:'使用道具',character:'武将',material:'进化素材'};
const stages=['normal_stage','bigboss_stage','survival_stage','tough_enemy_stage'];
const dates=['start_date','end_date','starts','ends'];
const labels={days:'离线天数',level:'等级',id:'资源编号',amount:'数量',name:'名称',description:'说明',
  category:'类别',icon:'图标',price:'价格',anitama:'魂玉价格'};
const line=(...nodes)=>h('div',{class:'op-line'},nodes);
const button=(label,fn,disabled=false)=>h('button',{type:'button',onClick:fn,disabled},label);
const remove=(rows,i)=>button('移除',()=>rows.splice(i,1));
const css=`
.pz-ops{padding:0 var(--content-padding,24px) 40px}
.pz-ops fieldset{min-width:0}
.pz-ops section{padding:16px;border:1px solid var(--theme--border-color);border-radius:10px;margin:12px 0}
.pz-ops .op-line{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:10px 0}
.pz-ops .op-line>button,.pz-ops .op-line>input{padding:7px 12px;border:1px solid var(--theme--border-color);border-radius:6px;color:var(--theme--primary)}
.pz-ops .op-line>button:disabled{opacity:.45}
.pz-ops strong{font-weight:600;margin-right:auto}
.pz-ops .error{color:var(--theme--danger)}
.pz-ops .op-calendar{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(320px,100%),1fr));gap:12px}
.pz-ops .op-calendar section{margin:0}
.pz-ops .op-tools{background:var(--theme--background);position:sticky;top:0;z-index:3;padding:6px 0}
`;

// Each instance edits one versioned schedule, including an initially empty collection.
const Schedule={
  props:['source'],
  setup(props){
    const table=props.source, calendar=table==='login_rewards', boost=table==='chara_boost';
    const route='/pazuani/api/'+routes[table];
    const api=useApi(),store=useStores().useFieldsStore();
    const month=ref(new Date().toISOString().slice(0,7)), data=ref(null), search=ref('');
    const busy=ref(false),error=ref(''),status=ref(''),original=ref('');
    const payload=()=>({rows:data.value.rows,...(data.value.materials?{materials:data.value.materials}:{}),
      ...(calendar?{month:data.value.month}:{}),expected:data.value.revision});
    const dirty=computed(()=>!!data.value && JSON.stringify(payload())!==original.value);
    const discard=()=>!dirty.value||confirm('放弃未保存的修改？');
    const leave=getCurrentInstance().proxy.$router.beforeEach(()=>!busy.value&&discard());
    const prevent=e=>{if(dirty.value){e.preventDefault();e.returnValue='';}};
    onBeforeUnmount(()=>{leave();window.removeEventListener('beforeunload',prevent);});
    async function request(save=false,next=month.value){
      if(busy.value||(!save&&!discard()))return;
      busy.value=true;error.value=status.value='';
      try{
        const response=save?await api.post(route,payload()):await api.get(route,{params:calendar?{month:next}:{}});
        data.value=response.data;
        month.value=next;
        original.value=JSON.stringify(payload());
        if(save)status.value='已保存';
      }catch(e){
        error.value=e.response?.data?.error||e.message;
      }finally{busy.value=false;}
    }
    onMounted(()=>{window.addEventListener('beforeunload',prevent);request();});
    const identities=new WeakMap();
    let serial=0;
    function key(row){
      if(!identities.has(row))identities.set(row,++serial);
      return identities.get(row);
    }
    // Reuse Studio's field labels, form controls and validation UI. Dates are UTC wall time.
    function form(row,keys,options={}){
      const fields=keys.map(field=>{
        const choices=options[field];
        const type=choices?'string':dates.includes(field)?'dateTime':stages.includes(field)?'boolean':
          field==='atk_rate'?'float':['title','msg','name','description'].includes(field)?'string':'integer';
        const name=store.getField(table,field)?.name||labels[field]||field;
        return {field,type,name:name+(dates.includes(field)?' UTC':''),meta:{field,
          width:['msg','description'].includes(field)?'full':'half',
          interface:choices?'select-dropdown':type==='dateTime'?'datetime':type==='boolean'?'boolean':
            ['msg','description'].includes(field)?'input-multiline':'input',
          options:choices?{choices:Object.entries(choices).map(([value,text])=>({value,text}))}:
            type==='dateTime'?{includeSeconds:true}:{}}};
      });
      const values=Object.fromEntries(keys.map(field=>[field,dates.includes(field)&&row[field]!=null?
        new Date(row[field]*1000).toISOString().slice(0,19):row[field]]));
      return h(resolveComponent('v-form'),{key:key(row),fields,modelValue:values,disabledMenu:true,disabled:busy.value,
        'onUpdate:modelValue':edits=>{
          for(const {field,type} of fields){
            if(!Object.hasOwn(edits||{},field)||edits[field]===values[field])continue;
            const v=edits[field];
            if(type==='dateTime')row[field]=v?Date.parse(v.slice(0,19)+'Z')/1000:null;
            else if(['integer','float'].includes(type))row[field]=v==null||v===''?null:Number(v);
            else row[field]=v??(type==='string'?'':null);
          }
        }});
    }
    function calendarForm(rows){
      const [year,m]=month.value.split('-').map(Number);
      const count=new Date(Date.UTC(year,m,0)).getUTCDate();
      return [line(button('配置全月',()=>data.value.rows=Array.from({length:count},()=>({kind:null,amount:null})),!!rows.length),
        button('首项填充空白',()=>{for(const row of rows)if(!row.kind&&row.amount==null)Object.assign(row,rows[0]);},
          !rows[0]?.kind||!rows[0].amount),
        button('清空当月',()=>{if(confirm('保存后当月停止发奖，确认清空？'))data.value.rows=[];},!rows.length)),
        h('div',{class:'op-calendar'},rows.map((row,i)=>h('section',{key:key(row)},[
          line(h('strong','第 '+(i+1)+' 次登录')),form(row,['kind','amount'],{kind:money})])))];
    }
    function boosts(rows){
      const q=search.value.trim().toLowerCase();
      const chars=data.value.characters;
      const choices=chars.filter(c=>String(c.id).includes(q)||c.name.toLowerCase().includes(q)).slice(0,10);
      return [line(h('input',{type:'search',placeholder:'搜索武将名称或 ID',value:search.value,onInput:e=>search.value=e.target.value})),
        line(...choices.map(c=>button('+ '+c.name+' #'+c.id,()=>rows.unshift({chara_id:c.id,start_date:null,end_date:null,
          atk_rate:null,...Object.fromEntries(stages.map(k=>[k,false]))})))),
        ...rows.map((row,i)=>h('section',{key:key(row)},[
          line(h('strong',(chars.find(c=>c.id===row.chara_id)?.name||'')+' #'+row.chara_id),remove(rows,i)),
          form(row,['chara_id','atk_rate','start_date','end_date',...stages])]))];
    }
    function gifts(rows){
      const materials=data.value.materials;
      const types={all:'全员礼包',return:'回归礼包',sugoroku:'大富翁活动武将'};
      const add=kind=>rows.unshift({id:'',kind,title:'',msg:'',starts:null,ends:null,days:kind==='return'?null:0,
        rewards:kind==='sugoroku'?[{kind:'character',id:null,amount:1,level:1}]:[]});
      function reward(item,j,list){
        const choices={item:data.value.items,character:data.value.characters,material:materials}[item.kind];
        const match=choices?.find(x=>x.id===item.id);
        return h('section',{key:key(item)},[
          line(h('strong',rewards[item.kind]+(match?' · '+match.name+' '+(match.detail||''):'')),remove(list,j)),
          form(item,[...(choices?['id']:[]),'amount',...(item.kind==='character'?['level']:[])])]);
      }
      return [line(...Object.entries(types).map(([kind,label])=>button('+ '+label,()=>add(kind)))),
        ...rows.map((row,i)=>h('section',{key:key(row)},[
          line(h('strong',types[row.kind]+' '+row.id),remove(rows,i)),
          form(row,['starts','ends',...(row.kind==='return'?['days']:row.kind==='all'?['title','msg']:[])]),
          ...(row.kind==='sugoroku'?[
            h('p','起点后第 6 格，落格获得 1 张 1 级武将。各期时间不可重叠，空档期改为赠礼。'),
            form(row.rewards[0],['id']),
            h('strong',data.value.characters.find(c=>c.id===row.rewards[0].id)?.name||'请输入有效的武将 ID')
          ]:[
          line(...Object.entries(row.kind==='all'?rewards:{item:rewards.item}).map(([kind,label])=>
            button('+ '+label,()=>row.rewards.push({kind,id:money[kind]?0:null,amount:null,level:kind==='character'?null:0})))),
          ...row.rewards.map(reward)])])),
        line(h('strong','进化素材'),button('+ 素材',()=>materials.push({id:null,category:null,icon:null,price:null,anitama:null,name:'',description:''}))),
        ...materials.map((row,i)=>h('section',{key:key(row)},[line(remove(materials,i)),
          form(row,['id','name','category','icon','price','anitama','description'])]))];
    }
    return ()=>h('div',{class:'pz-ops'},[h('style',css),h('fieldset',{disabled:busy.value},[
      h('div',{class:'op-tools'},[line(
        calendar&&h('input',{type:'month',value:month.value,'aria-label':'UTC 月份',onChange:async e=>{
          const input=e.target;
          if(input.value)await request(false,input.value);
          input.value=month.value;
        }}),
        button('重新读取',()=>request()),button('保存修改',()=>request(true),!dirty.value),
        h('span',{role:'status',class:error.value?'error':''},busy.value?'处理中…':error.value||(dirty.value?'待保存':status.value)))]),
      h('p',calendar?'按当月累计登录次数发放，须配置完整月份。':'日期与时间按 UTC 保存。仅选日期时请核对默认时间，开放区间不含结束时刻。'),
      ...(data.value?(calendar?calendarForm:boost?boosts:gifts)(data.value.rows):[])
    ])]);
  }
};

export default {
  id:'pazuani-operations',name:'运营表单',icon:'event_note',
  slots:{options:()=>null,sidebar:()=>null,actions:()=>null},
  setup(props){return {source:computed(()=>props.collection)};},
  component:{
    inheritAttrs:false,props:['source'],
    setup(p){return ()=>Object.hasOwn(routes,p.source)?h(Schedule,{key:p.source,source:p.source}):h('p','此布局仅适用于运营集合。');}
  }
};
