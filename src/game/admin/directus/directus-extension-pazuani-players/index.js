import { h, ref, toRefs, resolveComponent, getCurrentInstance, onBeforeUnmount } from 'vue';
import { useApi, useItems } from '@directus/extensions-sdk';

const tabs = {state:'资料与进度',wallet:'钱包和道具',instances:'武将库存',formation:'编队',tutorial:'教程',mail:'邮件',friends:'好友'};
const sections = {home:'首页设置',progress:'统帅进度',preferences:'通知偏好',restaurant:'食堂'};
const names = {
  awake_picture:'觉醒图',rem_gacha:'单抽通知',rem_gacha_10:'十连通知',rem_gacha_boss:'首领通知',
  rem_battle:'战斗通知',rem_friend:'好友通知',rem_help:'助战通知',rem_evo:'进化通知',
  money:'金币',anitama:'魂玉',quantity:'数量',lv:'等级',exp:'经验',awake_lv:'觉醒值',
  hp_up:'生命加成',atk_up:'攻击加成',rec_up:'回复加成',
  display_name:'玩家名称',experience:'统帅总经验',stamina:'士气',bp:'斗志',bgno:'背景编号',msn:'任务显示编号',
  manpuku_rate:'饱腹度',realtime_countdown_end:'实时倒计时已结束',subject:'主题',body:'正文',opened:'已读',
  received_at:'接收时间 UTC',is_html:'HTML 邮件',progress:'教程进度',topics:'提示位',price:'价格',stock:'库存',
  starts_at:'开放时间',ends_at:'结束时间',enabled:'启用',daily_free:'每日免费单抽',weight:'权重',amount:'数量',
  equip_tbl_id:'当前队伍',grace_num:'已开加护槽',new_flag:'新获得',isGraceSynthesis:'可作加护素材',favorites:'收藏',
};
const copy = value => JSON.parse(JSON.stringify(value));
const diff = (a,b) => Object.fromEntries(Object.entries(b).filter(([k,v]) => JSON.stringify(a[k]) !== JSON.stringify(v)));
const pick = (o, keys) => Object.fromEntries(keys.filter(k=>Object.hasOwn(o,k)).map(k=>[k,o[k]]));
const button = (text, action, cls='', disabled=false) => h('button',{type:'button',class:cls,disabled,onClick:action},text);
const line = (...children) => h('div',{class:'pz-line'},children);
const hint = text => h('p',{class:'pz-hint'},text);
const select = (options,value,change) => h('select',{value,onChange:e=>change(e.target.value)},
  Object.entries(options).map(([v,label])=>h('option',{value:v},label)));
const css=`
.pz-players{padding:0 var(--content-padding,24px) 36px;overflow-wrap:anywhere}
.pz-players fieldset{min-width:0}
.pz-players .pz-columns{display:grid;grid-template-columns:minmax(190px,26%) minmax(0,1fr);gap:20px}
.pz-players aside{max-height:70vh;overflow:auto}
.pz-players aside>button{display:block;width:100%;text-align:left;margin:4px 0}
.pz-players section,.pz-players button,.pz-players select{padding:8px 12px;border:1px solid var(--theme--border-color);border-radius:8px}
.pz-players section{margin:12px 0;padding:16px}
.pz-players .pz-line{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:10px 0}
.pz-players .active,.pz-players .primary,.pz-players button:hover{color:var(--theme--primary);border-color:currentColor}
.pz-players button:disabled{opacity:.5}
.pz-players small,.pz-players .pz-hint{display:block;color:var(--theme--foreground-subdued)}
.pz-players .error{color:var(--theme--danger)}
.pz-players h2,.pz-players h3{font-size:16px;font-weight:600}
@media(max-width:850px){.pz-players .pz-columns{display:block}.pz-players aside{max-height:200px}}
`;

