"""Local insight archive and the WorkBuddy blue editorial article format."""
from datetime import date
from hashlib import sha256
from html import escape
from pathlib import Path
import importlib.util
import re
from urllib.parse import unquote

from . import local_config, wechat_api
from .providers import ProviderError

ARCHIVE = None
DEFAULT_RULES = Path(__file__).resolve().parents[1] / 'docs' / 'wechat-writing'
AUTHOR = '公众号作者'
INTRO = '欢迎交流，一起学习，共同成长'
WISH = '愿所有人都能够被这个世界温柔以待~'
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI','PingFang SC','Microsoft YaHei',sans-serif"
SERIF = "'Noto Serif SC','Songti SC',SimSun,serif"


def read_file(path, size=256_000):
    with path.open('rb') as source:
        raw = source.read(size + 1)
    if len(raw) > size:
        raise ValueError('本地文件超出可读取大小')
    return raw.decode('utf-8-sig').replace('\r\n','\n')


def insights():
    configured = local_config.value('XIANGYANG_INSIGHTS_DIR')
    if not (configured or ARCHIVE):
        return []
    archive = Path(configured or ARCHIVE).expanduser()
    if not configured and not archive.exists():
        return []
    try:
        index = read_file(archive / 'INDEX.md')
    except (OSError, UnicodeError):
        raise ValueError('无法读取「灵感觉察」索引，请检查 Obsidian 档案目录。') from None
    records = []
    root = archive.resolve()
    for day, block in re.findall(r'^## (\d{4}-\d{2}-\d{2})\s*\n(.*?)(?=^## |\Z)', index, re.M | re.S):
        try:
            date.fromisoformat(day)
        except ValueError:
            continue
        for title, entry in re.findall(r'^### ([^\n]+)\n(.*?)(?=^### |\Z)', block, re.M | re.S):
            link = re.search(r'^- (?:详细记录|记录)：\[[^\]]+\]\(([^\r\n]+\.md)\)', entry, re.M)
            if not link:
                continue
            filename = unquote(link[1])
            target = (root / filename).resolve()
            if target.parent != root or not target.is_file():
                continue
            summary = re.search(r'^- 核心观点：(.+)', entry, re.M)
            outline = re.split(r'[；;。]\s*', summary[1]) if summary else []
            records.append(dict(id=sha256(target.name.encode()).hexdigest()[:24], date=day,
                                title=re.sub(r'^\d+\s+', '', title.strip()),
                                outline=[point.strip()[:110] for point in outline if point.strip()][:4], file=target))
    return sorted({item['id']:item for item in records}.values(),key=lambda item:item['date'], reverse=True)


