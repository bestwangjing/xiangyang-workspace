from PIL import Image

from backend import reports, tool_post_render


def test_local_tool_post_renders_six_publish_size_pages(tmp_path,monkeypatch):
    assets=tmp_path/'assets'/'brand-icons';assets.mkdir(parents=True)
    for _,key in tool_post_render.TOOLS:
        Image.new('RGBA',(80,80),(60,100,190,255)).save(assets/(key+'.png'))
    Image.new('RGBA',(200,80),(230,125,45,255)).save(assets/'xiangyang.png')
    monkeypatch.setattr(tool_post_render,'ASSETS',assets)
    monkeypatch.setattr(tool_post_render.db,'ROOT',tmp_path)
    tool_names=[name for name,_ in tool_post_render.TOOLS]
    cover={'eyebrow':'向阳AI','heading':'8个职场工具\n按任务选','subheading':'写作｜阅读｜录音｜排版',
           'bullets':[f'{tool_names[i]}｜功能；{tool_names[i+1]}｜功能' for i in range(0,8,2)],'callout':'先选任务，再选工具'}
    pages=[cover]
    for i in range(0,8,2):
        pages.append({'eyebrow':'工具用法','heading':'先把任务说具体','subheading':'围绕已有材料使用',
                      'bullets':[f'{tool_names[i]}｜用途：整理材料。','可以这样问：请整理要点。',
                                 f'{tool_names[i+1]}｜用途：调整表达。','可以这样问：请改写这段话。','交付前检查事实和日期。'],
                      'callout':'事实要自己核对'})
    pages.append({'eyebrow':'开始使用','heading':'先试一个','subheading':'用一份旧材料测试',
                  'bullets':['① 选任务：先挑一个。','② 给边界：不编造。','③ 查结果：核对事实。','④ 算返工：决定是否留下。','材料先脱敏。'],
                  'callout':'你最想解决哪个任务？'})
    preview={'image_pages':pages}
    assert tool_post_render.can_render(preview)
    paths=tool_post_render.render('isolated-test',preview)
    assert len(paths)==6
    assert all(Image.open(path).size==(1080,1440) for path in paths)


def test_xhs_public_wording_is_sanitized_before_rendering():
    preview={'title':'工具清单','cover_title':'工具清单','body_text':'做培训海报',
             'hashtags':['#AI办公'],'image_pages':[{'eyebrow':'','heading':'培训回顾','subheading':'','bullets':['培训大纲'],'callout':''}]}
    reports._sanitize_xhs_public_language(preview)
    assert '培训' not in reports._public_preview_text(preview)
    assert preview['body_text']=='做活动海报'
