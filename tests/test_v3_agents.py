import json
from unittest.mock import patch

from PIL import Image

from backend import creative_agent,db,worker
from test_workspace import client


def preview_fixture():
    return dict(
        design_system=dict(style_summary='米白手绘信息图',background='#FAF5EA',secondary_background='#EAF0F5',primary='#0D2B5B',accent='#F59A45',text='#15233B',surface='#FFFFFF'),
        image_pages=[dict(page_type='cover',layout='hero',eyebrow='AI实战',heading='AI创作工作流',subheading='从策划到复盘',bullets=['先定目标','再做检查'],callout='每一步都有证据',icon='spark',visual_note='米白纸张、深蓝线稿、橙色重点')],
    )


def candidate(relative):
    path=db.confined(relative);path.parent.mkdir(parents=True,exist_ok=True)
    Image.new('RGB',(1086,1448),'#faf5ea').save(path,format='PNG')
    return dict(relative_path=relative,width=1086,height=1448,revised_prompt='fixture',status='completed')


def qa(passed,score,repair=''):
    return dict(passed=passed,score=score,text_exact=passed,legible=True,safe_layout=True,style_consistent=True,
        observed_text=['AI创作工作流'],issues=[] if passed else ['标题少字'],repair_instruction=repair)


def test_v3_image_agent_revises_then_promotes_exact_publish_size(client):
    worker.worker.stop();job=worker.enqueue('plan',{})
    first=candidate('exports/agent-staging/test/first.png');second=candidate('exports/agent-staging/test/second.png')
    responses=[
        dict(text='PAGE_DONE',model='test',thread_id='image-thread',images=[first]),
        dict(text=json.dumps(qa(False,72,'修复标题文字'),ensure_ascii=False),model='test'),
        dict(text='PAGE_DONE',model='test',thread_id='image-thread',images=[second]),
        dict(text=json.dumps(qa(True,93),ensure_ascii=False),model='test'),
    ]
    with patch('backend.models.generate_text',side_effect=responses):
        result=creative_agent.generate_plan_images(job['id'],job['id'],preview_fixture(),'codex-v1',model_override='test')
    final=db.ROOT/'exports'/'plan-assets'/job['id']/'page-01.png'
    with Image.open(final) as image:assert image.size==(1080,1440)
    assert result['asset_count']==1 and result['thread_id']=='image-thread'
    with db.connect() as c:
        run=db.one(c,'SELECT * FROM agent_runs WHERE job_id=?',(job['id'],))
        steps=db.rows(c,'SELECT status FROM agent_steps WHERE run_id=? ORDER BY ordinal',(run['id'],))
        artifacts=db.rows(c,'SELECT kind FROM agent_artifacts WHERE run_id=?',(run['id'],))
    assert run['state']=='completed'
    assert [step['status'] for step in steps]==['needs_revision','completed']
    assert [item['kind'] for item in artifacts].count('generated_candidate')==2
    assert [item['kind'] for item in artifacts].count('final_page')==1


def test_v3_image_agent_never_saves_three_failed_rounds_as_formal_output(client):
    import pytest
    worker.worker.stop();job=worker.enqueue('plan',{})
    failed=candidate('exports/agent-staging/test/failed.png')
    responses=[]
    for _ in range(3):
        responses.extend([dict(text='PAGE_DONE',model='test',thread_id='image-thread',images=[failed]),dict(text=json.dumps(qa(False,60,'继续修复'),ensure_ascii=False),model='test')])
    with patch('backend.models.generate_text',side_effect=responses),pytest.raises(ValueError,match='连续 3 轮'):
        creative_agent.generate_plan_images(job['id'],job['id'],preview_fixture(),'codex-v1',model_override='test')
    assert not (db.ROOT/'exports'/'plan-assets'/job['id']/'page-01.png').exists()
    with db.connect() as c:assert db.one(c,'SELECT state FROM agent_runs WHERE job_id=?',(job['id'],))['state']=='failed'


def test_v3_image_agent_retries_missing_tool_result_and_reuses_finished_page(client):
    worker.worker.stop();job=worker.enqueue('plan',{})
    image=candidate('exports/agent-staging/test/recovered.png')
    responses=[
        dict(text='图片工具连接失败',model='test',thread_id='image-thread',images=[],image_tool_failed=True),
        dict(text='PAGE_DONE',model='test',thread_id='image-thread',images=[image]),
        dict(text=json.dumps(qa(True,92),ensure_ascii=False),model='test'),
    ]
    with patch('backend.models.generate_text',side_effect=responses) as generate,patch('backend.creative_agent.time.sleep'):
        result=creative_agent.generate_plan_images(job['id'],job['id'],preview_fixture(),'codex-v1',model_override='test')
    assert generate.call_count==3 and result['asset_count']==1
    with db.connect() as c:
        run=db.one(c,'SELECT * FROM agent_runs WHERE job_id=?',(job['id'],))
        steps=db.rows(c,'SELECT status FROM agent_steps WHERE run_id=? ORDER BY ordinal',(run['id'],))
        artifacts=db.rows(c,"SELECT kind FROM agent_artifacts WHERE run_id=?",(run['id'],))
    assert [step['status'] for step in steps]==['failed','completed']
    assert [item['kind'] for item in artifacts].count('final_page')==1
    with patch('backend.models.generate_text',side_effect=AssertionError('finished page was regenerated')):
        reused=creative_agent.generate_plan_images(job['id'],job['id'],preview_fixture(),'codex-v1',model_override='test')
    assert reused['asset_count']==1
