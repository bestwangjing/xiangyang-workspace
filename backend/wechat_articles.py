"""Refresh public WeChat article summaries into the local SQLite store."""

from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import httpx

from . import db, sync
from .providers import ProviderError, provider_secret, reserve_call
from .worker import enqueue


ENDPOINT = 'https://api.tikhub.io/api/v1/wechat_mp/v2/fetch_account_articles'
BEIJING = timezone(timedelta(hours=8))
MAX_PAGES = 10


def _biz(url):
    parsed = urlparse(url)
    if parsed.hostname != 'mp.weixin.qq.com':
        raise ProviderError('公众号文章链接来源异常，未写入数据')
    biz = parse_qs(parsed.query).get('__biz', [''])[0]
    if not biz:
        raise ProviderError('公众号文章缺少账号标识，未写入数据')
    return biz


def parse_articles(data, existing_biz):
    if not isinstance(data, dict) or not isinstance(data.get('articles'), list):
        raise ProviderError('TikHub 公众号文章列表结构异常，未写入数据')
    articles = data['articles']
    if not articles:
        raise ProviderError('TikHub 未返回公众号文章，已保留原有列表')
    result = []
    seen = set()
    for item in articles:
        if not isinstance(item, dict):
            raise ProviderError('TikHub 公众号文章条目结构异常，未写入数据')
        article_id = item.get('app_msg_id')
        title = item.get('title')
        url = item.get('url')
        cover = item.get('cover')
        timestamp = item.get('create_time')
        if not isinstance(article_id, (str, int)) or isinstance(article_id, bool) or not str(article_id).isdigit():
            raise ProviderError('公众号文章 ID 无效，未写入数据')
        if not isinstance(title, str) or not title.strip() or not isinstance(url, str):
            raise ProviderError('公众号文章标题或链接缺失，未写入数据')
        biz = _biz(url)
        if existing_biz and biz != existing_biz:
            raise ProviderError('公众号文章账号与现有列表不一致，未写入数据')
        if not existing_biz:
            existing_biz = biz
        if cover is not None and (not isinstance(cover, str) or urlparse(cover).hostname != 'mmbiz.qpic.cn'):
            raise ProviderError('公众号文章封面来源异常，未写入数据')
        if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)) or timestamp <= 0:
            raise ProviderError('公众号文章发布时间无效，未写入数据')
        key = str(article_id)
        if key in seen:
            continue
        seen.add(key)
        result.append(dict(app_msg_id=key, title=title.strip(), digest=item.get('digest') if isinstance(item.get('digest'), str) else None,
                           url=url, cover_url=cover, published_at=datetime.fromtimestamp(timestamp, BEIJING).isoformat()))
    return result


def enqueue_refresh():
    with db.connect() as c:
        account = db.one(c, "SELECT platform_account_id FROM accounts WHERE platform='wechat'")
        source = db.one(c, "SELECT credential_ref FROM provider_settings WHERE provider='tikhub'")
    if not account or not account['platform_account_id']:
        raise ValueError('请先配置公众号原始 ID')
    if not source or not source['credential_ref']:
        raise ValueError('请先在数据源设置中配置 TikHub')
    username = account['platform_account_id']
    minute = datetime.now(BEIJING).strftime('%Y%m%d%H%M')
    return enqueue('wechat_articles_fetch', {'username': username}, 'wechat_articles:' + sync.digest(username)[:12] + ':' + minute, exclusive=True)


def run_fetch(job_id, payload):
    username = payload['username']
    with db.connect() as c:
        existing = db.one(c, 'SELECT url FROM wechat_articles ORDER BY published_at DESC LIMIT 1')
    existing_biz = _biz(existing['url']) if existing else None
    secret = provider_secret('tikhub')
    articles = []
    seen_ids = set()
    seen_offsets = set()
    offset = None
    for page in range(MAX_PAGES):
        reserve_call('tikhub', 'wechat_articles_fetch')
        request = {'username': username, 'page_size': 20, 'raw': False}
        if offset:
            request['offset'] = offset
        try:
            response = httpx.post(ENDPOINT, headers={'Authorization': 'Bearer ' + secret},
                                  json=request, timeout=35, follow_redirects=False)
        except httpx.HTTPError:
            raise ProviderError('TikHub 公众号文章请求失败；未自动重复付费调用') from None
        if response.status_code != 200:
            raise ProviderError(f'TikHub 公众号文章请求失败（HTTP {response.status_code}）；未写入数据')
        try:
            body = response.json()
        except ValueError:
            raise ProviderError('TikHub 公众号文章响应格式异常；未写入数据') from None
        if not isinstance(body, dict) or body.get('code') != 200:
            raise ProviderError('TikHub 未成功返回公众号文章；未写入数据')
        data = body.get('data')
        page_articles = parse_articles(data, existing_biz)
        if not existing_biz:
            existing_biz = _biz(page_articles[0]['url'])
        for item in page_articles:
            if item['app_msg_id'] not in seen_ids:
                seen_ids.add(item['app_msg_id'])
                articles.append(item)
        next_offset = data.get('next_offset')
        if not next_offset:
            offset = None
            break
        if not isinstance(next_offset, str) or next_offset in seen_offsets:
            raise ProviderError('TikHub 公众号文章翻页标识异常；未写入数据')
        seen_offsets.add(next_offset)
        offset = next_offset
    observed = db.now()
    with db.connect() as c:
        for item in articles:
            c.execute('''INSERT INTO wechat_articles(app_msg_id,title,digest,url,cover_url,published_at,collected_at,source)
                         VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(app_msg_id) DO UPDATE SET
                         title=excluded.title,digest=excluded.digest,url=excluded.url,cover_url=excluded.cover_url,
                         published_at=excluded.published_at,collected_at=excluded.collected_at,source=excluded.source''',
                      (item['app_msg_id'], item['title'], item['digest'], item['url'], item['cover_url'], item['published_at'], observed, 'tikhub_wechat_mp_v2'))
        db.audit(c, 'wechat_articles_refreshed', job_id)
    return dict(saved=len(articles), pages=page + 1, has_more=bool(offset), updated_at=observed)
