"use strict";
if (new URLSearchParams(location.search).get("kiosk")==="1") document.documentElement.classList.add("kiosk");
const app = document.querySelector("#app"), toast = document.querySelector("#toast");
const $ = id => document.getElementById(id);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => "&#"+c.charCodeAt(0)+";");
const icon = id => `<svg class="icon" aria-hidden="true"><use href="/icons.svg#${id}"/></svg>`;
const num = n => n == null ? "待评估" : n.toFixed(4)+"%";
const names = ["当日进度","技术面试准备","贝斯演奏"];
const accents = ["var(--mint)","var(--gold)","var(--blue)"];
const modules = ["刷题准备","面试准备","面经准备","简历准备","模拟面试","概念准备"];
const stages = ["未记","已尝试","提示后完成","独立通过","隔天独立复测通过"];
const strings = ["节奏律动","音色制音","左右手技术","听音扒谱","完整演奏与合奏"];
const levels = ["尚未完成","慢速片段","稳定片段","慢速全曲","原速全曲","多次原速稳定完成"];
const criteria = ["跟节拍器保持时值与重音稳定","控制杂音、音头与延音","换弦、换把和双手同步","自行扒出贝斯声部，再核对音高与节奏","与伴奏或乐队稳定配合，保持完整结构"];
const fields = ["study","bass"];
const uuid = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), x=>x.toString(16).padStart(2,"0")).join("");
const localDay = () => new Intl.DateTimeFormat("sv-SE",{timeZone:"Asia/Shanghai",year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date());
function advanceCache() {
  const day=localDay();
  if(!offline||!data||day<=data.date)return false;
  data={...data,date:day,day:{study:0,bass:0,out:false},dayCount:0,dayPassed:0,
    scores:[0,...data.scores.slice(1)]};
  return true;
}
const timeText = t => t ? new Date(t).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false}) : "暂无";
function notice(msg) {
  clearTimeout(notice.timer);
  toast.hidden=false;
  toast.textContent=msg;
  notice.timer=setTimeout(()=>toast.hidden=true,4200);
}
function button(action,content,cls="",label="") {
  return `<button type="button" data-action="${esc(action)}" class="${cls}" ${label?'title="'+esc(label)+'" aria-label="'+esc(label)+'"':""}>${content}</button>`;
}
const tool = (action,img,label)=>button(action,icon(img),"square",label);
const row = (action,text,end="",sub="")=>button(action,`<span>${esc(text)}${sub?'<small>'+esc(sub)+'</small>':""}</span><b>${esc(end)}</b>${icon("ChevronRight")}`,"nav");
const check = (id,title,on=false)=>`<label class="terms"><input type="checkbox" id="${id}" ${on?"checked":""}>${esc(title)}</label>`;
const input = (id,title,value="",attrs="")=>`<label>${esc(title)}<input id="${id}" value="${esc(value)}" ${attrs}></label>`;
const numeric = (id,title,v,min=0,max=1440)=>input(id,title,v,`type="number" min="${min}" max="${max}" required`);
const save = (text="保存")=>`<button type="submit" class="primary full">${text}</button>`;
const opts = (arr,value,offset=0)=>arr.map((text,i)=>`<option value="${i+offset}" ${i+offset===value?"selected":""}>${esc(text)}</option>`).join("");
const choose = (id,title,arr,v,off=0)=>`<label>${title}<select id="${id}">${opts(arr,v,off)}</select></label>`;
const tracks = (v)=>`<span class="track ${v==null?'unknown':''}"><i style="width:${v||0}%"></i></span>`;
const percent = v=>`<span class="percent ${v==null?'empty':''}">${v==null?"未评估":num(v)}</span>`;
const hero = (n,label)=>`<div class="hero">${percent(n)}<small>${esc(label)}</small></div>`;
const tabs = (items,idx)=>`<div class="tabs">${items.map(([key,label],i)=>`<button type="button" data-action="${key}" aria-pressed="${idx===i}">${label}</button>`).join("")}</div>`;
let data, queue=[], failed="", lastSync="", offline=false, locked=false, source="", ns="";
let stack=["home"], current=()=>stack.at(-1), boundRevision=0, formDate, dayMode=0;
function go(route,replace=false) {
  if(replace) stack.pop();
  stack.push(route);
  render();
}
function back() {
  if(stack.length>1) stack.pop();
  render();
}
function status() {
  return failed ? "登记失败" : queue.length ? "待同步 "+queue.length : offline ? "离线缓存" : "已同步";
}
function header(title,extra="") {
  return `<header><div class="head">${button("back",icon("ArrowLeft"),"square back","返回")}<h1>${data.demo?"示例 · ":""}${esc(title)}</h1></div><div class="tools">${extra}${current()==="sync"?"":tool("sync",offline||failed?"CloudOff":queue.length?"RefreshCw":"CloudCheck",status())}</div></header>`;
}
function home() {
  const d=data.date, weekday="日一二三四五六"[new Date(d+"T12:00:00+08:00").getUTCDay()];
  return `<header><div class="date">${icon("CalendarDays")}${data.demo?"示例 ": ""}${d.replaceAll("-"," / ")} <small>周${weekday}</small></div>${button("radar:0",icon("Hexagon")+"六维图","radar-link")}</header>`+
    names.map((name,i)=>`<button class="bar" style="--accent:${accents[i]}" data-action="${["day","google","bass"][i]}"><span class="row"><span class="inline"><span class="mark">${icon(["SunMedium","ListChecks","Guitar"][i])}</span>${name}</span><span class="reading">${percent(data.scores[i])}${icon("ChevronRight")}</span></span>${tracks(data.scores[i])}</button>`).join("");
}
function stepper(id,value,step) {
  return `<div class="stepper">${tool("step:"+id+":-1","Minus","减一分钟")}<input aria-label="${id==="bass"?"贝斯":"刷题"}分钟" type="number" min="0" max="1440" id="${id}" value="${value}">${tool("step:"+id+":1","Plus","加一分钟")}${button("step:"+id+":"+step,"+"+step)}</div>`;
}
function daily() {
  const t=data.day;
  return header(names[0],tool("history","History","历史与撤销")+tool("config","Settings2","参数设置"))+
    hero(data.scores[0],`已练 ${data.dayCount} 题 · 独立 ${data.dayPassed} 题`)+
    tabs([["mode:0","新增分钟"],["mode:1","更正当天总量"]],dayMode)+
    fields.map((k,i)=>`<div class="line"><span>${["刷题","贝斯"][i]} <small>${t[k]} / ${data.config.minutes[i]} 分</small></span>${stepper(k,dayMode?t[k]:0,i?10:5)}${button("minutes:"+k,"保存","primary")}</div>`).join("")+
    `<div class="line">出门${button("outside",t.out?icon("CircleCheck")+" 已出门":"登记出门",t.out?"flat":"")}</div>`+
    row("life","运动与出门",data.outings[0]+" / 7 天","近 30 天出门 "+data.outings[1]+" 天")+
    row("resources:B","阅读书单",data.reading.join(" / ")+" 本")+
    row("practice","登记题目与表现")+row("sync",status(),queue.length?"待同步 "+queue.length:"",timeText(lastSync));
}
const entries = ()=>Object.entries(data.questions);
const list = items=>items.map(([key,q])=>row("practice:"+key,q.name,q.pending?"待核对":q.stage?stages[q.stage]:"",q.number?"#"+q.number:"")).join("")||"<p>暂无记录</p>";
function google() {
  const done=entries().filter(([,q])=>q.stage||q.pending);
  const pending=done.filter(([,q])=>q.pending);
  return header(names[1],tool("history","History","历史与撤销")+tool("config","Settings2","参数设置"))+
    hero(data.scores[1],`独立通过 ${data.passed} / ${data.config.questions} 题`)+
    `<div class="pair">${button("practice",icon("Plus")+" 登记练习","primary")}${button("library",icon("Search")+" 题库与复习")}</div>`+
    (pending.length?row("pending","历史阶段待核对",pending.length):"")+
    modules.map((m,i)=>row(i?"check:"+i:"library",m+" · "+data.config.google[i]+"%",num(data.modules[i]))).join("")+
    "<p>按个人目标准备，未完成项暂不计分。</p>";
}
function checklist(i) {
  return header(modules[i])+hero(data.modules[i],`${data.checks[i].filter(Boolean).length} / ${data.labels[i].length} 项`)+
    (i===5?"<p>掌握标准为无提示讲清并通过自测。</p>":i===1?"<p>面试准备材料</p>":i===4?"<p>实际限时演练</p>":"")+
    data.labels[i].map((t,j)=>check("check-"+i+"-"+j,t,data.checks[i][j])).join("");
}
function library(mode="all") {
  const qs=entries(), pool=qs.filter(([,q])=> mode==="review"?q.review:mode==="pending"?q.pending:mode==="unassigned"?q.topic===-1:true);
  return header(({review:"复习队列",pending:"历史待核对",unassigned:"待分类"})[mode]||"练习题库",tool("practice","Plus","登记练习"))+
    `<input id="filter" aria-label="检索题库" placeholder="题名、标签或已核对的题号">
    <div class="chips">${button("review","复习 "+qs.filter(([,q])=>q.review).length)}${button("unassigned","待分类 "+qs.filter(([,q])=>q.topic===-1).length)}${button("pending","待核对 "+qs.filter(([,q])=>q.pending).length)}</div>
    <p>候选题名 ${qs.filter(([,q])=>q.candidate).length} · 已核对题号 ${qs.filter(([,q])=>q.number).length} · 已练 ${qs.filter(([,q])=>q.stage).length}</p>
    <div id="list">${list(pool.sort((a,b)=>b[1].stage-a[1].stage))}</div>`;
}
const clean = s=>s.replace(/[\u200b-\u200d\ufeff]/g,"").trim().toLowerCase().replace(/\s+/g," ").replace(/^closet in sorted array$/,"closest in sorted array").replace(/^max product of cutting a rope$/,"max product of cutting rope");
const hint = n=>[/数组|二分|排序|binary search|sort|array/i,/链表|队列|栈|linked list|queue|stack/i,/树|堆|图|拓扑|tree|graph|heap|bfs|top k/i,/哈希|滑窗|字符串|string|hash/i,/回溯|递归|子集|排列|subsets|permutations|backtrack/i,/动态规划|背包|\bdp\b/i].findIndex(r=>r.test(n));
const topicSelect = v=>choose("topic","计分主主题",["待分类",...data.topics.map(x=>x.name)],v,-1);
const match = s=>entries().find(([,q])=>clean(q.name)===clean(s)||(q.number&&clean(q.number)===clean(s)))||[];
function practice(key) {
  const q=data.questions[key];
  return header(q?"登记练习":"添加练习",tool("library","Search","查找题名"))+
    `<form id="practice">
    <input id="name" aria-label="题名或已核对题号" placeholder="题名或已核对题号" required maxlength="120" autocomplete="off" list="bank" value="${esc(q?.name)}" ${q?"readonly":""}>
    <datalist id="bank">${entries().map(([,x])=>'<option value="'+esc(x.name)+'"></option>').join("")}</datalist>
    <div id="previous"></div>
    <label>本次表现<select id="stage">${opts(stages.slice(1),1,1)}</select></label>
    <div id="verify" hidden>${check("verified","无提示独立实现、过测，能解释复杂度和边界")}</div>
    <div class="row"><small>新增分钟 · 已记填 0</small>${stepper("minutes",0,5)}</div>
    ${topicSelect(q?.topic??-1)}
    ${check("mistake","本次失误，加入复习队列")}
    <details><summary>日期与跨设备练习 ID</summary>${input("when","练习日期",data.date,'required type="date" max="'+data.date+'"')}${input("pid","同一次练习沿用原 ID","",'maxlength="96"')}</details>${save("保存练习")}</form>
    ${q?row("assign:"+key,"更正主题、绑定题号或合并")+row("history:"+key,"更正阶段与撤销"):""}`;
}
function previous(fill=true) {
  const n=$("name").value, [key,q]=match(n);
  if(fill) $("topic").value=q?.topic??hint(n);
  const label=q?.pending?"旧快照 · "+stages[q.pending]+"待核对":q?.stage?"最高 · "+stages[q.stage]+" · "+q.attempts+" 次":q?"候选题 · 未练":"自定义题 · 请核对映射";
  $("previous").innerHTML=`<small>${esc(label)}${q?.first?" · 首过 "+q.first:""}</small>`;
  $("stage").options[3].disabled=!q?.first||$("when").value<=q.first;
  if($("stage").selectedOptions[0]?.disabled) $("stage").value=1;
  $("verify").hidden=+$("stage").value<3;
}
function assign(key) {
  const q=data.questions[key];
  return header("题目归属")+ `<h3>${esc(q.name)}</h3><form id="assign">${topicSelect(q.topic)}
    ${input("number","核对后的正式题号",q.number,'maxlength="40"')}${input("tags","检索标签（逗号分隔）",q.tags.join(", "))}
    <p>本地编号 · ${esc(key)}</p>${save("保存归属")}</form>`+
    (q.candidate?"":`<form id="merge"><label>映射到已有题<select id="into"><option value="">选择同一道题</option>${entries().filter(([k])=>k!==key).map(([k,x])=>'<option value="'+esc(k)+'">'+esc(x.name)+'</option>').join("")}</select></label>${save("合并练习历史")}</form>`);
}
function music() {
  const c=data.config;
  return header(names[2],tool("history","History","复测记录"))+hero(data.scores[2],"个人目标 · 独立完整演奏")+
    row("resources:C","教材 · "+c.mix[0]+"%",num(data.bassParts[0]),c.courses.length+" 本目标教材")+
    row("resources:S","目标曲 · "+c.mix[1]+"%",c.tracks.length?num(data.bassParts[1]):"曲库待确认",c.tracks.length?data.completedTracks+" / "+c.tracks.length+" 首达标":"")+
    `<h2>演奏能力 · ${c.mix[2]}% · ${num(data.bassParts[2])}</h2>`+
    row("song",c.song||"设定目标曲与完整录音",c.bpm?c.bpm+" BPM":"",c.recording)+
    strings.map((s,i)=>row("rate:"+i,s+" · "+c.bass[i]+"%",data.levels[i]==null?"未评估":data.levels[i]+" 级",data.evidence[i])).join("")+
    row("config","权重和目标");
}
const shelves={C:"贝斯教材",S:"独立演奏曲库",B:"阅读书单"};
function resources(k) {
  const items=Object.values(data.resources).filter(r=>r.code.startsWith(k)).sort((a,b)=>a.code.localeCompare(b.code));
  const keys=k==="C"?data.config.courses:data.config.tracks;
  const title=k==="B"?"已读 "+data.reading.join(" / ")+" 本":k==="C"?"目标教材 · 各本等权":"目标曲 · 独立、原速、稳定完成全曲";
  return header(shelves[k],tool("new:"+k,"Plus","新增"))+`<p>${esc(title)}</p>`+
    (k==="B"?"":row("targets:"+k,"目标清单",keys.length?keys.length+" 项":"待确认"))+
    (items.map(r=>row("edit:"+r.code,r.title||r.code,k==="C"?(r.total?r.done+" / "+r.total:"待核对单元"):r.done?(k==="B"?"已读":"已达标"):(k==="B"?"未读完":"未达标"),
      r.code+(k==="B"?"":keys.includes(r.code)?" · 目标":" · 拓展"))).join("")||"<p>暂无记录</p>");
}
function resourceForm(code) {
  const k=code[0], r=data.resources[code];
  let n=1;
  while(data.resources[k+String(n).padStart(3,"0")])n++;
  const next=k+String(n).padStart(3,"0");
  return header(shelves[k])+`<form id="resource">
    ${input("code","稳定编号",r?.code||next,r?"readonly":'required pattern="'+k+'[0-9]{3,5}"')}
    ${input("title","名称（仅派端保存）",r?.title||"",'maxlength="90"')}
    ${k==="C"?numeric("total","核对后的总单元",r?.total||"",1,9999)+numeric("done","已独立完成单元",r?.done||0,0,9999):check("done",k==="B"?"已读完":"已独立按原速稳定完成全曲",!!r?.done)}
    ${save()}</form>`;
}
function targets(k) {
  const group=k==="C"?"courses":"tracks", selected=data.config[group];
  const codes=[...new Set([...selected,...Object.keys(data.resources).filter(c=>c[0]===k)])];
  return header("目标清单")+`<p>${k==="C"?"目标教材 · 各本等权":"目标曲目 · 各曲等权"}</p>`+
    (codes.length?`<form id="targets">${codes.map(code=>check(code,code+" "+(data.resources[code]?.title||""),selected.includes(code))).join("")}${save("确认清单并保留旧版本")}</form>`:"<p>尚未添加曲目</p>")+
    row("new:"+k,"新增"+shelves[k]);
}
function life() {
  const recent=Object.keys(data.days).filter(d=>data.days[d].out).sort().reverse();
  return header("运动与出门")+ `<div class="line">出门天数<b>近 7 天 ${data.outings[0]} · 近 30 天 ${data.outings[1]}</b></div>
    <details><summary>出门日期 · ${recent.length} 天</summary><p>${recent.join(" · ")}</p></details>`+
    row("axis:3","运动目标",data.config.fitness?num(data.personal[3].value):"暂未设定")+
    `<form id="sport"><div class="pair">${choose("activity","项目",Object.values(data.sportsLabels),0)}${choose("unit","单位",Object.values(data.units),1)}</div>
    ${input("amount","本次实测","","required type=number step=any min=0")}${save("登记运动")}</form>`+
    data.sports.slice().reverse().map(s=>`<div class="line">${s.date} · ${data.sportsLabels[s.activity]}<b>${s.actual} ${data.units[s.unit]}</b></div>`).join("");
}
function jlpt() {
  const a=data.exam;
  const type=r=>r.official?(r.passed?"正式合格":"正式未合格"):(r.passed?"模拟达标":"模拟未达标");
  return header("日语 N2")+hero(data.personal[4].value,a?type(a)+" · "+a.scores.reduce((s,x)=>s+x,0)+" / 180":"尚无成套成绩")+
    `<p>达标参考 · 总分 ≥ 90，语言知识、阅读、听力各 ≥ 19</p><form id="jlpt">${["语言知识","阅读","听力"].map((name,i)=>numeric("n"+i,name+" / 60","",0,60)).join("")}
    ${check("official","正式成绩单")}${save("登记本次成绩")}</form>`+
    data.exams.slice().reverse().map(r=>`<div class="line">${r.date} · ${type(r)}<b>${r.scores.join(" / ")}</b></div>`).join("");
}
function rating(i) {
  return header(strings[i])+`<p>${criteria[i]}</p><form id="rate">
    ${choose("level","演奏等级",["未评估",...levels.map((l,j)=>j+" · "+l)],data.levels[i]??-1,-1)}
    ${input("evidence","复测证据摘要",data.evidence[i],'maxlength="240"')}${save("保存评估")}</form>`;
}
function song() {
  const c=data.config;
  return header("演奏目标")+`<form id="song">${input("songName","目标曲",c.song,'maxlength="180"')}${numeric("bpm","原速 BPM",c.bpm,0,1000)}${input("recording","完整录音标准或编号",c.recording,'maxlength="180"')}${save()}</form>`;
}

