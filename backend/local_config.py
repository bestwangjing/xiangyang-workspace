"""Optional machine settings. The process environment takes precedence."""
import os
from pathlib import Path

LOCAL_FILE = Path(__file__).resolve().parents[1] / '.env.local'


def value(*names, default=''):
    for name in names:
        if result := (os.environ.get(name) or '').strip():
            return result
    try:
        lines = LOCAL_FILE.read_text(encoding='utf-8-sig').splitlines()
    except FileNotFoundError:
        return default
    settings = {}
    for line in lines:
        key, sep, setting = line.strip().partition('=')
        if sep and key.strip() in names:
            setting = setting.strip()
            if len(setting)>1 and setting[0]==setting[-1] and setting[0] in ('"',"'"):
                setting = setting[1:-1]
            settings[key.strip()] = setting
    return next((settings[name] for name in names if settings.get(name)),default)
