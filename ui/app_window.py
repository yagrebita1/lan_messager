import os
import sys
import json
import math
import time
import queue
import random
import inspect
import threading
import functools
import subprocess
from pathlib import Path
from datetime import datetime
import tkinter as tk
from tkinter import filedialog, simpledialog, messagebox
import customtkinter as ctk
from PIL import Image, ImageDraw, ImageOps

ctk.set_default_color_theme("blue")

RESAMPLE = getattr(Image, "Resampling", Image).LANCZOS

# ==========================================================
# PARAMÈTRES UTILISATEUR (sauvegardés sur le disque)
# ==========================================================
SETTINGS_DIR = Path.home() / ".messager_lan"
SETTINGS_FILE = SETTINGS_DIR / "settings.json"

DEFAULT_SETTINGS = {
    "display_name": None,   # None -> valeur passée à AppWindow(username=...)
    "handle": None,         # None -> valeur passée à AppWindow(handle=...)
    "status": "En ligne",   # En ligne / Occupé / Invisible
    "theme": "Light",       # Light / Dark
    "accent": "#1D63DC",
    "sound": True,          # bip à la réception
    "animation": True,      # animation de l'écran d'accueil
    "photo": "",            # chemin de la photo de profil
}

STATUS_COLORS = {"En ligne": "#10B981", "Occupé": "#F59E0B", "Invisible": "#94A3B8"}

ACCENTS = {
    "Bleu": "#1D63DC",
    "Violet": "#7C3AED",
    "Vert": "#059669",
    "Orange": "#EA580C",
    "Rose": "#DB2777",
}


def _load_settings():
    data = dict(DEFAULT_SETTINGS)
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            saved = json.load(f)
        for k in DEFAULT_SETTINGS:
            if k in saved:
                data[k] = saved[k]
    except Exception:
        pass
    if data["photo"] and not os.path.exists(data["photo"]):
        data["photo"] = ""
    if data["theme"] not in ("Light", "Dark"):
        data["theme"] = "Light"
    if data["status"] not in STATUS_COLORS:
        data["status"] = "En ligne"
    return data


def _save_settings(data):
    try:
        SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


# ==========================================================
# OUTILS GRAPHIQUES
# ==========================================================
def _hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _lerp_color(c1, c2, k):
    k = max(0.0, min(1.0, k))
    a, b = _hex_to_rgb(c1), _hex_to_rgb(c2)
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3))


def _ease(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def _rrect(canvas, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return canvas.create_polygon(pts, smooth=True, **kw)


def _make_circle_image(path, size):
    """Photo recadrée en carré puis découpée en cercle (anti-aliasée)."""
    big = size * 4
    img = Image.open(path).convert("RGBA")
    img = ImageOps.fit(img, (big, big), RESAMPLE)
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, big - 1, big - 1), fill=255)
    img.putalpha(mask)
    return img.resize((size, size), RESAMPLE)


def build_theme(mode, accent):
    """Palette complète (clair / sombre) autour d'une couleur d'accent."""
    dark = mode == "Dark"
    if dark:
        t = {
            "bg": "#0B1220", "sidebar": "#0F172A", "panel": "#131E36",
            "chat_bg": "#0B1220", "card": "#111B2E", "border": "#1F2A44",
            "border2": "#2B3A5C", "text": "#F1F5F9", "text2": "#CBD5E1",
            "muted": "#94A3B8", "faint": "#64748B", "entry_bg": "#0F172A",
            "soft_btn": "#1B2742", "soft_btn_hover": "#26355A",
            "bubble_other": "#1B2742", "ok": "#10B981", "ok_text": "#34D399",
            "ok_soft": "#0F2A22", "err": "#F87171", "warn": "#FBBF24",
        }
        soft_k, soft_border_k = 0.78, 0.50
    else:
        t = {
            "bg": "#FFFFFF", "sidebar": "#F8FAFC", "panel": "#F1F5F9",
            "chat_bg": "#F8FAFC", "card": "#FFFFFF", "border": "#E2E8F0",
            "border2": "#CBD5E1", "text": "#0F172A", "text2": "#475569",
            "muted": "#64748B", "faint": "#94A3B8", "entry_bg": "#F8FAFC",
            "soft_btn": "#F1F5F9", "soft_btn_hover": "#E2E8F0",
            "bubble_other": "#FFFFFF", "ok": "#10B981", "ok_text": "#059669",
            "ok_soft": "#ECFDF5", "err": "#DC2626", "warn": "#F59E0B",
        }
        soft_k, soft_border_k = 0.88, 0.65
    t["mode"] = mode
    t["accent"] = accent
    t["accent_hover"] = _lerp_color(accent, "#000000", 0.25)
    t["accent_soft"] = _lerp_color(accent, t["card"], soft_k)
    t["accent_soft_border"] = _lerp_color(accent, t["card"], soft_border_k)
    t["me_meta"] = _lerp_color(accent, "#FFFFFF", 0.80)
    t["particle"] = _lerp_color(accent, t["card"], 0.70)
    return t


def _ui_thread(method):
    """Les méthodes publiques peuvent être appelées depuis un thread réseau :
    l'appel est alors mis en file d'attente et exécuté dans le thread Tkinter."""
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        if threading.current_thread() is threading.main_thread():
            return method(self, *args, **kwargs)
        self._ui_queue.put((method, (self,) + args, kwargs))
    return wrapper


def _get_file_icon(filename: str) -> str:
    ext = os.path.splitext(filename)[1].lower()
    if ext in {".mp3", ".wav", ".ogg", ".flac", ".m4a"}:
        return "🎵"
    if ext in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}:
        return "🖼️"
    if ext in {".mp4", ".mkv", ".avi", ".mov"}:
        return "🎬"
    if ext in {".zip", ".rar", ".7z", ".tar", ".gz"}:
        return "📦"
    if ext in {".pdf", ".doc", ".docx", ".txt", ".md"}:
        return "📄"
    return "📁"


def _open_local_file(path: str):
    if not path or not os.path.exists(path):
        return
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception:
        pass


