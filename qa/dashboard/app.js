const {useState:state,useEffect:effect,createElement:h}=React
const statuses={pass:'通过',fail:'失败',running:'执行中',queued:'排队中',done:'已评测'}
const icons=['✓','⇄','ϟ','✦','↗']
const active=r=>['running','queued'].includes(r.state)
const button=(text,fn,cls='',disabled=false)=>h('button',{className:cls,onClick:fn,disabled},text)
const badge=r=>h('span',{className:'tag '+r.state},statuses[r.state])
async function api(url,opt){
  const res=await fetch(url,opt)
  if(!res.ok)throw Error(res.status===409?'同类任务已在队列中':'请求失败 '+res.status)
  return res.json()
}
function App(){
  const [data,set]=state({suites:{},runs:[]}),[kind,choose]=state('all')
  const [pane,open]=state(null),[detail,show]=state(null),[error,alert]=state('')
  const [word,search]=state(''),[users,num]=state(4),[tab,switchTab]=state('logs')
  const [only,filter]=state(false)
  const tracked=name=>data.tracked?.includes(name)
  const toggle=name=>api('/api/track?name='+encodeURIComponent(name)+'&enabled='+!tracked(name),
    {method:'POST',headers:{'X-QA':'run'}}).then(reload).catch(e=>alert(e.message))
  const {runs,suites}=data
  const reload=()=>api('/api/runs').then(set).catch(e=>alert(e.message))
  effect(()=>{reload();const t=setInterval(reload,2500);return ()=>clearInterval(t)},[])
  effect(()=>{
    if(!pane?.id)return
    let live=true
    const update=()=>api('/api/runs/'+pane.id).then(x=>{if(live)show(x)}).catch(e=>alert(e.message))
    update()
    const t=setInterval(update,1800)
    return ()=>{live=false;clearInterval(t)}
  },[pane])
  const view=r=>{show(null);search('');switchTab(active(r)?'logs':'cases');open(r)}
  const focus=runs.find(r=>r.id===pane?.id)||pane
  async function launch(k){
    try{
      const row=await api('/api/run/'+k+'?users='+users,{method:'POST',headers:{'X-QA':'run'}})
      choose('all');await reload(); view({...row,suite:k,state:'queued'})
    }catch(e){alert(e.message)}
  }
  const rows=runs.filter(r=>kind==='all'||r.suite===kind)
  const judged=rows.filter(r=>['pass','fail'].includes(r.state))
  const recent=judged.slice(0,20).reverse()
  const count=s=>rows.filter(r=>r.state===s).length
  const rate=judged.length?Math.round(count('pass')*100/judged.length)+'%':'—'
  const link=r=>r.folder?h('a',{href:'/report/'+r.id,target:'_blank',rel:'noopener'},'报告 ↗'):null
  const metric=(title,n,color)=>h('div',{className:'metric'},title,h('strong',{style:{color}},n))
  return h(React.Fragment,null,
    h('header',null,h('nav',null,h('b',null,'Q'),h('strong',null,'Interview QA'),
      h('span',null,'测试工作台'),h('small',null,'●　LOCAL　 /　 PostgreSQL'))),
    h('main',null,
      h('div',{className:'line'},h('h1',null,'测试概览'),button('＋　新建任务',()=>open({suite:'offline'}),'primary')),
      error&&button(error+'　×',()=>alert(''),'fail'),
      h('section',{className:'numbers'},metric('任务总数',rows.length),
        metric('任务通过率',rate,'#107d66'),metric('失败任务',count('fail'),'#ce5042'),
        h('div',{className:'trend'},'最近 '+recent.length+' 次判定 · 从左到右',
          h('div',null,...recent.map(r=>h('button',{key:r.id,onClick:()=>view(r),
            title:suites[r.suite][0]+' '+r.stamp+' '+statuses[r.state],className:r.state}))))),
      h('h2',null,'测试套件'),
      h('div',{className:'grid'},...Object.entries(suites).map(([k,v],i)=>
        h('button',{key:k,className:'suite',onClick:()=>open({suite:k})},
          h('i',null,icons[i]),h('b',null,v[0]),h('small',null,v[1]),
          h('span',null,runs.some(r=>r.suite===k&&active(r))?'队列中':'运行任务　→')))),
      h('div',{className:'line'},h('h2',null,'执行记录'),
        h('select',{value:kind,onChange:e=>choose(e.target.value)},
          h('option',{value:'all'},'全部套件'),...Object.entries(suites).map(([k,v])=>
            h('option',{key:k,value:k},v[0])))),
      h('section',{className:'table'},h('table',null,
        h('thead',null,h('tr',null,...['编号','测试套件','执行时间','状态','结果','操作'].map(x=>h('th',{key:x},x)))),
        h('tbody',null,...rows.map(r=>h('tr',{key:r.id},h('td',null,'#'+r.id),
          h('td',null,suites[r.suite][0]),h('td',null,r.stamp),h('td',null,badge(r)),
          h('td',null,r.note||'—'),h('td',null,button('详情',()=>view(r),'text'),link(r)))))),
        !rows.length&&h('p',null,'暂无执行记录')),
      h('p',null,'统计最近 300 条记录。通过率仅计入通过与失败的任务，AI 回放单独展示。')),
    pane&&h('aside',{onClick:()=>open(null)},h('article',{onClick:e=>e.stopPropagation()},
      h('div',{className:'line'},h('h2',null,pane.id?'任务 #'+pane.id:'新建任务'),button('✕',()=>open(null))),
      !pane.id?h('div',{className:'form'},
        h('label',null,'选择测试套件'),h('select',{value:pane.suite,onChange:e=>open({suite:e.target.value})},
          ...Object.entries(suites).map(([k,v])=>h('option',{key:k,value:k},v[0]))),
        h('p',null,suites[pane.suite][1]),
        pane.suite==='day11'&&h('select',{value:users,onChange:e=>num(+e.target.value)},
          ...[2,4,8].map(n=>h('option',{key:n,value:n},n+' 并发'))),
        button('加入执行队列',()=>launch(pane.suite),'primary',runs.some(r=>r.suite===pane.suite&&active(r)))):
      h('div',null,h('h3',null,suites[pane.suite][0],'　',badge(focus),'　',link(focus)),
        button('执行日志',()=>switchTab('logs'),tab==='logs'?'primary':''),
        button('用例明细',()=>switchTab('cases'),tab==='cases'?'primary':''),
        button('重新运行',()=>open({suite:pane.suite})),
        tab==='logs'?h('pre',null,detail?.log||'等待任务输出…'):
        h('div',null,h('input',{placeholder:'按用例名称搜索',value:word,onChange:e=>search(e.target.value)}),
          detail&&!detail.cases.length&&h('p',null,'暂无 JUnit 明细，专项指标请查看报告。'),
          button(only?'显示全部':'只看关注',()=>filter(!only)),
          ...(detail?.cases||[]).filter(c=>c.name.includes(word)&&(!only||tracked(c.name))).map((c,i)=>
            h('div',{className:'case',key:i},button(tracked(c.name)?'★':'☆',()=>toggle(c.name),'text'),
              badge({state:c.ok?'pass':'fail'}),'　',c.name)))))))
}
ReactDOM.createRoot(document.getElementById('root')).render(h(App))