function chart(rows,personal) {
  const pt=(i,r)=>[116+Math.sin(i*Math.PI/3)*r,116-Math.cos(i*Math.PI/3)*r];
  const vertices=f=>rows.map((r,i)=>pt(i,f(r)).join(",")).join(" ");
  const short=["数组","链表","树图","哈希","回溯","DP"];
  const measured=rows.filter(x=>x.value!=null).length;
  let s='<svg class="radar" viewBox="0 0 232 232" role="img" aria-label="六维图，每圈 20%" text-anchor="middle" font-size="14">';
  for(let i=5;i>0;i--) s+=`<polygon points="${vertices(()=>i*16)}" stroke="#46505a" fill="${i%2?"#212730":"#191f27"}"/>`;
  rows.forEach((r,i)=>{
    const [x,y]=pt(i,80),[a,b]=pt(i,103);
    s+=`<path d="M116 116L${x} ${y}" stroke="#45515a"/><text x="${a}" y="${b+5}" fill="${r.value==null?"#adb7c3":"#f1f5fa"}">${esc(personal?Array.from(r.name).slice(0,2).join(""):short[i])}</text>`;
  });
  if(measured===6) s+=`<polygon class="area" points="${vertices(r=>r.value*.8)}" fill="var(--accent)" fill-opacity=".24" stroke="var(--accent)" stroke-width="2"/>`;
  rows.forEach((r,i)=>{
    if(r.value==null)return;
    const [x,y]=pt(i,r.value*.8);
    if(measured!==6) s+=`<path d="M116 116L${x} ${y}" stroke="var(--accent)" stroke-width="3"/>`;
    s+=`<circle cx="${x}" cy="${y}" r="4" stroke="#161a22" fill="var(--accent)"/>`;
  });
  if(!measured) s+='<rect x="77" y="102" width="78" height="28" rx="6" fill="#101317"/><text x="116" y="121" fill="#bec9d5">待评估</text>';
  return s+"</svg>";
}
function radar(p) {
  const rows=p?data.personal:data.topics;
  return `<header class="radar-head">${button("back",icon("ArrowLeft"),"square back","返回")}${tabs([["radar:0","题型掌握"],["radar:1","个人成长"]],p)}${tool(p?"config":"practice",p?"Settings2":"Plus",p?"参数设置":"登记练习")}</header>
    <div class="radar-grid">${chart(rows,p)}<div>
      <div class="metric sub"><span>${p?"目标":"主题"}</span><span>${p?"记录":"独立 / 已练"}</span><span>${p?"进度":"掌握度"}</span></div>
      ${rows.map((r,i)=>button((p?"axis:":"topic:")+i,`<span>${esc(r.name)}</span><span>${p?(r.goal==null?"待定":(r.done??"·")+"/"+r.goal):r.passed+" / "+r.n}</span><b class="num">${num(r.value)}</b>`,"metric")).join("")}
    </div></div>`;
}
function topic(i) {
  const t=data.topics[i], pool=entries().filter(([,q])=>q.topic===i);
  const done=pool.filter(([,q])=>q.stage).sort((a,b)=>a[1].stage-b[1].stage);
  return header(t.name,tool("practice","Plus","登记练习"))+hero(t.value,"已练题掌握度")+
    '<div class="stats">'+["已练","独立通过","隔天复测"].map((s,j)=>`<span><strong>${[t.n,t.passed,t.retested][j]}</strong><small>${s}</small></span>`).join("")+"</div>"+
    `<div class="line"><small>覆盖率 · ${t.n} / ${t.total}</small><b>${num(t.coverage)}</b></div>
    <details><summary>未练题 · ${t.total-t.n}</summary>${list(pool.filter(([,q])=>!q.stage))}</details>`+
    (done.length?list(done):"");
}
function axis(i) {
  const a=data.personal[i];
  if(i===4&&data.config.jlpt)return jlpt();
  if(i===3||i===4) {
    const g=data.config.goals[i-3];
    const unset=i===3&&!data.config.fitness;
    return header(a.name)+hero(a.value,unset?"目标待定":g.note)+(i===3?row("life","运动与出门",data.sports.length+" 次运动"):"")+`<form id="goal">
      ${input("actual","实测值 · "+g.unit+"（留空为待评估）",a.done,'type="number" min="0" step="any"')}
      <details ${unset?"open":""}><summary>个人目标 · ${unset?"待定":g.goal+" "+esc(g.unit)}</summary>
        ${input("dimension","名称",g.name,'required maxlength="5"')}${input("criterion","达标标准",unset?"":g.note,'required maxlength="80"')}
        <div class="pair">${input("unit","单位",unset?"":g.unit,'required maxlength="6"')}${input("target","目标",unset?"":g.goal,'type="number" step="any" min="0.0001" required')}</div>
      </details>${save("保存目标与实测值")}</form>`;
  }
  const why=["独立通过的不同题数","面试材料和模拟面试的完成项","已评估能力项 · 教材、曲库与能力加权","","","累计有练习时长或出门的日期"][i];
  return header(a.name)+hero(a.value,why)+`<h2>${a.done??0} / ${a.goal}</h2>`+
    (i===1?row("check:1","面试准备",num(data.modules[1]))+row("check:4","模拟面试",num(data.modules[4])):row(i===0?"library":i===2?"bass":"day","查看记录"))+
    row("config","调整目标")+(i===5?dailyHistory():"");
}
const dailyHistory=()=>Object.entries(data.days).sort().reverse().map(([k,d])=>`<div class="line"><b>${k}</b><small>刷题 ${d.study} 分 · 贝斯 ${d.bass} 分${d.out?" · 出门":""}</small></div>`).join("");
const cfgLabels = {minutes:["启动目标（分钟）",["刷题","贝斯"]],daily:["当日权重比例",["刷题","贝斯","出门"]],google:["面试 权重（合计 100）",modules],bass:["演奏权重（合计 100）",strings],credits:["阶段分（百分制）",stages]};
cfgLabels.mix=["贝斯总权重（合计 100）",["教材","目标曲","演奏能力"]];
function config() {
  const c=data.config;
  return header("参数与版本")+row("versions","历史版本","v"+data.versions.length)+
    `<p>按上海时间分日 · 每次修改都会保留旧版本</p><form id="config">
      <div class="split">${["questions","independent","expression","actions"].map((k,i)=>numeric(k,["刷题准备题数","算法独立题数","表达目标项数","累计行动日"][i],c[k],1,100000)).join("")}</div>
      ${Object.entries(cfgLabels).map(([k,[label,items]])=>`<details><summary>${label}<small>${c[k].join(" / ")}</small></summary><div class="split">${items.map((t,i)=>numeric(k+i,t,c[k][i],k==="minutes"?1:0,k==="minutes"?1440:100)).join("")}</div></details>`).join("")}
      ${save("保存新版本")}</form>`+row("sync","同步与历史快照");
}
function versions() {
  return header("配置历史")+data.versions.map((v,i)=>{
    const c=v.config;
    return `<details><summary>v${i+1} · ${data.versionDates?.[v.id]||data.history.find(h=>h.id===v.id)?.date||"初始"}</summary>
      ${Object.entries(cfgLabels).filter(([k])=>c[k]).map(([k,[name]])=>"<p>"+name+" · "+c[k].join(" / ")+"</p>").join("")}
      ${c.courses?"<p>教材 "+esc(c.courses.join("、"))+" · 曲库 "+esc(c.tracks.join("、")||"待确认")+"</p>":""}
      <p>刷题、独立、表达、行动 · ${[c.questions,c.independent,c.expression,c.actions].join(" / ")}</p>
      <p>${esc(c.song)} ${c.bpm} BPM · ${esc(c.recording)}</p>
      ${c.goals.map(g=>"<p>"+esc(g.name+" · "+g.note+" · "+g.goal+g.unit)+"</p>").join("")}</details>`;
  }).reverse().join("");
}
function describe(e) {
  const d=e.data;
  switch(e.kind){
    case "practice":return d.name+" · "+stages[e.stage]+" · "+e.minutes+" 分";
    case "correct":return "更正练习 · "+stages[e.stage]+" · "+e.minutes+" 分";
    case "assign":return d.name+" · 更正归属";
    case "minutes":return (d.activity==="study"?"刷题":"贝斯")+(d.mode==="add"?" +":" 总计 ")+e.minutes+" 分";
    case "check":return data.labels[d.module][d.item]+(d.value?" · 完成":" · 未完成");
    case "bass":return strings[d.index]+" · "+(d.level==null?"未评估":d.level+" 级")+" "+(d.evidence||"");
    case "outside":return d.value?"出门":"取消出门";
    case "sport":return data.sportsLabels[d.activity]+" · "+d.actual+" "+data.units[d.unit];
    case "tracklist":return "更新目标曲单 · "+d.tracks.length+" 首";
    case "resource":return d.code+" · "+(d.title||"")+" "+d.done+" / "+(d.total||1);
    case "n2":return "N2 "+(d.official?"正式":"模拟")+" · "+d.scores.join(" / ");
    case "goal":return (d.goal?.name||"实测")+" · "+(d.actual??"未评估");
    case "config":return "调整目标与权重";
    case "merge":return "合并题目映射";
    case "snapshot":return "历史快照导入";
    case "undo":return "撤销记录 · "+d.target.slice(0,8);
  }
}
let older=[],cursor=0,historyKey="",loadingHistory=false;
function resetHistory(key=""){
  older=[];
  historyKey=key;
  cursor=data.before||0;
}
function findEvent(id){
  return data.history.find(e=>e.id===id)||older.find(e=>e.id===id);
}
async function moreHistory(){
  if(!cursor||loadingHistory)return;
  const stamp=data.revision, key=historyKey, before=cursor;
  loadingHistory=true;
  try{
    const params=new URLSearchParams({revision:stamp,before,question:key});
    const page=await api("history?"+params);
    if(!data||page.store!==data.store||page.revision!==data.revision||
       historyKey!==key||cursor!==before||current().split(":")[0]!=="history")return;
    older=page.history.concat(older);
    cursor=page.before;
    render(true);
  }catch(e){
    if(e.status===401)return pairScreen();
    if(e.status===409){notice("历史已更新，请重新查看");await poll(true);}
    else notice("暂时无法读取更早记录，请重试");
  }finally{loadingHistory=false;}
}
function correction(id) {
  const e=findEvent(id);
  if(!e)return header("记录不可用");
  return header("更正表现与用时")+`<form id="correct"><h3>${esc(e.data.name)}</h3>
    ${choose("stageFix","本次表现",stages.slice(1),e.stage,1)}
    ${check("fixVerified","确认无提示独立过测，能解释复杂度和边界",e.stage>=3)}
    ${check("fixMistake","本次失误，加入复习队列",e.data.mistake)}
    ${input("fixDate","练习日期",e.date,'type="date" required max="'+data.date+'"')}
    ${numeric("fixMinutes","本次用时（分钟）",e.minutes)}
    ${save("保存更正")}</form>`;
}
function history(key) {
  if(historyKey!==key)resetHistory(key);
  let events=older.concat(data.history);
  if(key) events=events.filter(e=>{
    let k=e.question_id;
    while(data.aliases[k]) k=data.aliases[k];
    return k===key || e.data.name&&data.questions[key]&&clean(e.data.name)===clean(data.questions[key].name);
  });
  return header("历史与撤销")+(!key?"<details><summary>按日期查看</summary>"+dailyHistory()+"</details>":"")+
    (events.slice().reverse().map(e=>`<div class="history"><div class="row"><span>${esc(describe(e))}</span>
    ${e.disabled?"<small>已撤销</small>":'<div class="inline">'+(e.kind==="practice"?button("correct:"+e.id,"更正"):"")+tool("undo:"+e.id,"Undo2","撤销")+'</div>'}</div>
    <small>${e.date} · ${esc(e.source)}<br>练习 ID · ${esc(e.practice_id)}</small></div>`).join("")|| (cursor?"":"<p>暂无历史记录</p>"))+
    (cursor?button("older","加载更早记录","full"):"");
}
function sync() {
  const box=data.inbox, fresh=box?.online && !offline && Date.now()-Date.parse(box.checked)<150000;
  const lanes={algo:"算法",interview:"面经",mock:"模拟",hub:"汇总",bass:"贝斯",n2:"日语",life:"出门",reading:"阅读"};
  return header("同步与登记")+ `<div class="line"><b>本机 · ${status()}</b>${button("retry",icon("RefreshCw")+" 重新连接")}</div>
    <p>树莓派确认 · ${timeText(lastSync)}<br>待同步 ${queue.length} 条 · 已接收 ${data.revision} 条</p>
    ${!data.demo && box?`<div class="history"><b>项目收件箱 · ${fresh?"拉取正常":"连接待恢复"}</b>
    <p>上次拉取 · ${timeText(box.last)}<br>已确认 ${esc(box.accepted)} 条 · 待核对 ${esc(box.pending)} 条</p>
    ${box.probes.length?`<small>连通测试 · ${esc(box.probes.map(k=>lanes[k]).filter(Boolean).join("、"))}</small>`:""}
    ${box.errors.map(e=>`<p class="warn">${esc(e)}</p>`).join("")}</div>`:""}
    ${failed?`<p class="warn">${esc(failed)}</p>`:""}
    ${queue.map((b,i)=>`<div class="history"><b>${esc(describe(b.event))}</b><p>${esc(b.event.date+" · "+b.event.practice_id)}</p>${i===0?button("discard","取消这次提交")+(b.conflict?button("confirm","核对后确认提交","primary full"):""):""}</div>`).join("")}
    ${data.pairing?row("pin","手机配对","局域网"):""}
    ${row("history","历史与撤销")}${row("config","计分参数")}
    ${!data.demo&&data.canMigrate?'<details><summary>迁移原型个人 JSON</summary><input type="file" id="import" accept=".json"><div id="preview"></div></details>':""}
    ${!data.demo&&!box?"<p>项目收件箱 · 暂无拉取回执</p>":""}`;
}
function render(keep=false) {
  if(!data) return;
  const [view,...parts]=current().split(":"), key=parts.join(":"), i=+key;
  if(key&&["practice","assign"].includes(view)&&!data.questions[key])return back();
  const y=keep?scrollY:0;
  const pages={home,day:daily,google,bass:music,radar:()=>radar(i),topic:()=>topic(i),axis:()=>axis(i),
    life,resources:()=>resources(key),edit:()=>resourceForm(key),new:()=>resourceForm(key),targets:()=>targets(key),
    library:()=>library(),pending:()=>library("pending"),unassigned:()=>library("unassigned"),review:()=>library("review"),
    practice:()=>practice(key),assign:()=>assign(key),check:()=>checklist(i),song,rate:()=>rating(i),config,versions,
    history:()=>history(key),correct:()=>correction(key),sync,pin:()=>header("手机配对")+'<div id="pin"></div>'+button("newpin","生成 3 分钟配对码","primary full")};
  app.className=view==="home"?"home":view==="radar"?"radar-main":"";
  app.style.setProperty("--accent",accents[["google","check","practice","library","topic"].includes(view)?1:["bass","rate","song"].includes(view)||view==="radar"&&i?2:0]);
  boundRevision=data.revision;
  formDate=data.date;
  app.innerHTML=(pages[view]||home)();
  if(view==="practice")previous(false);
  if(view==="day"&&offline) notice("离线缓存 · "+queue.length+" 条待同步");
  scrollTo(0,y);
}

