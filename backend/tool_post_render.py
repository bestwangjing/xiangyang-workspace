"""Exact-text local renderer for the eight-tool XHS post.

Used only when the Codex image tool repeatedly returns no image. Brand marks are
cached from the products' own sites in the user's data root, with sources.json.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import db

W,H=1080,1440
BG='#FFF9F0';INK='#302C28';MUTED='#73665F';PRIMARY='#805039';ACCENT='#B95735';LINE='#E8D7C5';PANEL='#FFFFFF'
TOOLS=[('DeepSeek','deepseek'),('豆包','doubao'),('Kimi','kimi'),('腾讯元宝','yuanbao'),('通义听悟','tingwu'),('讯飞听见','iflyrec'),('WPS AI','wps'),('Canva可画','canva')]
ASSETS=db.ROOT/'assets'/'brand-icons'


def can_render(preview):
    pages=preview.get('image_pages') or []
    cover=' '.join(str(x) for x in (pages[0].get('bullets') or [])) if pages else ''
    return len(pages)==6 and all(name in cover for name,_ in TOOLS) and all((ASSETS/(key+'.png')).is_file() for _,key in TOOLS) and (ASSETS/'xiangyang.png').is_file()


def _font(size,bold=False):
    return ImageFont.truetype('C:/Windows/Fonts/msyhbd.ttc' if bold else 'C:/Windows/Fonts/msyh.ttc',size)


def _lines(draw,text,font,width):
    output=[]
    for para in str(text or '').split('\n'):
        line=''
        for char in para:
            if line and draw.textlength(line+char,font=font)>width:
                output.append(line);line=char
            else:line+=char
        if line:output.append(line)
    return output


def _text(draw,xy,text,size,color=INK,width=900,gap=8,bold=False,max_lines=None):
    font=_font(size,bold);x,y=xy
    lines=_lines(draw,text,font,width)
    if max_lines and len(lines)>max_lines:raise ValueError(f'图文排版溢出：{str(text)[:28]}')
    for line in lines:
        draw.text((x,y),line,font=font,fill=color)
        y+=size+gap
    return y


def _logo(image,key,box):
    x,y,w,h=box
    original=Image.open(ASSETS/(key+'.png')).convert('RGBA')
    alpha=original.getchannel('A').point(lambda value:255 if value>30 else 0)
    content=alpha.getbbox()
    if content:original=original.crop(content)
    original.thumbnail((w,h),Image.Resampling.LANCZOS)
    image.paste(original,(x+(w-original.width)//2,y+(h-original.height)//2),original)


def _base(index,total):
    image=Image.new('RGB',(W,H),BG);d=ImageDraw.Draw(image)
    d.rectangle((0,0,W,14),fill=ACCENT)
    d.ellipse((910,-125,1260,225),fill='#F5E7D6')
    d.line((72,124,1008,124),fill=LINE,width=2)
    _logo(image,'xiangyang',(72,44,192,68))
    _text(d,(932,69),f'{index:02d}/{total:02d}',24,PRIMARY,bold=True)
    return image,d


def _footer(draw,callout):
    draw.rounded_rectangle((72,1324,1008,1390),radius=24,fill=PRIMARY)
    _text(draw,(96,1341),callout,25,'#FFFFFF',width=888,bold=True,max_lines=1)


def _cover(image,d,page):
    _text(d,(72,166),page.get('eyebrow'),27,ACCENT,bold=True)
    _text(d,(72,218),page.get('heading'),69,INK,width=930,gap=2,bold=True,max_lines=2)
    _text(d,(72,398),page.get('subheading'),30,MUTED,width=936,max_lines=1)
    features={}
    for line in page.get('bullets') or []:
        for item in str(line).split('；'):
            if '｜' in item:
                name,feature=item.split('｜',1);features[name.strip()]=feature.strip()
    for i,(name,key) in enumerate(TOOLS):
        row,col=divmod(i,2);x=72+col*478;y=482+row*204
        d.rounded_rectangle((x,y,x+458,y+184),radius=26,fill=PANEL,outline=LINE,width=2)
        d.rounded_rectangle((x+20,y+22,x+124,y+126),radius=22,fill='#F9F3EB')
        _logo(image,key,(x+28,y+30,88,88))
        _text(d,(x+144,y+34),name,32,INK,width=290,bold=True,max_lines=1)
        _text(d,(x+144,y+90),features.get(name,''),27,PRIMARY,width=290,max_lines=1)
        d.line((x+24,y+145,x+434,y+145),fill='#EEE3D6',width=2)
        _text(d,(x+28,y+155),['写作与表达','读材料与检索','录音与会议','办公与排版'][row//1],16,MUTED,width=400,max_lines=1)
    _footer(d,page.get('callout') or '')


def _tool_key(text):
    return next((key for name,key in TOOLS if str(text).startswith(name+'｜')),'')


def _feature(image,d,page):
    _text(d,(72,162),page.get('eyebrow'),25,ACCENT,bold=True,max_lines=1)
    heading_end=_text(d,(72,210),page.get('heading'),58,INK,width=930,gap=6,bold=True,max_lines=2)
    _text(d,(72,heading_end+12),page.get('subheading'),29,MUTED,width=930,gap=6,max_lines=2)
    bullets=page.get('bullets') or []
    if len(bullets)<5:raise ValueError('工具详情页缺少用途、用法或检查项')
    for i in range(2):
        title=str(bullets[i*2]);instruction=str(bullets[i*2+1]);key=_tool_key(title)
        if not key:raise ValueError('工具详情页缺少对应工具标识')
        name=next(n for n,k in TOOLS if k==key)
        y=438+i*363
        d.rounded_rectangle((72,y,1008,y+340),radius=30,fill=PANEL,outline=LINE,width=2)
        d.rounded_rectangle((96,y+22,180,y+106),radius=20,fill='#F9F3EB')
        _logo(image,key,(103,y+29,70,70))
        _text(d,(206,y+40),name,35,INK,width=760,bold=True,max_lines=1)
        purpose=title.split('｜用途：',1)[-1] if '｜用途：' in title else title
        _text(d,(102,y+124),purpose,28,INK,width=862,gap=7,max_lines=2)
        d.rounded_rectangle((96,y+215,984,y+321),radius=20,fill='#F9F3EB')
        _text(d,(116,y+227),instruction,25,PRIMARY,width=846,gap=4,max_lines=3)
    d.rounded_rectangle((72,1170,1008,1300),radius=24,fill='#F3EBDD')
    _text(d,(96,1190),str(bullets[4]),25,INK,width=888,gap=7,max_lines=3)
    _footer(d,page.get('callout') or '')


def _steps(d,page):
    _text(d,(72,162),page.get('eyebrow'),25,ACCENT,bold=True,max_lines=1)
    heading_end=_text(d,(72,210),page.get('heading'),58,INK,width=930,bold=True,max_lines=2)
    _text(d,(72,heading_end+15),page.get('subheading'),29,MUTED,width=930,gap=6,max_lines=2)
    bullets=page.get('bullets') or []
    if len(bullets)<5:raise ValueError('步骤页内容不足')
    for i,item in enumerate(bullets[:4]):
        y=432+i*190
        d.rounded_rectangle((72,y,1008,y+172),radius=26,fill=PANEL,outline=LINE,width=2)
        d.rounded_rectangle((95,y+24,164,y+91),radius=20,fill=PRIMARY)
        _text(d,(112,y+38),f'{i+1:02d}',25,'#FFFFFF',bold=True,max_lines=1)
        content=str(item).lstrip('①②③④ ').strip()
        _text(d,(190,y+29),content,29,INK,width=780,gap=9,max_lines=3)
    _text(d,(82,1213),str(bullets[4]),24,MUTED,width=916,gap=6,max_lines=2)
    _footer(d,page.get('callout') or '')


def render(plan_id,preview):
    if not can_render(preview):raise ValueError('当前图文缺少真实 LOGO 素材，无法启用本地保底渲染')
    pages=preview['image_pages'];folder=db.ROOT/'exports'/'plan-assets'/plan_id;folder.mkdir(parents=True,exist_ok=True)
    targets=[]
    for index,page in enumerate(pages,1):
        image,draw=_base(index,len(pages))
        if index==1:_cover(image,draw,page)
        elif index==len(pages):_steps(draw,page)
        else:_feature(image,draw,page)
        target=folder/f'page-{index:02d}.png';tmp=folder/f'.page-{index:02d}.tmp.png'
        image.save(tmp,format='PNG',optimize=True);tmp.replace(target);targets.append(target)
    return targets
