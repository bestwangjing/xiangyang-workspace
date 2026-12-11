import pytest
from backend import local_config, providers


@pytest.fixture(autouse=True)
def _isolated_secret_root(tmp_path, monkeypatch):
    """Never touch the real DPAPI credential directory during tests."""
    monkeypatch.setattr(providers, 'secret_root', lambda: tmp_path / 'secrets')
    monkeypatch.setattr(local_config,'LOCAL_FILE',tmp_path/'.env.local')
    for variable in ('XIANGYANG_INSIGHTS_DIR','XIANGYANG_WECHAT_SKILL_DIR','XIANGYANG_WECHAT_AUTHOR',
                     'XIANGYANG_WECHAT_FOOTER','XIANGYANG_PRESENTATION_TRENDS','WECHAT_APP_ID',
                     'WECHAT_APP_SECRET','WX_APPID','WX_SECRET','API-ZHONG-ZHUAN','XIANGYANG_WECHAT_IMAGE_BASE_URL',
                     'XIANGYANG_WECHAT_IMAGE_API_KEY','XIANGYANG_WECHAT_IMAGE_MODEL'):
        monkeypatch.delenv(variable,raising=False)
