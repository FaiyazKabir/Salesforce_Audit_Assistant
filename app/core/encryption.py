import base64
import os
from typing import Optional
from cryptography.fernet import Fernet
from app.config import settings
from app.core.exceptions import FlowDocumenterException


def _get_fernet_engine() -> Fernet:
    key_str = settings.secret_key or settings.jwt_secret or "default-secret-key-salesforce-audit-32bytes"
    # Derive a valid 32-byte urlsafe base64 key for Fernet
    key_bytes = key_str.encode("utf-8").ljust(32, b"=")[:32]
    url_safe_key = base64.urlsafe_b64encode(key_bytes)
    return Fernet(url_safe_key)


def encrypt_credential(plain_text: Optional[str]) -> str:
    """Encrypts plaintext credential/token into an AES-128 Fernet ciphertext string."""
    if not plain_text:
        return ""
    fernet = _get_fernet_engine()
    return fernet.encrypt(plain_text.encode("utf-8")).decode("utf-8")


def decrypt_credential(cipher_text: Optional[str]) -> str:
    """Decrypts ciphertext string back into plaintext credential/token."""
    if not cipher_text:
        return ""
    try:
        fernet = _get_fernet_engine()
        return fernet.decrypt(cipher_text.encode("utf-8")).decode("utf-8")
    except Exception as e:
        # Fallback if text was stored unencrypted
        return cipher_text
