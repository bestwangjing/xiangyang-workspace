import {useEffect, useState, type ReactNode} from 'react';
import {ArrowLeft, ArrowRight, BookOpen, Check, CheckCircle2, Eye, Image, LockKeyhole, Maximize2, RefreshCw, Send, Sparkles, Trash2, Upload, X} from 'lucide-react';
import './wechat-management.css';

type Api = (path:string, method?:string, body?:unknown)=>Promise<any>;
type Insight = {id:string;date:string;title:string;outline:string[];draft?:{id:string;revision:number}|null};
type Draft = {
  id:string;version:number;revision:number;account:string;feedback:string;text_html?:string;final_html?:string;
  article?:{title:string;sections:{id:string;title:string}[];topics:string[]};
  assets:Record<string,{url:string;source:'manual'|'folder'|'generated'}>;
  delivery:{state?:string;verified_version?:number};
  job?:{id:string;type:string;state:string;error?:string;next_retry_at?:string};
};
type Scope = 'cover'|'missing'|'all';
const prefix='/wechat/manage';
const jobLabels:Record<string,string>={wechat_write:'文案处理',wechat_images:'封面与配图',wechat_send:'微信草稿发送'};
const busyStates=['queued','running','cancelling','waiting_auth','waiting_quota','recovery_required'];
const retryStates=['failed','partial','interrupted','waiting_auth','waiting_quota','blocked_config','needs_model_selection'];
const stateLabels:Record<string,string>={queued:'排队中',running:'处理中',waiting_auth:'等待接口可用',waiting_quota:'等待额度',recovery_required:'正在核实远端状态',failed:'失败',partial:'部分完成',interrupted:'已中断',blocked_config:'等待配置',needs_model_selection:'等待恢复原模型',cancelled:'已取消',cancelling:'终止确认中'};
const imageSources={manual:'手动上传',folder:'从指定目录匹配',generated:'自动生成插画'};

function Dialog({title,children,onClose,wide=false}:{title:string;children:ReactNode;onClose:()=>void;wide?:boolean}){
  useEffect(()=>{
    const dismiss=(event:KeyboardEvent)=>{if(event.key==='Escape')onClose();};
    document.addEventListener('keydown',dismiss);
    return()=>document.removeEventListener('keydown',dismiss);
  },[onClose]);
  return <div className="overlay" onClick={onClose}><section className={'modal wx-dialog '+(wide?'wide':'')} role="dialog" aria-label={title} aria-modal="true" onClick={event=>event.stopPropagation()}>
    <header><h2>{title}</h2><button className="icon-btn" onClick={onClose} aria-label="关闭"><X size={20}/></button></header>
    <div className="modal-body">{children}</div>
  </section></div>;
}

function UploadControl({label,onFile,disabled}:{label:string;onFile:(file:File)=>void;disabled:boolean}){
  return <label className={'btn small wx-upload '+(disabled?'disabled':'')}><Upload size={15}/>{label}
    <input type="file" aria-label={label} accept="image/jpeg,image/png,image/webp,image/gif,image/bmp" disabled={disabled}
      onChange={event=>{const file=event.target.files?.[0];if(file)onFile(file);event.target.value='';}}/>
  </label>;
}

function ArticlePreview({html}:{html?:string}){
  return html?<div className="wx-article" dangerouslySetInnerHTML={{__html:html}}/>:null;
}

