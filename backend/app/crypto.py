import os
from pathlib import Path
from cryptography.fernet import Fernet

BASE_DIR= Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
KEY_FILE = DATA_DIR / "secret.key"

def get_or_create_key() -> bytes:
    # 1. Check environment variable
    DATA_DIR.mkdir(parents= True, exist_ok= True)
    env_key = os.getenv("FERNET_KEY")

    if env_key:
        return env_key.encode()

    # 2. Check local key file
    if KEY_FILE.exists():
        return KEY_FILE.read_bytes()

    # 3. Fallback: Generate a new key and save it locally for offline use
    new_key = Fernet.generate_key()
    KEY_FILE.write_bytes(new_key)
    return new_key

fernet = Fernet(get_or_create_key())

def encrypt_data(data: str) -> str:
    if not data:
        return ""
    return fernet.encrypt(data.encode()).decode()

def decrypt_data(token: str) -> str:
    if not token:
        return ""
    return fernet.decrypt(token.encode()).decode()

encrypt= encrypt_data
decrypt= decrypt_data