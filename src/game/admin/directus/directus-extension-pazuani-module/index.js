import { h, ref, computed, onMounted, onBeforeUnmount, resolveComponent } from 'vue';
import { useApi } from '@directus/extensions-sdk';

const library = {characters:'武将图鉴', atlas:'模型资源', skills:'技能', effects:'技能效果', types:'技能类型',
  specials:'必杀', items:'道具', stories:'剧情', stars:'星级'};
const operations = {pools:'卡池管理', boost:'武将加成', calendar:'登录奖励', gifts:'礼包管理'};
const people = {players:'玩家存档', friends:'好友关系'};
const labels = {...library, ...operations, ...people};
const tabs = {state:'资料与进度',wallet:'钱包和道具',instances:'武将库存',formation:'编队',tutorial:'教程',mail:'邮件',friends:'好友'};
const sections = {home:'首页设置',progress:'统帅进度',preferences:'通知偏好',restaurant:'食堂'};
const names = {
  name:'名称', id:'编号',title:'标题',description:'说明',txt:'描述',model_id:'模型 ID',star_id:'星级 ID',attribute:'属性',
  collection_no:'图鉴编号',grace_max:'加护槽上限',skill_1:'常时技能',skill_2:'觉醒技能一',skill_3:'觉醒技能二',skill_4:'觉醒技能三',
  em_geo:'必杀类型',em_spattribute:'必杀属性',em_spaticonid:'图标',em_spateffectid:'特效',em_cnattypeid:'技能类型',
  em_hpmini:'初始生命',em_hpmax:'最大生命',em_atmini:'初始攻击',em_atmax:'最大攻击',em_remini:'初始回复',em_remax:'最大回复',
  em_maxlv:'等级上限',em_hprate:'生命成长',em_atrate:'攻击成长',em_rerate:'回复成长',em_defrate:'防御成长',
  cost:'费用',lv:'等级',exp:'经验',awake_lv:'觉醒值',hp_up:'生命加成',atk_up:'攻击加成',rec_up:'回复加成',
  use_item_id:'使用道具 ID',ctgry_id:'类别 ID',icon_id:'图标 ID',money:'金币',anitama:'魂玉',quantity:'数量',
  display_name:'玩家名称',experience:'统帅总经验',stamina:'士气',bp:'斗志',bgno:'背景编号',msn:'任务显示编号',
  manpuku_rate:'饱腹度',realtime_countdown_end:'实时倒计时已结束',subject:'主题',body:'正文',opened:'已读',
  received_at:'接收时间 UTC',is_html:'HTML 邮件',progress:'教程进度',topics:'提示位',price:'价格',stock:'库存',
  starts_at:'开放时间',ends_at:'结束时间',enabled:'启用',daily_free:'每日免费单抽',weight:'权重',amount:'数量',
  kind:'类型',chara_id:'武将 ID',start_date:'开始时间',end_date:'结束时间',atk_rate:'攻击倍率',normal_stage:'普通关卡',
  bigboss_stage:'讨伐',survival_stage:'生存',tough_enemy_stage:'强敌',starts:'开始时间',ends:'结束时间',msg:'消息',
  days:'离线天数',level:'等级',category:'类别',icon:'图标',text:'对白',frame:'帧',speaker:'说话人',label:'显示名',
  equip_tbl_id:'当前队伍',grace_num:'已开加护槽',new_flag:'新获得',isGraceSynthesis:'可作加护素材',favorites:'收藏',
};
const currencies = {money:'金币',anitama:'魂玉',friend:'友情点'};
const rewards = {...currencies,character:'武将',item:'道具',material:'进化素材'};
const specialKeys = ['em_geo','em_spattribute','em_spaticonid','em_spateffectid'];
const copy = value => JSON.parse(JSON.stringify(value));
const diff = (a,b) => Object.fromEntries(Object.entries(b).filter(([k,v]) => JSON.stringify(a[k]) !== JSON.stringify(v)));
const pick = (o, keys) => Object.fromEntries(keys.filter(k=>Object.hasOwn(o,k)).map(k=>[k,o[k]]));
const button = (text, action, cls='', disabled=false) => h('button',{type:'button',class:cls,disabled,onClick:action},text);
const line = (...children) => h('div',{class:'pz-line'},children);
const hint = text => h('p',{class:'pz-hint'},text);
const select = (options,value,change) => h('select',{value,onChange:e=>change(e.target.value)},
  Object.entries(options).map(([v,label])=>h('option',{value:v},label)));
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
    const access = ref('guest'), area = ref('characters'), query = ref(''), page = ref(1);
    const rows = ref([]), total = ref(0), selected = ref(null), blocks = ref([]), note = ref('');
    const tab = ref('state'), month = ref(new Date().toISOString().slice(0,7)), subpage = ref(1);
    const busy = ref(false), error = ref(''), status = ref(''), poolName = ref(''), poolKind = ref('stepup');
    const roster = ref([]), lookup = ref(''), versions = ref({}), images = ref({}), previews = ref([]);
    const size = 30;
    let source = {}, timer, skillLibrary;
    const admin = computed(()=>access.value==='admin');
    const isPlayer = computed(()=>['players','friends'].includes(area.value));
    const single = computed(()=>['boost','calendar','gifts'].includes(area.value));
    const get = async (path,params) => (await api.get('/pazuani/api/'+path,{params})).data;
    const send = async (path,body) => (await api.post('/pazuani/api/'+path,body)).data;
    const dirty = block => JSON.stringify(block.base)!==JSON.stringify(block.data);
    const pending = () => blocks.value.some(dirty);
    async function run(fn) {
      if (busy.value) return;
      busy.value=true; error.value=''; status.value='';
      try { await fn(); }
      catch(e) { error.value=e.response?.data?.error || e.response?.data?.errors?.[0]?.message || e.message; }
      finally { busy.value=false; }
    }
    function block(title,values,save,mode='',extra={}) {
      blocks.value.push({title,base:copy(values),data:copy(values),save,mode,...extra});
    }
    function edit(title,route,identity,record) {
      block(title,record.values, changes=>send(route,{...identity,changes,expected:record.revision}));
    }
    async function persist(b) {
      if (!dirty(b)) return;
      await b.save(diff(b.base,b.data),copy(b.data));
      b.base=copy(b.data);
    }
    function navigate(fn) {
      clearTimeout(timer);
      return run(async()=>{
        if (pending()) {
          if (area.value==='players') {
            for (const b of blocks.value) await persist(b);
          } else if (!confirm('放弃尚未保存的修改？')) return;
        }
        await fn();
      });
    }
    function stage() {
      if (area.value!=='players') return;
      clearTimeout(timer);
      timer=setTimeout(()=>{if(pending()) saveAll();},5000);
    }
    function saveAll() {
      clearTimeout(timer);
      run(async()=>{
        const changed = blocks.value.filter(dirty);
        for (const b of changed) await persist(b);
        await reloadDetail();
        status.value='已保存 · '+changed.length+' 项';
      });
    }
    function clear() {
      blocks.value=[];note.value='';roster.value=[];lookup.value='';previews.value=[];
    }
    async function load() {
      clear();selected.value=null;rows.value=[];total.value=0;subpage.value=1;
      const key=area.value, search=query.value.trim();
      if(single.value) return campaign(key);
      let data, list;
      if(['characters','atlas','players','friends'].includes(key)) {
        const args={search,page:page.value,page_size:size};
        if(key==='atlas') args.kind='models';
        if(key==='characters' && versions.value.list) args.v=versions.value.list;
        data=await get(isPlayer.value?'players':key,args);
        total.value=data.total;
        list=data.players||data.characters||data.items;
      } else {
        const route=({effects:'skills',types:'skills',pools:'gacha-kinds'})[key]||key;
        // The three skill views share one multi-megabyte response.
        if(route==='skills') {
          skillLibrary ??= await get(route);
          source=skillLibrary;
        } else source=await get(route);
        list=source[({effects:'effects',types:'skill_types',pools:'kinds',stars:'stars',stories:'items',items:'items'})[key]||'records'];
        list=list.filter(r=>[r.id,r.name,r.description,r.item_id,r.values?.name,r.kind,r.title,r.group,r.stages?.[0]?.stage]
          .some(v=>v!=null && String(v).toLowerCase().includes(search.toLowerCase())));
        total.value=list.length;
        list=list.slice((page.value-1)*size,page.value*size);
      }
      rows.value=list;
    }
    const id = r=>r.user_id??r.item_id??r.id??r.star_id??r.kind;
    const title = r=>r.name||r.title||r.values?.name||r.user_id||r.stages?.[0]?.stage||
      (area.value==='atlas'?'模型 '+r.id:labels[area.value]+' '+id(r));
    async function reloadDetail() {
      const k=selected.value && id(selected.value);
      skillLibrary=undefined;
      if (area.value==='characters') await refresh();
      await load();
      const row=rows.value.find(r=>id(r)===k);
      if(row) await detail(row);
    }
    async function detail(r) {
      clear();selected.value=r;
      const key=area.value;
      if(key==='characters') return character(r.id);
      if(key==='atlas') {
        previews.value=[r.id];
        note.value=[...r.characters,...r.links].map(c=>'#'+c.id+' '+c.name+' '+(c.usage||'')).join(' · ') || '未关联武将';
      }
      if(key==='items') block('道具 #'+r.item_id,r.values,(_,values)=>send('items',{item_id:r.item_id,values,expected:r.revision}));
      if(['types','skills','specials'].includes(key)) {
        const text=pick(r,['name','description']);
        block('名称与说明',text,(_,v)=>send(key==='types'?'skill-type':key,{id:r.id,kind:r.kind,...v,expected:text}));
      }
      if(['effects','skills','specials'].includes(key)) {
        const effect=source.effects.find(e=>e.id===r.id);
        if(effect) edit('效果参数',effect.kind+'-effect',{id:effect.id,kind:effect.kind},effect);
      }
      if(key==='stories') story(r);
      if(key==='stars') note.value=Object.entries(await get('stars/'+r.star_id)).map(([k,v])=>k+' · '+JSON.stringify(v)).join('  ');
      if(key==='pools') await pool(r.kind);
      if(isPlayer.value) await player(r.user_id);
    }
    async function refresh() {
      versions.value=await get('studio-versions');
      const digest=versions.value.images;
      if(digest && images.value.version!==digest)
        images.value={...await get('image-versions',{v:digest}),version:digest};
    }
    async function character(id) {
      const v=versions.value, r=await get('characters/'+id,{v:v.ids?.[id]||v.detail});
      previews.value=[r.model_id,r.costume_model_id,r.awake_model_id].filter(Boolean);
      const data={...pick(r,['name','collection_no','star_id','attribute','grace_max']),...pick(r.special,specialKeys)};
      ['em_cnat','em_cnat2','em_cnat3','em_cnat4'].forEach((k,i)=>{data['skill_'+(i+1)]=r.skill_ids[k];});
      block('基础信息与技能',data,changes=>{
        const special=pick(changes,specialKeys);
        for(const k of specialKeys) delete changes[k];
        if(Object.keys(special).length) changes.special=special;
        return send('characters',{changes:[{id,expected:r.revision,...changes}]});
      });
      edit('成长数值','character-statistics',{id},{values:r.statistics,revision:r.statistics_revision});
      edit('模型与觉醒','character-initial-values',{id},{values:r.initial_values,revision:r.initial_revision});
      note.value=[r.special.em_spatname,r.special.em_spatinst].filter(Boolean).join(' · ');
    }
    function story(r) {
      if(r.error) {note.value=r.error;return;}
      const stages=[...new Map(r.stages.map(s=>[s.part,{part:s.part,name:s.stage,requires:s.requires}])).values()];
      const actors=Object.fromEntries(r.actors.map(k=>[k,pick(source.actors[k],['model_id','star_id'])]));
      const dialogue={frames:r.frames,layers:r.layers||[],lines:r.dialogue.map(({frame,speaker,text,label=null,style=null})=>
        ({frame,speaker,text,label,style}))};
      block('剧情事件 '+r.id,{stages,actors,dialogue},(changes,v)=>send('stories',{
        event:r.id,expected:source.revision,stages:v.stages,actors:diff(actors,v.actors),dialogue:changes.dialogue||{}
      }),'story');
    }
    async function player(user_id) {
      const t=area.value==='friends'?'friends':tab.value;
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
          if(r.wallet) block('钱包',r.wallet,(_,v)=>send('player',{user_id,changes:{wallet:{...v,expected:r.wallet}}}));
          for(const item of r.items) block(item.name+' #'+item.id,{quantity:item.quantity},(_,v)=>
            send('player',{user_id,changes:{items:[{id:item.id,quantity:v.quantity,expected:item.quantity}]}}));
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
    async function pool(kind) {
      const [config,members]=await Promise.all([get('gacha-config',{kind}),get('gacha-pools',{kind})]);
      roster.value=members.characters;
      note.value=[config.cost,config.empty?'名单为空，保存名单后才可启用':'',kind==='rare_10'?'与普通单抽共用名单':''].filter(Boolean).join(' · ');
      block('卡池设置',config.values,changes=>{
        if(changes.enabled && config.switch_token) {
          if(!confirm('启用将关闭 '+Object.values(config.conflicts).join('、')+'，确认切换？')) throw Error('已取消');
          changes.switch_token=config.switch_token;
        }
        return send('gacha-config',{kind,changes,expected:config.revision});
      });
      block('名单与权重',{entries:members.entries},(_,v)=>send('gacha-pools',{kind,entries:v.entries,revision:members.revision}),'members');
    }
    async function campaign(key) {
      const route=({boost:'chara-boost',calendar:'login-rewards',gifts:'gifts'})[key];
      const r=await get(route,key==='calendar'?{month:month.value}:undefined);
      roster.value=r.characters||[];
      const data=pick(r,['rows','materials']);
      block(labels[key],data,(_,v)=>send(route,{...v,expected:r.revision,...(r.month?{month:r.month}:{})}),key);
    }
    function field(o,k,options,custom) {
      const value=o[k], label=custom||names[k]||k;
      const change=v=>{o[k]=v;stage();};
      let control;
      const long=['description','msg','body','txt','text'].includes(k);
      if(k==='star_id') options={0:'1 星',2:'2 星',3:'3 星',4:'4 星',5:'5 星',6:'6 星',7:'7 星'};
      if(k==='attribute') options=['FLAME','ICE','STORM','HOLY','MAGIC'];
      if(options) control=select(options,value,v=>change(typeof value==='number'?Number(v):v));
      else if(typeof value==='boolean') control=select({1:'是',0:'否'},value?1:0,v=>change(v==='1'));
      else if(['starts','ends','starts_at','ends_at','start_date','end_date'].includes(k)) {
        control=input(value==null?'':new Date(value*1000).toISOString().slice(0,19),
          v=>change(v?Date.parse(v+'Z')/1000:null),{type:'datetime-local',step:1,title:'UTC'});
      } else if(long) control=h('textarea',{value,onInput:e=>change(e.target.value)});
      else if(typeof value==='number'||value===null&&['id','level','amount','grace_max','frame','category','icon','price','stock','atk_rate','anitama','days','chara_id'].includes(k))
        control=input(value,v=>change(v===''?null:Number(v)),{type:'number',step:'any'});
      else control=input(value,v=>change(v));
      return h('label',{key:k,class:long?'wide':'',title:k},[label,control]);
    }
    const fields=(o,omit=[])=>h('div',{class:'pz-fields'},Object.keys(o).filter(k=>!omit.includes(k)).map(k=>field(o,k)));
    const remove=(list,i)=>button('移除',()=>list.splice(i,1),'danger');
    function rosterPicker(add) {
      const q=lookup.value.toLowerCase().trim();
      const options=roster.value.filter(r=>String(r.id).includes(q)||r.name?.toLowerCase().includes(q)).slice(0,12);
      return h('div',[input(lookup.value,v=>lookup.value=v,{placeholder:'搜索武将名称或 ID'}),
        line(...options.map(r=>button('+ '+r.name+' #'+r.id,()=>add(r))))]);
    }
    function members(v) {
      const entries=v.entries, index=new Map(roster.value.map(r=>[r.id,r.name]));
      const sum=entries.reduce((n,e)=>n+Number(e.weight),0);
      return [rosterPicker(r=>{
        if(entries.some(e=>e.id===r.id)){error.value='该武将已在名单中';return;}
        entries.unshift({id:r.id,weight:1});
      }),hint(entries.length+' 人 · 权重合计 '+sum),
        ...entries.map((e,i)=>line(h('span',(index.get(e.id)||'未找到')+' #'+e.id),
          field(e,'weight'),hint(sum?(100*e.weight/sum).toFixed(3)+'%':'—'),remove(entries,i)))];
    }
    function schedule(v) {
      const [year,m]=month.value.split('-').map(Number), count=new Date(Date.UTC(year,m,0)).getUTCDate();
      return [line(button('配置全月',()=>{
        if(!v.rows.length) v.rows=Array.from({length:count},()=>({kind:'',amount:null}));
      },'',!!v.rows.length),button('应用首日到全月',()=>v.rows=v.rows.map(()=>copy(v.rows[0])),'',!v.rows.length),
        button('清空当月',()=>{if(confirm('确认清空奖励？保存后生效。')) v.rows=[];},'danger')),
        ...v.rows.map((r,i)=>line(h('b','第 '+(i+1)+' 天'),field(r,'kind',{'':'选择奖励',...currencies}),field(r,'amount')))];
    }
    function campaigns(v) {
      const rows=v.rows;
      if(area.value==='boost')return [
        rosterPicker(r=>rows.unshift({chara_id:r.id,start_date:null,end_date:null,atk_rate:null,
          normal_stage:false,bigboss_stage:false,survival_stage:false,tough_enemy_stage:false})),
        ...rows.map((r,i)=>h('div',{class:'pz-row'},[fields(r),remove(rows,i)]))];
      return [
        line(...['all','return'].map(kind=>button(kind==='all'?'+ 全员礼包':'+ 回归礼包',()=>
          rows.unshift({id:'',kind,title:'',msg:'',days:kind==='all'?0:null,starts:null,ends:null,rewards:[]})))),
        ...rows.map((r,i)=>h('section',[
          line(h('h3',r.kind==='all'?'全员礼包':'回归礼包'),remove(rows,i)),
          fields(r,['kind','rewards',...(r.kind==='all'?['days']:['title','msg'])]),
          line(...Object.entries(r.kind==='all'?rewards:{item:'道具'}).map(([kind,label])=>
            button('+ '+label,()=>r.rewards.push({kind,id:currencies[kind]?0:null,amount:null,level:kind==='character'?null:0})))),
          ...r.rewards.map((item,j)=>line(h('b',rewards[item.kind]),field(item,'amount'),
            !currencies[item.kind]&&field(item,'id'),item.kind==='character'&&field(item,'level'),remove(r.rewards,j)))])),
        h('h3','进化素材'),button('+ 素材',()=>v.materials.push({id:null,category:null,icon:null,price:null,anitama:null,name:'',description:''})),
        ...v.materials.map((r,i)=>h('div',{class:'pz-row'},[fields(r),remove(v.materials,i)]))];
    }
    function formation(v,choices) {
      const options={'':'空槽'};
      for(const c of choices) options[c.id+':'+c.sn]=(c.name||c.id)+' · '+c.sn;
      return [field(v,'equip_tbl_id'),...v.tables.map(t=>line(h('b','队伍 '+t.tblId),
        ...t.slotList.map((slot,i)=>select(options,slot?slot.id+':'+slot.sn:'',value=>{
          const [id,sn]=value.split(':').map(Number);
          t.slotList[i]=value?{id,sn}:null;stage();
        }))))];
    }
    function renderBlock(b) {
      const v=b.data;
      let content;
      switch(b.mode) {
        case 'members': content=members(v);break;
        case 'calendar':content=schedule(v);break;
        case 'gifts':case 'boost':content=campaigns(v);break;
        case 'formation':content=formation(v,b.choices);break;
        case 'read':content=v.list.length?v.list.map(row=>hint(Object.entries(row).map(([k,x])=>k+' '+x).join(' · '))):[hint('暂无记录')];break;
        case 'withdraw':content=[hint(v.deadline),button('撤销删号申请',()=>navigate(async()=>{
          if(confirm('确认撤销该玩家的删号申请？')){
            await send('player-withdraw-deletion',{user_id:selected.value.user_id,expected:v.deadline});await reloadDetail();
          }
        }))];break;
        case 'pager':return pager(subpage.value,b.pages,n=>navigate(()=>{subpage.value=n;return detail(selected.value);}));
        case 'story':content=[
          ...v.stages.map(s=>line(h('span','关卡 '+s.part),field(s,'name'),hint('前置 '+s.requires.join('、')))),
          ...Object.entries(v.actors).map(([k,a])=>line(h('b',source.actors[k].name+' #'+k),fields(a))),
          field(v.dialogue,'frames'),
          ...v.dialogue.lines.map((r,i)=>h('div',{class:'pz-row'},[line(field(r,'frame'),field(r,'speaker'),field(r,'label'),
            remove(v.dialogue.lines,i)),field(r,'text')])),
          button('+ 对白',()=>v.dialogue.lines.push({frame:null,speaker:-1,text:'',label:null,style:null})),
          h('details',[h('summary','时间轴与图层'),h('textarea',{style:'width:100%;min-height:240px',
            value:JSON.stringify(v.dialogue.layers,null,2),onChange:e=>{
              try{const layers=JSON.parse(e.target.value);if(!Array.isArray(layers)) throw Error();v.dialogue.layers=layers;error.value='';}
              catch{error.value='图层格式有误，未应用';}
            }})])];break;
        default:content=[fields(v)];
      }
      return h('section',[line(h('h3',b.title),dirty(b)&&hint('待保存')),...content]);
    }
    const pager=(n,count,go)=>count>1?line(button('上一页',()=>go(n-1),'',n<=1),hint(n+' / '+count),
      button('下一页',()=>go(n+1),'',n>=count)):null;
    const search=()=>navigate(()=>{page.value=1;return load();});
    function newPool() {
      const options={stepup:'独立特赏',gold:'金券',silver:'银券',black:'黑券',wonder:'神符',rare:'普通常驻单抽',
        rare_10:'普通常驻十连',absolute:'必得',sengoku:'战国',sengoku10:'战国十连',limited_friend:'限定好友',
        friend:'好友',box:'活动箱',boss:'指定首领',medal:'幻玉',tough_medal:'强敌幻玉',paid:'普通订单'};
      for(const r of source.kinds||[]) if(r.kind!=='stepup') delete options[r.kind];
      return line(select(options,poolKind.value,v=>poolKind.value=v),
        input(poolName.value,v=>poolName.value=v,{placeholder:'新卡池名称'}),
        button('新建卡池',()=>navigate(async()=>{
          await send('gacha-kinds',{kind:poolKind.value,title:poolName.value.trim()});
          poolName.value='';poolKind.value='stepup';query.value='';page.value=1;await load();
        }),'',!poolName.value.trim()));
    }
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
        pager(page.value,Math.ceil(total.value/size),n=>navigate(()=>{page.value=n;return load();})),
        ...rows.value.map(r=>button([
          area.value==='characters'?photo(images.value.characters?.[r.id],'avatar'):area.value==='atlas'?photo(r.id,'avatar'):null,
          h('span',[title(r),h('small',['#'+id(r),r.star_level?'★ '+r.star_level:'',r.collection_no?'图鉴 '+r.collection_no:'',
            r.enabled===true?'已启用':r.enabled===false?'已关闭':'',r.character_id?'初始武将 '+r.character_id:''].filter(Boolean).join(' · '))])
        ],()=>navigate(()=>{subpage.value=1;return detail(r);}),selected.value===r?'active':''))]);
    }
    function main() {
      const r=selected.value;
      if(!r&&!single.value) return hint(rows.value.length?'选择左侧记录查看详情。':'没有匹配的记录');
      return h('div',{class:'pz-main',key:area.value+id(r||{})+tab.value},[
        r&&line(h('h2',title(r)+' · '+id(r)),area.value==='pools'&&button('删除卡池',()=>navigate(async()=>{
          if(!confirm('永久删除卡池 '+r.title+' ('+r.kind+')？'))return;
          await send('gacha-kinds',{delete:r.kind});await load();
        }),'danger')),
        area.value==='players'&&line(...Object.entries(tabs).map(([k,label])=>button(label,
          ()=>navigate(()=>{tab.value=k;subpage.value=1;return detail(r);}),tab.value===k?'active':''))),
        note.value&&hint(note.value),
        previews.value.length>0&&line(...previews.value.map(model=>h('div',[photo(model,'portrait'),hint('模型 '+model)]))),
        ...blocks.value.map(renderBlock)
      ]);
    }
    function prevent(e){if(pending()){e.preventDefault();e.returnValue='';}}
    const activate=()=>{
      if(document.hidden) skillLibrary=undefined;
      else if(!pending()&&!busy.value&&access.value!=='guest') refresh().catch(()=>{});
    };
    onMounted(()=>run(async()=>{
      access.value=(await api.get('/pazuani/access')).data.access;
      if(access.value==='guest'){error.value='此账号未获得游戏管理权限。';return;}
      await refresh();
      await load();
      window.addEventListener('beforeunload',prevent);
      document.addEventListener('visibilitychange',activate);
    }));
    onBeforeUnmount(()=>{
      clearTimeout(timer);
      window.removeEventListener('beforeunload',prevent);
      document.removeEventListener('visibilitychange',activate);
    });
    const nav=(name,links)=>line(h('small',name),...Object.entries(links).map(([k,label])=>
      button(label,()=>navigate(()=>{area.value=k;query.value='';page.value=1;return load();}),area.value===k?'active':'')));
    return ()=>h(resolveComponent('private-view'),{title:'游戏管理'},{
      default:()=>h('div',{class:'pz'},[
        h('style',css),
        h('fieldset',{disabled:busy.value},[
          h('div',{class:'pz-nav'},[nav('内容',library),admin.value&&nav('运营',operations),admin.value&&nav('玩家',people)]),
          line(h('h2',labels[area.value]),
            area.value==='calendar'&&input(month.value,v=>{if(v)navigate(()=>{month.value=v;return load();});},{type:'month'}),
            h('a',{href:'/pazuani/catalog',target:'_blank',rel:'noopener'},'公开图鉴 ↗'),
            button('刷新',()=>navigate(async()=>{await refresh();await reloadDetail();})),
            button('保存修改',saveAll,'primary',!pending())),
          h('div',{class:'pz-state '+(error.value?'error':''),role:'status'},
            busy.value?'处理中…':error.value||(pending()?(area.value==='players'?'待保存 · 切换前自动提交':'待保存'):status.value)),
          area.value==='pools'&&newPool(),
          single.value?main():h('div',{class:'pz-grid'},[list(),main()])
        ])
      ])
    });
  }
};
export default { id:'pazuani',name:'游戏管理',icon:'sports_esports',routes:[{path:'',component:Studio}] };
