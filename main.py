"""Launch LAN Messenger V2. All network operations are handled by Messenger."""
import argparse
from pathlib import Path

def main():
    parser=argparse.ArgumentParser(description="LAN Messenger V2")
    parser.add_argument("--data-dir",type=Path,help="Dossier local du profil et de l'historique")
    parser.add_argument("--tcp-port",type=int,default=55000)
    parser.add_argument("--udp-port",type=int,default=55001)
    parser.add_argument("--audio-port",type=int,default=55002)
    args=parser.parse_args()
    import socket
    import tkinter as tk
    from tkinter import simpledialog,messagebox
    import customtkinter as ctk
    from core.service import Messenger
    from ui.app_window import AppWindow
    ctk.set_appearance_mode("Dark")
    root=tk.Tk();root.withdraw()
    name=simpledialog.askstring("LAN Messenger V2","Votre pseudonyme :",initialvalue=socket.gethostname(),parent=root)
    if not name:root.destroy();return
    phrase=simpledialog.askstring("Salle privée","Phrase de salle commune (minimum 8 caractères, 16+ conseillé).\nIdentique sur tous les PC ; non enregistrée.",show="*",parent=root)
    if phrase is None:root.destroy();return
    service=None
    try:
        service=Messenger(name,phrase,args.data_dir,tcp_port=args.tcp_port,udp_port=args.udp_port,audio_port=args.audio_port)
        service.start()
    except Exception as exc:
        messagebox.showerror("Démarrage impossible",str(exc),parent=root)
        root.destroy();return
    root.destroy()
    try:app=AppWindow(service);app.mainloop()
    finally:
        if not service.closing:service.stop()

if __name__=="__main__":main()
