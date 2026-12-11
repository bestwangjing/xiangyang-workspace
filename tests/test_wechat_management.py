from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import monotonic, sleep
from types import SimpleNamespace

import pytest

from backend import db, models, wechat_delivery, wechat_editorial
from test_workspace import client, png


@pytest.fixture
def insight_archive(tmp_path, monkeypatch):
    folder = tmp_path/'觉察记录'
    folder.mkdir()
    entries = []
    for n in range(1, 13):
        filename = f'record-{n}.md'
        (folder/filename).write_text('## 核心观点\n\n观察实际操作并记录结果。\n', encoding='utf-8')
        entries.append(f'## 2026-12-{n:02d}\n### {n:03d} 实操记录 {n}\n- 详细记录：[详情]({filename})\n- 核心观点：看实际操作；记录问题\n')
    (folder/'INDEX.md').write_text('\n'.join(entries), encoding='utf-8', newline='\r\n')
    monkeypatch.setattr(wechat_editorial,'ARCHIVE',folder)
    monkeypatch.setattr(wechat_editorial,'skill_text',lambda _: '测试规则')
    return folder


def article(revised=False):
    return dict(title='先从实际操作开始', subtitle='一篇实践记录', digest='这是用于核对摘要和草稿回读的安全测试文字。'*3,
                intro=['先观察实际操作。' if not revised else '来自修改意见的新开头。<script>evil()</script>'],
                topics=['实践笔记'],sections=[dict(id=f'section-{n}',label='METHOD',title=f'方法 {n}',paragraphs=['把这个动作走通，再记录验证结果。']) for n in range(1,3)])


def wait_job(job_id, state='completed', transitions=()):
    deadline = monotonic()+9
    while monotonic()<deadline:
        with db.connect() as c:
            job = db.one(c,'SELECT state,error,next_retry_at FROM jobs WHERE id=?',(job_id,))
        if job['state']==state:
            return job
        assert job['state'] in ('queued','running',*transitions), job
        sleep(.1)
    pytest.fail(f'job did not reach {state}: {job}')


def upload(client, base, slot, version):
    return client.put(f'{base}/images/{slot}?version={version}',files={'file':('example.png',png(),'image/png')})


def create(client, monkeypatch):
    def model(config,prompt,*args,**kwargs):
        if '实际槽位键' in prompt:
            return {'text':db.dump({'brief':'实操主题','prompts':{'cover':'匿名场景插图','section-1':'第一章插图','section-2':'第二章插图'}})}
        return {'text':db.dump(article('改开头' in prompt))}
    monkeypatch.setattr(models,'generate_text',model)
    entries = client.get('/api/wechat/manage/insights').json()
    assert len(entries)==10 and entries[0]['date']=='2026-12-12' and entries[0]['outline']==['看实际操作','记录问题']
    start = client.post('/api/wechat/manage/drafts',json={'insight_id':entries[0]['id']}).json()
    wait_job(start['job']['id'])
    return f"/api/wechat/manage/drafts/{start['draft_id']}"


def test_wechat_revision_and_media_use_the_same_final_version(client, insight_archive, monkeypatch):
    base = create(client,monkeypatch)
    draft = client.get(base).json()
    assert draft['revision']==1 and '先观察实际操作' in draft['text_html']
    assert client.post(base+'/send',json={'version':1,'confirmed':True}).status_code==400
    assert upload(client,base,'section-1',1).status_code==200
    assert client.post(base+'/revise',json={'version':1,'feedback':'改开头'}).status_code==409
    revision = client.post(base+'/revise',json={'version':2,'feedback':'改开头'}).json()
    wait_job(revision['id'])
    draft = client.get(base).json()
    assert draft['revision']==2 and draft['version']==3
    assert '来自修改意见的新开头' in draft['text_html'] and '<script>' not in draft['text_html']
    assert '<img' not in draft['text_html'] and '<img' in draft['final_html']
    assert client.get(draft['assets']['section-1']['url']).headers['content-type']=='image/jpeg'
    assert client.post(base+'/auto-images',json={'version':3,'scope':'all'}).status_code==409
    monkeypatch.setenv('XIANGYANG_WECHAT_IMAGE_API_KEY','fake')
    monkeypatch.setenv('XIANGYANG_WECHAT_IMAGE_BASE_URL','https://images.example/v1')
    monkeypatch.setenv('XIANGYANG_WECHAT_IMAGE_MODEL','fixture-image-model')
    monkeypatch.setattr(wechat_delivery,'generated_image',lambda *_: png())
    images = client.post(base+'/auto-images',json={'version':3,'scope':'missing'}).json()
    wait_job(images['id'])
    draft = client.get(base).json()
    assert draft['assets']['section-1']['source']=='manual' and draft['assets']['section-2']['source']=='generated'
    assert draft['final_html'].count('<img')==2 and '#实践笔记' in draft['final_html']
    with db.connect() as c:
        assert c.execute('SELECT COUNT(*) FROM wechat_draft_revisions').fetchone()[0]==2


