"""Terminal companion using the same V2 TCP/UDP protocol as the GUI."""
import argparse
import getpass
import queue
import threading
from core.service import Messenger

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--data-dir");parser.add_argument("--tcp-port",type=int,default=55000)
    parser.add_argument("--udp-port",type=int,default=55001);parser.add_argument("--audio-port",type=int,default=55002)
    a=parser.parse_args()
    service=Messenger(input("Pseudo : "),getpass.getpass("Phrase de salle : "),a.data_dir,
                      tcp_port=a.tcp_port,udp_port=a.udp_port,audio_port=a.audio_port)
    service.start();quit_event=threading.Event()
    def events():
        while not quit_event.is_set():
            try:kind,data=service.events.get(timeout=.3)
            except queue.Empty:continue
            if kind=="peers":continue
            if kind in ("file_offer","call_offer"):
                print(f"\nDemande {kind} de {data['sender_name']} ID={data['id']} ; accepter/refuser avec a/r ID")
            elif kind=="message":print(f"\n[{data[1]}] {data[2]}")
            elif kind=="transfer":print(f"\n[{data['direction']}] {data['name']} : {data['done']}/{data['size']} octets")
            elif kind!="history":print(f"\n{kind}: {data}")
    threading.Thread(target=events,daemon=True).start()
    print("p = pairs | ip ADRESSE | m ID MESSAGE | f ID CHEMIN | ping ID | call ID | end | a/r ID | q")
    try:
        while True:
            parts=input("> ").strip().split(maxsplit=2)
            if not parts:continue
            cmd=parts[0]
            try:
                if cmd=="q":break
                if cmd=="p":
                    for k,p in service.peers().items():print(k,p.name,p.ip,p.status)
                elif cmd=="ip":service.discovery.add_manual(parts[1])
                elif cmd=="m":service.send_message(service.direct(parts[1]),parts[2])
                elif cmd=="f":service.send_file(service.direct(parts[1]),parts[2])
                elif cmd=="ping":service.ping(parts[1])
                elif cmd=="call":service.call(parts[1])
                elif cmd=="end":service.hangup()
                elif cmd in ("a","r"):service.answer(parts[1],cmd=="a")
                else:print("Commande inconnue.")
            except Exception as e:print("Erreur :",e)
    except (KeyboardInterrupt,EOFError):pass
    finally:quit_event.set();service.stop()

if __name__=="__main__":main()
