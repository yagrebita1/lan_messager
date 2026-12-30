"""CustomTkinter desktop UI. Native network worker events are marshalled to Tk."""
import time
import tkinter as tk
from tkinter import ttk, simpledialog, messagebox, filedialog
from pathlib import Path
import customtkinter as ctk

BG="#101827";PANEL="#172337";CARD="#203149";LINE="#30435d";TEXT="#eef4ff"
MUTED="#93a7c1";BLUE="#3979f6";GREEN="#46d6a0";RED="#ff8585"

def amount(n):
    n=float(n)
    for unit in ("o","Kio","Mio","Gio"):
        if n<1024:return f"{n:.1f} {unit}"
        n/=1024
    return f"{n:.1f} Tio"

def duration(s):
    return "—" if s is None else f"{int(s)//60:02d}:{int(s)%60:02d}"

class AppWindow(ctk.CTk):
    def __init__(self,service):
        super().__init__()
        self.service=service;self.title("LAN Messenger V2")
        self.geometry("1180x760");self.minsize(900,590);self.configure(fg_color=BG)
        self.active=None;self.page="Messages";self.transfer_data={};self.rows=[];self.last_events=None
        self.last_peer_keys=None;self.last_conversations=None
        self.call_state=("Aucun appel","");self.muted=False;self._poll_id=None
        self.protocol("WM_DELETE_WINDOW",self.close)
        self.grid_columnconfigure(1,weight=1);self.grid_rowconfigure(0,weight=1)
        self._build_sidebar()
        self.main=ctk.CTkFrame(self,fg_color=BG,corner_radius=0)
        self.main.grid(row=0,column=1,sticky="nsew")
        self.main.grid_columnconfigure(0,weight=1);self.main.grid_rowconfigure(1,weight=1)
        self._show_messages();self._refresh_contacts(force=True)
        self._poll_id=self.after(100,self._poll)

    def _label(self,parent,text,size=14,color=TEXT,bold=False,**kw):
        return ctk.CTkLabel(parent,text=text,text_color=color,font=ctk.CTkFont(size=size,weight="bold" if bold else "normal"),**kw)

    def _button(self,parent,text,cmd,primary=False,**kw):
        return ctk.CTkButton(parent,text=text,command=cmd,fg_color=BLUE if primary else CARD,
            hover_color="#285ec8" if primary else LINE,text_color=TEXT,corner_radius=8,height=36,**kw)

    def _build_sidebar(self):
        side=ctk.CTkFrame(self,fg_color=PANEL,width=248,corner_radius=0)
        side.grid(row=0,column=0,sticky="nsew");side.grid_propagate(False)
        brand=ctk.CTkFrame(side,fg_color="transparent");brand.pack(fill="x",padx=19,pady=(25,14))
        self._label(brand,"LAN",32,BLUE,True).pack(side="left")
        self._label(brand,"Messenger",20,TEXT,True).pack(side="left",padx=5)
        self._label(side,f"●  {self.service.name}",15,GREEN,True).pack(anchor="w",padx=22)
        self._label(side,"Réseau local • salle privée",11,MUTED).pack(anchor="w",padx=22,pady=(0,18))
        self.nav={}
        for name,cmd in [("Messages",self._show_messages),("Transferts",self._show_transfers),
                         ("Appels",self._show_calls),("Network Inspector",self._show_inspector)]:
            btn=self._button(side,name,cmd,anchor="w");btn.pack(fill="x",padx=15,pady=3);self.nav[name]=btn
        self._label(side,"CONTACTS & GROUPES",11,MUTED,True).pack(anchor="w",padx=18,pady=(18,5))
        self.search=ctk.CTkEntry(side,placeholder_text="Rechercher...",fg_color=BG,border_color=LINE)
        self.search.pack(fill="x",padx=15);self.search.bind("<KeyRelease>",lambda _:self._refresh_contacts(True))
        self.contacts=ctk.CTkScrollableFrame(side,fg_color="transparent",corner_radius=0)
        self.contacts.pack(fill="both",expand=True,padx=8,pady=7)
        self._button(side,"+ Groupe",self._new_group).pack(fill="x",padx=15,pady=3)
        self._button(side,"+ Ajouter par IP",self._manual).pack(fill="x",padx=15,pady=3)
        self.status=ctk.CTkOptionMenu(side,values=["En ligne","Occupé","Invisible"],
            command=self.service.discovery.set_status,fg_color=CARD,button_color=LINE)
        self.status.pack(fill="x",padx=15,pady=(5,14));self.status.set("En ligne")

    def _refresh_contacts(self,force=False):
        peers=self.service.peers();convs=self.service.history.conversations()
        keys=tuple(sorted((k,v.name,v.ip,v.status) for k,v in peers.items()))
        convkeys=tuple((c["id"],c["title"],c["is_group"]) for c in convs)
        if not force and keys==self.last_peer_keys and convkeys==self.last_conversations:return
        self.last_peer_keys=keys;self.last_conversations=convkeys
        for w in self.contacts.winfo_children():w.destroy()
        query=self.search.get().lower()
        entries={c["id"]:(c["title"],bool(c["is_group"])) for c in convs}
        entries.update({node:(p.name,False) for node,p in peers.items()})
        for cid,(name,group) in sorted(entries.items(),key=lambda a:a[1][0].lower()):
            if query not in name.lower() and query not in getattr(peers.get(cid),"ip",""):continue
            p=peers.get(cid)
            icon="◆" if group else "●" if p else "○"
            detail="Groupe" if group else f"{p.status} · {p.ip}" if p else "Hors ligne"
            row=ctk.CTkFrame(self.contacts,fg_color=CARD if cid==self.active else "transparent")
            row.pack(fill="x",pady=3)
            btn=ctk.CTkButton(row,text=f"{icon}  {name}\n     {detail}",anchor="w",height=49,
                fg_color="transparent",hover_color=CARD,text_color=TEXT if p or group else MUTED,
                font=ctk.CTkFont(size=12),command=lambda c=cid,n=name,g=group:self._select(c,n,g))
            btn.pack(fill="x")
        if not entries:self._label(self.contacts,"Aucun pair détecté",12,MUTED).pack(pady=14)

    def _select(self,cid,name,group):
        try:
            if not group:self.service.direct(cid,name)
            self.active=cid;self._show_messages();self._refresh_contacts(True)
        except Exception as e:self._notice(str(e),True)

    def _clear(self,page,heading,subtitle):
        self.page=page
        for k,b in self.nav.items():b.configure(fg_color=BLUE if k==page else CARD)
        for w in self.main.winfo_children():w.destroy()
        top=ctk.CTkFrame(self.main,fg_color=PANEL,corner_radius=0)
        top.grid(row=0,column=0,sticky="ew")
        top.grid_columnconfigure(0,weight=1)
        self._label(top,heading,24,TEXT,True).grid(row=0,column=0,sticky="w",padx=25,pady=(17,0))
        self._label(top,subtitle,12,MUTED).grid(row=1,column=0,sticky="w",padx=25,pady=(0,15))
        self.banner=self._label(self.main,"",12,MUTED,anchor="w")
        self.banner.grid(row=2,column=0,sticky="ew",padx=20,pady=5)
        body=ctk.CTkFrame(self.main,fg_color=BG,corner_radius=0)
        body.grid(row=1,column=0,sticky="nsew",padx=20,pady=15)
        return body,top

    def _conv(self):
        return next((c for c in self.service.history.conversations() if c["id"]==self.active),None)

    def _show_messages(self):
        conv=self._conv();peer=self.service.peers().get(self.active)
        body,top=self._clear("Messages",conv["title"] if conv else "Messagerie",
            ("Conversation de groupe" if conv["is_group"] else f"{peer.status} • {peer.ip}:{peer.tcp_port}" if peer else "Hors ligne") if conv else "Sélectionnez un correspondant pour commencer")
        body.grid_columnconfigure(0,weight=1);body.grid_rowconfigure(0,weight=1)
        if not conv:
            center=ctk.CTkFrame(body,fg_color=PANEL,corner_radius=14);center.grid(row=0,column=0,sticky="nsew")
            block=ctk.CTkFrame(center,fg_color="transparent");block.place(relx=.5,rely=.44,anchor="center")
            self._label(block,"LAN",62,BLUE,True).pack()
            self._label(block,"Communiquez sans Internet",24,TEXT,True).pack(pady=5)
            self._label(block,"Sélectionnez un contact ou ajoutez une adresse IP.",14,MUTED,wraplength=360).pack()
            return
        if peer and not conv["is_group"]:
            actions=ctk.CTkFrame(top,fg_color="transparent");actions.grid(row=0,column=1,rowspan=2,padx=20)
            self._button(actions,"RTT",lambda:self.service.ping(self.active),width=65).pack(side="left",padx=3)
            self._button(actions,"Appeler",lambda:self._call(self.active),True,width=92).pack(side="left",padx=3)
        self.chat=ctk.CTkScrollableFrame(body,fg_color=PANEL,corner_radius=12)
        self.chat.grid(row=0,column=0,sticky="nsew")
        composer=ctk.CTkFrame(body,fg_color=PANEL,corner_radius=12)
        composer.grid(row=1,column=0,sticky="ew",pady=(12,0))
        if not conv["is_group"]:
            self._button(composer,"Fichier",self._attach,width=80).pack(side="left",padx=10,pady=10)
        self.entry=ctk.CTkEntry(composer,placeholder_text="Écrire un message...",height=43,fg_color=BG,border_color=LINE)
        self.entry.pack(side="left",fill="x",expand=True,padx=6,pady=10)
        self.entry.bind("<Return>",lambda _:self._send())
        self._button(composer,"Envoyer",self._send,True,width=90).pack(side="right",padx=10,pady=10)
        self._render_chat()

    def _render_chat(self):
        if self.page!="Messages" or not self.active or not hasattr(self,"chat") or not self.chat.winfo_exists():return
        for w in self.chat.winfo_children():w.destroy()
        records=self.service.history.messages(self.active)
        if not records:self._label(self.chat,"Début de la conversation",12,MUTED).pack(pady=25)
        for m in records:
            mine=m["state"]!="received" and m["sender"]==self.service.name
            # Incoming file confirmations can share the same display name; stored sender is a label only.
            bubble=ctk.CTkFrame(self.chat,fg_color="#2856a5" if mine else CARD,corner_radius=12)
            bubble.pack(anchor="e" if mine else "w",pady=5,padx=10)
            self._label(bubble,m["sender"],11,"#c8dcff" if mine else GREEN,True).pack(anchor="w",padx=12,pady=(7,0))
            text=("Fichier : " if m["kind"]=="file" else "")+m["body"]
            self._label(bubble,text,14,TEXT,wraplength=470,justify="left").pack(anchor="w",padx=12,pady=4)
            stamp=time.strftime("%H:%M",time.localtime(m["ts"]))
            self._label(bubble,f"{stamp} · {m['state']}",10,"#d2e2ff" if mine else MUTED).pack(anchor="e",padx=12,pady=(0,7))
            if m["path"] and Path(m["path"]).is_file():
                self._button(bubble,"Enregistrer une copie",lambda p=m["path"]:self._copy_file(p),width=160).pack(padx=10,pady=(0,8))
        self.chat.after_idle(lambda:self.chat._parent_canvas.yview_moveto(1.0) if self.chat.winfo_exists() else None)

    def _copy_file(self,path):
        import shutil
        target=filedialog.asksaveasfilename(parent=self,initialfile=Path(path).name)
        if target:
            try:shutil.copy2(path,target);self._notice("Copie enregistrée")
            except OSError as e:self._notice(str(e),True)

    def _send(self):
        try:
            self.service.send_message(self.active,self.entry.get());self.entry.delete(0,"end")
        except Exception as e:self._notice(str(e),True)

    def _attach(self):
        path=filedialog.askopenfilename(parent=self)
        if path:
            try:self.service.send_file(self.active,path)
            except Exception as e:self._notice(str(e),True)

    def _manual(self):
        ip=simpledialog.askstring("Découverte manuelle","Adresse IPv4 du correspondant",parent=self)
        if ip:
            try:self.service.discovery.add_manual(ip.strip());self._notice("Requête UDP envoyée")
            except Exception as e:self._notice(str(e),True)

    def _new_group(self):
        peers=self.service.peers()
        if len(peers)<2:messagebox.showinfo("Groupe","Deux correspondants en ligne sont requis.",parent=self);return
        win=ctk.CTkToplevel(self);win.title("Nouveau groupe");win.geometry("400x460");win.grab_set()
        name=ctk.CTkEntry(win,placeholder_text="Nom du groupe");name.pack(fill="x",padx=18,pady=15)
        choices={}
        area=ctk.CTkScrollableFrame(win);area.pack(fill="both",expand=True,padx=15)
        for node,p in peers.items():
            var=tk.BooleanVar();choices[node]=var;ctk.CTkCheckBox(area,text=f"{p.name} · {p.ip}",variable=var).pack(anchor="w",pady=7)
        def submit():
            try:
                cid=self.service.group(name.get(),[n for n,v in choices.items() if v.get()])
                win.destroy();self.active=cid;self._show_messages();self._refresh_contacts(True)
            except Exception as e:messagebox.showerror("Groupe",str(e),parent=win)
        self._button(win,"Créer le groupe",submit,True).pack(pady=15)

    def _tree(self,parent,columns,widths):
        style=ttk.Style(self);style.theme_use("clam")
        style.configure("LAN.Treeview",background=PANEL,fieldbackground=PANEL,foreground=TEXT,rowheight=30,borderwidth=0)
        style.configure("LAN.Treeview.Heading",background=CARD,foreground=TEXT,relief="flat")
        style.map("LAN.Treeview",background=[("selected",BLUE)])
        tree=ttk.Treeview(parent,columns=columns,show="headings",style="LAN.Treeview")
        for col,width in zip(columns,widths):tree.heading(col,text=col);tree.column(col,width=width,minwidth=45)
        scroll=ttk.Scrollbar(parent,orient="vertical",command=tree.yview);tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y");tree.pack(fill="both",expand=True)
        return tree

    def _show_transfers(self):
        body,top=self._clear("Transferts","Transferts","Progression et confirmations d'intégrité reçues du correspondant")
        self._button(top,"Annuler la sélection",self._cancel_selected,width=150).grid(row=0,column=1,rowspan=2,padx=20)
        self.transfer_tree=self._tree(body,["Fichier","Sens","Progression","Débit","Restant","État"],[220,50,120,100,80,185])
        self._refresh_transfers()

    def _refresh_transfers(self):
        if self.page!="Transferts":return
        for mid,d in self.transfer_data.items():
            size=d.get("size",0);done=d.get("done",0)
            progress=f"{100*done/size:.0f}% · {amount(done)}" if size else amount(done)
            values=(d.get("name","Fichier"),d.get("direction","RX"),progress,amount(d.get("rate",0))+"/s",
                    duration(d.get("eta")),d.get("state",""))
            if self.transfer_tree.exists(mid):self.transfer_tree.item(mid,values=values)
            else:self.transfer_tree.insert("","end",iid=mid,values=values)

    def _cancel_selected(self):
        for mid in self.transfer_tree.selection():self.service.cancel_file(mid)
        self._notice("Annulation demandée pour les envois sélectionnés")

    def _call(self,node):
        try:self.service.call(node);self._show_calls()
        except Exception as e:self._notice(str(e),True)

    def _show_calls(self):
        body,top=self._clear("Appels","Appels audio","Signalisation TCP • flux audio UDP direct, 16 kHz")
        center=ctk.CTkFrame(body,fg_color=PANEL,corner_radius=14);center.pack(fill="both",expand=True)
        self.call_title=self._label(center,self.call_state[0],28,TEXT,True);self.call_title.pack(pady=(70,5))
        self.call_name=self._label(center,self.call_state[1],19,MUTED);self.call_name.pack(pady=12)
        controls=ctk.CTkFrame(center,fg_color="transparent");controls.pack(pady=20)
        self.mute_btn=self._button(controls,"Réactiver micro" if self.muted else "Couper micro",self._toggle_mute,width=140)
        self.mute_btn.pack(side="left",padx=8)
        ctk.CTkButton(controls,text="Raccrocher",fg_color="#bc394a",hover_color="#a52f3e",
                      command=self.service.hangup,height=36,width=140).pack(side="left",padx=8)
        self._label(center,"Pour appeler : sélectionnez un contact en ligne, puis Appeler.",13,MUTED,wraplength=420).pack(pady=14)

    def _toggle_mute(self):
        self.muted=self.service.mute();self.mute_btn.configure(text="Réactiver micro" if self.muted else "Couper micro")

    def _show_inspector(self):
        body,top=self._clear("Network Inspector","Network Inspector","Événements applicatifs réels — pas une capture Wireshark")
        body.grid_columnconfigure(0,weight=1);body.grid_rowconfigure(2,weight=1)
        metrics=ctk.CTkFrame(body,fg_color="transparent");metrics.grid(row=0,column=0,sticky="ew",pady=(0,12))
        self.metrics=[]
        for idx,label in enumerate(("Pairs actifs","RTT applicatif","Débit TX / RX","Audio reçu / manquant")):
            metrics.grid_columnconfigure(idx,weight=1)
            card=ctk.CTkFrame(metrics,fg_color=PANEL,corner_radius=10);card.grid(row=0,column=idx,sticky="ew",padx=4)
            self._label(card,label,11,MUTED).pack(pady=(12,2))
            value=self._label(card,"—",15,TEXT,True);value.pack(pady=(0,12));self.metrics.append(value)
        filters=ctk.CTkFrame(body,fg_color="transparent");filters.grid(row=1,column=0,sticky="ew",pady=5)
        self.filter=tk.StringVar(value="Tout")
        ctk.CTkSegmentedButton(filters,values=["Tout","TCP","UDP","Erreurs"],variable=self.filter,
            command=lambda _:self._refresh_inspector(True)).pack(side="left")
        self._button(filters,"Exporter CSV",self._export_events,width=110).pack(side="right")
        table=ctk.CTkFrame(body,fg_color=PANEL,corner_radius=8);table.grid(row=2,column=0,sticky="nsew")
        self.event_tree=self._tree(table,["Heure","Proto","Sens","Événement","Adresse","Octets"],[72,65,56,175,160,70])
        self.last_events=None;self._refresh_inspector(True)

    def _refresh_inspector(self,force=False):
        if self.page!="Network Inspector":return
        s=self.service.monitor.snapshot()
        for widget,value in zip(self.metrics,[str(len(self.service.peers())),f"{s['rtt']:.1f} ms" if s['rtt'] is not None else "Non mesuré",
            f"{amount(s['tx_rate'])}/s · {amount(s['rx_rate'])}/s",f"{s['audio_received']} / {s['audio_lost']}"]):widget.configure(text=value)
        sel=self.filter.get()
        events=[e for e in s["events"] if sel=="Tout" or e[1]==sel or (sel=="Erreurs" and e[2]=="ERR")][-250:]
        if events==self.last_events and not force:return
        self.last_events=events
        self.event_tree.delete(*self.event_tree.get_children())
        for event in reversed(events):self.event_tree.insert("","end",values=event)

    def _export_events(self):
        import csv
        path=filedialog.asksaveasfilename(parent=self,defaultextension=".csv",filetypes=[("CSV","*.csv")])
        if path:
            try:
                with open(path,"w",newline="",encoding="utf-8-sig") as f:
                    writer=csv.writer(f);writer.writerow(["Heure","Protocole","Sens","Événement","Adresse","Octets"])
                    # Avoid spreadsheet formula injection in arbitrary text fields.
                    for event in self.service.monitor.snapshot()["events"]:
                        writer.writerow([("'"+v if isinstance(v,str) and v.startswith(("=","+","-","@")) else v) for v in event])
                self._notice("Journal exporté")
            except OSError as e:self._notice(str(e),True)

    def _notice(self,text,error=False):
        if self.banner.winfo_exists():self.banner.configure(text=text[:240],text_color=RED if error else MUTED)

    def _poll(self):
        import queue
        dirty=False
        for _ in range(100):
            try:kind,value=self.service.events.get_nowait()
            except queue.Empty:break
            if kind=="peers":self._refresh_contacts()
            elif kind=="history":dirty|=value==self.active;self._refresh_contacts()
            elif kind=="message":
                cid,name,body=value
                if cid!=self.active:self._notice(f"Nouveau message de {name}");self.bell()
            elif kind=="file_offer":
                accepted=messagebox.askyesno("Fichier entrant",f"{value['sender_name']} propose :\n{value['filename']} ({amount(value['size'])}).\nAccepter ?",parent=self)
                self.service.answer(value["id"],accepted)
            elif kind=="call_offer":
                accepted=messagebox.askyesno("Appel entrant",f"{value['sender_name']} vous appelle. Accepter ?",parent=self)
                self.service.answer(value["id"],accepted)
            elif kind=="transfer":
                self.transfer_data[value["id"]]=value;self._refresh_transfers()
            elif kind=="transfer_result":
                mid,state=value;data=self.transfer_data.setdefault(mid,{});data["state"]=state
                self._refresh_transfers();self._notice(state)
            elif kind=="call":
                self.call_state=value
                if self.page=="Appels":self.call_title.configure(text=value[0]);self.call_name.configure(text=value[1])
                elif value[0]=="En communication":self._show_calls()
                else:self._notice(value[0])
            elif kind in ("error","notice"):self._notice(value,kind=="error")
        if dirty:self._render_chat()
        if self.page=="Network Inspector":self._refresh_inspector()
        self._poll_id=self.after(250,self._poll)

    def close(self):
        if self._poll_id:
            try:self.after_cancel(self._poll_id)
            except tk.TclError:pass
        self.service.stop();self.destroy()
