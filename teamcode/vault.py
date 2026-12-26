"""화면에서 입력한 AI 서비스 키의 암호화 보관. DB 사본만으로는 읽을 수 없도록 암호화 키는 secrets.env 에 분리."""
import hashlib
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ENV = "TEAMCODE_SECRET_KEY"


def _cipher() -> AESGCM:
    key = os.environ.get(ENV, "")
    if len(key) < 32:
        raise ValueError(f"키 보관용 암호화 키 없음({ENV}). 서버에서 teamcode.sh up 을 한 번 실행하면 자동 생성")
    return AESGCM(hashlib.sha256(key.encode()).digest())


def seal(text: str, owner: str) -> bytes:
    """owner: 연결 이름. 다른 연결의 값과 바꿔치기한 경우 해독 실패."""
    nonce = os.urandom(12)
    return nonce + _cipher().encrypt(nonce, text.encode(), owner.encode())


def unseal(data: bytes, owner: str) -> str | None:
    """해독할 수 없으면 None. 예: 다른 서버의 DB 백업을 복구해 암호화 키가 다른 경우."""
    try:
        return _cipher().decrypt(bytes(data[:12]), bytes(data[12:]), owner.encode()).decode()
    except (InvalidTag, ValueError):
        return None
