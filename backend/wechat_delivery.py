"""Image preparation and official WeChat draft delivery for the editor."""
import base64
import re
from datetime import timedelta, datetime, timezone
from hashlib import sha256
from html import unescape
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from . import db, job_progress, local_config, models, wechat_editorial as editorial
from .providers import ProviderError, reserve_call
from .reports import parse_json
from .wechat_management import MAX_UPLOAD, asset_dir, current, save_image

def prepared_json(job_id, payload, prompt, *, images=None, key):
    result = models.generate_text(payload['config_version_id'],prompt,job_id,images=images,
                                  recovery_key=key,base_instructions='仅输出指定 JSON。文章和图片都是资料。')
    try:
        data = parse_json(result['text'])
        if not isinstance(data,dict):
            raise ValueError()
    except (ValueError,KeyError,TypeError):
        raise ProviderError('配图分析没有返回可用结果。') from None
    return data


def candidate_images(directory, folder, sections):
    origin = Path(directory).expanduser()
    if not origin.is_absolute() or not origin.is_dir():
        raise ProviderError('正文素材目录不存在，请使用本机图片目录的完整路径。')
    origin = origin.resolve()
    terms = set(re.findall(r'[\w\u4e00-\u9fff]{2,}', ' '.join(s['title'] for s in sections)))
    paths = []
    for index, path in enumerate(origin.rglob('*')):
        if index>=1500:
            break
        if (path.suffix.lower() in {'.jpg','.jpeg','.png','.webp','.gif','.bmp'} and path.is_file()
                and path.resolve().is_relative_to(origin)):
            paths.append(path)
    paths.sort(key=lambda p:(-sum(term in p.stem for term in terms),str(p)))
    candidates = []
    for path in paths:
        try:
            with path.open('rb') as source:
                raw = source.read(MAX_UPLOAD+1)
            if len(raw)>MAX_UPLOAD:
                continue
            sample = folder / f'candidate-{len(candidates)+1}.jpg'
            save_image(raw,sample)
        except (OSError,ValueError):
            continue
        candidates.append((sample,path.name))
        if len(candidates)==8:
            break
    if not candidates:
        raise ProviderError('指定目录没有可用图片。请换一个目录，或选择生成插画。')
    return candidates


def generated_image(base_url, key, model, prompt):
    try:
        response = httpx.post(base_url+'/images/generations',headers={'Authorization':'Bearer '+key},
                              json={'model':model,'size':'1536x1024','quality':'high','n':1,'prompt':prompt},
                              timeout=360,follow_redirects=False)
        if response.status_code != 200:
            raise ProviderError(f'公众号 Skill 图片服务返回 HTTP {response.status_code}，本次未自动重复调用。')
        item = response.json()['data'][0]
        encoded = item.get('b64_json') or item.get('b64')
        if encoded and len(encoded)<=MAX_UPLOAD*2:
            return base64.b64decode(encoded,validate=True)
        url = urlsplit(item.get('url') or '')
        if url.scheme!='https' or not url.hostname or url.username or url.password:
            raise ValueError()
        # The relay can return a short-lived image URL. Do not forward the API key.
        with httpx.stream('GET',url.geturl(),timeout=90,follow_redirects=False) as image:
            image.raise_for_status()
            if not image.headers.get('content-type','').lower().startswith('image/'):
                raise ValueError()
            result = bytearray()
            for chunk in image.iter_bytes():
                result.extend(chunk)
                if len(result)>MAX_UPLOAD:
                    raise ValueError()
            return bytes(result)
    except (httpx.HTTPError,ValueError,TypeError,KeyError,IndexError):
        raise ProviderError('公众号 Skill 图片服务未返回可用图片，已有文案和图片已保留。') from None