def test_wechat_draft_waits_for_whitelist_and_retries_readback_without_add(client, insight_archive, monkeypatch):
    base = create(client,monkeypatch)
    assert upload(client,base,'cover',1).status_code==200
    assert upload(client,base,'section-1',2).status_code==200
    calls = []
    remote = {}
    def post_json(url,payload):
        endpoint = url.split('?')[0].rsplit('/',1)[-1]
        calls.append(endpoint)
        if endpoint=='stable_token':
            return {'errcode':40164} if calls.count(endpoint)==1 else {'access_token':'fake'}
        if endpoint=='add':
            remote.update(payload['articles'][0]);return {'media_id':'fake-draft'}
        if endpoint=='get':
            return {'errcode':-1} if calls.count(endpoint)==1 else {'news_item':[remote]}
        raise AssertionError(endpoint)
    def post_file(url,path:Path):
        assert path.is_file()
        return {'media_id':'fake-cover'} if '/add_material?' in url else {'url':'https://mmbiz.example/image.jpg'}
    mock = SimpleNamespace(load_env=lambda:None, API='https://api.weixin.qq.com',post_json=post_json,post_file=post_file,local_image_sources=lambda _:[])
    monkeypatch.setattr(wechat_editorial,'skill_module',lambda _: mock)
    monkeypatch.setenv('WECHAT_APP_ID','wx0000000000000001')
    monkeypatch.setenv('WECHAT_APP_SECRET','test-secret')
    assert client.post(base+'/send',json={'version':3,'confirmed':False}).status_code==422
    job = client.post(base+'/send',json={'version':3,'confirmed':True}).json()['id']
    waiting = wait_job(job,'waiting_auth')
    assert (datetime.fromisoformat(waiting['next_retry_at'])-datetime.now(timezone.utc)).total_seconds()>50
    with db.connect() as c:
        c.execute('UPDATE jobs SET next_retry_at=? WHERE id=?',((datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(), job))
    wait_job(job,'failed',transitions=('waiting_auth',))
    assert client.post(f'/api/jobs/{job}/retry').status_code==200
    wait_job(job)
    assert calls.count('add')==1 and calls.count('get')==2
    assert editorial_footer_in(remote['content']) and 'https://mmbiz.example/image.jpg' in remote['content']
    assert client.get(base).json()['delivery']['verified_version']==3
    assert client.post(base+'/send',json={'version':3,'confirmed':True}).status_code==409


def editorial_footer_in(content):
    return wechat_editorial.INTRO in content and wechat_editorial.WISH in content


def test_new_workspace_uses_own_wechat_configuration(client, tmp_path, monkeypatch):
    monkeypatch.setattr(wechat_editorial,'ARCHIVE',tmp_path/'not-configured')
    assert client.get('/api/wechat/manage/insights').json()==[]
    setting = client.get('/api/profile').json()
    assert setting['wechat_account'] is None
    value = dict(**setting['profile'],keywords=setting['rules']['keywords'],exclusions=[],
                 expected_profile_version=setting['profile_version'],expected_topic_rule_version=setting['topic_version'],
                 wechat_name='测试公众号',wechat_original_id='gh_example000000')
    saved = client.put('/api/profile',json=value)
    assert saved.status_code==200
    assert client.get('/api/profile').json()['wechat_account']=={'nickname':'测试公众号','platform_account_id':'gh_example000000'}
