"""TCP request/reply transport, streamed file transfer and remote integrity ACK."""
import os
import re
import socket
import threading
import time
import tempfile
from pathlib import Path
from .protocol import (TCP_PORT, CHUNK_SIZE, MAX_FILE_SIZE, encode, decode,
                       envelope, check, send_frame, recv_frame, valid_id)
from .crypto_utils import compute_sha256_file

DEFAULT_TCP_PORT=TCP_PORT

def safe_name(name):
    if not isinstance(name,str): raise ValueError("Nom de fichier invalide")
    name=name.replace("\\","/").split("/")[-1]
    if not name or name in (".","..") or len(name)>180 or re.search(r'[<>:"|?*\x00-\x1f]',name):
        raise ValueError("Nom de fichier invalide")
    if name.rstrip(" .")!=name or name.split(".")[0].upper() in {"CON","PRN","AUX","NUL",*[f"COM{i}" for i in range(1,10)],*[f"LPT{i}" for i in range(1,10)]}:
        raise ValueError("Nom de fichier réservé")
    return name

class Cancelled(Exception): pass

class Transport:
    def __init__(self,cipher,monitor,node_id,name,handler,offer,progress,completed,downloads,
                 host="0.0.0.0",port=TCP_PORT):
        self.cipher,self.monitor,self.node_id,self.name=cipher,monitor,node_id,name
        self.handler,self.offer,self.progress,self.completed=handler,offer,progress,completed
        self.downloads=Path(downloads); self.downloads.mkdir(parents=True,exist_ok=True)
        self.host,self.port=host,port
        self.sock=None
        self.stop_event=threading.Event()
        self.lock=threading.Lock()
        self.sessions=set()
        self.workers=set()
        self.limit=threading.BoundedSemaphore(16)

    def _send(self,sock,data,kind,addr):
        size=send_frame(sock,self.cipher,data)
        self.monitor.record("TCP","TX",kind,addr,size)

    def _recv(self,sock,kind,addr):
        data,size=recv_frame(sock,self.cipher)
        self.monitor.record("TCP","RX",kind,addr,size)
        return data

    def _json_send(self,sock,item,addr):
        self._send(sock,encode(item),item["type"],addr)

    def _json_recv(self,sock,addr):
        # Record the actual decoded application event, not a fabricated TCP flag.
        raw,size=recv_frame(sock,self.cipher)
        item=check(decode(raw))
        self.monitor.record("TCP","RX",item["type"],addr,size)
        return item

    def start(self):
        sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            sock.bind((self.host,self.port));sock.listen(16);sock.settimeout(.5)
        except Exception:
            sock.close();raise
        self.sock=sock; self.port=sock.getsockname()[1]
        self.stop_event.clear()
        self.thread=threading.Thread(target=self._accept,daemon=True);self.thread.start()

    def _accept(self):
        while not self.stop_event.is_set():
            try: sock,addr=self.sock.accept()
            except socket.timeout: continue
            except OSError: break
            if not self.limit.acquire(False): sock.close();continue
            sock.settimeout(15)
            with self.lock:
                self.sessions.add(sock)
                worker=threading.Thread(target=self._serve,args=(sock,addr),daemon=True)
                self.workers.add(worker)
            worker.start()

    def _serve(self,sock,addr):
        try:
            with sock:
                item=self._json_recv(sock,addr)
                if item.get("target")!=self.node_id or not valid_id(item.get("sender")):
                    raise ValueError("Destinataire ou identité invalide")
                if item["type"]=="FILE_OFFER":
                    self._receive_file(sock,item,addr)
                else:
                    result=self.handler(item,addr)
                    self._json_send(sock,envelope("ACK",ref=item["id"],ok=True,**(result or {})),addr)
        except Exception as exc:
            self.monitor.record("TCP","ERR",str(exc),addr)
        finally:
            with self.lock:
                self.sessions.discard(sock)
                self.workers.discard(threading.current_thread())
            self.limit.release()

    def _connect(self,peer,timeout=15):
        return socket.create_connection((peer.ip,peer.tcp_port),timeout=timeout)

    def request(self,peer,item,timeout=15):
        item={**item,"sender":self.node_id,"sender_name":self.name,"target":peer.id}
        addr=(peer.ip,peer.tcp_port)
        with self._connect(peer,timeout=timeout) as sock:
            self._json_send(sock,item,addr)
            response=self._json_recv(sock,addr)
            if response["type"]!="ACK" or response.get("ref")!=item["id"] or response.get("ok") is not True:
                raise ConnectionError("Accusé de réception invalide")
            return response

    def _receive_file(self,sock,item,addr):
        mid=item["id"]
        name=safe_name(item.get("filename"))
        size=item.get("size")
        digest=item.get("sha256")
        if type(size) is not int or not 0<=size<=MAX_FILE_SIZE or not isinstance(digest,str) or not re.fullmatch("[a-f0-9]{64}",digest):
            raise ValueError("Métadonnées de fichier invalides")
        if not self.offer(item,addr):
            self._json_send(sock,envelope("FILE_DECISION",ref=mid,accepted=False),addr)
            return
        self._json_send(sock,envelope("FILE_DECISION",ref=mid,accepted=True),addr)
        final=self.downloads/f"{mid[:12]}_{envelope('FILE')['id'][:8]}_{name}"
        temp=None
        received=0;start=time.monotonic()
        try:
            with tempfile.NamedTemporaryFile(dir=self.downloads,prefix=f".{mid}-",suffix=".part",delete=False) as stream:
                temp=Path(stream.name)
                while received<size:
                    block=self._recv(sock,"FILE_CHUNK",addr)
                    if not 0<len(block)<=min(CHUNK_SIZE,size-received): raise ValueError("Bloc invalide")
                    stream.write(block);received+=len(block)
                    self.progress(mid,name,received,size,start,"RX")
            if received!=size or compute_sha256_file(temp)!=digest:
                raise ValueError("SHA-256 différent ou taille incorrecte")
            os.replace(temp,final)
            self.completed(item,str(final),True)
            self._json_send(sock,envelope("FILE_RESULT",ref=mid,ok=True,sha256=digest),addr)
        except Exception as exc:
            if temp is not None:temp.unlink(missing_ok=True)
            self.completed(item,"",False)
            try: self._json_send(sock,envelope("FILE_RESULT",ref=mid,ok=False,error=str(exc)),addr)
            except OSError: pass
            raise

    def send_file(self,peer,path,mid,cancel):
        name=safe_name(Path(path).name)
        size=os.path.getsize(path)
        if size>MAX_FILE_SIZE: raise ValueError("Limite : 512 Mio")
        digest=compute_sha256_file(path)
        if cancel.is_set(): raise Cancelled("Annulé")
        addr=(peer.ip,peer.tcp_port)
        item=envelope("FILE_OFFER",id=mid,sender=self.node_id,sender_name=self.name,target=peer.id,
                      filename=name,size=size,sha256=digest)
        with self._connect(peer,timeout=70) as sock:
            self._json_send(sock,item,addr)
            decision=self._json_recv(sock,addr)
            if decision["type"]!="FILE_DECISION" or decision.get("ref")!=mid or decision.get("accepted") is not True:
                raise Cancelled("Refusé ou demande expirée")
            sock.settimeout(15)
            start=time.monotonic();sent=0
            with open(path,"rb") as stream:
                while True:
                    if cancel.is_set(): raise Cancelled("Annulé")
                    block=stream.read(CHUNK_SIZE)
                    if not block: break
                    self._send(sock,block,"FILE_CHUNK",addr);sent+=len(block)
                    self.progress(mid,name,sent,size,start,"TX")
            result=self._json_recv(sock,addr)
            if result["type"]!="FILE_RESULT" or result.get("ref")!=mid or result.get("ok") is not True or result.get("sha256")!=digest:
                raise IOError("Le destinataire n'a pas confirmé l'intégrité")
            self.progress(mid,name,size,size,start,"TX")
            return digest

    def stop(self):
        if not self.sock:return
        self.stop_event.set();self.sock.close()
        with self.lock: sessions=list(self.sessions);workers=list(self.workers)
        for sock in sessions:
            try:sock.shutdown(socket.SHUT_RDWR)
            except OSError:pass
            sock.close()
        self.thread.join(timeout=1)
        for worker in workers:worker.join(timeout=.5)
        self.sock=None