async function api(path,body) {
  const controller=new AbortController(), clock=setTimeout(()=>controller.abort(),9000);
  try {
    const response=await fetch("/api/"+path,{headers:{"Content-Type":"application/json","X-Growth":"1"},
      method:body?"POST":"GET",body:body?JSON.stringify(body):undefined,signal:controller.signal,cache:"no-store"});
    const obj=await response.json();
    if(!response.ok) throw Object.assign(new Error(obj.error),{status:response.status});
    return obj;
  } finally { clearTimeout(clock); }
}
function pairScreen() {
  data=null;
  app.className="";
  app.innerHTML='<header><h1>配对成长仪表盘</h1></header><form id="pair">'+input("code","树莓派配对码","",'inputmode="numeric" autocomplete="off" required pattern="[0-9]{8}"')+save("连接设备")+"</form>";
}
const pendingKey=()=>ns+"queue";
let outbox;
function openOutbox(){
  if(!outbox)outbox=new Promise((resolve,reject)=>{
    const req=indexedDB.open("growth-outbox",1);
    req.onupgradeneeded=()=>req.result.createObjectStore("queues");
    req.onerror=()=>reject(req.error);
    req.onsuccess=()=>resolve(req.result);
  });
  return outbox;
}

// All tabs read the latest queue inside the same transaction as the mutation.
// Never hold an IndexedDB transaction open across a network request.
async function editQueue(change){
  const key=pendingKey(),db=await openOutbox();
  const legacy=localStorage.getItem(key);
  const imported=JSON.parse(legacy||"[]");
  const rows=await new Promise((resolve,reject)=>{
    const tx=db.transaction("queues",change||legacy?"readwrite":"readonly");
    const store=tx.objectStore("queues"),read=store.get(key);
    let items;
    tx.oncomplete=()=>resolve(items);
    tx.onabort=()=>reject(tx.error||new Error("queue aborted"));
    read.onsuccess=()=>{
      items=read.result||[];
      for(const item of imported){
        if(!items.some(row=>row.event.id===item.event.id))items.push(item);
      }
      if(change)change(items);
      if(change||legacy)store.put(items,key);
    };
  });
  if(legacy&&localStorage.getItem(key)===legacy)localStorage.removeItem(key);
  if(key===pendingKey()){
    queue=rows;
    failed=queue[0]?.error||"";
  }
}
async function updateHead(head,change){
  await editQueue(items=>{
    if(items[0]?.event.id===head.event.id)change(items);
  });
}
function cache(fresh) {
  if(data&&fresh.store===data.store&&fresh.revision<data.revision)return;
  const changed=!data||data.store!==fresh.store||data.revision!==fresh.revision;
  data=fresh;
  if(changed)resetHistory();
  ns="growth.6."+data.store+".";
  lastSync=new Date().toISOString();
  offline=false;
  try {
    localStorage.setItem("growth.6.cache",JSON.stringify({data,lastSync}));
  } catch {notice("本地缓存空间不足");}
}
async function loadQueue() {
  source=localStorage.getItem(ns+"source")||(data.mobile?"phone-":"pi-")+uuid().slice(0,10);
  localStorage.setItem(ns+"source",source);
  await editQueue();
}
function eventFor(kind,details,other={}) {
  return {id:uuid(),date:offline?localDay():formDate,timezone:data.timezone,source,practice_id:uuid(),question_id:"",
    minutes:0,stage:0,kind,data:details,...other};
}
function resultMessage(r) {
  if(r.duplicate) return "已确认原记录 · 未重复计分";
  const d=r.delta, sign=v=>(v>0?"+":"")+v;
  const scores=d.scores.map(v=>(v>0?"+":"")+v.toFixed(4)).join(" / ");
  return "当日 · 面试 · 贝斯（百分点）\n"+scores+
    (d.unchanged?"\n复习 "+d.reviews+" 次 · 刷题 "+sign(d.study)+" 分":d.study||d.bass?"\n"+(d.study?"刷题 "+sign(d.study):"贝斯 "+sign(d.bass))+" 分":"");
}
async function drain(){
  const send=async()=>{
    await editQueue();
    let msg="";
    while(queue.length&&!failed) {
      const head=queue[0];
      let r;
      try {
        r=await api("events",{event:head.event,base:head.base,confirmed:head.confirmed,store:data.store});
      } catch(e) {
        if(e.status===401){pairScreen();return;}
        if(!e.status||e.status>=500){offline=true;notice("暂未确认 · 待同步 "+queue.length+" 条");return;}
        await updateHead(head,items=>{
          if(items[0].confirmed===head.confirmed&&items[0].base===head.base){
            items[0].error=e.message;
            items[0].conflict=e.status===409;
          }
        });
        if(failed)notice("登记失败 · "+failed);
        break;
      }
      msg=resultMessage(r);
      await updateHead(head,items=>{
        items.shift();
        if(!r.duplicate&&r.revision===head.base+1){
          for(const next of items)if(next.base===head.base)next.base=r.revision;
        }
      });
    }
    cache(await api("summary"));
    if(msg&&!failed)notice(msg);
  };
  // Serialize delivery when supported. Duplicate sends still use the original IDs.
  if(navigator.locks)return navigator.locks.request(pendingKey(),send);
  return send();
}
async function push(e) {
  if(!data)return;
  if(locked)return notice("正在同步，请稍后重试");
  if(failed){go("sync");notice("先核对未提交的记录");return;}
  locked=true;
  try {
    const item={event:e,base:boundRevision};
    try {await editQueue(items=>items.push(item));}
    catch {notice("本地队列写入失败，未保存");return;}
    await drain();
    if(!data)return;
    if(failed) { if(current()!=="sync") go("sync"); else render();return; }
    if(["practice","song","rate","assign","axis","config","correct","new","edit","targets"].includes(current().split(":")[0])&&stack.length>1)back();
    else render(true);
  } catch { offline=true;notice("连接中断 · 等待重新确认"); }
  finally {locked=false;}
}
async function poll(force=false) {
  if(locked||!data)return;
  locked=true;
  try {
    const previous=data, oldOffline=offline, queued=queue.length;
    await editQueue();
    if(queue.length&&!failed) await drain();
    else {
      const version=await api("version");
      if(version.store!==data.store){notice("设备已变化，请核对后重新加载");return;}
      if(force||version.revision!==data.revision||version.date!==data.date||version.pairing!==data.pairing||offline)cache(await api("summary"));
      else {
        lastSync=new Date().toISOString();
        if(version.inbox?.checked!==data.inbox?.checked) {
          data.inbox=version.inbox;
          if(current()==="sync")render(true);
        }
      }
      offline=false;
    }
    if(!data)return;
    if(force||previous!==data||oldOffline!==offline||queued!==queue.length){
      if(!document.querySelector("form")&&current()!=="pin"&&!document.querySelector("input:focus")&&!$("preview")?.textContent)render(true);
    }
  } catch(e) {
    if(e.status===401) {pairScreen();return;}
    if(!offline)notice("连接中断 · 当前为缓存");
    offline=true;
    const newDay=advanceCache();
    if(current()==="sync"||newDay&&!document.querySelector("form")) render(true);
  } finally {locked=false;}
}
async function start() {
  try {
    cache(await api("summary"));
  }catch(e) {
    if(e.status===401){pairScreen();return;}
    const saved=JSON.parse(localStorage.getItem("growth.6.cache")||"null");
    if(!saved){app.innerHTML='<p>无法连接树莓派</p>'+button("start","重试");setTimeout(()=>{if(!data&&!$("pair"))start();},5000);return;}
    data=saved.data;
    lastSync=saved.lastSync;
    ns="growth.6."+data.store+".";
    offline=true;
    advanceCache();
  }
  resetHistory();
  try {await loadQueue();}
  catch {notice("本地队列读取失败，请检查浏览器存储");}
  stack=["home"];
  render();
  if(offline||queue.length)notice(status());
  if(queue.length&&!offline)poll();
}
let snapshot;
app.addEventListener("click",async ev=>{
  const action=ev.target.closest("button")?.dataset.action;
  if(!action)return;
  const [a,b,c]=action.split(":");
  if(a==="start")return start();
  if(a==="back")return back();
  if(a==="older")return moreHistory();
  if(a==="history")resetHistory(action.slice(8));
  if(a==="pin"){go("pin");$("pin").textContent="正在生成配对码…";app.querySelector('[data-action="newpin"]').click();return;}
  if(a==="mode"){dayMode=+b;render();return;}
  if(a==="step"){$(b).value=Math.min(1440,Math.max(0,+$(b).value+Number(c)));return;}
  if(a==="radar")return go(action,current().startsWith("radar:"));
  if(a==="minutes"){
    const v=$(b);
    if(v.value===""||!v.reportValidity())return;
    if(!dayMode&&+v.value===0)return notice("请选择新增分钟");
    if(dayMode&&!confirm("更正 "+formDate+" "+(b==="study"?"刷题":"贝斯")+"累计为 "+v.value+" 分钟？"))return;
    return push(eventFor("minutes",{activity:b,mode:dayMode?"set":"add"},{minutes:+v.value}));
  }
  if(a==="outside")return push(eventFor("outside",{value:!data.day.out}));
  if(a==="undo"){
    if(confirm("撤销这条记录并重新计算？"))return push(eventFor("undo",{target:action.slice(5)}));
    return;
  }
  if(a==="retry")return poll(true);
  if(a==="discard"||a==="confirm"){
    if(locked||!queue.length)return;
    const head=queue[0];
    if(!confirm(a==="discard"?"只取消本机排队的这次提交？已确认的记录仍会保留。":"已核对原记录，仍要作为单独事件提交？"))return;
    locked=true;
    try{
      await updateHead(head,items=>{
        if(a==="discard")items.shift();
        else{
          items[0].confirmed=true;
          delete items[0].error;
        }
      });
    }catch{notice("本地队列写入失败");return;}
    finally{locked=false;}
    return poll(true);
  }
  if(a==="newpin"){
    try {
      const p=await api("pin",{});
      if($("pin"))$("pin").innerHTML=`<h3>${esc(p.url)}</h3><div class="pin">${esc(p.pin)}</div><small>同一局域网 · 3 分钟一次有效 · 证书 SHA-256</small><p class="mono">${esc(p.fingerprint)}</p>`;
    } catch {notice("局域网配对暂不可用");}
    return;
  }
  if(a==="migrate"){
    if(snapshot&&confirm("确认是个人快照，已有勾选经过核对？独立与复测阶段需另行核实。"))return push(eventFor("snapshot",snapshot));
    return;
  }
  if(a==="day")dayMode=0;
  go(action);
});
app.addEventListener("input",e=>{
  if(e.target.id==="name")previous();
  if(e.target.id==="filter") {
    const n=clean(e.target.value);
    for(const b of $("list").querySelectorAll("button")) {
      const q=data.questions[b.dataset.action.split(":")[1]];
      b.hidden=!clean([q.name,q.number,...q.tags].join(" ")).includes(n)&&clean(q.name)!==n;
    }
  }
});
app.addEventListener("change",async e=>{
  const id=e.target.id;
  if(["stage","when"].includes(id))previous(false);
  if(id.startsWith("check-")){
    const [,m,i]=id.split("-").map(Number), value=e.target.checked;
    e.target.checked=!value;
    if(m===5&&value&&!confirm("已无提示讲清并通过自测？"))return;
    return push(eventFor("check",{module:m,item:i,value,verified:m===5&&value}));
  }
  if(id==="import"){
    snapshot=null;
    try {
      const f=e.target.files[0];
      if(!f||f.size>500000)throw Error();
      const s=JSON.parse(await f.text());
      const keys=new Set(s.tasks.map(t=>clean(t.name)));
      const pending=s.tasks.filter(t=>t.s>=3).length;
      if(!s.days||!s.bass||!s.checks||s.demo)throw Error();
      $("preview").innerHTML=`<p>记录 ${Object.keys(s.days).length} 天 · ${keys.size} 道不同题 · 合并 ${s.tasks.length-keys.size} 次重复 · ${pending} 条阶段待核对</p>`+button("migrate","确认个人快照并导入","primary full");
      snapshot=s;
    } catch { $("preview").textContent="无法读取原型个人快照"; }
  }
});
app.addEventListener("submit",async ev=>{
  ev.preventDefault();
  const form=ev.target.id, key=current().split(":").slice(1).join(":"), v=id=>$(id).value.trim();
  if(form==="pair"){
    try{await api("pair",{pin:v("code")});await start();}catch(e){notice(e.message);}
  } else if(form==="correct"){
    const e=findEvent(key), verified=$("fixVerified").checked;
    if(!e)return notice("记录已更新，请返回历史重新选择");
    if(+v("stageFix")>=3&&!verified)return notice("请确认独立完成条件");
    return push(eventFor("correct",{target:key,verified,mistake:$("fixMistake").checked},
      {stage:+v("stageFix"),minutes:+v("fixMinutes"),date:v("fixDate"),question_id:e.question_id}));
  } else if(form==="practice"){
    const [id,q]=match(v("name")),stage=+v("stage");
    if(stage>=3&&!$("verified").checked)return notice("请先确认独立完成条件");
    const details={name:q?.name||v("name"),topic:+v("topic"),verified:$("verified").checked,mistake:$("mistake").checked};
    if(v("when")!==data.date&&!confirm("本次按 "+v("when")+" 登记，确认练习日期？"))return;
    return push(eventFor("practice",details,{stage,minutes:+v("minutes"),date:v("when"),practice_id:v("pid")||uuid(),question_id:id||""}));
  } else if(form==="assign"){
    return push(eventFor("assign",{name:data.questions[key].name,topic:+v("topic"),number:v("number"),tags:v("tags").split(/[,，]/).map(s=>s.trim()).filter(Boolean)},{question_id:key}));
  } else if(form==="merge"){
    if(v("into")&&confirm("合并至同一道题并保留所有练习？")){
      const target=v("into");
      stack[stack.length-2]="practice:"+target;
      return push(eventFor("merge",{into:target},{question_id:key}));
    }
  } else if(form==="jlpt"){
    return push(eventFor("n2",{scores:[0,1,2].map(i=>+v("n"+i)),official:$("official").checked}));
  } else if(form==="sport"){
    return push(eventFor("sport",{activity:Object.keys(data.sportsLabels)[+v("activity")],unit:Object.keys(data.units)[+v("unit")],actual:+v("amount")}));
  } else if(form==="resource"){
    const code=v("code"), existing=data.resources[code];
    if(existing&&key!==code)return notice("编号已存在，请打开原记录");
    const done=key[0]==="C"?+v("done"):+$("done").checked;
    if(done<(existing?.done||0))return notice("请在历史记录中撤销原完成项");
    const d={code,title:v("title"),done,verified:!!done};
    if(code[0]==="C")d.total=+v("total");
    if(done&&code[0]==="C"&&!confirm("确认已独立完成 "+done+" 个单元？"))return;
    return push(eventFor("resource",d));
  } else if(form==="targets"){
    const selected=Array.from(ev.target.querySelectorAll("input:checked"),el=>el.id);
    if(!selected.length&&key==="C")return notice("至少保留一本目标教材");
    if(!confirm("确认目标清单共 "+selected.length+" 项？将重算贝斯进度，原记录保留。"))return;
    return push(eventFor("config",{[key==="C"?"courses":"tracks"]:selected}));
  } else if(form==="rate"){
    return push(eventFor("bass",{index:+key,level:+v("level")<0?null:+v("level"),evidence:v("evidence")}));
  } else if(form==="song"){
    return push(eventFor("config",{song:v("songName"),bpm:+v("bpm"),recording:v("recording")}));
  } else if(form==="goal"){
    const index=+key-3, goal={name:v("dimension"),note:v("criterion"),unit:v("unit"),goal:+v("target")};
    const changed=!data.config.fitness&&index===0||Object.keys(goal).some(k=>goal[k]!==data.config.goals[index][k]);
    if(changed&&!confirm("目标有变化，请核对新单位和实测数值。确认保存？"))return;
    return push(eventFor("goal",{index,goal,actual:v("actual")===""?null:+v("actual"),confirmed:changed}));
  } else if(form==="config"){
    const patch={};
    for(const k of ["questions","independent","expression","actions"])patch[k]=+v(k);
    for(const k of Object.keys(cfgLabels))patch[k]=data.config[k].map((_,i)=>+v(k+i));
    for(const k of ["google","bass","mix"])if(patch[k].reduce((a,b)=>a+b)!==100)return notice("各组权重合计须为 100");
    if(patch.mix.some(x=>!x))return notice("贝斯三项总权重均须大于零");
    return push(eventFor("config",patch));
  }
});
window.addEventListener("online",()=>poll(true));
window.addEventListener("offline",()=>{offline=true;notice("当前离线 · 记录将排队");});
document.addEventListener("visibilitychange",()=>{if(!document.hidden)poll(true);});
if("serviceWorker" in navigator)navigator.serviceWorker.register("/sw.js").catch(()=>{});
setInterval(()=>poll(),5000);
start();
