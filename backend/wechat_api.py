"""Small client for the public WeChat Official Account draft API."""
import re

import httpx

API = 'https://api.weixin.qq.com'


def post_json(url, payload):
    try:
        return httpx.post(url,json=payload,timeout=45,trust_env=False,follow_redirects=False).json()
    except (httpx.HTTPError,ValueError):
        raise OSError('微信响应无效') from None


def post_file(url, file_path):
    try:
        with file_path.open('rb') as asset:
            return httpx.post(url,files={'media':(file_path.name,asset,'image/jpeg')},timeout=90,
                              trust_env=False,follow_redirects=False).json()
    except (httpx.HTTPError,ValueError):
        raise OSError('微信素材响应无效') from None


def local_image_sources(content):
    urls = re.findall(r'<img\b[^>]*\bsrc=[\'\"]([^\'\"]+)[\'\"]',content,re.I)
    return [url for url in urls if not url.startswith(('https://','http://'))]
