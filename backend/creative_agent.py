"""V3 image-post agent: generate, inspect, revise, and promote every page."""
from __future__ import annotations

import base64
import mimetypes
import time

from PIL import Image

from . import agent_runtime,db,job_progress,models,tool_post_render


VISUAL_QA_SCHEMA={
    'type':'object','additionalProperties':False,
    'required':['passed','score','text_exact','legible','safe_layout','style_consistent','observed_text','issues','repair_instruction'],
    'properties':{
        'passed':{'type':'boolean'},'score':{'type':'number'},'text_exact':{'type':'boolean'},
        'legible':{'type':'boolean'},'safe_layout':{'type':'boolean'},'style_consistent':{'type':'boolean'},
        'observed_text':{'type':'array','items':{'type':'string'}},
        'issues':{'type':'array','items':{'type':'string'}},'repair_instruction':{'type':'string'},
    }
}


def _data_url(relative_path):
    path=db.confined(relative_path);mime=mimetypes.guess_type(path.name)[0] or 'image/png'
    return 'data:'+mime+';base64,'+base64.b64encode(path.read_bytes()).decode('ascii')


def _page_text(page):
    return [str(value).strip() for value in [page.get('eyebrow'),page.get('heading'),page.get('subheading'),*(page.get('bullets') or []),page.get('callout')] if str(value or '').strip()]


def _image_prompt(preview,page,index,total,repair=''):
    design=preview['design_system'];exact=_page_text(page)
    return f'''为小红书图文帖生成第 {index}/{total} 页正式成品图。必须调用图片生成工具；生成后用看图能力检查文字、裁切、层级和留白，不合格时在本轮内修正一次，只把最后合格版本作为结果。

画布与质量：竖版 3:4，目标导出 1080x1440，高清，专业中文编辑设计，无水印、无页码、无平台标识。所有关键内容距离边缘至少 8%，不得裁字。
统一视觉系统：{db.dump(design)}
本页类型与版式：{page['page_type']} / {page['layout']}
视觉说明：{page['visual_note']}
图标意象：{page['icon']}

以下文字必须逐字准确、清晰可读、各出现一次，禁止增删、改写、错别字或生成其他可见文字：
{db.dump(exact)}

信息层级：eyebrow 最小；heading 最大；subheading 次级；bullets 形成清晰内容区；callout 作为视觉记忆点。让插画、质感、图标和构图服务信息，不要做成普通办公模板。
{('上一版检查后的修订要求：'+repair) if repair else ''}
完成后只回复 PAGE_DONE。'''


def _qa_prompt(page,index,total,has_reference):
    exact=_page_text(page)
    return f'''严格检查附带的第 {index}/{total} 页小红书成品图。第一张是当前页，{('第二张是上一页的风格参照。' if has_reference else '本页是首图，没有上一页参照。')}
逐项核对：
1. 画面应为竖版 3:4，标题、正文和重点元素没有裁切，边缘有安全留白。
2. 所有可见中文必须清楚，无乱码、错字、粘连和重复。
3. 规定文字必须逐字出现且没有额外文字：{db.dump(exact)}
4. 信息层级、构图、质感达到可直接发布的专业图文质量。
5. {('与上一页配色、字体气质、插画语言一致，但版式允许随内容变化。' if has_reference else '视觉系统清晰，可作为后续页面基准。')}
只有五项全部满足，passed 才能为 true；score 低于 85 时必须判失败。repair_instruction 要写成可直接交给图片生成模型的单次修订指令。只返回结构化 JSON。'''


def _technical_check(relative_path):
    with Image.open(db.confined(relative_path)) as image:
        ratio=image.width/image.height
        return dict(width=image.width,height=image.height,ratio=ratio,valid=image.width>=900 and image.height>=1200 and abs(ratio-.75)<=.08)


def _failed_image_calls(job_id):
    with db.connect() as c:
        return c.execute("SELECT COUNT(*) FROM job_model_calls WHERE job_id=? AND call_key LIKE 'v3:image:%' AND state='failed' AND error='图片生成工具未返回可用图片'",(job_id,)).fetchone()[0]


def _render_local(job_id,run_id,preview,thread_id,model):
    """Finish this branded post when the remote image service is unavailable."""
    job_progress.update(job_id,'rendering',53,'图片服务不可用，正在用已核验的品牌素材完成图文')
    paths=tool_post_render.render(job_id,preview)
    quality=[]
    for index,path in enumerate(paths,1):
        step_id=agent_runtime.start_step(run_id,'local_render',f'本地精确排版第 {index} 页',payload={'page':index,'renderer':'local_brand_cards'})
        relative=path.relative_to(db.ROOT).as_posix()
        record={'page':index,'renderer':'local_brand_cards','technical':_technical_check(relative),'text_source':'structured_preview','brand_asset_sources':'assets/brand-icons/sources.json'}
        agent_runtime.record_artifact(run_id,step_id,'final_page',relative,index,record)
        agent_runtime.finish_step(step_id,'completed',f'第 {index} 页已完成本地排版与尺寸检查',record)
        quality.append(record)
    agent_runtime.update_run(run_id,state='completed',phase='completed',thread_id=thread_id,model=model)
    job_progress.update(job_id,'rendering',94,'全部页面已完成本地精确排版与尺寸检查')
    return dict(run_id=run_id,thread_id=thread_id,model=model,asset_count=len(paths),quality=quality,renderer='local_brand_cards')


