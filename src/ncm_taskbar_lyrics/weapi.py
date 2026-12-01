from __future__ import annotations

import base64
import json
import secrets

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

_PRESET = b"0CoJUm6Qyw8W8jud"
_IV = b"0102030405060708"
_MODULUS = int(
    "00e0b509f6259df8642dbc35662901477df22677ec152b5ff68ace615bb7"
    "b725152b3ab17a876aea8a5aa76d2e417629ec4ee341f56135fccf695280"
    "104e0312ecbda92557c93870114af6c9d05c4f7f0c3685b7a46bee255932"
    "575cce10b424d813cfe4875d3e82047b97ddef52741d546b8e289dc6935b"
    "3ece0462db0a22b8e7",
    16,
)
_PUBLIC = 0x010001
_ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def encrypt_weapi(payload: dict) -> dict[str, str]:
    """Encrypt a request body the way music.163.com's web player does.

    The cipher is the publicly described double AES plus raw RSA used by
    the site's own ``weapi`` calls. No account cookie is involved.
    """

    secret = "".join(secrets.choice(_ALPHABET) for _ in range(16))
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    params = _aes(_aes(text, _PRESET), secret.encode("ascii"))
    return {"params": params, "encSecKey": _rsa(secret)}


def _aes(text: str, key: bytes) -> str:
    padder = padding.PKCS7(128).padder()
    data = padder.update(text.encode("utf-8")) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key), modes.CBC(_IV)).encryptor()
    encrypted = encryptor.update(data) + encryptor.finalize()
    return base64.b64encode(encrypted).decode("ascii")


def _rsa(secret: str) -> str:
    reversed_secret = secret[::-1]
    number = int(reversed_secret.encode("utf-8").hex(), 16)
    encrypted = pow(number, _PUBLIC, _MODULUS)
    return f"{encrypted:0256x}"