def source_material(path):
    """Read relevant sections only, skipping private transcripts, prices and source links."""
    raw = read_file(path)
    parts = re.findall(r'^## ([^\n]+)\n(.*?)(?=^## |\Z)', raw, re.M | re.S)
    keep = [content for header, content in parts if header.strip() in (
        '核心观点', '原话记录', '本人原话', '延伸思考', '当前材料与未验证项')]
    if not keep:
        keep = [content for header, content in parts if '观点' in header or '觉察' in header]
    lines = []
    for line in '\n'.join(keep).splitlines():
        if re.search(r'报价|预算|元/人天|微信号|手机号|合同金额|https?://', line):
            continue
        lines.append(re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', line))
    return '\n'.join(lines).strip()[:15_000]


def skill_text(relative):
    external = local_config.value('XIANGYANG_WECHAT_SKILL_DIR')
    path = (Path(external).expanduser() / relative) if external else (DEFAULT_RULES / Path(relative).name)
    try:
        return read_file(path, 80_000)
    except (OSError, UnicodeError):
        raise ProviderError('指定 WorkBuddy 公众号 Skill 缺少所需文件，请检查安装目录。', 'blocked_config') from None


def skill_module(name):
    external = local_config.value('XIANGYANG_WECHAT_SKILL_DIR')
    if not external and name=='wx_draft':
        return wechat_api
    path = Path(external).expanduser() / 'scripts' / f'{name}.py'
    if not path.is_file():
        raise ProviderError('指定 WorkBuddy 公众号 Skill 缺少所需脚本。', 'blocked_config')
    spec = importlib.util.spec_from_file_location(f'workspace_skill_{name}', path)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except (ImportError, OSError):
        raise ProviderError('工作台无法加载公众号 Skill 脚本，请检查本机安装。', 'blocked_config') from None
    return module


def identity(nickname=''):
    author = local_config.value('XIANGYANG_WECHAT_AUTHOR',default=nickname or AUTHOR)[:32]
    return dict(author=author,intro=local_config.value('XIANGYANG_WECHAT_FOOTER',default=INTRO)[:320])


def render(article, observed_date, image_refs=None, identity_data=None):
    """Only the trusted renderer writes markup. All model text is escaped."""
    refs = image_refs or {}
    author_data = identity_data or identity()
    def paragraphs(lines):
        return ''.join('<p style="margin:0 0 17px;font-size:16px;line-height:1.95;letter-spacing:.4px;">'
                       + escape(line) + '</p>' for line in lines)
    result = [f'<section style="max-width:760px;margin:0 auto;background:#fff;color:#364857;font-family:{FONT};">',
              '<section style="background:#f5f8fb;border-top:4px solid #315f88;border-bottom:1px solid #d9e3ed;padding:25px 15px 20px;">',
              '<p style="margin:0 0 14px;color:#58738d;font-size:11px;letter-spacing:2px;font-weight:700;">PRACTICE NOTES / AI &amp; REFLECTION</p>',
              f'<h1 style="margin:0;color:#193650;font-size:30px;line-height:1.5;font-family:{SERIF};">{escape(article["title"])}</h1>',
              '<p style="margin:14px 0;color:#58738d;font-size:15px;line-height:1.85;">' + escape(article['subtitle']) + '</p>',
              '<div style="width:35px;height:2px;background:#4778a4;"></div>',
              f'<p style="margin:10px 0 0;color:#58738d;font-size:11px;">{escape(author_data["author"])}　{escape(observed_date)}</p></section>',
              '<section style="padding:23px 15px 18px;">', paragraphs(article['intro'])]
    for index, section in enumerate(article['sections'], 1):
        result.extend(['<section style="margin:28px 0 0;">',
                       f'<p style="margin:0 0 7px;color:#58738d;font-size:11px;letter-spacing:1.5px;"><span style="border:1px solid #b9ccde;padding:1px 6px;margin-right:8px;color:#315f88;font-weight:700;">{index:02d}</span>{escape(section["label"])}</p>',
                       f'<h2 style="margin:0;color:#1c405f;font-size:22px;line-height:1.55;">{escape(section["title"])}</h2>',
                       '<div style="width:28px;height:2px;margin:9px 0 18px;background:#7898b5;"></div>',
                       paragraphs(section['paragraphs'])])
        if ref := refs.get(section['id']):
            result.append(f'<figure style="margin:17px 0 23px;"><img src="{escape(ref,quote=True)}" alt="{escape(section["title"],quote=True)}配图" style="display:block;width:100%;height:auto;" /></figure>')
        result.append('</section>')
    topics = '　'.join('#' + topic.strip().lstrip('#') for topic in article['topics'] if topic.strip().lstrip('#'))
    if topics:
        result.append(f'<p style="margin:22px 0 0;color:#58738d;font-size:13px;">{escape(topics)}</p>')
    result.extend(['</section><section style="padding:18px 15px;background:#f1f6fb;border-top:1px solid #d9e3ed;text-align:center;">',
                   f'<p style="font-size:15px;color:#315f88;">{escape(author_data["intro"])}</p><p style="color:#315f88;font-size:16px;font-weight:700;">{WISH}</p></section></section>'])
    return ''.join(result)