def generate_plan_images(job_id,plan_id,preview,config_version_id,*,model_override='gpt-6-astra'):
    pages=preview['image_pages'];run=agent_runtime.ensure_run(job_id,'creative_v3',{
        'version':'3.0','quality_gate':85,'max_attempts':3,'target_size':'1080x1440','renderer':'codex_image_generation'})
    run_id=run['id'];thread_id=run.get('thread_id');previous_final=None;quality=[];model=run.get('model')
    with db.connect() as c: job_attempt=db.one(c,'SELECT attempts FROM jobs WHERE id=?',(job_id,))['attempts']
    agent_runtime.update_run(run_id,state='running',phase='preparing')
    try:
        if _failed_image_calls(job_id)>=3 and tool_post_render.can_render(preview):
            return _render_local(job_id,run_id,preview,thread_id,model)
        for index,page in enumerate(pages,1):
            completed=agent_runtime.completed_page(run_id,index)
            if completed:
                previous_final=completed['relative_path'];quality.append(completed['metadata']);continue
            repair='';accepted=False
            for attempt in range(1,4):
                models.check_cancellation(job_id)
                prompt=_image_prompt(preview,page,index,len(pages),repair)
                step_id=agent_runtime.start_step(run_id,'image_generation',f'生成第 {index} 页 · 第 {attempt} 轮',prompt,{'page':index,'attempt':attempt})
                span=38/max(1,len(pages));low=52+(index-1)*span;attempt_span=span/3
                result=models.generate_text(config_version_id,prompt,job_id,thread_id=thread_id,persistent=True,effort='high',
                    model_override=model_override,base_instructions='你是向阳AI工作台 V3 的专业图文设计代理。只可使用图片生成与看图能力。必须生成真实图片并在本轮看图检查；禁止读取文件、访问网络或调用其他工具。',
                    progress_range=(low+(attempt-1)*attempt_span,low+attempt*attempt_span*.68),
                    progress_message=f'正在生成并检查第 {index}/{len(pages)} 页',recovery_key=f'v3:image:{index}:{attempt}:job{job_attempt}',capability_profile='creative_image')
                thread_id=result.get('thread_id') or thread_id;model=result.get('model') or model
                agent_runtime.update_run(run_id,thread_id=thread_id,model=model,phase='visual_qa')
                candidates=result.get('images') or []
                if not candidates:
                    agent_runtime.finish_step(step_id,'failed','图片工具没有返回成品',{'page':index,'attempt':attempt,'tool_failed':bool(result.get('image_tool_failed'))})
                    if not result.get('image_tool_failed'):
                        raise ValueError(f'第 {index} 页没有调用成功图片工具，请检查所需素材与生成要求。')
                    if attempt==3:
                        if tool_post_render.can_render(preview):
                            return _render_local(job_id,run_id,preview,thread_id,model)
                        raise ValueError(f'第 {index} 页的 Codex 图片工具连续 3 轮连接失败，已保留文案和任务记录；请稍后重试。')
                    models.check_cancellation(job_id)
                    time.sleep(10)
                    continue
                candidate=candidates[-1];technical=_technical_check(candidate['relative_path'])
                artifact=agent_runtime.record_artifact(run_id,step_id,'generated_candidate',candidate['relative_path'],index,{**candidate,'attempt':attempt,'technical':technical})
                qa_images=[_data_url(candidate['relative_path'])]
                if previous_final:qa_images.append(_data_url(previous_final))
                qa_prompt=_qa_prompt(page,index,len(pages),bool(previous_final))
                qa_result=models.generate_text(config_version_id,qa_prompt,job_id,images=qa_images,effort='high',output_schema=VISUAL_QA_SCHEMA,
                    model_override=model_override,base_instructions='你是严格的中文图文成品质检员。只根据附带图片和明确验收项判断，不美化问题，不调用工具。',
                    progress_range=(low+attempt*attempt_span*.68,low+attempt*attempt_span),progress_message=f'正在质检第 {index}/{len(pages)} 页',recovery_key=f'v3:qa:{index}:{attempt}:{artifact["sha256"][:16]}')
                import json
                qa=json.loads(qa_result['text']);passed=bool(technical['valid'] and qa.get('passed') and qa.get('text_exact') and qa.get('legible') and qa.get('safe_layout') and qa.get('style_consistent') and float(qa.get('score') or 0)>=85)
                record={'page':index,'attempt':attempt,'technical':technical,'visual':qa}
                if passed:
                    final=agent_runtime.promote_plan_image(run_id,step_id,candidate['relative_path'],plan_id,index,record)
                    previous_final=final['relative_path'];quality.append(record);accepted=True
                    agent_runtime.finish_step(step_id,'completed',f'第 {index} 页通过质量门（{qa.get("score")}分）',record)
                    break
                repair=str(qa.get('repair_instruction') or '修复全部文字、裁切、留白与风格一致性问题。')
                agent_runtime.finish_step(step_id,'needs_revision',f'第 {index} 页未通过，进入第 {attempt+1} 轮' if attempt<3 else f'第 {index} 页三轮均未通过',record)
            if not accepted:raise ValueError(f'第 {index} 页连续 3 轮未通过文字与视觉质量门，未保存为正式成品。')
        agent_runtime.update_run(run_id,state='completed',phase='completed',thread_id=thread_id,model=model)
        job_progress.update(job_id,'rendering',94,'全部页面已通过 Codex 看图与独立质量检查')
        return dict(run_id=run_id,thread_id=thread_id,model=model,asset_count=len(pages),quality=quality)
    except BaseException:
        agent_runtime.update_run(run_id,state='failed',phase='failed',thread_id=thread_id,model=model)
        raise