class AppWindow(ctk.CTk):
    def __init__(
        self,
        username="Y. Grégoire Bihina",
        handle="@yagrebita",
        on_send_message=None,
        on_send_file=None,
        on_profile_change=None,   # (nom, pseudo, statut) -> None
        on_logout=None,           # () -> None  : arrêter l'annonce UDP / fermer les connexions
        on_login=None,            # () -> None  : reprendre l'annonce UDP
    ):
        super().__init__()

        # Paramètres sauvegardés
        self.settings = _load_settings()
        self.username = self.settings["display_name"] or username
        self.handle = self.settings["handle"] or handle
        self.on_send_message = on_send_message
        self.on_send_file = on_send_file
        self.on_profile_change = on_profile_change
        self.on_logout = on_logout
        self.on_login = on_login

        # Thème
        self.T = build_theme(self.settings["theme"], self.settings["accent"])
        ctk.set_appearance_mode(self.settings["theme"])

        self.title("Messager LAN — P2P Sécurisé")
        self.geometry("1100x680")
        self.minsize(920, 560)
        self.configure(fg_color=self.T["bg"])

        # État dynamique
        self.peers = {}          # {"Pseudo": {"ip": "192.168.x.x", "online": True}}
        self.active_peer = None
        self.chat_history = {}   # {"Pseudo": [items...]}
        self.unread_counts = {}  # {"Pseudo": int}
        self.file_widgets = {}   # {(peer_name, filename): {"bar": ..., "pct": ..., "badge": ...}}
        self.logged_in = True
        self._settings_win = None
        self._login_overlay = None
        self._demo_token = 0
        self._particles = []

        # File d'attente pour les appels venant d'autres threads
        self._ui_queue = queue.Queue()
        self.after(50, self._pump_ui_queue)

        # Grille principale : Sidebar (290px) + Zone de discussion extensible
        self.grid_columnconfigure(0, weight=0, minsize=290)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()
        self._build_chat_area()

        self._refresh_peer_list()
        self._sync_header()
        self._render_empty_chat_state()

    def _pump_ui_queue(self):
        try:
            while True:
                fn, args, kwargs = self._ui_queue.get_nowait()
                try:
                    fn(*args, **kwargs)
                except Exception as exc:  # ne jamais casser la boucle UI
                    print("[UI] erreur :", exc)
        except queue.Empty:
            pass
        try:
            self.after(50, self._pump_ui_queue)
        except tk.TclError:
            pass

    # ==========================================================
    # THÈME : reconstruit l'interface avec la nouvelle palette
    # ==========================================================
    def _apply_theme(self):
        pending_text = ""
        try:
            pending_text = self.msg_entry.get()
        except Exception:
            pass

        self._stop_demo()
        self.T = build_theme(self.settings["theme"], self.settings["accent"])
        ctk.set_appearance_mode(self.settings["theme"])
        self.configure(fg_color=self.T["bg"])

        self.sidebar.destroy()
        self.chat_container.destroy()
        self._build_sidebar()
        self._build_chat_area()
        self._refresh_peer_list()
        self._sync_header()

        if self.active_peer and self.active_peer in self.peers:
            self._set_input_enabled(True)
            self._render_messages()
            if pending_text:
                self.msg_entry.insert(0, pending_text)
        else:
            self._render_empty_chat_state()

    # ==========================================================
    # AVATAR UTILISATEUR (photo ronde ou initiale)
    # ==========================================================
    def _avatar_widget(self, parent, size, font_size):
        T = self.T
        path = self.settings.get("photo")
        if path and os.path.exists(path):
            try:
                img = ctk.CTkImage(_make_circle_image(path, size), size=(size, size))
                return ctk.CTkLabel(
                    parent, image=img, text="", width=size, height=size,
                    fg_color="transparent",
                )
            except Exception:
                pass
        return ctk.CTkLabel(
            parent,
            text=(self.username[:1] or "?").upper(),
            width=size, height=size, corner_radius=size // 2,
            fg_color=T["accent"], text_color="#FFFFFF",
            font=ctk.CTkFont(size=font_size, weight="bold"),
        )

    # ==========================================================
    # COLONNE DE GAUCHE : SIDEBAR CONTACTS, RECHERCHE & PROFIL
    # ==========================================================
    def _build_sidebar(self):
        T = self.T
        old_query = self.search_var.get() if hasattr(self, "search_var") else ""

        self.sidebar = ctk.CTkFrame(
            self, width=290, corner_radius=0, fg_color=T["sidebar"]
        )
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_rowconfigure(3, weight=1)
        self.sidebar.grid_columnconfigure(0, weight=1)

        # Séparateur vertical droit
        v_sep = ctk.CTkFrame(self.sidebar, width=1, fg_color=T["border"])
        v_sep.place(relx=1.0, rely=0, relheight=1.0, anchor="ne")

        # En-tête de marque + bouton ajout manuel IP
        brand_row = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        brand_row.grid(row=0, column=0, padx=18, pady=(20, 12), sticky="ew")
        brand_row.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            brand_row,
            text="Messager LAN",
            font=ctk.CTkFont(family="Segoe UI", size=22, weight="bold"),
            text_color=T["accent"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            brand_row,
            text="+ IP",
            width=48,
            height=28,
            corner_radius=8,
            fg_color=T["accent_soft"],
            hover_color=T["accent_soft_border"],
            text_color=T["accent"],
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._prompt_manual_peer,
        ).grid(row=0, column=1, sticky="e")

        # Barre de recherche
        self.search_var = tk.StringVar(value=old_query)
        self.search_var.trace_add("write", lambda *_: self._refresh_peer_list())
        self.search_entry = ctk.CTkEntry(
            self.sidebar,
            textvariable=self.search_var,
            placeholder_text="🔍  Rechercher un pair...",
            placeholder_text_color=T["faint"],
            height=38,
            corner_radius=10,
            fg_color=T["card"],
            border_width=1,
            border_color=T["border"],
            text_color=T["text"],
            font=ctk.CTkFont(size=13),
        )
        self.search_entry.grid(row=1, column=0, padx=16, pady=(0, 12), sticky="ew")

        # Sous-titre section contacts
        self.section_lbl = ctk.CTkLabel(
            self.sidebar,
            text="APPAREILS SUR LE RÉSEAU (0)",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=T["muted"],
            anchor="w",
        )
        self.section_lbl.grid(row=2, column=0, padx=20, pady=(2, 6), sticky="ew")

        # Liste scrollable des pairs
        self.peers_frame = ctk.CTkScrollableFrame(
            self.sidebar,
            fg_color="transparent",
            corner_radius=0,
            scrollbar_button_color=T["border2"],
            scrollbar_button_hover_color=T["muted"],
        )
        self.peers_frame.grid(row=3, column=0, padx=8, pady=0, sticky="nsew")
        self.peers_frame.grid_columnconfigure(0, weight=1)

        # Carte profil utilisateur local en bas
        ctk.CTkFrame(self.sidebar, height=1, fg_color=T["border"]).grid(
            row=4, column=0, sticky="ew"
        )

        footer = ctk.CTkFrame(self.sidebar, fg_color=T["panel"], corner_radius=0, height=72)
        footer.grid(row=5, column=0, sticky="ew")
        footer.grid_columnconfigure(1, weight=1)

        avatar_me = self._avatar_widget(footer, 40, 15)
        avatar_me.grid(row=0, column=0, rowspan=2, padx=(16, 12), pady=15)

        name_me = ctk.CTkLabel(
            footer,
            text=self.username,
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=T["text"],
            anchor="w",
        )
        name_me.grid(row=0, column=1, sticky="sw", pady=(14, 0))

        status = self.settings["status"]
        status_me = ctk.CTkLabel(
            footer,
            text=f"● {status}  •  {self.handle}",
            font=ctk.CTkFont(size=11),
            text_color=STATUS_COLORS.get(status, T["ok"]),
            anchor="w",
        )
        status_me.grid(row=1, column=1, sticky="nw", pady=(0, 14))

        ctk.CTkButton(
            footer,
            text="⚙",
            width=34,
            height=34,
            corner_radius=10,
            fg_color="transparent",
            hover_color=T["soft_btn_hover"],
            text_color=T["text2"],
            font=ctk.CTkFont(size=18),
            command=self._open_settings,
        ).grid(row=0, column=2, rowspan=2, padx=(4, 12))

        for w in (avatar_me, name_me, status_me):
            w.bind("<Button-1>", lambda e: self._open_settings())

    def _prompt_manual_peer(self):
        ip = simpledialog.askstring(
            "Connexion directe P2P",
            "Entrez l'adresse IP locale du pair (ex: 192.168.43.1) :",
            parent=self,
        )
        if not ip or not ip.strip():
            return
        ip = ip.strip()
        name = simpledialog.askstring(
            "Nom du contact",
            "Entrez un nom pour cet appareil :",
            initialvalue=f"Pair_{ip.split('.')[-1]}",
            parent=self,
        )
        peer_name = (name or f"Pair_{ip.split('.')[-1]}").strip()
        self.peers[peer_name] = {"ip": ip, "online": True}
        self.chat_history.setdefault(peer_name, [])
        self.select_peer(peer_name)

    def _refresh_peer_list(self):
        T = self.T
        for widget in self.peers_frame.winfo_children():
            widget.destroy()

        self.section_lbl.configure(
            text=f"APPAREILS SUR LE RÉSEAU ({len(self.peers)})"
        )

        query = self.search_var.get().strip().lower()
        filtered_peers = {
            name: info
            for name, info in self.peers.items()
            if not query or query in name.lower() or query in info.get("ip", "")
        }

        if not filtered_peers:
            empty_msg = (
                "Aucun appareil ne correspond à votre recherche."
                if self.peers
                else "Aucun pair détecté.\n\nEn attente d'annonces UDP sur le réseau local ou cliquez sur « + IP »."
            )
            empty_card = ctk.CTkFrame(
                self.peers_frame,
                fg_color=T["card"],
                border_width=1,
                border_color=T["border"],
                corner_radius=12,
            )
            empty_card.grid(row=0, column=0, padx=8, pady=24, sticky="ew")

            ctk.CTkLabel(
                empty_card, text="📡", font=ctk.CTkFont(size=24)
            ).pack(pady=(16, 4))

            ctk.CTkLabel(
                empty_card,
                text=empty_msg,
                font=ctk.CTkFont(size=12),
                text_color=T["muted"],
                wraplength=215,
                justify="center",
            ).pack(padx=14, pady=(0, 16))
            return

        avatar_palette = ["#0EA5E9", "#10B981", "#F59E0B", "#6366F1", "#EC4899"]
        for row_idx, (name, info) in enumerate(filtered_peers.items()):
            is_selected = name == self.active_peer
            bg_color = T["accent_soft"] if is_selected else "transparent"
            border_col = T["accent_soft_border"] if is_selected else T["sidebar"]

            item = ctk.CTkFrame(
                self.peers_frame,
                fg_color=bg_color,
                border_width=1,
                border_color=border_col,
                corner_radius=12,
                height=58,
            )
            item.grid(row=row_idx, column=0, padx=4, pady=3, sticky="ew")
            item.grid_columnconfigure(1, weight=1)

            avatar = ctk.CTkLabel(
                item,
                text=name[0].upper(),
                width=38,
                height=38,
                corner_radius=19,
                fg_color=avatar_palette[row_idx % len(avatar_palette)],
                text_color="#FFFFFF",
                font=ctk.CTkFont(size=14, weight="bold"),
            )
            avatar.grid(row=0, column=0, rowspan=2, padx=(10, 10), pady=10)

            name_lbl = ctk.CTkLabel(
                item,
                text=name,
                font=ctk.CTkFont(size=13, weight="bold"),
                text_color=T["accent"] if is_selected else T["text"],
                anchor="w",
            )
            name_lbl.grid(row=0, column=1, sticky="sw", pady=(9, 0))

            ip_lbl = ctk.CTkLabel(
                item,
                text=info.get("ip", "LAN"),
                font=ctk.CTkFont(size=11),
                text_color=T["muted"],
                anchor="w",
            )
            ip_lbl.grid(row=1, column=1, sticky="nw", pady=(0, 9))

            unread = self.unread_counts.get(name, 0)
            if unread > 0 and not is_selected:
                badge = ctk.CTkLabel(
                    item,
                    text=str(unread),
                    width=22,
                    height=22,
                    corner_radius=11,
                    fg_color=T["accent"],
                    text_color="#FFFFFF",
                    font=ctk.CTkFont(size=11, weight="bold"),
                )
                badge.grid(row=0, column=2, rowspan=2, padx=(6, 12))
            else:
                dot = ctk.CTkLabel(
                    item,
                    text="●",
                    font=ctk.CTkFont(size=11),
                    text_color=T["ok"],
                )
                dot.grid(row=0, column=2, rowspan=2, padx=(6, 14))

            for w in item.winfo_children() + [item]:
                w.bind("<Button-1>", lambda e, n=name: self.select_peer(n))

    # ==========================================================
    # ZONE DE DROITE : EN-TÊTE, DISCUSSION & BARRE D'ENVOI
    # ==========================================================
    def _build_chat_area(self):
        T = self.T
        self.chat_container = ctk.CTkFrame(
            self, fg_color=T["bg"], corner_radius=0
        )
        self.chat_container.grid(row=0, column=1, sticky="nsew")
        self.chat_container.grid_rowconfigure(1, weight=1)
        self.chat_container.grid_columnconfigure(0, weight=1)

        # En-tête supérieur
        self.header = ctk.CTkFrame(
            self.chat_container, fg_color=T["bg"], corner_radius=0, height=72
        )
        self.header.grid(row=0, column=0, sticky="ew")
        self.header.grid_columnconfigure(1, weight=1)

        self.header_avatar = ctk.CTkLabel(
            self.header,
            text="?",
            width=42,
            height=42,
            corner_radius=21,
            fg_color=T["border"],
            text_color=T["muted"],
            font=ctk.CTkFont(size=16, weight="bold"),
        )
        self.header_avatar.grid(row=0, column=0, rowspan=2, padx=(24, 14), pady=15)

        self.header_name = ctk.CTkLabel(
            self.header,
            text="Aucune conversation sélectionnée",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=T["text"],
            anchor="w",
        )
        self.header_name.grid(row=0, column=1, sticky="sw", pady=(14, 0))

        self.header_status = ctk.CTkLabel(
            self.header,
            text="En attente d'un appareil sur le réseau local",
            font=ctk.CTkFont(size=12),
            text_color=T["muted"],
            anchor="w",
        )
        self.header_status.grid(row=1, column=1, sticky="nw", pady=(0, 14))

        self.security_pill = ctk.CTkLabel(
            self.header,
            text="🔒  SHA-256 + Chiffrement LAN",
            fg_color=T["panel"],
            text_color=T["text2"],
            corner_radius=8,
            font=ctk.CTkFont(size=11, weight="bold"),
            padx=12,
            height=28,
        )
        self.security_pill.grid(row=0, column=2, rowspan=2, padx=24)

        sep_top = ctk.CTkFrame(self.chat_container, height=1, fg_color=T["border"])
        sep_top.grid(row=0, column=0, sticky="sew")

        # Zone centrale de messages
        self.messages_scroll = ctk.CTkScrollableFrame(
            self.chat_container,
            fg_color=T["chat_bg"],
            corner_radius=0,
            scrollbar_button_color=T["border2"],
            scrollbar_button_hover_color=T["muted"],
        )
        self.messages_scroll.grid(row=1, column=0, sticky="nsew")
        self.messages_scroll.grid_columnconfigure(0, weight=1)

        # Barre inférieure de saisie
        sep_bot = ctk.CTkFrame(self.chat_container, height=1, fg_color=T["border"])
        sep_bot.grid(row=2, column=0, sticky="new")

        input_bar = ctk.CTkFrame(
            self.chat_container, fg_color=T["bg"], corner_radius=0, height=74
        )
        input_bar.grid(row=2, column=0, sticky="ew")
        input_bar.grid_columnconfigure(1, weight=1)

        self.attach_btn = ctk.CTkButton(
            input_bar,
            text="📎",
            width=42,
            height=42,
            corner_radius=12,
            fg_color=T["soft_btn"],
            hover_color=T["soft_btn_hover"],
            text_color=T["text2"],
            font=ctk.CTkFont(size=18),
            command=self._handle_attach_file,
        )
        self.attach_btn.grid(row=0, column=0, padx=(20, 10), pady=16)

        entry_wrapper = ctk.CTkFrame(
            input_bar,
            fg_color=T["entry_bg"],
            border_width=1,
            border_color=T["border2"],
            corner_radius=12,
            height=42,
        )
        entry_wrapper.grid(row=0, column=1, padx=(0, 10), pady=16, sticky="ew")
        entry_wrapper.grid_columnconfigure(0, weight=1)

        self.msg_entry = ctk.CTkEntry(
            entry_wrapper,
            placeholder_text="Sélectionnez un appareil à gauche pour démarrer...",
            placeholder_text_color=T["faint"],
            border_width=0,
            fg_color="transparent",
            text_color=T["text"],
            font=ctk.CTkFont(size=13),
        )
        self.msg_entry.grid(row=0, column=0, padx=14, pady=5, sticky="ew")
        self.msg_entry.bind("<Return>", lambda e: self._handle_send_text())

        self.send_btn = ctk.CTkButton(
            input_bar,
            text="Envoyer  ➤",
            width=112,
            height=42,
            corner_radius=12,
            fg_color=T["accent"],
            hover_color=T["accent_hover"],
            text_color="#FFFFFF",
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._handle_send_text,
        )
        self.send_btn.grid(row=0, column=2, padx=(0, 20), pady=16)

    def _sync_header(self):
        """Met l'en-tête de la discussion en cohérence avec le pair actif."""
        T = self.T
        if self.active_peer and self.active_peer in self.peers:
            info = self.peers[self.active_peer]
            self.header_avatar.configure(
                text=self.active_peer[0].upper(), fg_color=T["ok"], text_color="#FFFFFF"
            )
            self.header_name.configure(text=self.active_peer)
            self.header_status.configure(
                text=f"● Connecté en P2P  •  IP {info.get('ip', 'LAN')}",
                text_color=T["ok"],
            )
            self.security_pill.configure(
                text="✔  Canal P2P Actif", fg_color=T["ok_soft"], text_color=T["ok_text"]
            )
        else:
            self.header_avatar.configure(
                text="?", fg_color=T["border"], text_color=T["muted"]
            )
            self.header_name.configure(text="Aucune conversation sélectionnée")
            self.header_status.configure(
                text="En attente d'un appareil sur le réseau local",
                text_color=T["muted"],
            )
            self.security_pill.configure(
                text="🔒  SHA-256 + Chiffrement LAN",
                fg_color=T["panel"],
                text_color=T["text2"],
            )

    # ==========================================================
    # GESTION DES ÉTATS VIDES & CONVERSATIONS ACTIVES
    # ==========================================================
    def _set_input_enabled(self, enabled: bool):
        state = "normal" if enabled else "disabled"
        self.msg_entry.configure(
            state=state,
            placeholder_text=f"Écrire un message à {self.active_peer}..."
            if enabled
            else "Sélectionnez un appareil à gauche pour démarrer...",
        )
        self.attach_btn.configure(state=state)
        self.send_btn.configure(state=state)

    def _render_empty_chat_state(self):
        """Écran d'accueil : titre + animation locale (fonctionne sans aucune connexion)."""
        T = self.T
        self._set_input_enabled(False)
        self._stop_demo()
        self.file_widgets.clear()
        for widget in self.messages_scroll.winfo_children():
            widget.destroy()

        card = ctk.CTkFrame(
            self.messages_scroll,
            fg_color=T["card"],
            border_width=1,
            border_color=T["border"],
            corner_radius=16,
        )
        card.grid(row=0, column=0, padx=60, pady=(24, 14), sticky="ew")

        ctk.CTkLabel(card, text="💬", font=ctk.CTkFont(size=30)).pack(pady=(18, 4))

        ctk.CTkLabel(
            card,
            text="Messagerie Locale Instantanée & Transfert P2P",
            font=ctk.CTkFont(size=17, weight="bold"),
            text_color=T["text"],
        ).pack(padx=24, pady=(0, 6))

        ctk.CTkLabel(
            card,
            text="Choisissez un appareil connecté dans la colonne de gauche pour envoyer des messages chiffrés "
            "ou partager des fichiers avec vérification automatique d'empreinte SHA-256.",
            font=ctk.CTkFont(size=13),
            text_color=T["muted"],
            wraplength=440,
            justify="center",
        ).pack(padx=32, pady=(0, 10))

        ctk.CTkLabel(
            card,
            text="📴  100 % local  •  aucune connexion internet requise",
            fg_color=T["accent_soft"],
            text_color=T["accent"],
            corner_radius=8,
            font=ctk.CTkFont(size=11, weight="bold"),
            padx=12,
            height=26,
        ).pack(pady=(0, 18))

        if self.settings.get("animation", True):
            self._start_demo()

    def select_peer(self, peer_name):
        if peer_name not in self.peers:
            return
        self._stop_demo()
        self.active_peer = peer_name
        self.unread_counts[peer_name] = 0
        self._refresh_peer_list()
        self._set_input_enabled(True)
        self._sync_header()
        self._render_messages()
        self.msg_entry.focus_set()

    def _scroll_to_bottom(self):
        self.update_idletasks()
        try:
            self.messages_scroll._parent_canvas.yview_moveto(1.0)
        except Exception:
            pass

    # ==========================================================
    # ANIMATION D'ACCUEIL : deux appareils qui s'échangent des messages
    # (dessinée sur un Canvas, 100 % locale, aucune connexion requise)
    # ==========================================================
    ANIM_CYCLE = 8.0
    ANIM_FLIGHT = 1.5
    ANIM_EVENTS = [("A", "B", 1.0), ("B", "A", 5.0)]  # (émetteur, récepteur, début en s)
    ANIM_GREEN = "#10B981"

    def _stop_demo(self):
        """Arrête l'animation en cours (invalide les callbacks planifiés)."""
        self._demo_token += 1

    def _start_demo(self):
        T = self.T
        token = self._demo_token

        stage = ctk.CTkFrame(
            self.messages_scroll,
            fg_color=T["card"],
            border_width=1,
            border_color=T["border"],
            corner_radius=16,
        )
        stage.grid(row=1, column=0, padx=60, pady=(0, 24), sticky="ew")

        self._anim_canvas = tk.Canvas(
            stage, height=270, bg=T["card"], highlightthickness=0
        )
        self._anim_canvas.pack(fill="x", padx=12, pady=(12, 2))

        ctk.CTkLabel(
            stage,
            text="Messages et fichiers échangés directement entre appareils du réseau local",
            font=ctk.CTkFont(size=12),
            text_color=T["muted"],
        ).pack(pady=(0, 14))

        rng = random.Random(11)
        self._particles = [
            (rng.random(), rng.uniform(12, 34), rng.random(), rng.uniform(2.0, 4.5))
            for _ in range(16)
        ]
        self._anim_t0 = time.monotonic()
        self._anim_tick(token)

    def _anim_tick(self, token):
        if token != self._demo_token:
            return
        c = self._anim_canvas
        try:
            if not c.winfo_exists():
                return
            self._draw_scene(c, time.monotonic() - self._anim_t0)
        except tk.TclError:
            return
        self.after(33, lambda: self._anim_tick(token))

    def _draw_typing(self, c, x, y, t):
        T = self.T
        _rrect(c, x - 30, y - 15, x + 30, y + 15, 14, fill=T["bubble_other"], outline=T["border2"])
        for i in (-1, 0, 1):
            dy = -4 * max(0.0, math.sin(t * 9 - i * 0.9))
            c.create_oval(
                x + i * 12 - 3.5, y + dy - 3.5, x + i * 12 + 3.5, y + dy + 3.5,
                fill=T["muted"], outline="",
            )

    def _draw_scene(self, c, t):
        T = self.T
        bg = T["card"]
        c.delete("all")
        W = max(320, c.winfo_width())
        H = int(c.cget("height"))
        ay = H * 0.6
        R = 36
        F = self.ANIM_FLIGHT
        nodes = {"A": (W * 0.2, ay), "B": (W * 0.8, ay)}
        colors = {"A": T["accent"], "B": self.ANIM_GREEN}
        icons = {"A": "💻", "B": "🖥️"}
        labels = {"A": "Votre appareil", "B": "Appareil du pair"}
        tt = t % self.ANIM_CYCLE

        # Particules flottantes en arrière-plan
        for fx, speed, phase, size in self._particles:
            y = H - ((t * speed + phase * H) % (H + 20)) + 10
            x = W * fx + 6 * math.sin(t * 0.8 + phase * 9)
            tw = 0.5 + 0.5 * math.sin(t * 1.3 + phase * 6.0)
            col = _lerp_color(bg, T["particle"], 0.3 + 0.7 * tw)
            c.create_oval(x - size, y - size, x + size, y + size, fill=col, outline="")

        # Lien réseau en pointillés animés
        ax, bx = nodes["A"][0], nodes["B"][0]
        c.create_line(
            ax + R + 8, ay, bx - R - 8, ay,
            fill=T["border2"], width=2, dash=(6, 6), dashoffset=int(t * 30) % 12,
        )
        mx = (ax + bx) / 2
        _rrect(c, mx - 96, ay + 22, mx + 96, ay + 48, 12, fill=T["panel"], outline=T["border"])
        c.create_text(
            mx, ay + 35, text="🔒  SHA-256 • chiffré en LAN",
            fill=T["text2"], font=("Segoe UI", 9, "bold"),
        )

        # Petit "rebond" d'un appareil quand il reçoit
        bump = {"A": 0.0, "B": 0.0}
        for src, dst, start in self.ANIM_EVENTS:
            age = tt - (start + F)
            if 0 <= age < 0.35:
                bump[dst] = 5 * (1 - age / 0.35)

        # Appareils : anneaux ambiants + disque + icône
        for n, (nx, ny) in nodes.items():
            for k in range(3):
                ph = (t * 0.45 + k / 3) % 1
                rad = R + 4 + ph * 30
                col = _lerp_color(colors[n], bg, 0.35 + 0.65 * ph)
                c.create_oval(nx - rad, ny - rad, nx + rad, ny + rad, outline=col, width=2)
            r = R + bump[n]
            c.create_oval(nx - r, ny - r, nx + r, ny + r, fill=colors[n], outline="")
            c.create_oval(
                nx - r + 5, ny - r + 5, nx + r - 5, ny + r - 5,
                fill=_lerp_color(colors[n], "#FFFFFF", 0.12), outline="",
            )
            c.create_text(nx, ny, text=icons[n], font=("Segoe UI Emoji", 20), fill="#FFFFFF")
            c.create_text(
                nx, ny + R + 20, text=labels[n],
                fill=T["muted"], font=("Segoe UI", 10, "bold"),
            )

        # Messages : saisie -> envoi -> arrivée
        for src, dst, start in self.ANIM_EVENTS:
            sx, sy = nodes[src]
            dx, dy = nodes[dst]
            col = colors[src]
            d = 1 if dx > sx else -1
            x0 = sx + d * (R + 14)
            x1 = dx - d * (R + 14)

            # 1) l'émetteur "écrit"
            if start - 0.9 <= tt < start:
                self._draw_typing(c, sx, sy - R - 36, t)

            # 2) onde d'envoi
            fl = tt - start
            if 0 <= fl < 0.5:
                rad = R + fl * 70
                c.create_oval(
                    sx - rad, sy - rad, sx + rad, sy + rad,
                    outline=_lerp_color(col, bg, fl / 0.5), width=2,
                )

            # 3) la bulle voyage en arc avec une traînée
            if start <= tt < start + F:
                p = _ease((tt - start) / F)
                for k in range(5, 0, -1):
                    pk = max(0.0, p - k * 0.035)
                    px = x0 + (x1 - x0) * pk
                    py = sy - 34 * math.sin(math.pi * pk)
                    rad = max(1, 6 - k)
                    c.create_oval(
                        px - rad, py - rad, px + rad, py + rad,
                        fill=_lerp_color(col, bg, 0.15 * k + 0.1), outline="",
                    )
                px = x0 + (x1 - x0) * p
                py = sy - 34 * math.sin(math.pi * p)
                _rrect(c, px - 23, py - 15, px + 23, py + 15, 12, fill=col, outline="")
                for i in (-1, 0, 1):
                    c.create_oval(
                        px + i * 10 - 3, py - 3, px + i * 10 + 3, py + 3,
                        fill="#FFFFFF", outline="",
                    )

            # 4) arrivée : onde + bulle reçue qui monte et s'efface
            age = tt - (start + F)
            if 0 <= age < 1.6:
                if age < 0.6:
                    rad = R + age * 80
                    c.create_oval(
                        dx - rad, dy - rad, dx + rad, dy + rad,
                        outline=_lerp_color(col, bg, age / 0.6), width=2,
                    )
                rise = _ease(age / 1.1)
                fade = _ease((age - 0.7) / 0.9)
                by = dy - R - 30 - 30 * rise
                _rrect(
                    c, dx - 38, by - 20, dx + 38, by + 20, 14,
                    fill=_lerp_color(col, bg, fade), outline="",
                )
                line_col = _lerp_color(T["me_meta"], bg, fade)
                c.create_line(dx - 26, by - 7, dx + 26, by - 7, fill=line_col, width=4, capstyle="round")
                c.create_line(dx - 26, by + 3, dx + 8, by + 3, fill=line_col, width=4, capstyle="round")
                c.create_text(dx + 24, by + 12, text="✓✓", fill=line_col, font=("Segoe UI", 8, "bold"))

    # ==========================================================
    # RENDU DES CONVERSATIONS RÉELLES
    # ==========================================================
    def _render_messages(self):
        T = self.T
        self.file_widgets.clear()
        for widget in self.messages_scroll.winfo_children():
            widget.destroy()

        history = self.chat_history.get(self.active_peer, [])
        if not history:
            info_box = ctk.CTkFrame(
                self.messages_scroll,
                fg_color=T["card"],
                border_width=1,
                border_color=T["border"],
                corner_radius=12,
            )
            info_box.grid(row=0, column=0, padx=110, pady=130, sticky="ew")
            ctk.CTkLabel(
                info_box,
                text=f"Connexion établie avec {self.active_peer}.\nEnvoyez un message ou cliquez sur 📎 pour partager un fichier.",
                font=ctk.CTkFont(size=13),
                text_color=T["muted"],
                justify="center",
            ).pack(padx=24, pady=24)
            return

        for idx, item in enumerate(history):
            if item["type"] == "text":
                self._add_text_bubble(
                    idx, item["text"], item["is_me"], item.get("time", "")
                )
            elif item["type"] == "file":
                self._add_file_card(
                    idx,
                    self.active_peer,
                    item["filename"],
                    item["size_str"],
                    item.get("progress", 1.0),
                    item.get("verified", True),
                    item["is_me"],
                    item.get("time", ""),
                    item.get("save_path", ""),
                )
        self._scroll_to_bottom()

    def _add_text_bubble(self, row, text, is_me, timestamp):
        T = self.T
        wrapper = ctk.CTkFrame(self.messages_scroll, fg_color="transparent")
        wrapper.grid(row=row, column=0, padx=18, pady=5, sticky="ew")

        bubble_bg = T["accent"] if is_me else T["bubble_other"]
        border_w = 0 if is_me else 1
        text_col = "#FFFFFF" if is_me else T["text"]
        meta_col = T["me_meta"] if is_me else T["faint"]
        side = "right" if is_me else "left"

        bubble = ctk.CTkFrame(
            wrapper,
            fg_color=bubble_bg,
            border_width=border_w,
            border_color=T["border"],
            corner_radius=16,
        )
        bubble.pack(side=side, padx=4)

        ctk.CTkLabel(
            bubble,
            text=text,
            text_color=text_col,
            font=ctk.CTkFont(size=13),
            wraplength=460,
            justify="left",
        ).pack(padx=14, pady=(10, 2), anchor="w")

        meta_txt = f"{timestamp}  ✓✓" if is_me else timestamp
        ctk.CTkLabel(
            bubble,
            text=meta_txt,
            text_color=meta_col,
            font=ctk.CTkFont(size=10),
        ).pack(padx=14, pady=(0, 7), anchor="e")

    def _add_file_card(
        self, row, peer_name, filename, size_str, progress, verified, is_me, timestamp, save_path=""
    ):
        T = self.T
        wrapper = ctk.CTkFrame(self.messages_scroll, fg_color="transparent")
        wrapper.grid(row=row, column=0, padx=18, pady=7, sticky="ew")

        side = "right" if is_me else "left"
        card = ctk.CTkFrame(
            wrapper,
            fg_color=T["card"],
            border_width=1,
            border_color=T["border2"],
            corner_radius=14,
            width=390,
        )
        card.pack(side=side, padx=4)
        card.grid_columnconfigure(1, weight=1)

        icon_box = ctk.CTkLabel(
            card,
            text=_get_file_icon(filename),
            width=44,
            height=44,
            corner_radius=10,
            fg_color=T["accent_soft"],
            font=ctk.CTkFont(size=22),
        )
        icon_box.grid(row=0, column=0, rowspan=2, padx=(14, 12), pady=(14, 6))

        ctk.CTkLabel(
            card,
            text=filename,
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=T["text"],
            anchor="w",
        ).grid(row=0, column=1, padx=(0, 10), pady=(14, 0), sticky="w")

        ctk.CTkLabel(
            card,
            text=f"{size_str}  •  {timestamp}",
            font=ctk.CTkFont(size=11),
            text_color=T["muted"],
            anchor="w",
        ).grid(row=1, column=1, padx=(0, 10), pady=(0, 6), sticky="w")

        if save_path and os.path.exists(save_path):
            ctk.CTkButton(
                card,
                text="Ouvrir",
                width=64,
                height=28,
                corner_radius=8,
                fg_color=T["soft_btn"],
                hover_color=T["soft_btn_hover"],
                text_color=T["accent"],
                font=ctk.CTkFont(size=11, weight="bold"),
                command=lambda p=save_path: _open_local_file(p),
            ).grid(row=0, column=2, rowspan=2, padx=(0, 14), pady=(14, 6))

        bar = ctk.CTkProgressBar(
            card,
            width=280,
            height=8,
            corner_radius=4,
            progress_color=T["ok"],
            fg_color=T["border"],
        )
        bar.set(progress)
        bar.grid(row=2, column=0, columnspan=2, padx=(14, 8), pady=6, sticky="ew")

        pct_lbl = ctk.CTkLabel(
            card,
            text=f"{int(progress * 100)}%",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=T["text"],
        )
        pct_lbl.grid(row=2, column=2, padx=(0, 14), pady=6, sticky="e")

        if verified and progress >= 1.0:
            badge_text = "✔  Transfert réussi • Vérifié SHA-256"
            badge_color = T["ok_text"]
        elif progress >= 1.0 and not verified:
            badge_text = "✖  Erreur d'intégrité SHA-256"
            badge_color = T["err"]
        else:
            badge_text = "⏳ Transfert par blocs en cours..."
            badge_color = T["muted"]

        badge = ctk.CTkLabel(
            card,
            text=badge_text,
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=badge_color,
            anchor="w",
        )
        badge.grid(row=3, column=0, columnspan=3, padx=14, pady=(2, 12), sticky="w")

        self.file_widgets[(peer_name, filename)] = {
            "bar": bar,
            "pct": pct_lbl,
            "badge": badge,
        }

    # ==========================================================
    # PARAMÈTRES DU PROFIL (photo, thème, accent, statut, déconnexion)
    # ==========================================================
    def _open_settings(self):
        if not self.logged_in:
            return
        if self._settings_win is not None and self._settings_win.winfo_exists():
            self._settings_win.lift()
            self._settings_win.focus_force()
            return

        T = self.T
        win = ctk.CTkToplevel(self)
        self._settings_win = win
        win.title("Paramètres du profil")
        win.geometry("480x720")
        win.minsize(440, 560)
        win.configure(fg_color=T["card"])
        win.transient(self)

        pending = {
            "photo_src": None,       # nouvelle photo choisie (chemin)
            "remove_photo": False,   # supprimer la photo actuelle
            "accent": self.settings["accent"],
        }

        def section(parent, title):
            ctk.CTkLabel(
                parent, text=title.upper(),
                font=ctk.CTkFont(size=11, weight="bold"),
                text_color=T["muted"], anchor="w",
            ).pack(fill="x", padx=24, pady=(18, 6))

        # ---------- Pied de fenêtre (boutons) ----------
        footer = ctk.CTkFrame(win, fg_color=T["panel"], corner_radius=0)
        footer.pack(side="bottom", fill="x")
        ctk.CTkFrame(win, height=1, fg_color=T["border"]).pack(side="bottom", fill="x")

        # ---------- Corps défilant ----------
        body = ctk.CTkScrollableFrame(
            win, fg_color=T["card"], corner_radius=0,
            scrollbar_button_color=T["border2"],
            scrollbar_button_hover_color=T["muted"],
        )
        body.pack(side="top", fill="both", expand=True)

        # --- Photo de profil ---
        photo_row = ctk.CTkFrame(body, fg_color="transparent")
        photo_row.pack(fill="x", padx=24, pady=(20, 0))
        preview_holder = ctk.CTkFrame(photo_row, fg_color="transparent", width=96, height=96)
        preview_holder.pack(side="left")
        preview_holder.pack_propagate(False)

        def render_preview():
            for w in preview_holder.winfo_children():
                w.destroy()
            path = None
            if pending["photo_src"]:
                path = pending["photo_src"]
            elif not pending["remove_photo"] and self.settings.get("photo"):
                path = self.settings["photo"]
            lbl = None
            if path:
                try:
                    img = ctk.CTkImage(_make_circle_image(path, 96), size=(96, 96))
                    lbl = ctk.CTkLabel(preview_holder, image=img, text="", fg_color="transparent")
                except Exception:
                    lbl = None
            if lbl is None:
                initial = (name_entry.get().strip()[:1] or self.username[:1] or "?").upper()
                lbl = ctk.CTkLabel(
                    preview_holder, text=initial, width=96, height=96, corner_radius=48,
                    fg_color=pending["accent"], text_color="#FFFFFF",
                    font=ctk.CTkFont(size=34, weight="bold"),
                )
            lbl.pack()

        def choose_photo():
            path = filedialog.askopenfilename(
                parent=win,
                title="Choisir une photo de profil",
                filetypes=[("Images", "*.png *.jpg *.jpeg *.gif *.webp *.bmp")],
            )
            if not path:
                return
            try:
                with Image.open(path) as im:
                    im.verify()
            except Exception:
                messagebox.showerror("Photo invalide", "Impossible de lire cette image.", parent=win)
                return
            pending["photo_src"] = path
            pending["remove_photo"] = False
            render_preview()

        def remove_photo():
            pending["photo_src"] = None
            pending["remove_photo"] = True
            render_preview()

        btn_col = ctk.CTkFrame(photo_row, fg_color="transparent")
        btn_col.pack(side="left", padx=(20, 0))
        ctk.CTkButton(
            btn_col, text="📷  Changer la photo", height=34, corner_radius=10,
            fg_color=T["accent"], hover_color=T["accent_hover"], text_color="#FFFFFF",
            font=ctk.CTkFont(size=12, weight="bold"), command=choose_photo,
        ).pack(anchor="w")
        ctk.CTkButton(
            btn_col, text="Supprimer", height=30, corner_radius=10,
            fg_color=T["soft_btn"], hover_color=T["soft_btn_hover"], text_color=T["text2"],
            font=ctk.CTkFont(size=12), command=remove_photo,
        ).pack(anchor="w", pady=(8, 0))

        # --- Identité ---
        section(body, "Identité")
        name_entry = ctk.CTkEntry(
            body, height=38, corner_radius=10, fg_color=T["entry_bg"],
            border_color=T["border2"], text_color=T["text"],
            placeholder_text="Nom affiché", placeholder_text_color=T["faint"],
        )
        name_entry.pack(fill="x", padx=24)
        name_entry.insert(0, self.username)

        def refresh_initial(_event=None):
            has_photo = pending["photo_src"] or (
                self.settings.get("photo") and not pending["remove_photo"]
            )
            if not has_photo:
                render_preview()

        name_entry.bind("<KeyRelease>", refresh_initial)

        handle_entry = ctk.CTkEntry(
            body, height=38, corner_radius=10, fg_color=T["entry_bg"],
            border_color=T["border2"], text_color=T["text"],
            placeholder_text="@pseudo", placeholder_text_color=T["faint"],
        )
        handle_entry.pack(fill="x", padx=24, pady=(8, 0))
        handle_entry.insert(0, self.handle)

        render_preview()

        # --- Statut ---
        section(body, "Statut")
        status_var = tk.StringVar(value=self.settings["status"])
        ctk.CTkSegmentedButton(
            body, values=list(STATUS_COLORS.keys()), variable=status_var,
            fg_color=T["soft_btn"], selected_color=T["accent"],
            selected_hover_color=T["accent_hover"],
            unselected_color=T["soft_btn"], unselected_hover_color=T["soft_btn_hover"],
            text_color=T["text"],
        ).pack(fill="x", padx=24)

        # --- Thème ---
        section(body, "Thème")
        theme_var = tk.StringVar(value="Sombre" if self.settings["theme"] == "Dark" else "Clair")
        ctk.CTkSegmentedButton(
            body, values=["Clair", "Sombre"], variable=theme_var,
            fg_color=T["soft_btn"], selected_color=T["accent"],
            selected_hover_color=T["accent_hover"],
            unselected_color=T["soft_btn"], unselected_hover_color=T["soft_btn_hover"],
            text_color=T["text"],
        ).pack(fill="x", padx=24)

        # --- Couleur d'accent ---
        section(body, "Couleur d'accent")
        accent_row = ctk.CTkFrame(body, fg_color="transparent")
        accent_row.pack(fill="x", padx=24)
        accent_btns = {}

        def pick_accent(hex_color):
            pending["accent"] = hex_color
            for h, b in accent_btns.items():
                b.configure(border_width=3 if h == hex_color else 0)
            refresh_initial()

        for label, hex_color in ACCENTS.items():
            b = ctk.CTkButton(
                accent_row, text="", width=34, height=34, corner_radius=17,
                fg_color=hex_color, hover_color=_lerp_color(hex_color, "#000000", 0.2),
                border_color=T["text"],
                border_width=3 if hex_color == pending["accent"] else 0,
                command=lambda h=hex_color: pick_accent(h),
            )
            b.pack(side="left", padx=(0, 10))
            accent_btns[hex_color] = b

        # --- Préférences ---
        section(body, "Préférences")
        sound_var = tk.BooleanVar(value=bool(self.settings["sound"]))
        anim_var = tk.BooleanVar(value=bool(self.settings["animation"]))
        for text, var in (
            ("🔔  Son à la réception d'un message", sound_var),
            ("✨  Animation de l'écran d'accueil", anim_var),
        ):
            ctk.CTkSwitch(
                body, text=text, variable=var, text_color=T["text"],
                progress_color=T["accent"], button_color="#FFFFFF",
                button_hover_color="#F1F5F9", fg_color=T["border2"],
                font=ctk.CTkFont(size=13),
            ).pack(anchor="w", padx=24, pady=6)

        # --- Compte ---
        section(body, "Compte")
        ctk.CTkButton(
            body, text="⏻   Se déconnecter", height=40, corner_radius=10,
            fg_color="transparent", hover_color=T["soft_btn"],
            border_width=1, border_color=T["err"], text_color=T["err"],
            font=ctk.CTkFont(size=13, weight="bold"),
            command=lambda: self._confirm_logout(win),
        ).pack(fill="x", padx=24, pady=(0, 24))

        # ---------- Boutons du pied ----------
        def save():
            name = name_entry.get().strip() or self.username
            handle = handle_entry.get().strip().replace(" ", "") or self.handle
            if not handle.startswith("@"):
                handle = "@" + handle

            try:
                SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
                if pending["photo_src"]:
                    img = Image.open(pending["photo_src"]).convert("RGBA")
                    img = ImageOps.fit(img, (256, 256), RESAMPLE)
                    dest = SETTINGS_DIR / "avatar.png"
                    img.save(dest)
                    self.settings["photo"] = str(dest)
                elif pending["remove_photo"]:
                    old = self.settings.get("photo")
                    if old and os.path.exists(old):
                        try:
                            os.remove(old)
                        except OSError:
                            pass
                    self.settings["photo"] = ""
            except Exception as exc:
                messagebox.showerror("Photo", f"Impossible d'enregistrer la photo :\n{exc}", parent=win)

            self.settings["display_name"] = name
            self.settings["handle"] = handle
            self.settings["status"] = status_var.get()
            self.settings["theme"] = "Dark" if theme_var.get() == "Sombre" else "Light"
            self.settings["accent"] = pending["accent"]
            self.settings["sound"] = bool(sound_var.get())
            self.settings["animation"] = bool(anim_var.get())
            _save_settings(self.settings)

            self.username, self.handle = name, handle
            win.destroy()

            if self.on_profile_change:
                try:
                    self.on_profile_change(name, handle, self.settings["status"])
                except Exception as exc:
                    print("[UI] on_profile_change :", exc)
            self._apply_theme()

        ctk.CTkButton(
            footer, text="Enregistrer", height=38, width=130, corner_radius=10,
            fg_color=T["accent"], hover_color=T["accent_hover"], text_color="#FFFFFF",
            font=ctk.CTkFont(size=13, weight="bold"), command=save,
        ).pack(side="right", padx=(8, 20), pady=14)
        ctk.CTkButton(
            footer, text="Annuler", height=38, width=100, corner_radius=10,
            fg_color=T["soft_btn"], hover_color=T["soft_btn_hover"], text_color=T["text2"],
            font=ctk.CTkFont(size=13), command=win.destroy,
        ).pack(side="right", pady=14)

        def _focus():
            try:
                win.lift()
                win.focus_force()
                win.grab_set()
            except tk.TclError:
                pass
        win.after(150, _focus)

    # ==========================================================
    # DÉCONNEXION / RECONNEXION
    # ==========================================================
    def _confirm_logout(self, parent_win=None):
        ok = messagebox.askyesno(
            "Se déconnecter",
            "Voulez-vous vraiment vous déconnecter ?\n"
            "Vous ne serez plus visible sur le réseau local.",
            parent=parent_win or self,
        )
        if ok:
            if parent_win is not None:
                try:
                    parent_win.destroy()
                except tk.TclError:
                    pass
            self._logout()

    def _logout(self):
        self._stop_demo()
        self.logged_in = False
        if self.on_logout:
            try:
                self.on_logout()
            except Exception as exc:
                print("[UI] on_logout :", exc)

        self.peers = {}
        self.active_peer = None
        self.unread_counts.clear()
        self.file_widgets.clear()
        self._refresh_peer_list()
        self._sync_header()
        self._set_input_enabled(False)
        for widget in self.messages_scroll.winfo_children():
            widget.destroy()
        self._show_login_screen()

    def _show_login_screen(self):
        T = self.T
        overlay = ctk.CTkFrame(self, fg_color=T["bg"], corner_radius=0)
        overlay.place(x=0, y=0, relwidth=1, relheight=1)
        overlay.lift()
        self._login_overlay = overlay

        card = ctk.CTkFrame(
            overlay, fg_color=T["card"], border_width=1,
            border_color=T["border"], corner_radius=20,
        )
        card.place(relx=0.5, rely=0.5, anchor="center")

        self._avatar_widget(card, 84, 30).pack(padx=70, pady=(34, 10))
        ctk.CTkLabel(
            card, text=self.username,
            font=ctk.CTkFont(size=18, weight="bold"), text_color=T["text"],
        ).pack(padx=40)
        ctk.CTkLabel(
            card, text="Vous êtes déconnecté du réseau local.",
            font=ctk.CTkFont(size=13), text_color=T["muted"],
        ).pack(padx=40, pady=(4, 20))

        ctk.CTkButton(
            card, text="Se reconnecter", height=42, corner_radius=12,
            fg_color=T["accent"], hover_color=T["accent_hover"], text_color="#FFFFFF",
            font=ctk.CTkFont(size=13, weight="bold"), command=self._login,
        ).pack(fill="x", padx=40)
        ctk.CTkButton(
            card, text="Quitter l'application", height=38, corner_radius=12,
            fg_color=T["soft_btn"], hover_color=T["soft_btn_hover"], text_color=T["text2"],
            font=ctk.CTkFont(size=12), command=self.destroy,
        ).pack(fill="x", padx=40, pady=(8, 34))

    def _login(self):
        if self._login_overlay is not None:
            try:
                self._login_overlay.destroy()
            except tk.TclError:
                pass
            self._login_overlay = None
        self.logged_in = True
        if self.on_login:
            try:
                self.on_login()
            except Exception as exc:
                print("[UI] on_login :", exc)
        self._sync_header()
        self._render_empty_chat_state()

    def _notify_sound(self):
        if self.settings.get("sound") and self.logged_in:
            try:
                self.bell()
            except tk.TclError:
                pass

    # ==========================================================
    # MÉTHODES PUBLIQUES POUR L'INTÉGRATION RÉSEAU
    # (appelables depuis un thread réseau : exécutées dans le thread UI)
    # ==========================================================
    def _handle_send_text(self):
        if not self.active_peer:
            return
        text = self.msg_entry.get().strip()
        if not text:
            return
        self.msg_entry.delete(0, "end")
        self.append_message(self.active_peer, text, is_me=True)

        if self.on_send_message:
            target_ip = self.peers[self.active_peer]["ip"]
            self.on_send_message(target_ip, self.active_peer, text)

    def _handle_attach_file(self):
        if not self.active_peer:
            return
        file_path = filedialog.askopenfilename(title="Choisir un fichier à envoyer")
        if not file_path:
            return
        filename = os.path.basename(file_path)
        size_bytes = os.path.getsize(file_path)
        size_str = (
            f"{size_bytes / (1024 * 1024):.2f} MB"
            if size_bytes >= 1024 * 1024
            else f"{max(0.1, size_bytes / 1024):.1f} KB"
        )
        peer = self.active_peer
        self.append_file(
            peer,
            filename,
            size_str,
            progress=0.05,
            verified=True,   # "pas d'erreur" : le badge reste "en cours" tant que < 100 %
            is_me=True,
            save_path=file_path,
        )

        if self.on_send_file:
            target_ip = self.peers[peer]["ip"]

            # Callback que le code réseau peut appeler : progress_cb(0.4) ... progress_cb(1.0, True)
            def progress_cb(progress, verified=None, _peer=peer, _name=filename):
                self.update_file_progress(_peer, _name, progress, verified)

            try:
                n_params = len(inspect.signature(self.on_send_file).parameters)
            except (TypeError, ValueError):
                n_params = 2
            if n_params >= 3:
                self.on_send_file(target_ip, file_path, progress_cb)
            else:
                self.on_send_file(target_ip, file_path)

    @_ui_thread
    def update_file_progress(self, peer_name, filename, progress, verified=None):
        """Met à jour en direct la barre de progression d'une carte fichier."""
        T = self.T
        progress = max(0.0, min(1.0, progress))
        history = self.chat_history.get(peer_name, [])
        for item in reversed(history):
            if item["type"] == "file" and item["filename"] == filename:
                item["progress"] = progress
                if verified is not None:
                    item["verified"] = verified
                break

        widgets = self.file_widgets.get((peer_name, filename))
        if widgets:
            widgets["bar"].set(progress)
            widgets["pct"].configure(text=f"{int(progress * 100)}%")
            if progress >= 1.0:
                is_ok = True if verified is None else verified
                widgets["badge"].configure(
                    text="✔  Transfert réussi • Vérifié SHA-256"
                    if is_ok
                    else "✖  Erreur d'intégrité SHA-256",
                    text_color=T["ok_text"] if is_ok else T["err"],
                )
        elif peer_name == self.active_peer and progress >= 1.0:
            self._render_messages()

    @_ui_thread
    def append_message(self, peer_name, text, is_me=False):
        now_str = datetime.now().strftime("%H:%M")
        self.chat_history.setdefault(peer_name, []).append(
            {"type": "text", "text": text, "is_me": is_me, "time": now_str}
        )
        if not is_me:
            self._notify_sound()
        if peer_name == self.active_peer:
            self._render_messages()
        elif not is_me:
            self.unread_counts[peer_name] = self.unread_counts.get(peer_name, 0) + 1
            self._refresh_peer_list()

    @_ui_thread
    def append_file(
        self,
        peer_name,
        filename,
        size_str,
        progress=1.0,
        verified=True,
        is_me=False,
        save_path="",
    ):
        now_str = datetime.now().strftime("%H:%M")
        self.chat_history.setdefault(peer_name, []).append(
            {
                "type": "file",
                "filename": filename,
                "size_str": size_str,
                "progress": progress,
                "verified": verified,
                "is_me": is_me,
                "time": now_str,
                "save_path": save_path,
            }
        )
        if not is_me:
            self._notify_sound()
        if peer_name == self.active_peer:
            self._render_messages()
        elif not is_me:
            self.unread_counts[peer_name] = self.unread_counts.get(peer_name, 0) + 1
            self._refresh_peer_list()

    @_ui_thread
    def update_online_peers(self, peers_dict):
        """Appelée par core/discovery.py pour mettre à jour la liste des pairs."""
        if not self.logged_in:
            return  # déconnecté : on ignore les annonces du réseau
        self.peers = {
            name: {"ip": ip, "online": True} for name, ip in peers_dict.items()
        }
        for name in self.peers:
            self.chat_history.setdefault(name, [])

        if self.active_peer and self.active_peer not in self.peers:
            self.active_peer = None
            self._sync_header()
            self._render_empty_chat_state()

        self._refresh_peer_list()


if __name__ == "__main__":
    app = AppWindow()
    app.mainloop()
