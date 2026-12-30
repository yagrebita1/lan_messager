"""Room-scoped authenticated encryption; no plaintext or XOR fallback."""
import base64
import hashlib
from cryptography.fernet import Fernet

def compute_sha256_file(path, chunk_size=65536):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(chunk_size), b""):
            digest.update(block)
    return digest.hexdigest()

class RoomCipher:
    def __init__(self, phrase):
        if len(phrase) < 8:
            raise ValueError("Phrase de salle : 8 caractères minimum (préférer 16+).")
        key = hashlib.pbkdf2_hmac("sha256", phrase.encode("utf-8"),
                                  b"LAN-Messenger-v2/room", 600_000, dklen=32)
        self._fernet = Fernet(base64.urlsafe_b64encode(key))

    def encrypt(self, payload):
        return self._fernet.encrypt(payload)

    def decrypt(self, token, ttl=None):
        return self._fernet.decrypt(token, ttl=ttl)
