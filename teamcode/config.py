"""설정 로딩. 기본값(config/teamcode.yaml) 위에 설치 장소별 설정(TEAMCODE_CONFIG)을 덮어씀. ${이름} 은 환경변수로 치환.

설치 장소별 파일에는 바꿀 항목만 기록 → 업그레이드 시 새 기본값 자동 적용.
"""
import os
import re
from functools import lru_cache
from pathlib import Path

import yaml


class Cfg(dict):
    """cfg["a"]["b"] 와 cfg.a.b 동시 지원."""

    def __getattr__(self, key):
        try:
            value = self[key]
        except KeyError as e:
            raise AttributeError(f"설정 항목 없음: {key}") from e
        return Cfg(value) if isinstance(value, dict) else value


def _read(path: Path) -> dict:
    return yaml.safe_load(re.sub(r"\$\{(\w+)\}", lambda m: os.environ.get(m[1], ""), path.read_text(encoding="utf-8"))) or {}


def _merge(base: dict, over: dict) -> dict:
    return {**base, **{k: _merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v for k, v in over.items()}}


@lru_cache
def load() -> Cfg:
    cfg = _read(Path(os.environ.get("TEAMCODE_DEFAULTS", "config/teamcode.yaml")))
    if site := os.environ.get("TEAMCODE_CONFIG"):
        cfg = _merge(cfg, _read(Path(site)))
    cfg = Cfg(cfg)
    if not cfg.get("db_url") or not cfg.get("data_dir"):
        raise SystemExit("TEAMCODE_DB_URL, TEAMCODE_DATA_DIR 환경변수 확인 필요")
    return cfg


def vpn_first() -> str:
    """안내 문구 앞부분. VPN 전용 접속(기본값)일 때만 VPN 연결 안내."""
    return "VPN 연결 후 " if (load().gateway.get("access") or "vpn") == "vpn" else ""


def data_path(*parts: str) -> Path:
    p = Path(load().data_dir, *parts)
    p.mkdir(parents=True, exist_ok=True)
    return p
