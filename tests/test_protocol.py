import socket
import struct
import unittest
from unittest.mock import patch
from core.discovery import broadcast_addresses
from cryptography.fernet import InvalidToken
from core.crypto_utils import RoomCipher
from core.protocol import send_frame,recv_frame,MAX_FRAME
from core.audio import JitterBuffer,pack_audio,unpack_audio,PCM_BYTES,SILENCE
from core.transport import safe_name

class ProtocolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cipher=RoomCipher("test-room-phrase-only")
    def test_frame_and_fragmentation(self):
        a,b=socket.socketpair()
        with a,b:
            sent=send_frame(a,self.cipher,b"bonjour")
            data,received=recv_frame(b,self.cipher)
            self.assertEqual(data,b"bonjour");self.assertEqual(sent,received)
    def test_oversize_rejected_before_allocation(self):
        a,b=socket.socketpair()
        with a,b:
            a.sendall(struct.pack("!I",MAX_FRAME+1))
            with self.assertRaises(ValueError):recv_frame(b,self.cipher)
    def test_integrity_and_wrong_room(self):
        token=self.cipher.encrypt(b"secret")
        with self.assertRaises(InvalidToken):RoomCipher("wrong-room-phrase").decrypt(token)
        raw=bytearray(token);raw[len(raw)//2]=ord("A") if raw[len(raw)//2]!=ord("A") else ord("B")
        with self.assertRaises(InvalidToken):self.cipher.decrypt(bytes(raw))
        with self.assertRaises(InvalidToken):self.cipher.decrypt(b"plaintext")
    def test_audio_datagram_and_jitter(self):
        sid="a"*32;pcm=b"a"*PCM_BYTES
        self.assertEqual(unpack_audio(pack_audio(sid,7,pcm)),(sid,7,pcm))
        with self.assertRaises(ValueError):unpack_audio(b"x")
        jitter=JitterBuffer(delay=2);jitter.put(2,pcm);jitter.put(0,pcm)
        self.assertEqual(jitter.pop(),(pcm,False))
        self.assertEqual(jitter.pop(),(SILENCE,True))
        self.assertEqual(jitter.pop(),(pcm,False))
        self.assertFalse(jitter.put(1,pcm))
    def test_discovery_without_psutil(self):
        with patch('core.discovery.psutil', None):
            self.assertEqual(broadcast_addresses(), ['255.255.255.255'])
    def test_windows_filename(self):
        self.assertEqual(safe_name("../test.pdf"),"test.pdf")
        for name in ("CON","NUL.txt","...","evil:stream","file."):
            with self.assertRaises(ValueError):safe_name(name)
