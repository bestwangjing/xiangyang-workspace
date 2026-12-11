"""Durable V3 agent runs, steps, and generated artifacts."""
from __future__ import annotations

import hashlib
from pathlib import Path

from PIL import Image

from . import db


def ensure_run(job_id,kind,config=None):
    with db.connect() as c:
        existing=db.one(c,'SELECT * FROM agent_runs WHERE job_id=?',(job_id,))
        if existing:return existing
        run_id=db.uid();now=db.now()
        c.execute('INSERT INTO agent_runs VALUES(?,?,?,?,?,?,?,?,?,?)',
            (run_id,job_id,kind,'running',None,None,'preparing',db.dump(config or {}),now,now))
        return db.one(c,'SELECT * FROM agent_runs WHERE id=?',(run_id,))


def update_run(run_id,*,state=None,thread_id=None,model=None,phase=None):
    values=[];args=[]
    for column,value in [('state',state),('thread_id',thread_id),('model',model),('current_phase',phase)]:
        if value is not None:values.append(column+'=?');args.append(value)
    if not values:return
    with db.connect() as c:
        c.execute('UPDATE agent_runs SET '+','.join(values)+',updated_at=? WHERE id=?',(*args,db.now(),run_id))


def start_step(run_id,phase,summary,prompt=None,payload=None):
    with db.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        ordinal=c.execute('SELECT COALESCE(MAX(ordinal),0)+1 FROM agent_steps WHERE run_id=?',(run_id,)).fetchone()[0]
        step_id=db.uid();now=db.now()
        prompt_hash=hashlib.sha256(str(prompt).encode('utf-8')).hexdigest() if prompt else None
        c.execute('INSERT INTO agent_steps VALUES(?,?,?,?,?,?,?,?,?,?)',
            (step_id,run_id,ordinal,phase,'running',prompt_hash,str(summary)[:300],db.dump(payload or {}),now,None))
        c.execute('UPDATE agent_runs SET current_phase=?,updated_at=? WHERE id=?',(phase,now,run_id))
        return step_id


def finish_step(step_id,status='completed',summary=None,payload=None):
    if status not in ['completed','needs_revision','failed']:raise ValueError('无效 Agent 步骤状态')
    with db.connect() as c:
        old=db.one(c,'SELECT * FROM agent_steps WHERE id=?',(step_id,))
        if not old:return
        c.execute('UPDATE agent_steps SET status=?,summary=?,payload_json=?,completed_at=? WHERE id=?',
            (status,str(summary or old['summary'])[:300],db.dump(payload if payload is not None else db.load(old['payload_json'])),db.now(),step_id))


def record_artifact(run_id,step_id,kind,relative_path,page_index=None,metadata=None):
    path=db.confined(relative_path)
    if not path.is_file():raise ValueError('Agent 产物不存在')
    digest=hashlib.sha256(path.read_bytes()).hexdigest();artifact_id=db.uid()
    with db.connect() as c:
        c.execute('INSERT INTO agent_artifacts VALUES(?,?,?,?,?,?,?,?,?)',
            (artifact_id,run_id,step_id,kind,page_index,Path(relative_path).as_posix(),digest,db.dump(metadata or {}),db.now()))
    return dict(id=artifact_id,relative_path=Path(relative_path).as_posix(),sha256=digest,metadata=metadata or {})


def completed_page(run_id,page_index):
    """Reuse a finished page only while its on-disk image still matches the recorded hash."""
    with db.connect() as c:
        row=db.one(c,"SELECT relative_path,sha256,metadata_json FROM agent_artifacts WHERE run_id=? AND kind='final_page' AND page_index=? ORDER BY created_at DESC LIMIT 1",(run_id,page_index))
    if not row:return None
    path=db.confined(row['relative_path'])
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=row['sha256']:return None
    return dict(relative_path=row['relative_path'],metadata=db.load(row['metadata_json']))


def promote_plan_image(run_id,step_id,source_relative,plan_id,page_index,metadata=None):
    """Normalize a validated generated image to the exact 1080x1440 publish size."""
    source=db.confined(source_relative);folder=db.ROOT/'exports'/'plan-assets'/plan_id
    folder.mkdir(parents=True,exist_ok=True)
    target=folder/f'page-{page_index:02d}.png';temp=target.with_suffix('.png.part')
    with Image.open(source) as raw:
        image=raw.convert('RGB');target_ratio=3/4;ratio=image.width/image.height
        if ratio>target_ratio:
            width=round(image.height*target_ratio);left=(image.width-width)//2
            image=image.crop((left,0,left+width,image.height))
        elif ratio<target_ratio:
            height=round(image.width/target_ratio);top=(image.height-height)//2
            image=image.crop((0,top,image.width,top+height))
        image=image.resize((1080,1440),Image.Resampling.LANCZOS)
        image.save(temp,format='PNG',optimize=True)
    temp.replace(target)
    relative=target.relative_to(db.ROOT).as_posix()
    return record_artifact(run_id,step_id,'final_page',relative,page_index,{**(metadata or {}),'width':1080,'height':1440})


def view_for_job(connection,job_id):
    run=db.one(connection,'SELECT * FROM agent_runs WHERE job_id=?',(job_id,))
    if not run:return None
    run['config']=db.load(run.pop('config_json'))
    run['steps']=db.rows(connection,'SELECT id,ordinal,phase,status,summary,payload_json,started_at,completed_at FROM agent_steps WHERE run_id=? ORDER BY ordinal',(run['id'],))
    for step in run['steps']:step['payload']=db.load(step.pop('payload_json'))
    artifacts=db.rows(connection,'SELECT id,step_id,kind,page_index,relative_path,sha256,metadata_json,created_at FROM agent_artifacts WHERE run_id=? ORDER BY created_at',(run['id'],))
    for artifact in artifacts:artifact['metadata']=db.load(artifact.pop('metadata_json'))
    run['artifacts']=artifacts
    return run