export default {
  id:'pazuani-players', name:'玩家分栏', icon:'manage_accounts',
  slots:{options:()=>null,sidebar:()=>null,actions:()=>null},
  setup(props) {
    const {collection,search,filter,filterSystem}=toRefs(props);
    if(collection.value!=='player_saves') return {unsupported:true};
    const page=ref(1);
    const {items,loading,error,totalPages,itemCount,getItems,getItemCount}=useItems(collection,{
      fields:ref(['user_id','character_id']),sort:ref(['user_id']),limit:ref(30),page,search,filter,filterSystem
    });
    return {items,loading,error,totalPages,itemCount,page,toPage(n){page.value=n;},
      refresh(){getItems();getItemCount();}};
  },
  component:{
    inheritAttrs:false,
    props:['items','loading','error','page','totalPages','itemCount','toPage','unsupported'],
    setup(props) {
      if(props.unsupported) return ()=>h('p','请在玩家管理集合使用此布局。');
      const api=useApi(), router=getCurrentInstance().proxy.$router;
      const selected=ref(null),tab=ref('state'),subpage=ref(1),blocks=ref([]),note=ref('');
      const busy=ref(false),error=ref(''),status=ref('');
      const get=async(path,params)=>(await api.get('/pazuani/api/'+path,{params})).data;
      const send=async(path,body)=>(await api.post('/pazuani/api/'+path,body)).data;
      const dirty=b=>JSON.stringify(b.base)!==JSON.stringify(b.data);
      const pending=()=>blocks.value.some(dirty);
      let timer, running;
      function block(title,values,save,mode='',extra={}) {
        blocks.value.push({title,base:copy(values),data:copy(values),save,mode,...extra});
      }
      function edit(title,route,identity,record) {
        block(title,record.values, changes=>send(route,{...identity,changes,expected:record.revision}));
      }
      async function persist(){
        const changes={};
        for(const b of blocks.value.filter(dirty)){
          if(b.mode==='wallet') changes.wallet={...b.data,expected:b.base};
          else if(b.mode==='item') (changes.items??=[]).push({id:b.id,quantity:b.data.quantity,expected:b.base.quantity});
          else {
            await b.save(diff(b.base,b.data));
            b.base=copy(b.data);
          }
        }
        if(Object.keys(changes).length){
          await send('player',{user_id:selected.value,changes});
          for(const b of blocks.value) if(b.mode==='wallet'||b.mode==='item') b.base=copy(b.data);
        }
      }
      function navigate(fn){
        clearTimeout(timer);
        if(busy.value) return running;
        busy.value=true;
        error.value=status.value='';
        running=(async()=>{
          try {
            if(pending()) {await persist();status.value='已保存';}
            await fn();
            return true;
          } catch(e) {
            error.value=e.response?.data?.error || e.response?.data?.errors?.[0]?.message || e.message;
            return false;
          } finally {busy.value=false;}
        })();
        return running;
      }
      const leave=router.beforeEach(async()=>{
        if(busy.value && !await running) return false;
        if(pending()) return navigate(async()=>{});
      });
      const prevent=e=>{if(pending()){e.preventDefault();e.returnValue='';}};
      window.addEventListener('beforeunload',prevent);
      onBeforeUnmount(()=>{clearTimeout(timer);leave();window.removeEventListener('beforeunload',prevent);});
      function stage(){
        clearTimeout(timer);
        timer=setTimeout(()=>{if(pending()) navigate(reloadDetail);},5000);
      }
      async function reloadDetail(){
        blocks.value=[];note.value='';
        if(selected.value!==null) await player(selected.value);
      }
      function choose(id,key){
        return navigate(async()=>{selected.value=id;tab.value=key;subpage.value=1;await reloadDetail();});
      }
      async function player(user_id) {
        const t=tab.value;
        const args={id:user_id};
        if(t==='state'){
          const data=await get('player-state',args);
          for(const [section,name] of Object.entries(sections)){
            if(data[section]) edit(name,'player-section',{user_id,section},data[section]);
          }
        } else if (t==='friends'){
          const data=await get('friends',args);
          note.value='好友上限 '+data.capacity;
          for(const [k,name] of Object.entries({friends:'好友',incoming:'收到的申请',outgoing:'发出的申请'}))
            block(name,{list:data[k]},null,'read');
        } else if(t==='wallet'||t==='mail'){
          const r=await get('player',args);
          if(r.deletion_deadline) block('删号申请',{deadline:r.deletion_deadline},null,'withdraw');
          if(t==='wallet'){
            if(r.wallet) block('钱包',r.wallet,null,'wallet');
            for(const item of r.items) block(item.name+' #'+item.id,{quantity:item.quantity},null,'item',{id:item.id});
          } else for(const m of r.mail){
            const fields=['subject','body','received_at','is_html','opened'];
            if(m.claimed===false) fields.push('money','anitama');
            edit('邮件 '+m.uid,'mail-edit',{user_id,uid:m.uid},{values:pick(m,fields),revision:m.revision});
          }
        } else if(t==='instances'){
          const r=await get('player-instances',{...args,page:subpage.value});
          note.value='共 '+r.total+' 个实例';
          for(const obj of r.instances)
            edit((obj.name||'武将')+' #'+obj.char_id+' · 副本 '+obj.serial_no,'player-instance',
              {user_id,char_id:obj.char_id,serial_no:obj.serial_no},obj);
          blocks.value.push({mode:'pager',pages:Math.ceil(r.total/r.page_size)});
        } else if(t==='tutorial'){
          const r=await get('player-tutorial',args);
          block('教程进度',r.values,changes=>{
            const complete=changes.progress===9 && !r.completed;
            if(complete&&!confirm('永久完成教程？不会发放奖励。')) throw Error('已取消');
            return send('player-tutorial',{user_id,changes,expected:r.revision,confirmed_complete:complete});
          });
        } else if(t==='formation'){
          const r=await get('player-formation',args);
          block('五槽编队',r.values,changes=>{
            if(changes.tables) changes.tables=changes.tables.filter((v,i)=>JSON.stringify(v)!==JSON.stringify(r.values.tables[i]));
            return send('player-formation',{user_id,changes,expected:r.revision});
          },'formation',{choices:r.choices});
        }
        if(!blocks.value.length) note.value='没有已初始化的记录';
      }
      // Directus renders each editable partition from the server's existing values.
      function form(b,keys=Object.keys(b.base)){
        const fields=keys.map(field=>{
          const v=b.base[field];
          const type=typeof v==='boolean'?'boolean':typeof v==='number'?(field==='manpuku_rate'?'float':'integer'):'string';
          return {field,type,name:names[field]||field,meta:{field,width:field==='body'?'full':'half',
            interface:type==='boolean'?'boolean':field==='body'?'input-multiline':'input'}};
        });
        return h(resolveComponent('v-form'),{fields,initialValues:b.base,modelValue:diff(b.base,b.data),
          disabledMenu:true,disabled:busy.value,'onUpdate:modelValue':edits=>{
            for(const {field,type} of fields){
              const value=Object.hasOwn(edits||{},field)?edits[field]:b.base[field];
              b.data[field]=['integer','float'].includes(type)&&typeof value==='string'&&value!==''?Number(value):value;
            }
            stage();
          }});
      }
      function formation(b,choices) {
        const v=b.data,options={'':'空槽'};
        for(const c of choices) options[c.id+':'+c.sn]=(c.name||c.id)+' · '+c.sn;
        return [form(b,['equip_tbl_id']),...v.tables.map(t=>line(h('b','队伍 '+t.tblId),
          ...t.slotList.map((slot,i)=>select(options,slot?slot.id+':'+slot.sn:'',value=>{
            const [id,sn]=value.split(':').map(Number);
            t.slotList[i]=value?{id,sn}:null;stage();
          }))))];
      }
      function renderBlock(b) {
        const v=b.data;
        let content;
        switch(b.mode) {
          case 'formation':content=formation(b,b.choices);break;
          case 'read':content=v.list.length?v.list.map(row=>hint(Object.entries(row).map(([k,x])=>k+' '+x).join(' · '))):[hint('暂无记录')];break;
          case 'withdraw':content=[hint(v.deadline),button('撤销删号申请',()=>navigate(async()=>{
            if(confirm('确认撤销该玩家的删号申请？')){
              await send('player-withdraw-deletion',{user_id:selected.value,expected:v.deadline});await reloadDetail();
            }
          }))];break;
          case 'pager':return pager(subpage.value,b.pages,n=>navigate(()=>{subpage.value=n;return reloadDetail();}));
          default:content=[form(b)];
        }
        return h('section',[line(h('h3',b.title),dirty(b)&&hint('待保存')),...content]);
      }
      const pager=(n,count,go)=>count>1?line(button('上一页',()=>go(n-1),'',n<=1),hint(n+' / '+count),
        button('下一页',()=>go(n+1),'',n>=count)):null;
      return ()=>h('div',{class:'pz-players'},[
        h('style',css),
        h('fieldset',{disabled:busy.value},[
          line(h('strong','共 '+(props.itemCount??0)+' 个存档'),
            selected.value!==null && button('保存修改',()=>navigate(reloadDetail),'primary',!pending()),
            selected.value!==null && button('重新读取',()=>{
              if(pending()&&!confirm('丢弃未保存修改并重新读取？'))return;
              blocks.value=[];navigate(reloadDetail);
            }),
            h('span',{role:'status',class:error.value?'error':''},
              busy.value?'处理中…':error.value||(pending()?'待保存 · 切换前自动提交':status.value))),
          h('div',{class:'pz-columns'},[
            h('aside',[pager(props.page,props.totalPages,n=>navigate(()=>props.toPage(n))),
              props.error?hint('无法读取存档列表'):props.loading?hint('加载中…'):
                props.items?.map(r=>button([r.user_id,h('small','初始武将 #'+r.character_id)],
                  ()=>choose(r.user_id,tab.value),selected.value===r.user_id?'active':''))]),
            h('div',{key:JSON.stringify([selected.value,tab.value,subpage.value])},selected.value===null?
              [hint('选择左侧存档查看详情。')]:[
                h('h2',selected.value),
                line(...Object.entries(tabs).map(([key,label])=>button(label,()=>choose(selected.value,key),tab.value===key?'active':''))),
                note.value&&hint(note.value),...blocks.value.map(renderBlock)
              ])
          ])
        ])
      ]);
    }
  }
};
