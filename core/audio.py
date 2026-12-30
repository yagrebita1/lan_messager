"""Full-duplex 16 kHz PCM UDP audio, encrypted, sequence-numbered and buffered."""
import queue
import socket
import struct
import threading
import time
import uuid

RATE=16000
FRAMES=320
PCM_BYTES=640
HEADER=struct.Struct("!16sI")
SILENCE=bytes(PCM_BYTES)

def pack_audio(session,seq,pcm):
    if len(pcm)!=PCM_BYTES: raise ValueError("Trame audio invalide")
    return HEADER.pack(uuid.UUID(hex=session).bytes,seq)+pcm

def unpack_audio(data):
    if len(data)!=HEADER.size+PCM_BYTES: raise ValueError("Datagramme audio invalide")
    sid,seq=HEADER.unpack_from(data)
    return uuid.UUID(bytes=sid).hex,seq,data[HEADER.size:]

class JitterBuffer:
    """Bounded reordering buffer; missing frames become silence at playout."""
    def __init__(self,delay=3):
        self.delay=delay;self.expected=None;self.frames={};self.started=False
        self.lock=threading.Lock()

    def put(self,seq,data):
        with self.lock:
            if self.expected is not None and (seq<self.expected or seq>self.expected+250):return False
            if len(self.frames)>=100 or seq in self.frames:return False
            self.frames[seq]=data
            return True

    def pop(self):
        with self.lock:
            if not self.started:
                if len(self.frames)<self.delay:return SILENCE,False
                self.expected=min(self.frames);self.started=True
            seq=self.expected;self.expected+=1
            data=self.frames.pop(seq,None)
            return (data,False) if data is not None else (SILENCE,True)

class AudioEngine:
    def __init__(self,cipher,monitor,host,port,events):
        self.cipher,self.monitor,self.host,self.port,self.events=cipher,monitor,host,port,events
        self.lock=threading.RLock();self.stop_event=threading.Event()
        self.session=None;self.stream=None;self.muted=False
        self.sock=None

    def bind(self):
        sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        try: sock.bind((self.host,self.port));sock.settimeout(.25)
        except Exception: sock.close();raise
        self.sock=sock;self.port=sock.getsockname()[1]

    def start(self,session,peer):
        import sounddevice as sd
        with self.lock:
            if self.session:raise RuntimeError("Appel déjà actif")
            if not self.sock:raise RuntimeError("Socket audio non disponible")
            self.session=session;self.peer=peer;self.muted=False
            self.stop_event=threading.Event()
            self.outgoing=queue.Queue(maxsize=30);self.buffer=JitterBuffer();self.sequence=0
            try:
                self.stream=sd.RawStream(samplerate=RATE,blocksize=FRAMES,channels=1,
                    dtype="int16",callback=self._callback)
                self.stream.start()
            except Exception:
                if self.stream:
                    try:self.stream.close()
                    except Exception:pass
                self.stream=None;self.session=None
                raise
            self.threads=[threading.Thread(target=fn,daemon=True) for fn in (self._send,self._receive)]
            for t in self.threads:t.start()

    def _callback(self,indata,outdata,frames,time_info,status):
        # Keep expensive encryption and sockets off the real-time callback.
        if frames!=FRAMES:
            outdata[:]=bytes(len(outdata));return
        data=SILENCE if self.muted else bytes(indata)
        seq=self.sequence;self.sequence+=1
        try:self.outgoing.put_nowait((seq,data))
        except queue.Full:pass
        pcm,lost=self.buffer.pop()
        outdata[:]=pcm
        if lost:self.monitor.audio_sample(lost=1)

    def _send(self):
        while not self.stop_event.is_set():
            try:seq,pcm=self.outgoing.get(timeout=.2)
            except queue.Empty:continue
            try:
                token=self.cipher.encrypt(pack_audio(self.session,seq,pcm))
                addr=(self.peer.ip,self.peer.audio_port)
                n=self.sock.sendto(token,addr)
                self.monitor.record("UDP","TX","AUDIO_FRAME",addr,n)
            except Exception as exc:
                if not self.stop_event.is_set():self.monitor.record("UDP","ERR",str(exc),"audio")

    def _receive(self):
        while not self.stop_event.is_set():
            try:token,addr=self.sock.recvfrom(2048)
            except socket.timeout:continue
            except OSError:break
            if addr!=(self.peer.ip,self.peer.audio_port):continue
            try:
                session,seq,pcm=unpack_audio(self.cipher.decrypt(token,ttl=30))
                if session==self.session and self.buffer.put(seq,pcm):
                    self.monitor.record("UDP","RX","AUDIO_FRAME",addr,len(token))
                    self.monitor.audio_sample(received=1)
            except Exception:continue

    def stop(self):
        with self.lock:
            if not self.session:return
            self.stop_event.set()
            if self.stream:
                try:self.stream.stop();self.stream.close()
                except Exception:pass
            for t in self.threads:t.join(timeout=.6)
            self.stream=None;self.session=None

    def close(self):
        self.stop()
        if self.sock:self.sock.close();self.sock=None
