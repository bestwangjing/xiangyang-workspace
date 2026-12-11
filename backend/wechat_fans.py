"""Extract the Official Account total-user count from a supplied dashboard screenshot."""

import re

from . import db


COUNT = re.compile(r'(?<!\d)(\d{1,3}(?:,\d{3})+|\d{1,8})(?!\d)')


def _center_y(block):
    polygon = block.get('polygon') or []
    values = [point.get('Y') for point in polygon if isinstance(point, dict) and isinstance(point.get('Y'), (int, float))]
    return sum(values) / len(values) if values else None


def _right_x(block):
    polygon = block.get('polygon') or []
    values = [point.get('X') for point in polygon if isinstance(point, dict) and isinstance(point.get('X'), (int, float))]
    return max(values) if values else None


def _left_x(block):
    polygon = block.get('polygon') or []
    values = [point.get('X') for point in polygon if isinstance(point, dict) and isinstance(point.get('X'), (int, float))]
    return min(values) if values else None


def extract_total_users(blocks, account_name):
    if not isinstance(blocks, list):
        raise ValueError('截图文字识别结果无效')
    joined = ''.join(re.sub(r'\s+', '', str(block.get('text', ''))) for block in blocks if isinstance(block, dict)).lower()
    if re.sub(r'\s+', '', account_name).lower() not in joined:
        raise ValueError('截图未清晰显示当前公众号名称，请上传包含账号名称和总用户数的首页截图')
    labels = [block for block in blocks if isinstance(block, dict) and re.search(r'总用户数|总粉丝数|粉丝总数', str(block.get('text', '')))]
    labels = [block for block in labels if (block.get('confidence') or 0) >= 85]
    if len(labels) != 1:
        raise ValueError('未能唯一识别“总用户数”，请上传清晰的公众号首页截图')
    label = labels[0]
    text = str(label.get('text', ''))
    tail = re.split(r'总用户数|总粉丝数|粉丝总数', text, maxsplit=1)[-1]
    match = COUNT.search(tail)
    if match:
        return int(match.group(1).replace(',', ''))
    y = _center_y(label)
    x = _right_x(label)
    if y is None or x is None:
        raise ValueError('截图文字位置不清晰，无法确认总用户数对应的数值')
    candidates = []
    for block in blocks:
        if block is label or not isinstance(block, dict) or (block.get('confidence') or 0) < 85:
            continue
        value_x, value_y = _left_x(block), _center_y(block)
        if value_x is None or value_y is None or value_x < x - 8 or abs(value_y - y) > 28:
            continue
        match = COUNT.search(str(block.get('text', '')))
        if match:
            candidates.append((value_x - x, int(match.group(1).replace(',', ''))))
    if not candidates:
        raise ValueError('已找到“总用户数”，但未能可靠识别旁边的数值')
    candidates.sort()
    return candidates[0][1]


def save_screenshot_total(evidence_id, parsed):
    with db.connect() as c:
        account = db.one(c, "SELECT id,nickname FROM accounts WHERE platform='wechat'")
        evidence = db.one(c, 'SELECT id,sha256,received_at FROM evidence WHERE id=?', (evidence_id,))
    if not account or not evidence:
        raise ValueError('公众号账号或截图不存在')
    fans = extract_total_users(parsed.get('blocks'), account['nickname'])
    if not 0 <= fans <= 100_000_000:
        raise ValueError('识别出的总用户数超出合理范围，未保存')
    key = 'wechat_fans_screenshot:' + evidence['sha256']
    with db.connect() as c:
        old = db.one(c, 'SELECT id,observed_at FROM metric_snapshots WHERE dedupe_key=?', (key,))
        if old:
            return dict(fans=fans, observed_at=old['observed_at'], duplicate=True)
        snapshot_id = db.uid()
        observed_at = db.now()
        c.execute('INSERT INTO metric_snapshots VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                  (snapshot_id, None, account['id'], evidence_id, 'wechat_backend_screenshot_ocr', observed_at,
                   None, None, 'cumulative', key, observed_at))
        c.execute('INSERT INTO metric_values VALUES(?,?,?,?,0)', (snapshot_id, 'fans', fans, 'count'))
        db.audit(c, 'wechat_fans_saved', snapshot_id)
    return dict(fans=fans, observed_at=observed_at, duplicate=False)