export default function WechatManagement({api}:{api:Api}){
  const [insights,setInsights]=useState<Insight[]|null>(null);
  const [selectedId,setSelectedId]=useState('');
  const [error,setError]=useState('');
  const [loading,setLoading]=useState(true);
  const [saving,setSaving]=useState(false);
  const [draftId,setDraftId]=useState('');
  const [draft,setDraft]=useState<Draft|null>(null);
  const [step,setStep]=useState(0);
  const [feedback,setFeedback]=useState('');
  const [submittedRevision,setSubmittedRevision]=useState<number|null>(null);
  const [dialog,setDialog]=useState<'images'|'send'|'full'|null>(null);
  const [scope,setScope]=useState<Scope>('missing');
  const [directory,setDirectory]=useState('');
  const [replace,setReplace]=useState(false);
  const selected=insights?.find(item=>item.id===selectedId);
  const job=draft?.job;
  const locked=saving||Boolean(job&&busyStates.includes(job.state));
  const article=draft?.article;
  const sent=Boolean(draft&&draft.delivery.verified_version===draft.version);
  const hasCover=Boolean(draft?.assets.cover);
  const sectionCount=article?.sections.filter(section=>draft?.assets[section.id]).length||0;
  const needsReplace=Boolean((scope==='cover'&&hasCover)||(scope==='all'&&Object.keys(draft?.assets||{}).length));

  const loadInsights=async()=>{
    setLoading(true);setError('');
    try{
      const items:Insight[]=await api(`${prefix}/insights`);
      setInsights(items);
      setSelectedId(id=>items.some(x=>x.id===id)?id:items[0]?.id||'');
    }catch(e){setError((e as Error).message);}finally{setLoading(false);}
  };

  useEffect(()=>{void loadInsights();},[]);
  useEffect(()=>{
    if(!draftId)return;
    let active=true;
    const fetchDraft=()=>api(`${prefix}/drafts/${draftId}`).then(data=>{if(active)setDraft(data);})
      .catch(e=>{if(active)setError((e as Error).message);});
    void fetchDraft();
    const timer=window.setInterval(fetchDraft,2000);
    return()=>{active=false;window.clearInterval(timer);};
  },[draftId]);
  useEffect(()=>{
    if(submittedRevision!==null&&draft&&draft.revision>submittedRevision){setFeedback('');setSubmittedRevision(null);}
  },[draft?.revision,submittedRevision]);

  const mutate=async(action:()=>Promise<void>)=>{
    setSaving(true);setError('');
    try{await action();}catch(e){setError((e as Error).message);}finally{setSaving(false);}
  };
  const openDraft=()=>selected&&void mutate(async()=>{
    const id=selected.draft?.revision?selected.draft.id:(await api(`${prefix}/drafts`,'POST',{insight_id:selected.id})).draft_id;
    const current=await api(`${prefix}/drafts/${id}`);
    setFeedback('');setSubmittedRevision(null);setDraft(current);setDraftId(id);setStep(1);
  });
  const edit=()=>draft&&void mutate(async()=>{
    setSubmittedRevision(draft.revision);
    await api(`${prefix}/drafts/${draft.id}/revise`,'POST',{version:draft.version,feedback:feedback.trim()});
    setDraft(await api(`${prefix}/drafts/${draft.id}`));
  });
  const setImage=(slot:string,file?:File)=>draft&&void mutate(async()=>{
    const form=new FormData();if(file)form.append('file',file);
    await api(`${prefix}/drafts/${draft.id}/images/${slot}?version=${draft.version}`,file?'PUT':'DELETE',file?form:undefined);
    setDraft(await api(`${prefix}/drafts/${draft.id}`));
  });
  const beginImages=(selection:Scope)=>{setScope(selection);setReplace(false);setDialog('images');};
  const autoImages=()=>draft&&void mutate(async()=>{
    await api(`${prefix}/drafts/${draft.id}/auto-images`,'POST',{version:draft.version,scope,directory:scope==='cover'?'':directory,replace});
    setDialog(null);setDraft(await api(`${prefix}/drafts/${draft.id}`));
  });
  const send=()=>draft&&void mutate(async()=>{
    await api(`${prefix}/drafts/${draft.id}/send`,'POST',{version:draft.version,confirmed:true});
    setDialog(null);setDraft(await api(`${prefix}/drafts/${draft.id}`));
  });
  const retry=()=>job&&draft&&void mutate(async()=>{
    await api(`/jobs/${job.id}/retry`,'POST');setDraft(await api(`${prefix}/drafts/${draft.id}`));
  });
  const previous=()=>{
    if(step===1)void loadInsights();
    setStep(step-1);
  };

  return <div className="wx-management">
    <div className="heading"><div><h1>公众号管理</h1><p>从个人觉察生成公众号文章，完成配图后预览和发送。</p></div><div className="actions">
      {step===0?<span className="wx-badge"><LockKeyhole size={13}/>本地灵感档案</span>:<button className="btn" onClick={previous}><ArrowLeft size={16}/>返回上一步</button>}
      {step===1&&<button className="btn primary" disabled={!article||locked} onClick={()=>setStep(2)}>下一步：封面与配图<ArrowRight size={16}/></button>}
      {step===2&&<button className="btn primary" disabled={locked} onClick={()=>setStep(3)}><Eye size={16}/>预览文章</button>}
      {step===3&&<button className="btn primary" title={!hasCover?'请先配置封面':undefined}
        disabled={!hasCover||locked||sent||draft?.delivery.state==='unknown'} onClick={()=>setDialog('send')}><Send size={16}/>{sent?'已发送到草稿箱':'发送到草稿箱'}</button>}
    </div></div>
    <ol className="wx-steps" aria-label="创作步骤">{['选择灵感','文案预览与修改','封面与配图','最终预览'].map((name,index)=><li key={name} aria-current={index===step?'step':undefined} className={index===step?'active':index<step?'done':''}><span>{index<step?<Check size={14}/>:index+1}</span>{name}</li>)}</ol>
    {error&&<div className="error" role="alert">{error}<button className="icon-btn" aria-label="关闭错误" onClick={()=>setError('')}><X size={16}/></button></div>}
    {step>0&&job&&job.state!=='completed'&&<div className="wx-job between" role="status"><div><strong>{jobLabels[job.type]} · {stateLabels[job.state]||job.state}</strong>{job.error&&<p>{job.error}</p>}</div>
      {retryStates.includes(job.state)&&job.state!=='partial'&&!job.next_retry_at&&draft?.delivery.state!=='unknown'&&<button className="btn small" onClick={retry} disabled={saving}>重试</button>}
    </div>}
    {step>0&&draft?.delivery.state==='unknown'&&<div className="notice">微信草稿创建结果待核实。请在公众号后台检查是否收到草稿。</div>}
    {step===3&&sent&&<div className="wx-job wx-success" role="status"><CheckCircle2 size={16}/> 微信草稿已回读确认</div>}
    {step===0&&<div className="wx-grid">
      <section className="card wx-card"><header className="wx-card-head between"><h2>最近灵感</h2><div className="actions"><span className="muted">最新 {insights?.length||0} 条</span><button className="btn small" onClick={()=>void loadInsights()} disabled={loading}><RefreshCw size={15}/>刷新</button></div></header>
        {insights?.length?<><div className="wx-list-label"><span/><span>记录时间</span><span>标题与大纲</span></div>
          <div role="radiogroup" aria-label="选择灵感">{insights.map(item=><button className={'wx-insight '+(item.id===selectedId?'chosen':'')} role="radio" aria-checked={item.id===selectedId} key={item.id} onClick={()=>setSelectedId(item.id)}>
            <span className="wx-radio"/><time>{item.date}</time><span className="wx-list-text"><strong>{item.title}</strong><small>{item.outline.join(' · ')||'档案未填写摘要'}</small></span>
          </button>)}</div></>:<div className="wx-pad muted">{loading?'正在读取灵感觉察…':error?'读取失败，可点击刷新重试。':'尚无觉察记录。请在本机设置 XIANGYANG_INSIGHTS_DIR 指向自己的记录目录，再点击刷新。'}</div>}
      </section>
      <section className="card wx-card"><header className="wx-card-head between"><h2>所选灵感</h2>{selected&&<span className="wx-badge">{selected.date}</span>}</header>
        {selected?<><div className="wx-pad"><p className="wx-inline muted"><BookOpen size={15}/>来自「灵感觉察」</p><h3 className="wx-source-title">{selected.title}</h3><div className="wx-outline"><strong>精简大纲</strong><ol>{selected.outline.map((point,index)=><li key={index}><span>{String(index+1).padStart(2,'0')}</span><p>{point}</p></li>)}</ol>{!selected.outline.length&&<p className="muted">档案未填写摘要。</p>}</div></div>
          <footer className="wx-pad wx-card-foot"><button className="btn primary wx-block" disabled={saving} onClick={openDraft}><Sparkles size={16}/>{selected.draft?.revision?'继续已有草稿':'确认并生成文章'}</button><small className="muted">使用「灵感觉察公众号写作」Skill</small></footer></>:<div className="wx-pad muted">选择一条灵感后查看大纲。</div>}
      </section>
    </div>}
    {step===1&&<div className="wx-grid">
      <section className="card wx-card"><header className="wx-card-head between"><div className="wx-inline"><h2>纯文案预览</h2><span className="wx-badge blue">蓝色编辑版</span></div>{article&&<span className="muted">第 {draft.revision} 版{draft.revision>1?' · 预览已更新':''}</span>}</header>
        <div className="wx-stage"><ArticlePreview html={draft?.text_html}/>{!article&&<div className="wx-pad muted">初稿生成后会在此显示。</div>}</div>
      </section>
      <aside className="wx-stack"><section className="card wx-card"><header className="wx-card-head"><h2>修改意见</h2></header><div className="wx-pad">
        <label className="wx-feedback">你希望这篇文章怎么改？<textarea maxLength={1600} value={feedback} disabled={locked||!article} onChange={event=>setFeedback(event.target.value)} placeholder="例如：让开头直接进入场景，缩短第二段。"/></label>
        <div className="between"><span className="muted">完成后，左侧预览自动刷新。</span><button className="btn primary" disabled={!feedback.trim()||locked||!article} onClick={edit}><Sparkles size={16}/>应用修改</button></div>
      </div></section>{draft?.feedback&&<section className="card wx-card"><header className="wx-card-head"><h2>最近一次修改</h2></header><div className="wx-pad wx-note">{draft.feedback}</div></section>}</aside>
    </div>}
    {step===2&&draft&&article&&<div className="wx-grid wx-image-grid">
      <section className="card wx-card"><header className="wx-card-head between"><h2>文章封面</h2><span className="wx-badge">2.35:1</span></header><div className="wx-pad">
        {draft.assets.cover?<img className="wx-cover" src={draft.assets.cover.url} alt="文章封面"/>:<div className="wx-placeholder"><Image size={24}/>待配封面</div>}
        <div className="wx-image-actions actions"><UploadControl label={hasCover?'更换封面':'上传封面'} disabled={locked} onFile={file=>setImage('cover',file)}/><button className="btn small" disabled={locked} onClick={()=>beginImages('cover')}><Sparkles size={15}/>自动生成封面</button>
        {hasCover&&<button className="icon-btn" aria-label="移除封面" disabled={locked} onClick={()=>setImage('cover')}><Trash2 size={15}/></button>}</div>
      </div></section>
      <section className="card wx-card"><header className="wx-card-head between"><div className="wx-inline"><h2>章节配图</h2><span className="wx-badge blue">{sectionCount} / {article.sections.length} 章已配图</span></div><button className="btn small" disabled={locked} onClick={()=>beginImages('missing')}><Sparkles size={15}/>自动配图</button></header>
        {article.sections.map((section,index)=>{const asset=draft.assets[section.id];return <div className="wx-image-row" key={section.id}><span className="wx-number">{String(index+1).padStart(2,'0')}</span>
          {asset?<img className="wx-thumb" src={asset.url} alt={`${section.title}配图`}/>:<span className="wx-thumb wx-placeholder"><Image size={17}/></span>}
          <div><strong>{section.title}</strong><small>{asset?imageSources[asset.source]:'可以留空或手动上传'}</small></div>
          <div className="actions"><UploadControl label={asset?'更换图片':'手动配图'} onFile={file=>setImage(section.id,file)} disabled={locked}/>{asset&&<button className="icon-btn" aria-label={`移除${section.title}配图`} disabled={locked} onClick={()=>setImage(section.id)}><Trash2 size={15}/></button>}</div></div>;})}
      </section>
    </div>}
    {step===3&&draft&&article&&<div className="wx-grid">
      <section className="card wx-card"><header className="wx-card-head between"><div className="wx-inline"><h2>正文效果</h2><span className="wx-badge blue">蓝色编辑版</span></div><button className="btn small" onClick={()=>setDialog('full')}><Maximize2 size={15}/>全屏预览</button></header><div className="wx-stage final"><ArticlePreview html={draft.final_html}/></div></section>
      <aside><section className="card wx-card"><header className="wx-card-head between"><h2>封面效果</h2><span className="wx-badge">2.35:1</span></header><div className="wx-pad"><div className="wx-cover-card">{hasCover?<img className="wx-cover" src={draft.assets.cover.url} alt="文章封面"/>:<div className="wx-placeholder">待配封面</div>}<strong>{article.title}</strong></div>{!hasCover&&<p className="muted">添加封面后即可发送到草稿箱。</p>}</div></section></aside>
    </div>}
    {dialog==='images'&&article&&<Dialog title="按文章自动配图" onClose={()=>setDialog(null)}>
      <div className="wx-scope" role="radiogroup" aria-label="配图范围">{([['cover','仅生成封面'],['missing','只为未配图章节补图'],['all','封面与全部章节']] as [Scope,string][]).map(([value,label])=><label key={value}><input type="radio" name="wx-scope" checked={scope===value} onChange={()=>{setScope(value);setReplace(false);}}/>{label}</label>)}</div>
      {scope!=='cover'&&<label className="wx-feedback">正文素材目录（可选）<input placeholder="粘贴本机图片目录的完整路径" value={directory} onChange={event=>setDirectory(event.target.value)}/><small className="muted">指定目录时优先匹配其中的素材。留空时按章节生成概念插画。</small></label>}
      {needsReplace&&<label className="wx-confirm"><input type="checkbox" checked={replace} onChange={event=>setReplace(event.target.checked)}/>确认替换该范围内已有图片</label>}
      <div className="actions wx-dialog-actions"><button className="btn" onClick={()=>setDialog(null)}>取消</button><button className="btn primary" disabled={locked||(needsReplace&&!replace)||(scope==='missing'&&sectionCount===article.sections.length)} onClick={autoImages}><Sparkles size={16}/>生成选定图片</button></div>
    </Dialog>}
    {dialog==='send'&&draft&&article&&<Dialog title="发送到公众号草稿箱" onClose={()=>setDialog(null)}>
      <p>将当前预览中的文章发送至「{draft.account}」。</p><dl className="wx-summary"><dt>文章标题</dt><dd>{article.title}</dd><dt>配图</dt><dd>1 张封面 · {sectionCount} 张正文配图</dd></dl>
      <p className="muted">保存至微信草稿箱后，系统会回读核对草稿。</p><div className="actions wx-dialog-actions"><button className="btn" onClick={()=>setDialog(null)}>取消</button><button className="btn primary" onClick={send} disabled={locked}><Send size={16}/>确认发送</button></div>
    </Dialog>}
    {dialog==='full'&&<Dialog title="公众号图文预览" onClose={()=>setDialog(null)} wide><ArticlePreview html={draft?.final_html}/></Dialog>}
  </div>;
}