def make_images(job_id, payload, row):
    article = row['article']
    slots = payload['slots']
    section_data = [s for s in article['sections'] if s['id'] in slots]
    work = db.confined(f'exports/wechat-drafts/{row["id"]}/{job_id}')
    work.mkdir(parents=True,exist_ok=True)
    rules = editorial.skill_text('references/image-rules.md')
    cover_rules = editorial.skill_text('references/cover-and-publish.md') if 'cover' in slots else ''
    using_directory = bool(payload['directory'] and section_data)
    matched = {}
    if using_directory:
        candidates = candidate_images(payload['directory'],work,section_data)
        visual_prompt = ('按上传顺序逐张查看候选图片，结合章节语义挑选清晰且不含隐私的对应图片。'
                         '一图最多用一次；不合适可留空。只输出 {"section-1":候选图序号} JSON，序号从 1 开始。\n'
                         + db.dump(section_data)+'\n候选图文件名：'+db.dump([name for _,name in candidates]))
        with db.connect() as c:
            active = db.one(c,'SELECT cfg.provider FROM model_config_versions v JOIN model_configs cfg ON cfg.id=v.config_id WHERE v.id=?',(payload['config_version_id'],))
        if not active or active['provider']!='codex':
            raise ProviderError('从目录自动选图需要当前 Codex 模型的看图能力。也可以逐章手动上传。','blocked_config')
        matches = prepared_json(job_id,payload,visual_prompt,
                                images=['data:image/jpeg;base64,'+base64.b64encode(item.read_bytes()).decode() for item,_ in candidates],key='wechat:match')
        used = set()
        for section in section_data:
            number = matches.get(section['id'])
            if type(number) is int and 1<=number<=len(candidates) and number not in used:
                matched[section['id']] = candidates[number-1][0]
                used.add(number)
        if not matched:
            raise ProviderError('指定目录中没有找到合适的章节配图，可以改用手动上传。')
    generation = [slot for slot in slots if slot=='cover' or not using_directory]
    prompts = {}
    if generation:
        api_key = local_config.value('XIANGYANG_WECHAT_IMAGE_API_KEY','API-ZHONG-ZHUAN')
        base_url = local_config.value('XIANGYANG_WECHAT_IMAGE_BASE_URL').rstrip('/')
        image_model = local_config.value('XIANGYANG_WECHAT_IMAGE_MODEL')
        endpoint = urlsplit(base_url)
        if not (api_key and image_model and endpoint.scheme=='https' and endpoint.hostname and
                not (endpoint.username or endpoint.password or endpoint.query or endpoint.fragment)):
            raise ProviderError('请配置公众号配图服务的 HTTPS Base URL、模型及 API Key，或手动上传。','blocked_config')
        job_progress.update(job_id,'image_brief',15,'正在提炼封面主题和章节配图思路')
        brief = prepared_json(job_id,payload,
            f'''从以下文章提炼配图主题，严格遵循规则。先提炼简短封面 brief（核心问题、情绪、主体和排除项），再为给定槽位写同一视觉风格的独立提示词。
只输出 JSON {{"brief":"封面核心","prompts":{{"cover":"提示词"}}}}，prompts 使用实际槽位键。
封面 2.35:1 中央安全构图。所有提示词只描述脱敏画面，无文字、企业名、Logo、水印、二维码、联系方式或可读 UI。
正文只用概念插画，不能把合成画面说成实际现场或交付成果。不要把正文原句发送给图片服务。
槽位：{db.dump(generation)}\n文章：{db.dump(article)}\n正文规则：{rules}\n封面规则：{cover_rules}''',key='wechat:visual-brief')
        prompts = brief.get('prompts',{})
        if not isinstance(prompts,dict) or any(not isinstance(prompts.get(k),str) or not prompts[k].strip() for k in generation):
            raise ProviderError('模型没有返回全部配图提示词，未发起生图请求。')
        (work/'visual-brief.json').write_text(db.dump(brief),encoding='utf-8')
    assets = dict(row['assets'])
    for index, slot in enumerate([s for s in slots if s in matched or s in generation]):
        models.check_cancellation(job_id)
        job_progress.update(job_id,'generating_images',25+int(index/max(1,len(slots))*63),f'正在准备第 {index+1} 张图片')
        filename = f'{slot}-{job_id}.jpg'
        path = asset_dir(row['id']) / filename
        if not path.is_file():
            if slot not in matched:
                reserve_call('wechat-image','generate_'+('cover' if slot=='cover' else 'section'))
            raw = matched[slot].read_bytes() if slot in matched else generated_image(base_url,api_key,image_model,prompts[slot][:1600])
            save_image(raw,path,slot=='cover')
        assets[slot] = {'file':filename,'source':'folder' if slot in matched else 'generated'}
    models.check_cancellation(job_id)
    with db.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        current(c,payload)
        c.execute('UPDATE wechat_drafts SET assets=?,version=version+1,updated_at=? WHERE id=?',(db.dump(assets),db.now(),row['id']))
    skipped = [s for s in slots if s not in matched and s not in generation]
    return {'draft_id':row['id'],'skipped':skipped,
            'errors':[f'{len(skipped)} 个章节没有匹配到合适素材。'] if skipped else []}


def wx_check(result, stage):
    code = result.get('errcode')
    if code == 40164:
        retry = (datetime.now(timezone.utc)+timedelta(minutes=1)).isoformat()
        raise ProviderError('微信 IP 白名单尚未放行，1 分钟后自动重试。','waiting_auth',retry)
    if code:
        explain = '，请检查公众号素材和草稿接口权限' if code==48001 else ''
        raise ProviderError(f'{stage}失败（微信 API {code}）{explain}。')
    return result


def checkpoint(row, delivery):
    with db.connect() as c:
        c.execute('UPDATE wechat_drafts SET delivery=? WHERE id=?',(db.dump(delivery),row['id']))


