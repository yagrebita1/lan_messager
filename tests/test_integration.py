import os
import queue
import tempfile
import time
import unittest
from pathlib import Path
from core.service import Messenger
from core.protocol import envelope
from core.crypto_utils import compute_sha256_file
from core.audio import pack_audio,unpack_audio,PCM_BYTES

def wait_for(fn,timeout=8):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        result=fn()
        if result:return result
        time.sleep(.04)
    raise AssertionError("Délai de test dépassé")

def event(node,kind,timeout=8):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        try:k,v=node.events.get(timeout=min(.2,end-time.monotonic()))
        except queue.Empty:continue
        if k==kind:return v
    raise AssertionError("Événement absent : "+kind)

class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.nodes=[Messenger(n,"integration-room-test",Path(cls.tmp.name)/n,host="127.0.0.1",
                             tcp_port=0,udp_port=0,audio_port=0) for n in ("Alice","Bob","Claire")]
        for n in cls.nodes:n.start()
        for n in cls.nodes:
            for p in cls.nodes:
                if n!=p:n.discovery.add_manual("127.0.0.1",p.discovery.udp_port)
        for n in cls.nodes:wait_for(lambda:len(n.peers())==2)
    @classmethod
    def tearDownClass(cls):
        for n in cls.nodes:n.stop()
        for n in cls.nodes:n.history.close()
        cls.tmp.cleanup()
    def setUp(self):self.a,self.b,self.c=self.nodes
    def test_udp_discovery_and_ports(self):
        peer=self.a.peers()[self.b.node]
        self.assertEqual(peer.tcp_port,self.b.transport.port)
        self.assertEqual(peer.audio_port,self.b.audio.port)
    def test_message_ack_and_deduplication(self):
        cid=self.a.direct(self.b.node)
        mid=self.a.send_message(cid,"Salut réel sur TCP")
        wait_for(lambda:any(m["id"]==mid and m["state"]=="Distribué" for m in self.a.history.messages(cid)))
        self.assertTrue(any(m["id"]==mid for m in self.b.history.messages(self.a.node)))
        self.a.transport.request(self.a.peers()[self.b.node],envelope("CHAT_MESSAGE",id=mid,body="Salut réel sur TCP",group=None))
        self.assertEqual(sum(m["id"]==mid for m in self.b.history.messages(self.a.node)),1)
    def test_group_fanout(self):
        cid=self.a.group("ITT3 réseau",[self.b.node,self.c.node])
        mid=self.a.send_message(cid,"Bonjour le groupe")
        wait_for(lambda:any(m["id"]==mid and m["state"]=="Distribué" for m in self.a.history.messages(cid)))
        for peer in (self.b,self.c):
            self.assertTrue(any(m["id"]==mid for m in peer.history.messages(cid)))
    def test_file_accept_and_remote_hash(self):
        path=Path(self.tmp.name)/"demo.bin";path.write_bytes(os.urandom(150000))
        cid=self.a.direct(self.b.node);mid=self.a.send_file(cid,path)
        offer=event(self.b,"file_offer");self.assertEqual(offer["id"],mid)
        self.b.answer(mid,True)
        wait_for(lambda:any(m["id"]==mid and m["state"]=="SHA-256 confirmé" for m in self.a.history.messages(cid)))
        rec=next(m for m in self.b.history.messages(self.a.node) if m["id"]==mid)
        self.assertEqual(compute_sha256_file(path),compute_sha256_file(rec["path"]))
    def test_file_refusal(self):
        path=Path(self.tmp.name)/"refuse.bin";path.write_bytes(b"refus")
        mid=self.a.send_file(self.a.direct(self.b.node),path)
        offer=event(self.b,"file_offer");self.b.answer(offer["id"],False)
        wait_for(lambda:any(m["id"]==mid and "Refusé" in m["state"] for m in self.a.history.messages(self.b.node)))
        self.assertFalse(any(m["id"]==mid for m in self.b.history.messages(self.a.node)))
    def test_ping_and_monitor(self):
        self.a.ping(self.b.node)
        wait_for(lambda:self.a.monitor.snapshot()["rtt"] is not None)
        self.assertGreaterEqual(self.a.monitor.snapshot()["rtt"],0)
        self.assertTrue(any(e[3]=="PING" for e in self.a.monitor.snapshot()["events"]))
    def test_audio_udp_real_socket_no_microphone(self):
        session="a"*32;pcm=os.urandom(PCM_BYTES)
        token=self.a.cipher.encrypt(pack_audio(session,1,pcm))
        self.a.audio.sock.sendto(token,("127.0.0.1",self.b.audio.port))
        self.b.audio.sock.settimeout(2)
        data,addr=self.b.audio.sock.recvfrom(2048)
        self.assertEqual(addr[1],self.a.audio.port)
        self.assertEqual(unpack_audio(self.b.cipher.decrypt(data)),(session,1,pcm))
        self.b.audio.sock.settimeout(.25)
    def test_call_declined_over_tcp(self):
        # Verify signaling without accessing a real microphone.
        import threading
        peer=self.a.peers()[self.b.node];request=envelope("CALL_INVITE")
        result={}
        thread=threading.Thread(target=lambda:result.update(self.a.transport.request(peer,request,timeout=10)))
        thread.start()
        offer=event(self.b,"call_offer");self.b.answer(offer["id"],False)
        thread.join(10);self.assertEqual(result.get("accepted"),False)

    def test_call_accepted_and_duplex_udp_mock_device(self):
        import sys
        import types
        from unittest.mock import patch
        class DummyStream:
            def __init__(self,**kw):self.callback=kw["callback"]
            def start(self):pass
            def stop(self):pass
            def close(self):pass
        dummy=types.SimpleNamespace(RawStream=DummyStream,check_input_settings=lambda **kw:None,
                                    check_output_settings=lambda **kw:None)
        with patch.dict(sys.modules,{"sounddevice":dummy}):
            self.a.call(self.b.node)
            offer=event(self.b,"call_offer")
            self.b.answer(offer["id"],True)
            wait_for(lambda:self.a.audio.session and self.b.audio.session)
            self.assertEqual(self.a.audio.session,self.b.audio.session)
            a_before=self.a.monitor.snapshot()["audio_received"]
            b_before=self.b.monitor.snapshot()["audio_received"]
            for i in range(5):
                for node in (self.a,self.b):
                    node.audio._callback(b"x"*PCM_BYTES,bytearray(PCM_BYTES),320,None,None)
            wait_for(lambda:self.a.monitor.snapshot()["audio_received"]>=a_before+5)
            wait_for(lambda:self.b.monitor.snapshot()["audio_received"]>=b_before+5)
            self.a.hangup();wait_for(lambda:self.b.audio.session is None)
            self.assertIsNone(self.a.audio.session)
