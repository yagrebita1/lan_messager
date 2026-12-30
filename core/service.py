"""Shared application service for GUI and CLI. All UI updates use a queue."""
import json
import queue
import threading
import time
from pathlib import Path
from .protocol import (identifier,valid_id,envelope,MAX_TEXT,TCP_PORT,UDP_PORT,AUDIO_PORT)
from .crypto_utils import RoomCipher
from .discovery import PeerDiscovery
from .transport import Transport,Cancelled
from .network_monitor import Monitor
from .audio import AudioEngine
from storage.database import History

class Messenger:
    def __init__(self,name,phrase,data_dir=None,host="0.0.0.0",
                 tcp_port=TCP_PORT,udp_port=UDP_PORT,audio_port=AUDIO_PORT):
        self.name=name.strip()[:40]
        if not self.name:raise ValueError("Pseudonyme obligatoire")
        self.data=Path(data_dir or Path.home()/".lan_messenger_v2")
        self.data.mkdir(parents=True,exist_ok=True)
        identity=self.data/"identity.json"
        try:self.node=json.loads(identity.read_text(encoding="utf-8"))["id"]
        except (OSError,ValueError,KeyError,TypeError):self.node=identifier()
        if not valid_id(self.node):self.node=identifier()
        identity.write_text(json.dumps({"id":self.node}),encoding="utf-8")
        self.cipher=RoomCipher(phrase);self.monitor=Monitor();self.events=queue.Queue()
        self.history=History(self.data/"history.sqlite3")
        self.audio=AudioEngine(self.cipher,self.monitor,host,audio_port,self.events)
        self.transport=Transport(self.cipher,self.monitor,self.node,self.name,self._handle,
                                 self._file_offer,self._progress,self._completed,self.data/"downloads",host,tcp_port)
        self.discovery=PeerDiscovery(self.node,self.name,self.cipher,self.monitor,
                                     self._on_peers,tcp_port,udp_port,audio_port,host)
        self.pending={};self.cancel={};self.lock=threading.RLock()
        self.call_peer=None;self.call_id=None;self.closing=False

    def emit(self,kind,value=None):
        if not self.closing:self.events.put((kind,value))

    def start(self):
        try:
            self.transport.start();self.audio.bind()
            self.discovery.tcp_port=self.transport.port
            self.discovery.audio_port=self.audio.port
            self.discovery.start()
        except Exception:
            self.discovery.stop();self.audio.close();self.transport.stop()
            raise

    def stop(self):
        self.closing=True
        with self.lock:peer,sid=self.call_peer,self.call_id
        if peer and sid:
            try:self.transport.request(peer,envelope("CALL_END",session=sid),timeout=2)
            except Exception:pass
        with self.lock:
            for _,event in self.pending.values(): event.set()
            for event in self.cancel.values():event.set()
        self.discovery.stop();self.audio.close();self.transport.stop()
        # Workers may be draining after an interrupted connection; keep DB open until process exit.

    def _on_peers(self,peers):
        self.emit("peers",peers)
        with self.lock:
            lost=self.call_peer and self.call_peer.id not in peers
        if lost and not self.closing:self._worker(self._end_local)

    def peers(self):return self.discovery.snapshot()

    def _peer(self,node):
        peer=self.peers().get(node)
        if not peer:raise ValueError("Correspondant hors ligne. Ajoutez-le par IP si nécessaire.")
        return peer

    def _worker(self,fn,*args):
        def run():
            try:fn(*args)
            except Exception as exc:self.emit("error",str(exc))
        threading.Thread(target=run,daemon=True).start()

    def direct(self,node,name=None):
        if not valid_id(node):raise ValueError("Identifiant invalide")
        title=name or self._peer(node).name
        self.history.conversation(node,title,{node:title},False)
        return node

    def group(self,title,nodes):
        title=title.strip()[:60]
        if not title or not 2<=len(set(nodes))<=20:raise ValueError("Groupe : nom et 2 à 20 correspondants")
        members={self.node:self.name}
        for node in nodes:members[node]=self._peer(node).name
        cid=identifier()
        self.history.conversation(cid,title,members,True)
        self.emit("history",cid)
        return cid

    def _conversation(self,cid):
        for conv in self.history.conversations():
            if conv["id"]==cid:return conv
        raise ValueError("Conversation introuvable")

    def send_message(self,cid,body):
        body=body.strip()
        if not body or len(body.encode("utf-8"))>MAX_TEXT:raise ValueError("Message vide ou trop long (16 000 octets)")
        conv=self._conversation(cid);mid=identifier()
        self.history.add(mid,cid,self.name,body,state="En attente")
        self.emit("history",cid)
        self._worker(self._send_message,conv,mid,body)
        return mid

    def _send_message(self,conv,mid,body):
        cid=conv["id"];members=conv["members"]
        targets=[node for node in members if node!=self.node]
        ok=0; errors=[]
        for target in targets:
            try:
                peer=self._peer(target)
                item=envelope("CHAT_MESSAGE",id=mid,body=body,group=cid if conv["is_group"] else None,
                              group_title=conv["title"],members=members if conv["is_group"] else {})
                self.transport.request(peer,item);ok+=1
            except Exception as e:errors.append(str(e))
        state="Distribué" if ok==len(targets) and ok else f"Distribué {ok}/{len(targets)}" if ok else "Échec"
        self.history.status(mid,state);self.emit("history",cid)
        if errors:self.emit("notice","; ".join(errors))

    def _handle(self,item,addr):
        kind=item["type"];sender=item["sender"];name=item.get("sender_name","")
        if not isinstance(name,str) or not 1<=len(name)<=40:raise ValueError("Nom invalide")
        if kind=="PING":return {"pong":True}
        if kind=="CHAT_MESSAGE":
            body=item.get("body")
            if not isinstance(body,str) or not 0<len(body.encode("utf-8"))<=MAX_TEXT:raise ValueError("Message invalide")
            group=item.get("group")
            if group:
                title,members=item.get("group_title"),item.get("members")
                if not valid_id(group) or not isinstance(title,str) or not 1<=len(title)<=60 or not isinstance(members,dict) or not 3<=len(members)<=21:
                    raise ValueError("Groupe invalide")
                if self.node not in members or sender not in members or not all(valid_id(k) and isinstance(v,str) and 1<=len(v)<=40 for k,v in members.items()):
                    raise ValueError("Membres invalides")
                self.history.conversation(group,title,members,True);cid=group
            else:cid=self.direct(sender,name)
            if self.history.add(item["id"],cid,name,body):self.emit("message",(cid,name,body));self.emit("history",cid)
            return {}
        if kind=="CALL_INVITE":
            return {"accepted":self._incoming_call(item,addr)}
        if kind=="CALL_END":
            with self.lock:
                match=self.call_id==item.get("session") and self.call_peer and self.call_peer.id==sender
            if match:self._end_local()
            return {}
        raise ValueError("Type de requête inconnu")

    def ping(self,node):
        def run():
            peer=self._peer(node);start=time.monotonic()
            self.transport.request(peer,envelope("PING"))
            ms=(time.monotonic()-start)*1000
            self.monitor.set_rtt(ms);self.emit("notice",f"RTT applicatif : {ms:.1f} ms")
        self._worker(run)

    def _ask(self,item,kind):
        mid=item["id"];event=threading.Event();decision=[False]
        with self.lock:self.pending[mid]=(decision,event)
        self.emit(kind,item)
        signalled=event.wait(45)
        with self.lock:self.pending.pop(mid,None)
        return signalled and decision[0] and not self.closing

    def answer(self,mid,accepted):
        with self.lock:
            entry=self.pending.get(mid)
            if entry:entry[0][0]=bool(accepted);entry[1].set()

    def _file_offer(self,item,addr):
        return self._ask(item,"file_offer")

    def _progress(self,mid,name,done,size,start,direction):
        elapsed=max(time.monotonic()-start,.001);rate=done/elapsed
        self.emit("transfer",{"id":mid,"name":name,"done":done,"size":size,
                              "rate":rate,"eta":(size-done)/rate if rate else None,
                              "direction":direction,"state":"En cours"})

    def _completed(self,item,path,ok):
        cid=self.direct(item["sender"],item["sender_name"])
        self.history.add(item["id"],cid,item["sender_name"],item["filename"],"file","SHA-256 confirmé" if ok else "Échec",path)
        self.emit("transfer_result",(item["id"],"SHA-256 confirmé" if ok else "Échec"))
        self.emit("history",cid)

    def send_file(self,cid,path):
        conv=self._conversation(cid)
        if conv["is_group"]:raise ValueError("Transfert disponible en conversation privée")
        peer=self._peer(cid);mid=identifier();cancel=threading.Event()
        with self.lock:self.cancel[mid]=cancel
        self.history.add(mid,cid,self.name,Path(path).name,"file","En attente",str(path))
        self.emit("history",cid)
        self.emit("transfer",{"id":mid,"name":Path(path).name,"done":0,"size":Path(path).stat().st_size,
                              "rate":0,"eta":None,"direction":"TX","state":"Demande envoyée"})
        def run():
            try:self.transport.send_file(peer,path,mid,cancel);state="SHA-256 confirmé"
            except Cancelled as e:state=str(e)
            except Exception as e:state="Échec : "+str(e)
            finally:
                with self.lock:self.cancel.pop(mid,None)
            self.history.status(mid,state);self.emit("transfer_result",(mid,state));self.emit("history",cid)
        self._worker(run)
        return mid

    def cancel_file(self,mid):
        with self.lock:
            if mid in self.cancel:self.cancel[mid].set()

    def call(self,node):
        peer=self._peer(node)
        with self.lock:
            if self.call_id:raise ValueError("Appel déjà en cours")
            self.call_id=identifier();self.call_peer=peer;sid=self.call_id
        self.emit("call",("Appel sortant",peer.name))
        self._worker(self._outgoing_call,peer,sid)

    def _outgoing_call(self,peer,sid):
        try:
            # Fail explicitly if the local audio dependency/device is unavailable.
            import sounddevice as sd
            sd.check_input_settings(channels=1,samplerate=16000,dtype="int16")
            sd.check_output_settings(channels=1,samplerate=16000,dtype="int16")
            response=self.transport.request(peer,envelope("CALL_INVITE",id=sid),timeout=55)
            with self.lock:still_active=self.call_id==sid
            if not still_active:
                if response.get("accepted"):self.transport.request(peer,envelope("CALL_END",session=sid))
                return
            if not response.get("accepted"):raise Cancelled("Appel refusé")
            with self.lock:
                if self.call_id!=sid:return
                self.audio.start(sid,peer)
            self.emit("call",("En communication",peer.name))
        except Exception as exc:
            try:self.transport.request(peer,envelope("CALL_END",session=sid),timeout=3)
            except Exception:pass
            with self.lock:active=self.call_id==sid
            if active:self._end_local()
            self.emit("error",str(exc))

    def _incoming_call(self,item,addr):
        try:peer=self._peer(item["sender"])
        except ValueError:return False
        if peer.ip!=addr[0]:return False
        with self.lock:
            if self.call_id:return False
            self.call_id=item["id"];self.call_peer=peer
        if not self._ask(item,"call_offer"):
            self._end_local();return False
        with self.lock:
            if self.call_id!=item["id"]:return False
        try:
            with self.lock:
                if self.call_id!=item["id"]:return False
                self.audio.start(item["id"],peer)
            self.emit("call",("En communication",peer.name));return True
        except Exception as exc:self._end_local();self.emit("error",str(exc));return False

    def _end_local(self):
        with self.lock:
            self.audio.stop()
            self.call_id=None;self.call_peer=None
        self.emit("call",("Aucun appel",""))

    def hangup(self):
        with self.lock:peer,sid=self.call_peer,self.call_id
        if not sid:return
        self.answer(sid,False);self._end_local()
        if peer:self._worker(lambda:self.transport.request(peer,envelope("CALL_END",session=sid),timeout=5))

    def mute(self):
        self.audio.muted=not self.audio.muted
        return self.audio.muted