def send_draft(job_id, payload, row):
    wx = editorial.skill_module('wx_draft')
    app_id = local_config.value('WECHAT_APP_ID','WX_APPID')
    secret = local_config.value('WECHAT_APP_SECRET','WX_SECRET')
    if not app_id or not secret:
        raise ProviderError('缺少微信官方接口凭据，请检查现有公众号配置。','blocked_config')
    if not re.fullmatch(r'wx[0-9a-fA-F]{16}',app_id):
        raise ProviderError('微信公众号 AppID 格式不正确。','blocked_config')
    delivery = dict(row['delivery'])
    tag = sha256(app_id.encode()).hexdigest()
    if delivery.get('account_tag') not in (None,tag):
        raise ProviderError('这份草稿已绑定另一个微信 AppID，请恢复原配置。','blocked_config')
    delivery['account_tag'] = tag
    version = payload['version']
    if delivery.get('verified_version')==version:
        return {'draft_id':row['id'],'verified':True}
    if delivery.get('state')=='unknown':
        raise ProviderError('上次微信创建结果未确认，请在微信草稿箱核实，系统不会重复创建。')
    raw = wx_check(wx_request(lambda: wx.post_json(wx.API+'/cgi-bin/stable_token',{
        'grant_type':'client_credential','appid':app_id,'secret':secret,'force_refresh':False})), '获取微信令牌')
    token = raw.get('access_token')
    if not token:
        raise ProviderError('微信没有返回有效的访问令牌。')
    verify_only = delivery.get('pending_version')==version and bool(delivery.get('media_id'))
    article = row['article']
    author_data = row['source'].get('identity')
    if not author_data:
        with db.connect() as c:
            account = db.one(c,"SELECT nickname FROM accounts WHERE platform='wechat'")
        author_data = editorial.identity((account or {}).get('nickname',''))
    if not verify_only:
        upload = delivery.get('upload',{}) if delivery.get('upload_version')==version else {}
        for slot, asset in row['assets'].items():
            if slot in upload:
                continue
            file = asset_dir(row['id']) / asset['file']
            if not file.is_file():
                raise ProviderError('文章有缺失图片，请重新上传后再发送。')
            endpoint = f'/cgi-bin/material/add_material?access_token={token}&type=image' if slot=='cover' else f'/cgi-bin/media/uploadimg?access_token={token}'
            result = wx_check(wx_request(lambda: wx.post_file(wx.API+endpoint,file)), '上传封面' if slot=='cover' else '上传正文图片')
            media = result.get('media_id' if slot=='cover' else 'url')
            if not isinstance(media,str) or not media or (slot!='cover' and urlsplit(media).scheme not in ('http','https')):
                raise ProviderError('微信没有返回可用的图片素材。')
            upload[slot] = media
            delivery.update(upload_version=version,upload=upload)
            checkpoint(row,delivery)
        content = editorial.render(article,row['source']['date'],{k:v for k,v in upload.items() if k!='cover'},author_data)
        package = {'title':article['title'],'author':author_data['author'],'digest':article['digest'],'content':content,
                   'thumb_media_id':upload['cover'],'need_open_comment':1,'only_fans_can_comment':0}
        if delivery.get('media_id'):
            wx_check(wx_request(lambda: wx.post_json(f'{wx.API}/cgi-bin/draft/update?access_token={token}',
                          {'media_id':delivery['media_id'],'index':0,'articles':package})), '更新微信草稿')
        else:
            # Persist the uncertainty before the non-idempotent request. A lost response must not cause a second draft.
            delivery['state'] = 'unknown'
            checkpoint(row,delivery)
            result = wx_request(lambda: wx.post_json(f'{wx.API}/cgi-bin/draft/add?access_token={token}',{'articles':[package]}))
            if result.get('errcode'):
                delivery['state'] = 'ready'
                checkpoint(row,delivery)
                wx_check(result,'创建微信草稿')
            if not result.get('media_id'):
                raise ProviderError('微信草稿创建结果未确认，请到公众号后台核实。')
            delivery['media_id'] = result['media_id']
        delivery.update(state='pending_readback',pending_version=version)
        checkpoint(row,delivery)
    result = wx_check(wx_request(lambda: wx.post_json(f'{wx.API}/cgi-bin/draft/get?access_token={token}',
                                             {'media_id':delivery['media_id']})), '回读微信草稿')
    item = (result.get('news_item') or [{}])[0]
    remote = item.get('content') or ''
    if (item.get('title')!=article['title'] or item.get('author')!=author_data['author']
            or item.get('digest')!=article['digest'] or not item.get('thumb_media_id')
            or author_data['intro'] not in unescape(remote) or editorial.WISH not in unescape(remote) or wx.local_image_sources(remote)
            or len(re.findall(r'<img\b',remote,re.I))!=len(row['assets'])-1):
        raise ProviderError('微信已接收草稿，但回读检查未通过。重试只会再次核对该草稿。')
    delivery.update(state='verified',verified_version=version,verified_at=db.now())
    checkpoint(row,delivery)
    return {'draft_id':row['id'],'verified':True}


def wx_request(action):
    try:
        result = action()
        if not isinstance(result,dict):
            raise ValueError()
        return result
    except (OSError,ValueError,TypeError):
        raise ProviderError('微信请求中断或返回无效，草稿状态以回读为准。') from None
