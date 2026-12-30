"""Versioned JSON envelopes and bounded TCP frames over native sockets."""
import json
import struct
import uuid
import time

VERSION = 2
MAX_FRAME = 128 * 1024
MAX_TEXT = 16_000
CHUNK_SIZE = 64 * 1024
MAX_FILE_SIZE = 512 * 1024 * 1024
TCP_PORT = 55000
UDP_PORT = 55001
AUDIO_PORT = 55002

def identifier():
    return uuid.uuid4().hex

def valid_id(value):
    return isinstance(value, str) and len(value) == 32 and all(c in "0123456789abcdef" for c in value)

def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

def decode(data):
    item = json.loads(data.decode("utf-8"))
    if not isinstance(item, dict):
        raise ValueError("Objet JSON attendu")
    return item

def envelope(kind, **fields):
    return {"v": VERSION, "type": kind, "id": identifier(), "ts": time.time(), **fields}

def check(item):
    if item.get("v") != VERSION or not isinstance(item.get("type"), str) or not valid_id(item.get("id")):
        raise ValueError("Trame incompatible")
    return item

def recv_exact(sock, size):
    chunks = bytearray()
    while len(chunks) < size:
        chunk = sock.recv(size - len(chunks))
        if not chunk:
            raise ConnectionError("Connexion interrompue")
        chunks.extend(chunk)
    return bytes(chunks)

def send_frame(sock, cipher, data):
    token = cipher.encrypt(data)
    if not 0 < len(token) <= MAX_FRAME:
        raise ValueError("Trame trop grande")
    sock.sendall(struct.pack("!I", len(token)) + token)
    return len(token) + 4

def recv_frame(sock, cipher):
    size, = struct.unpack("!I", recv_exact(sock, 4))
    if not 0 < size <= MAX_FRAME:
        raise ValueError("Longueur de trame invalide")
    return cipher.decrypt(recv_exact(sock, size)), size + 4
