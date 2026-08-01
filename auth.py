"""账号认证：密码哈希 + 校验 + 管理员判断（零新依赖）"""
import hashlib
import os
import config

_ITERATIONS = 100_000


def hash_password(pw: str) -> str:
    """pbkdf2 哈希，存 salt$hash 格式"""
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, _ITERATIONS)
    return f"{salt.hex()}${dk.hex()}"


def verify_password(pw: str, stored: str) -> bool:
    """校验密码。stored 为 salt$hash 或异常时返回 False"""
    try:
        salt_hex, hash_hex = stored.split("$", 1)
        salt = bytes.fromhex(salt_hex)
        dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, _ITERATIONS)
        return dk.hex() == hash_hex
    except Exception:
        return False


def is_admin_cred(user: str, pw: str) -> bool:
    """管理员凭证：来自 .env 的 ADMIN_USERNAME/ADMIN_PASSWORD"""
    return bool(config.ADMIN_USERNAME and config.ADMIN_PASSWORD
                and user == config.ADMIN_USERNAME and pw == config.ADMIN_PASSWORD)
