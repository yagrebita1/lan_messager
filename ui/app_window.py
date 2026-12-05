import hashlib
import json
import os
import tkinter as tk
from dataclasses import dataclass, field
from datetime import datetime
from tkinter import colorchooser, filedialog, ttk
from typing import Callable, Optional

try:
    from PIL import Image, ImageTk
    HAS_PIL = True
except ImportError:
    HAS_PIL = False


# ==============================================================================
# 1. MODÈLES DE DONNÉES & PARAMÈTRES
# ==============================================================================

SETTINGS_FILE = "messager_lan_settings.json"

THEMES = {
    "clair": {
        "label": "Clair",
        "bg_app": "#F1F5F9",
        "bg_panel": "#FFFFFF",
        "bg_chat": "#F8FAFC",
        "bg_input": "#F1F5F9",
        "bg_selected": "#EFF6FF",
        "border": "#E2E8F0",
        "border_focus": "#2563EB",
        "text_primary": "#0F172A",
        "text_secondary": "#64748B",
        "text_muted": "#94A3B8",
        "accent": "#2563EB",
        "accent_hover": "#1D4ED8",
        "bubble_peer": "#FFFFFF",
        "bubble_peer_fg": "#0F172A",
        "online": "#16A34A",
    },
    "sombre": {
        "label": "Sombre",
        "bg_app": "#0B1120",
        "bg_panel": "#111827",
        "bg_chat": "#0F172A",
        "bg_input": "#1E293B",
        "bg_selected": "#1E3A8A",
        "border": "#1F2937",
        "border_focus": "#3B82F6",
        "text_primary": "#F8FAFC",
        "text_secondary": "#94A3B8",
        "text_muted": "#64748B",
        "accent": "#2563EB",
        "accent_hover": "#1D4ED8",
        "bubble_peer": "#1E293B",
        "bubble_peer_fg": "#F8FAFC",
        "online": "#22C55E",
    },
    "nuit": {
        "label": "Bleu nuit",
        "bg_app": "#091326",
        "bg_panel": "#0E1C36",
        "bg_chat": "#0B162C",
        "bg_input": "#162647",
        "bg_selected": "#1D3566",
        "border": "#1E325C",
        "border_focus": "#38BDF8",
        "text_primary": "#F1F5F9",
        "text_secondary": "#93C5FD",
        "text_muted": "#64748B",
        "accent": "#0284C7",
        "accent_hover": "#0369A1",
        "bubble_peer": "#162647",
        "bubble_peer_fg": "#F1F5F9",
        "online": "#34D399",
    },
}

DEFAULT_SETTINGS = {
    "local_name": "Moi",
    "theme": "clair",
    "wallpaper_mode": "uni",        # "uni", "grille", "points", "image"
    "wallpaper_color": "",          # vide = utilise bg_chat du thème
    "wallpaper_image": "",          # chemin vers une image de la galerie
    "notifications": True,
    "sound_alert": False,
    "verify_sha256": True,
    "download_dir": os.path.join(os.path.expanduser("~"), "Downloads"),
}


@dataclass
class ChatMessage:
    sender: str              # "me" ou "peer"
    content: str
    timestamp: str
    msg_type: str = "text"   # "text" ou "file"
    file_name: Optional[str] = None
    sha256: Optional[str] = None
    progress: int = 100
    delivered: bool = True


@dataclass
class PeerContact:
    peer_id: str
    name: str
    ip_address: str
    online: bool = True
    avatar_color: str = "#2563EB"
    messages: list[ChatMessage] = field(default_factory=list)
    pending_queue: list[ChatMessage] = field(default_factory=list)

    @property
    def initial(self) -> str:
        return self.name.strip()[0].upper() if self.name.strip() else "?"

    @property
    def status_label(self) -> str:
        return "En ligne" if self.online else "Hors ligne"


# ==============================================================================
# 2. GESTIONNAIRE DE PARAMÈTRES
# ==============================================================================

class SettingsManager:
    def __init__(self, path: str = SETTINGS_FILE):
        self.path = path
        self.data = dict(DEFAULT_SETTINGS)
        self.load()

    def load(self):
        if os.path.exists(self.path):
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    self.data.update({k: v for k, v in loaded.items() if k in DEFAULT_SETTINGS})
            except (OSError, json.JSONDecodeError):
                pass

    def save(self):
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
        except OSError:
            pass

    def reset(self):
        self.data = dict(DEFAULT_SETTINGS)
        self.save()


# ==============================================================================
# 3. INTERFACE MESSAGER LAN + PARAMÈTRES
# ==============================================================================

class MessagerLANApp:
    AVATAR_COLORS = ("#2563EB", "#0D9488", "#D97706", "#7C3AED", "#DB2777", "#4F46E5")
    WALLPAPER_SWATCHES = ("", "#E2E8F0", "#DBEAFE", "#DCFCE7", "#FEF3C7", "#1E293B")

    def __init__(
        self,
        root: tk.Tk,
        local_name: Optional[str] = None,
        local_ip: str = "127.0.0.1",
        on_send_message: Optional[Callable[[PeerContact, str], bool]] = None,
        on_send_file: Optional[Callable[[PeerContact, str, str], bool]] = None,
        on_profile_update: Optional[Callable[[str], None]] = None,
    ):
        self.root = root
        self.settings_mgr = SettingsManager()
        if local_name:
            self.settings_mgr.data["local_name"] = local_name
            self.settings_mgr.save()

        self.local_ip = local_ip
        self.on_send_message_cb = on_send_message
        self.on_send_file_cb = on_send_file
        self.on_profile_update_cb = on_profile_update

        self.peers: dict[str, PeerContact] = {}
        self.active_peer_id: Optional[str] = None
        self.settings_open = False
        self.placeholder = "Rechercher..."

        self._photo_image = None
        self._build_shell()
        self._apply_theme_and_wallpaper()
        self._refresh_contacts()
        self._show_empty_network_view()

    @property
    def cfg(self) -> dict:
        return self.settings_mgr.data

    @property
    def theme(self) -> dict:
        return THEMES.get(self.cfg.get("theme", "clair"), THEMES["clair"])

    # --------------------------------------------------------------------------
    # API RÉSEAU
    # --------------------------------------------------------------------------

    def add_or_update_peer(self, peer_id: str, name: str, ip_address: str):
        def _run():
            if peer_id not in self.peers:
                color = self.AVATAR_COLORS[len(self.peers) % len(self.AVATAR_COLORS)]
                peer = PeerContact(
                    peer_id=peer_id,
                    name=name,
                    ip_address=ip_address,
                    online=True,
                    avatar_color=color,
                )
                self.peers[peer_id] = peer
            else:
                peer = self.peers[peer_id]
                peer.name = name
                peer.ip_address = ip_address
                peer.online = True
                self._flush_pending(peer)

            self._refresh_contacts()
            if not self.settings_open:
                if self.active_peer_id == peer_id:
                    self._refresh_active_peer_view(peer)
                elif self.active_peer_id is None:
                    self._show_select_contact_view()

        self.root.after(0, _run)

    def set_peer_offline(self, peer_id: str):
        def _run():
            peer = self.peers.get(peer_id)
            if not peer:
                return
            peer.online = False
            self._refresh_contacts()
            if not self.settings_open and self.active_peer_id == peer_id:
                self._refresh_active_peer_view(peer)

        self.root.after(0, _run)

    def receive_message(self, peer_id: str, message: ChatMessage):
        def _run():
            peer = self.peers.get(peer_id)
            if not peer:
                return
            peer.online = True
            peer.messages.append(message)
            self._refresh_contacts()

            if self.cfg.get("sound_alert", False):
                self.root.bell()

            if not self.settings_open and self.active_peer_id == peer_id:
                self._render_messages(peer)

        self.root.after(0, _run)

    def _flush_pending(self, peer: PeerContact):
        if not peer.pending_queue or not self.on_send_message_cb:
            return
        remaining = []
        for msg in peer.pending_queue:
            if msg.msg_type == "text" and self.on_send_message_cb(peer, msg.content):
                msg.delivered = True
            else:
                remaining.append(msg)
        peer.pending_queue = remaining

    # --------------------------------------------------------------------------
    # STRUCTURE GLOBALE (SIDEBAR + ZONE DROITE BASCULABLE CHAT / PARAMÈTRES)
    # --------------------------------------------------------------------------

    def _build_shell(self):
        f = "Segoe UI"
        self.root.title("Messager LAN")
        self.root.geometry("1000x660")
        self.root.minsize(800, 540)

        self.main_container = tk.Frame(self.root)
        self.main_container.pack(fill=tk.BOTH, expand=True)

        # --- Colonne gauche ---
        self.sidebar = tk.Frame(self.main_container, width=300)
        self.sidebar.pack(side=tk.LEFT, fill=tk.Y)
        self.sidebar.pack_propagate(False)

        self.v_sep = tk.Frame(self.main_container, width=1)
        self.v_sep.pack(side=tk.LEFT, fill=tk.Y)

        self.side_header = tk.Frame(self.sidebar, padx=16, pady=14)
        self.side_header.pack(fill=tk.X)

        top_row = tk.Frame(self.side_header)
        top_row.pack(fill=tk.X)
        self.side_header_inner = top_row

        self.brand_lbl = tk.Label(top_row, text="Messager LAN", font=(f, 10, "bold"))
        self.brand_lbl.pack(side=tk.LEFT)

        self.settings_btn = tk.Button(
            top_row,
            text="⚙",
            font=(f, 10, "bold"),
            relief=tk.FLAT,
            padx=8,
            pady=2,
            cursor="hand2",
            command=self.toggle_settings,
        )
        self.settings_btn.pack(side=tk.RIGHT)

        self.presence_lbl = tk.Label(
            self.side_header, text="● Réseau local prêt", font=(f, 8, "bold"), anchor="w"
        )
        self.presence_lbl.pack(fill=tk.X, pady=(2, 0))

        # Barre de recherche
        self.search_wrap = tk.Frame(self.sidebar, padx=14, pady=6)
        self.search_wrap.pack(fill=tk.X)

        self.search_box = tk.Frame(self.search_wrap, highlightthickness=1)
        self.search_box.pack(fill=tk.X, ipady=5)

        self.search_icon = tk.Label(self.search_box, text="🔍", font=(f, 10))
        self.search_icon.pack(side=tk.LEFT, padx=(10, 6))

        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._refresh_contacts())

        self.search_entry = tk.Entry(
            self.search_box, textvariable=self.search_var, font=(f, 10), relief=tk.FLAT
        )
        self.search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.search_entry.insert(0, self.placeholder)

        self.search_entry.bind("<FocusIn>", self._on_search_focus_in)
        self.search_entry.bind("<FocusOut>", self._on_search_focus_out)
        self.search_entry.bind("<Button-1>", lambda _e: self.search_entry.focus_set())

        self.clear_btn = tk.Button(
            self.search_box,
            text="✕",
            font=(f, 8, "bold"),
            relief=tk.FLAT,
            cursor="hand2",
            command=self._clear_search,
        )

        # Liste contacts
        self.list_wrap = tk.Frame(self.sidebar)
        self.list_wrap.pack(fill=tk.BOTH, expand=True, pady=(6, 0))

        self.contacts_canvas = tk.Canvas(self.list_wrap, highlightthickness=0)
        contacts_sb = ttk.Scrollbar(
            self.list_wrap, orient="vertical", command=self.contacts_canvas.yview
        )
        self.contacts_frame = tk.Frame(self.contacts_canvas)

        self.contacts_frame.bind(
            "<Configure>",
            lambda _e: self.contacts_canvas.configure(
                scrollregion=self.contacts_canvas.bbox("all")
            ),
        )
        self.contacts_win = self.contacts_canvas.create_window(
            (0, 0), window=self.contacts_frame, anchor="nw"
        )
        self.contacts_canvas.bind(
            "<Configure>",
            lambda e: self.contacts_canvas.itemconfigure(self.contacts_win, width=e.width),
        )
        self.contacts_canvas.configure(yscrollcommand=contacts_sb.set)

        self.contacts_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        contacts_sb.pack(side=tk.RIGHT, fill=tk.Y)

        # --- Colonne droite : conteneur qui héberge soit la discussion soit les paramètres ---
        self.right_pane = tk.Frame(self.main_container)
        self.right_pane.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.chat_view = tk.Frame(self.right_pane)
        self.settings_view = tk.Frame(self.right_pane)

        self._build_chat_view()
        self._build_settings_view()
        self.chat_view.pack(fill=tk.BOTH, expand=True)

    def _build_chat_view(self):
        f = "Segoe UI"

        self.chat_header = tk.Frame(self.chat_view, padx=20, pady=12)
        self.chat_header.pack(fill=tk.X)
        self.chat_sep_top = tk.Frame(self.chat_view, height=1)
        self.chat_sep_top.pack(fill=tk.X)

        self.header_avatar = tk.Canvas(self.chat_header, width=40, height=40, highlightthickness=0)
        self.header_avatar.pack(side=tk.LEFT, padx=(0, 12))

        header_text = tk.Frame(self.chat_header)
        header_text.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.header_text_frame = header_text

        self.header_title = tk.Label(header_text, text="Discussions", font=(f, 10, "bold"), anchor="w")
        self.header_title.pack(fill=tk.X)

        self.header_sub = tk.Label(header_text, text="", font=(f, 8), anchor="w")
        self.header_sub.pack(fill=tk.X)

        # Zone messages
        self.msg_wrap = tk.Frame(self.chat_view)
        self.msg_wrap.pack(fill=tk.BOTH, expand=True)

        self.msg_canvas = tk.Canvas(self.msg_wrap, highlightthickness=0)
        msg_sb = ttk.Scrollbar(self.msg_wrap, orient="vertical", command=self.msg_canvas.yview)
        self.msg_frame = tk.Frame(self.msg_canvas)

        self.msg_frame.bind(
            "<Configure>",
            lambda _e: self.msg_canvas.configure(scrollregion=self.msg_canvas.bbox("all")),
        )
        self.msg_win = self.msg_canvas.create_window((0, 0), window=self.msg_frame, anchor="nw")
        self.msg_canvas.bind(
            "<Configure>",
            lambda e: self._on_msg_canvas_resize(e.width, e.height),
        )
        self.msg_canvas.configure(yscrollcommand=msg_sb.set)

        self.msg_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        msg_sb.pack(side=tk.RIGHT, fill=tk.Y)

        # Zone saisie
        self.chat_sep_bottom = tk.Frame(self.chat_view, height=1)
        self.chat_sep_bottom.pack(fill=tk.X)
        self.composer = tk.Frame(self.chat_view, padx=16, pady=12)
        self.composer.pack(fill=tk.X)

        self.file_btn = tk.Button(
            self.composer,
            text="📎",
            font=(f, 10),
            relief=tk.FLAT,
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._send_file,
            state=tk.DISABLED,
        )
        self.file_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.msg_entry = tk.Entry(
            self.composer, font=(f, 10), relief=tk.FLAT, state=tk.DISABLED
        )
        self.msg_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=7, padx=(0, 8))
        self.msg_entry.bind("<Return>", lambda _e: self._send_text())

        self.send_btn = tk.Button(
            self.composer,
            text="Envoyer",
            font=(f, 10, "bold"),
            fg="#FFFFFF",
            relief=tk.FLAT,
            padx=16,
            pady=6,
            cursor="hand2",
            command=self._send_text,
            state=tk.DISABLED,
        )
        self.send_btn.pack(side=tk.RIGHT)

    # --------------------------------------------------------------------------
    # VUE PARAMÈTRES (THÈME, FOND D'ÉCRAN + GALERIE, PROFIL, FICHIERS, ALERTES)
    # --------------------------------------------------------------------------

    def _build_settings_view(self):
        f = "Segoe UI"

        self.settings_header = tk.Frame(self.settings_view, padx=20, pady=12)
        self.settings_header.pack(fill=tk.X)

        self.back_btn = tk.Button(
            self.settings_header,
            text="← Retour",
            font=(f, 10, "bold"),
            relief=tk.FLAT,
            padx=10,
            pady=4,
            cursor="hand2",
            command=self.toggle_settings,
        )
        self.back_btn.pack(side=tk.LEFT, padx=(0, 12))

        self.settings_title_lbl = tk.Label(
            self.settings_header, text="Paramètres", font=(f, 10, "bold")
        )
        self.settings_title_lbl.pack(side=tk.LEFT)

        self.settings_sep = tk.Frame(self.settings_view, height=1)
        self.settings_sep.pack(fill=tk.X)

        s_canvas = tk.Canvas(self.settings_view, highlightthickness=0)
        s_sb = ttk.Scrollbar(self.settings_view, orient="vertical", command=s_canvas.yview)
        self.settings_body = tk.Frame(s_canvas, padx=24, pady=20)

        self.settings_body.bind(
            "<Configure>",
            lambda _e: s_canvas.configure(scrollregion=s_canvas.bbox("all")),
        )
        s_win = s_canvas.create_window((0, 0), window=self.settings_body, anchor="nw")
        s_canvas.bind(
            "<Configure>", lambda e: s_canvas.itemconfigure(s_win, width=e.width)
        )
        s_canvas.configure(yscrollcommand=s_sb.set)

        s_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        s_sb.pack(side=tk.RIGHT, fill=tk.Y)

        self.settings_canvas = s_canvas
        self._populate_settings_cards()

    def _populate_settings_cards(self):
        f = "Segoe UI"
        for w in self.settings_body.winfo_children():
            w.destroy()

        # --- Carte 1 : Profil local ---
        card_profile = self._make_card("Profil sur le réseau local")

        row_p = tk.Frame(card_profile)
        row_p.pack(fill=tk.X, pady=(4, 0))
        self._style_sub(row_p)

        tk.Label(row_p, text="Nom affiché", font=(f, 10)).pack(side=tk.LEFT)
        self.name_var = tk.StringVar(value=self.cfg.get("local_name", "Moi"))
        name_entry = tk.Entry(row_p, textvariable=self.name_var, font=(f, 10), width=24)
        name_entry.pack(side=tk.LEFT, padx=(12, 8), ipady=3)

        save_name_btn = tk.Button(
            row_p,
            text="Appliquer",
            font=(f, 8, "bold"),
            fg="#FFFFFF",
            relief=tk.FLAT,
            padx=12,
            pady=4,
            cursor="hand2",
            command=self._apply_profile_name,
        )
        save_name_btn.pack(side=tk.LEFT)

        # --- Carte 2 : Thème de discussion ---
        card_theme = self._make_card("Thème de discussion")
        self.theme_var = tk.StringVar(value=self.cfg.get("theme", "clair"))

        row_t = tk.Frame(card_theme)
        row_t.pack(fill=tk.X, pady=(6, 0))
        self._style_sub(row_t)

        for key, spec in THEMES.items():
            rb = tk.Radiobutton(
                row_t,
                text=spec["label"],
                variable=self.theme_var,
                value=key,
                font=(f, 10),
                cursor="hand2",
                command=self._on_theme_changed,
            )
            rb.pack(side=tk.LEFT, padx=(0, 18))

        # --- Carte 3 : Fond d'écran de discussion + Galerie ---
        card_wall = self._make_card("Fond d'écran de discussion")
        self.wall_mode_var = tk.StringVar(value=self.cfg.get("wallpaper_mode", "uni"))

        modes = [
            ("uni", "Uni"),
            ("grille", "Quadrillage"),
            ("points", "Points"),
            ("image", "Image (Galerie)"),
        ]
        row_m = tk.Frame(card_wall)
        row_m.pack(fill=tk.X, pady=(6, 8))
        self._style_sub(row_m)

        for val, lbl in modes:
            tk.Radiobutton(
                row_m,
                text=lbl,
                variable=self.wall_mode_var,
                value=val,
                font=(f, 10),
                cursor="hand2",
                command=self._on_wallpaper_mode_changed,
            ).pack(side=tk.LEFT, padx=(0, 14))

        row_c = tk.Frame(card_wall)
        row_c.pack(fill=tk.X, pady=(2, 10))
        self._style_sub(row_c)

        tk.Label(row_c, text="Couleur du fond", font=(f, 8)).pack(side=tk.LEFT, padx=(0, 10))

        for sw in self.WALLPAPER_SWATCHES:
            bg_col = sw if sw else self.theme["bg_chat"]
            txt = "Auto" if not sw else ""
            b = tk.Button(
                row_c,
                text=txt,
                font=(f, 8, "bold"),
                bg=bg_col,
                fg=self.theme["text_primary"],
                width=4 if not sw else 2,
                height=1,
                relief=tk.SOLID,
                bd=1,
                cursor="hand2",
                command=lambda col=sw: self._set_wallpaper_color(col),
            )
            b.pack(side=tk.LEFT, padx=(0, 6))

        pick_col_btn = tk.Button(
            row_c,
            text="Palette...",
            font=(f, 8, "bold"),
            relief=tk.FLAT,
            padx=10,
            pady=3,
            cursor="hand2",
            command=self._choose_custom_wallpaper_color,
        )
        pick_col_btn.pack(side=tk.LEFT, padx=(6, 0))

        row_img = tk.Frame(card_wall)
        row_img.pack(fill=tk.X, pady=(2, 0))
        self._style_sub(row_img)

        gallery_btn = tk.Button(
            row_img,
            text="Choisir dans la galerie",
            font=(f, 8, "bold"),
            fg="#FFFFFF",
            relief=tk.FLAT,
            padx=12,
            pady=5,
            cursor="hand2",
            command=self._pick_wallpaper_from_gallery,
        )
        gallery_btn.pack(side=tk.LEFT)

        clear_img_btn = tk.Button(
            row_img,
            text="Retirer l'image",
            font=(f, 8),
            relief=tk.FLAT,
            padx=10,
            pady=5,
            cursor="hand2",
            command=self._clear_wallpaper_image,
        )
        clear_img_btn.pack(side=tk.LEFT, padx=(8, 0))

        img_path = self.cfg.get("wallpaper_image", "")
        img_txt = os.path.basename(img_path) if img_path else "Aucune image sélectionnée"
        self.wall_img_lbl = tk.Label(row_img, text=img_txt, font=(f, 8))
        self.wall_img_lbl.pack(side=tk.LEFT, padx=(12, 0))

        # --- Carte 4 : Notifications, transferts & sécurité ---
        card_prefs = self._make_card("Notifications et transferts")

        self.notif_var = tk.BooleanVar(value=bool(self.cfg.get("notifications", True)))
        self.sound_var = tk.BooleanVar(value=bool(self.cfg.get("sound_alert", False)))
        self.sha_var = tk.BooleanVar(value=bool(self.cfg.get("verify_sha256", True)))

        for var, label, cb in (
            (self.notif_var, "Afficher les indicateurs de nouveaux messages", self._on_prefs_changed),
            (self.sound_var, "Alerte sonore à la réception d'un message", self._on_prefs_changed),
            (self.sha_var, "Vérifier l'intégrité SHA-256 des fichiers échangés", self._on_prefs_changed),
        ):
            r = tk.Frame(card_prefs)
            r.pack(fill=tk.X, pady=2)
            self._style_sub(r)
            tk.Checkbutton(
                r, text=label, variable=var, font=(f, 10), cursor="hand2", command=cb
            ).pack(anchor="w")

        row_dir = tk.Frame(card_prefs)
        row_dir.pack(fill=tk.X, pady=(8, 0))
        self._style_sub(row_dir)

        tk.Button(
            row_dir,
            text="Dossier de réception",
            font=(f, 8, "bold"),
            relief=tk.FLAT,
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._choose_download_dir,
        ).pack(side=tk.LEFT)

        self.dl_dir_lbl = tk.Label(
            row_dir, text=self.cfg.get("download_dir", ""), font=(f, 8)
        )
        self.dl_dir_lbl.pack(side=tk.LEFT, padx=(10, 0))

        # --- Réinitialisation ---
        reset_row = tk.Frame(self.settings_body)
        reset_row.pack(fill=tk.X, pady=(10, 0))
        self._style_sub(reset_row)

        tk.Button(
            reset_row,
            text="Réinitialiser les paramètres",
            font=(f, 8, "bold"),
            relief=tk.FLAT,
            padx=12,
            pady=6,
            cursor="hand2",
            command=self._reset_settings,
        ).pack(side=tk.RIGHT)

        self._style_settings_widgets(save_name_btn, gallery_btn)

    def _make_card(self, title: str) -> tk.Frame:
        f = "Segoe UI"
        t = self.theme
        outer = tk.Frame(
            self.settings_body,
            bg=t["bg_panel"],
            highlightbackground=t["border"],
            highlightthickness=1,
            padx=16,
            pady=14,
        )
        outer.pack(fill=tk.X, pady=(0, 14))

        tk.Label(
            outer,
            text=title,
            font=(f, 10, "bold"),
            fg=t["text_primary"],
            bg=t["bg_panel"],
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))

        inner = tk.Frame(outer, bg=t["bg_panel"])
        inner.pack(fill=tk.X)
        return inner

    def _style_sub(self, frame: tk.Frame):
        frame.configure(bg=self.theme["bg_panel"])

    def _style_settings_widgets(self, *accent_btns):
        t = self.theme
        for b in accent_btns:
            b.configure(bg=t["accent"], activebackground=t["accent_hover"])

        def _walk(w):
            for ch in w.winfo_children():
                cls = ch.winfo_class()
                if cls in ("Frame", "Label", "Radiobutton", "Checkbutton"):
                    if ch not in accent_btns:
                        ch.configure(bg=t["bg_panel"])
                    if cls == "Label":
                        ch.configure(fg=t["text_primary"])
                    elif cls in ("Radiobutton", "Checkbutton"):
                        ch.configure(
                            fg=t["text_primary"],
                            selectcolor=t["bg_input"],
                            activebackground=t["bg_panel"],
                            activeforeground=t["text_primary"],
                        )
                elif cls == "Entry":
                    ch.configure(
                        bg=t["bg_input"],
                        fg=t["text_primary"],
                        insertbackground=t["text_primary"],
                    )
                elif cls == "Button" and ch not in accent_btns:
                    ch.configure(
                        bg=t["bg_input"],
                        fg=t["text_primary"],
                        activebackground=t["border"],
                    )
                _walk(ch)

        _walk(self.settings_body)

    # --------------------------------------------------------------------------
    # ACTIONS PARAMÈTRES
    # --------------------------------------------------------------------------

    def toggle_settings(self):
        self.settings_open = not self.settings_open
        if self.settings_open:
            self.chat_view.pack_forget()
            self._populate_settings_cards()
            self.settings_view.pack(fill=tk.BOTH, expand=True)
        else:
            self.settings_view.pack_forget()
            self.chat_view.pack(fill=tk.BOTH, expand=True)
            if self.active_peer_id and self.active_peer_id in self.peers:
                self._refresh_active_peer_view(self.peers[self.active_peer_id])
            elif self.peers:
                self._show_select_contact_view()
            else:
                self._show_empty_network_view()

    def _apply_profile_name(self):
        new_name = self.name_var.get().strip()
        if not new_name:
            return
        self.cfg["local_name"] = new_name
        self.settings_mgr.save()
        if self.on_profile_update_cb:
            self.on_profile_update_cb(new_name)

    def _on_theme_changed(self):
        self.cfg["theme"] = self.theme_var.get()
        self.settings_mgr.save()
        self._apply_theme_and_wallpaper()
        self._refresh_contacts()
        if self.settings_open:
            self._populate_settings_cards()
        elif self.active_peer_id and self.active_peer_id in self.peers:
            self._render_messages(self.peers[self.active_peer_id])

    def _on_wallpaper_mode_changed(self):
        mode = self.wall_mode_var.get()
        self.cfg["wallpaper_mode"] = mode
        if mode == "image" and not self.cfg.get("wallpaper_image"):
            self._pick_wallpaper_from_gallery()
            return
        self.settings_mgr.save()
        self._draw_wallpaper()
        if not self.settings_open and self.active_peer_id and self.active_peer_id in self.peers:
            self._render_messages(self.peers[self.active_peer_id])

    def _set_wallpaper_color(self, color: str):
        self.cfg["wallpaper_color"] = color
        if self.cfg.get("wallpaper_mode") == "image":
            self.cfg["wallpaper_mode"] = "uni"
            self.wall_mode_var.set("uni")
        self.settings_mgr.save()
        self._draw_wallpaper()
        if self.settings_open:
            self._populate_settings_cards()

    def _choose_custom_wallpaper_color(self):
        chosen = colorchooser.askcolor(
            initialcolor=self.cfg.get("wallpaper_color") or self.theme["bg_chat"],
            title="Choisir une couleur de fond",
        )
        if chosen and chosen[1]:
            self._set_wallpaper_color(chosen[1])

    def _pick_wallpaper_from_gallery(self):
        path = filedialog.askopenfilename(
            title="Choisir une image dans la galerie",
            filetypes=[
                ("Images", "*.png *.jpg *.jpeg *.webp *.gif *.bmp"),
                ("Tous les fichiers", "*.*"),
            ],
        )
        if not path:
            self.wall_mode_var.set(self.cfg.get("wallpaper_mode", "uni"))
            return
        self.cfg["wallpaper_image"] = path
        self.cfg["wallpaper_mode"] = "image"
        self.wall_mode_var.set("image")
        self.settings_mgr.save()
        self._draw_wallpaper()
        if hasattr(self, "wall_img_lbl"):
            self.wall_img_lbl.configure(text=os.path.basename(path))

    def _clear_wallpaper_image(self):
        self.cfg["wallpaper_image"] = ""
        if self.cfg.get("wallpaper_mode") == "image":
            self.cfg["wallpaper_mode"] = "uni"
            self.wall_mode_var.set("uni")
        self.settings_mgr.save()
        self._draw_wallpaper()
        if hasattr(self, "wall_img_lbl"):
            self.wall_img_lbl.configure(text="Aucune image sélectionnée")

    def _on_prefs_changed(self):
        self.cfg["notifications"] = bool(self.notif_var.get())
        self.cfg["sound_alert"] = bool(self.sound_var.get())
        self.cfg["verify_sha256"] = bool(self.sha_var.get())
        self.settings_mgr.save()

    def _choose_download_dir(self):
        folder = filedialog.askdirectory(
            initialdir=self.cfg.get("download_dir") or os.path.expanduser("~"),
            title="Choisir le dossier de réception des fichiers",
        )
        if folder:
            self.cfg["download_dir"] = folder
            self.settings_mgr.save()
            if hasattr(self, "dl_dir_lbl"):
                self.dl_dir_lbl.configure(text=folder)

    def _reset_settings(self):
        self.settings_mgr.reset()
        self._apply_theme_and_wallpaper()
        self._refresh_contacts()
        self._populate_settings_cards()

    # --------------------------------------------------------------------------
    # APPLICATION DU THÈME & FOND D'ÉCRAN
    # --------------------------------------------------------------------------

    def _apply_theme_and_wallpaper(self):
        t = self.theme
        self.root.configure(bg=t["bg_app"])
        self.main_container.configure(bg=t["bg_app"])
        self.sidebar.configure(bg=t["bg_panel"])
        self.v_sep.configure(bg=t["border"])
        self.side_header.configure(bg=t["bg_panel"])
        self.side_header_inner.configure(bg=t["bg_panel"])
        self.brand_lbl.configure(bg=t["bg_panel"], fg=t["text_primary"])
        self.settings_btn.configure(
            bg=t["bg_input"], fg=t["text_primary"], activebackground=t["border"]
        )

        self.search_wrap.configure(bg=t["bg_panel"])
        self.search_box.configure(
            bg=t["bg_input"], highlightbackground=t["border"], highlightthickness=1
        )
        self.search_icon.configure(bg=t["bg_input"], fg=t["text_secondary"])
        self.clear_btn.configure(
            bg=t["bg_input"], fg=t["text_secondary"], activebackground=t["border"]
        )

        raw = self.search_var.get()
        is_ph = raw == self.placeholder or not raw.strip()
        self.search_entry.configure(
            bg=t["bg_input"],
            fg=t["text_secondary"] if is_ph else t["text_primary"],
            insertbackground=t["text_primary"],
        )

        self.list_wrap.configure(bg=t["bg_panel"])
        self.contacts_canvas.configure(bg=t["bg_panel"])
        self.contacts_frame.configure(bg=t["bg_panel"])

        self.right_pane.configure(bg=t["bg_chat"])
        self.chat_view.configure(bg=t["bg_chat"])
        self.chat_header.configure(bg=t["bg_panel"])
        self.header_text_frame.configure(bg=t["bg_panel"])
        self.header_avatar.configure(bg=t["bg_panel"])
        self.header_title.configure(bg=t["bg_panel"], fg=t["text_primary"])
        self.header_sub.configure(bg=t["bg_panel"])
        self.chat_sep_top.configure(bg=t["border"])
        self.chat_sep_bottom.configure(bg=t["border"])
        self.msg_wrap.configure(bg=t["bg_chat"])
        self.msg_frame.configure(bg=t["bg_chat"])

        self.composer.configure(bg=t["bg_panel"])
        self.file_btn.configure(
            bg=t["bg_input"], fg=t["text_primary"], activebackground=t["border"]
        )
        self.msg_entry.configure(
            bg=t["bg_input"],
            fg=t["text_primary"],
            insertbackground=t["text_primary"],
        )
        self.send_btn.configure(bg=t["accent"], activebackground=t["accent_hover"])

        self.settings_view.configure(bg=t["bg_chat"])
        self.settings_header.configure(bg=t["bg_panel"])
        self.settings_title_lbl.configure(bg=t["bg_panel"], fg=t["text_primary"])
        self.back_btn.configure(
            bg=t["bg_input"], fg=t["text_primary"], activebackground=t["border"]
        )
        self.settings_sep.configure(bg=t["border"])
        if hasattr(self, "settings_canvas"):
            self.settings_canvas.configure(bg=t["bg_chat"])

        self._draw_wallpaper()

    def _on_msg_canvas_resize(self, width: int, height: int):
        self.msg_canvas.itemconfigure(self.msg_win, width=width)
        self._draw_wallpaper(width, height)

    def _draw_wallpaper(self, width: Optional[int] = None, height: Optional[int] = None):
        t = self.theme
        base_bg = self.cfg.get("wallpaper_color") or t["bg_chat"]
        mode = self.cfg.get("wallpaper_mode", "uni")
        img_path = self.cfg.get("wallpaper_image", "")

        self.msg_canvas.configure(bg=base_bg)
        self.msg_canvas.delete("wallpaper")

        w = width or max(self.msg_canvas.winfo_width(), 1)
        h = height or max(self.msg_canvas.winfo_height(), 1)

        if mode == "image" and img_path and os.path.exists(img_path):
            try:
                if HAS_PIL:
                    pil_img = Image.open(img_path).resize((w, h), Image.Resampling.LANCZOS)
                    self._photo_image = ImageTk.PhotoImage(pil_img)
                else:
                    self._photo_image = tk.PhotoImage(file=img_path)
                self.msg_canvas.create_image(
                    0, 0, image=self._photo_image, anchor="nw", tags="wallpaper"
                )
                self.msg_canvas.tag_lower("wallpaper")
                return
            except tk.TclError:
                pass

        pattern_col = t["border"]
        if mode == "grille":
            step = 28
            for x in range(0, w, step):
                self.msg_canvas.create_line(x, 0, x, h, fill=pattern_col, tags="wallpaper")
            for y in range(0, h, step):
                self.msg_canvas.create_line(0, y, w, y, fill=pattern_col, tags="wallpaper")
        elif mode == "points":
            step = 24
            for x in range(12, w, step):
                for y in range(12, h, step):
                    self.msg_canvas.create_oval(
                        x - 1, y - 1, x + 1, y + 1, fill=pattern_col, outline="", tags="wallpaper"
                    )

        self.msg_canvas.tag_lower("wallpaper")

    # --------------------------------------------------------------------------
    # RECHERCHE & CONTACTS
    # --------------------------------------------------------------------------

    def _on_search_focus_in(self, _event=None):
        t = self.theme
        self.search_box.configure(highlightbackground=t["border_focus"], highlightthickness=2)
        if self.search_entry.get() == self.placeholder:
            self.search_entry.delete(0, tk.END)
            self.search_entry.configure(fg=t["text_primary"])

    def _on_search_focus_out(self, _event=None):
        t = self.theme
        self.search_box.configure(highlightbackground=t["border"], highlightthickness=1)
        if not self.search_entry.get().strip():
            self.search_entry.configure(fg=t["text_secondary"])
            self.search_entry.insert(0, self.placeholder)

    def _clear_search(self):
        self.search_var.set("")
        self.search_entry.focus_set()
        self.search_entry.configure(fg=self.theme["text_primary"])
        self.clear_btn.pack_forget()

    def _matches(self, peer: PeerContact, query: str) -> bool:
        if not query:
            return True
        if query in peer.name.lower() or query in peer.ip_address.lower():
            return True
        return any(
            query in m.content.lower() or (m.file_name and query in m.file_name.lower())
            for m in peer.messages
        )

    def _refresh_contacts(self):
        t = self.theme
        f = "Segoe UI"
        raw = self.search_var.get()
        query = "" if raw == self.placeholder else raw.strip().lower()

        if query:
            self.clear_btn.pack(side=tk.RIGHT, padx=(0, 8))
        else:
            self.clear_btn.pack_forget()

        online_count = sum(1 for p in self.peers.values() if p.online)
        if online_count > 0:
            self.presence_lbl.configure(
                text=f"● {online_count} en ligne sur le réseau", fg=t["online"]
            )
        else:
            self.presence_lbl.configure(
                text="● Aucun contact en ligne", fg=t["text_secondary"]
            )

        for w in self.contacts_frame.winfo_children():
            w.destroy()

        ordered = sorted(
            self.peers.values(), key=lambda p: (0 if p.online else 1, p.name.lower())
        )
        matches = [p for p in ordered if self._matches(p, query)]

        if not matches:
            msg = "Aucun contact trouvé" if query else "Aucun contact disponible pour le moment"
            tk.Label(
                self.contacts_frame,
                text=msg,
                font=(f, 8),
                fg=t["text_muted"],
                bg=t["bg_panel"],
                pady=28,
            ).pack(fill=tk.X)
            return

        for peer in matches:
            self._render_contact_row(peer)

    def _render_contact_row(self, peer: PeerContact):
        t = self.theme
        f = "Segoe UI"
        selected = peer.peer_id == self.active_peer_id
        bg = t["bg_selected"] if selected else t["bg_panel"]

        row = tk.Frame(self.contacts_frame, bg=bg, padx=14, pady=10, cursor="hand2")
        row.pack(fill=tk.X)

        avatar = tk.Canvas(row, width=38, height=38, bg=bg, highlightthickness=0)
        avatar.pack(side=tk.LEFT, padx=(0, 12))
        avatar.create_oval(2, 2, 36, 36, fill=peer.avatar_color, outline="")
        avatar.create_text(19, 19, text=peer.initial, fill="#FFFFFF", font=(f, 10, "bold"))

        info = tk.Frame(row, bg=bg)
        info.pack(side=tk.LEFT, fill=tk.X, expand=True)

        name_lbl = tk.Label(
            info, text=peer.name, font=(f, 10, "bold"), fg=t["text_primary"], bg=bg, anchor="w"
        )
        name_lbl.pack(fill=tk.X)

        if peer.messages:
            last = peer.messages[-1]
            preview = last.file_name if last.msg_type == "file" else last.content
            sub_fg = t["text_secondary"]
        else:
            preview = peer.status_label
            sub_fg = t["online"] if peer.online else t["text_muted"]

        sub_lbl = tk.Label(info, text=preview, font=(f, 8), fg=sub_fg, bg=bg, anchor="w")
        sub_lbl.pack(fill=tk.X)

        tk.Frame(self.contacts_frame, bg=t["border"], height=1).pack(fill=tk.X, padx=14)

        for w in (row, avatar, info, name_lbl, sub_lbl):
            w.bind("<Button-1>", lambda _e, pid=peer.peer_id: self.open_chat(pid))

    # --------------------------------------------------------------------------
    # VUES DE DISCUSSION
    # --------------------------------------------------------------------------

    def _clear_messages_frame(self):
        for w in self.msg_frame.winfo_children():
            w.destroy()

    def _show_empty_network_view(self):
        t = self.theme
        f = "Segoe UI"
        self.active_peer_id = None
        self.header_avatar.delete("all")
        self.header_title.configure(text="Discussions")
        self.header_sub.configure(text="Les contacts du réseau local apparaîtront ici", fg=t["text_secondary"])
        self._set_composer_enabled(False)
        self._clear_messages_frame()

        box = tk.Frame(self.msg_frame, bg=t["bg_panel"], padx=24, pady=20)
        box.pack(pady=110)

        tk.Label(
            box, text="Aucune conversation disponible", font=(f, 10, "bold"), fg=t["text_primary"], bg=t["bg_panel"]
        ).pack()
        tk.Label(
            box,
            text="Dès qu'un autre appareil rejoint le réseau local,\ncliquez sur son nom pour démarrer un échange.",
            font=(f, 8),
            fg=t["text_secondary"],
            bg=t["bg_panel"],
            justify=tk.CENTER,
        ).pack(pady=(6, 0))

    def _show_select_contact_view(self):
        t = self.theme
        f = "Segoe UI"
        self.header_title.configure(text="Discussions")
        self.header_sub.configure(text="Sélectionnez un contact dans la liste", fg=t["text_secondary"])
        self._set_composer_enabled(False)
        self._clear_messages_frame()

        box = tk.Frame(self.msg_frame, bg=t["bg_panel"], padx=24, pady=20)
        box.pack(pady=110)

        tk.Label(
            box, text="Sélectionnez un contact", font=(f, 10, "bold"), fg=t["text_primary"], bg=t["bg_panel"]
        ).pack()
        tk.Label(
            box,
            text="Choisissez une personne à gauche pour ouvrir la discussion.",
            font=(f, 8),
            fg=t["text_secondary"],
            bg=t["bg_panel"],
        ).pack(pady=(6, 0))

    def open_chat(self, peer_id: str):
        peer = self.peers.get(peer_id)
        if not peer:
            return
        if self.settings_open:
            self.settings_open = False
            self.settings_view.pack_forget()
            self.chat_view.pack(fill=tk.BOTH, expand=True)

        self.active_peer_id = peer_id
        self._refresh_contacts()
        self._refresh_active_peer_view(peer)

    def _refresh_active_peer_view(self, peer: PeerContact):
        self._update_header(peer)
        self._render_messages(peer)
        self._set_composer_enabled(peer.online)
        if peer.online:
            self.msg_entry.focus_set()

    def _set_composer_enabled(self, enabled: bool):
        state = tk.NORMAL if enabled else tk.DISABLED
        self.msg_entry.configure(state=state)
        self.send_btn.configure(state=state)
        self.file_btn.configure(state=state)

    def _update_header(self, peer: PeerContact):
        t = self.theme
        f = "Segoe UI"
        self.header_avatar.delete("all")
        self.header_avatar.create_oval(2, 2, 38, 38, fill=peer.avatar_color, outline="")
        self.header_avatar.create_text(19, 19, text=peer.initial, fill="#FFFFFF", font=(f, 10, "bold"))
        self.header_title.configure(text=peer.name)
        self.header_sub.configure(
            text=f"{peer.status_label} • {peer.ip_address}",
            fg=t["online"] if peer.online else t["text_muted"],
        )

    def _render_messages(self, peer: PeerContact):
        t = self.theme
        f = "Segoe UI"
        self._clear_messages_frame()

        if not peer.messages:
            empty = tk.Frame(self.msg_frame, bg=t["bg_panel"], padx=24, pady=20)
            empty.pack(pady=100)

            tk.Label(
                empty, text="Commencer la discussion", font=(f, 10, "bold"), fg=t["text_primary"], bg=t["bg_panel"]
            ).pack()
            subtitle = (
                f"Envoyez un message ou un fichier à {peer.name}."
                if peer.online
                else f"{peer.name} est actuellement hors ligne."
            )
            tk.Label(
                empty, text=subtitle, font=(f, 8), fg=t["text_secondary"], bg=t["bg_panel"]
            ).pack(pady=(6, 0))
            return

        for msg in peer.messages:
            self._render_message_bubble(msg)

        self.root.after(15, lambda: self.msg_canvas.yview_moveto(1.0))

    def _render_message_bubble(self, msg: ChatMessage):
        t = self.theme
        f = "Segoe UI"
        is_me = msg.sender == "me"

        row = tk.Frame(self.msg_frame, padx=20, pady=6)
        row.pack(fill=tk.X)

        if msg.msg_type == "file":
            card = tk.Frame(
                row,
                bg=t["bubble_peer"],
                highlightbackground=t["border"],
                highlightthickness=1,
                padx=14,
                pady=10,
            )
            card.pack(anchor="e" if is_me else "w")

            tk.Label(
                card,
                text=f"📄 {msg.file_name}",
                font=(f, 10, "bold"),
                fg=t["bubble_peer_fg"],
                bg=t["bubble_peer"],
            ).pack(anchor="w")

            bar_bg = tk.Frame(card, bg=t["border"], height=6, width=220)
            bar_bg.pack(fill=tk.X, pady=(6, 4))
            bar_bg.pack_propagate(False)
            tk.Frame(
                bar_bg, bg=t["online"], height=6, width=int(220 * (msg.progress / 100))
            ).pack(side=tk.LEFT)

            tk.Label(
                card,
                text=f"{msg.content} ({msg.progress}%)",
                font=(f, 8, "bold"),
                fg=t["online"],
                bg=t["bubble_peer"],
            ).pack(anchor="w")
            return

        bubble_bg = t["accent"] if is_me else t["bubble_peer"]
        text_fg = "#FFFFFF" if is_me else t["bubble_peer_fg"]

        bubble = tk.Frame(
            row,
            bg=bubble_bg,
            padx=14,
            pady=9,
            highlightbackground=t["border"] if not is_me else bubble_bg,
            highlightthickness=1 if not is_me else 0,
        )
        bubble.pack(anchor="e" if is_me else "w")

        tk.Label(
            bubble,
            text=msg.content,
            font=(f, 10),
            fg=text_fg,
            bg=bubble_bg,
            wraplength=420,
            justify=tk.LEFT,
        ).pack(anchor="w")

        suffix = "" if msg.delivered else " • En attente"
        tk.Label(
            bubble,
            text=f"{msg.timestamp}{suffix}",
            font=(f, 8),
            fg="#DBEAFE" if is_me else t["text_muted"],
            bg=bubble_bg,
        ).pack(anchor="e", pady=(3, 0))

    # --------------------------------------------------------------------------
    # ENVOI DE MESSAGES ET FICHIERS
    # --------------------------------------------------------------------------

    def _send_text(self):
        if not self.active_peer_id:
            return
        peer = self.peers.get(self.active_peer_id)
        if not peer or not peer.online:
            return

        text = self.msg_entry.get().strip()
        if not text:
            return

        self.msg_entry.delete(0, tk.END)
        now = datetime.now().strftime("%H:%M")

        sent = True
        if self.on_send_message_cb:
            sent = bool(self.on_send_message_cb(peer, text))

        msg = ChatMessage(sender="me", content=text, timestamp=now, msg_type="text", delivered=sent)
        peer.messages.append(msg)
        if not sent:
            peer.pending_queue.append(msg)

        self._render_messages(peer)
        self._refresh_contacts()

    def _send_file(self):
        if not self.active_peer_id:
            return
        peer = self.peers.get(self.active_peer_id)
        if not peer or not peer.online:
            return

        path = filedialog.askopenfilename(title="Choisir un fichier à envoyer")
        if not path:
            return

        name = os.path.basename(path)
        digest = self._sha256_file(path) if self.cfg.get("verify_sha256", True) else ""
        now = datetime.now().strftime("%H:%M")

        ok = True
        if self.on_send_file_cb:
            ok = bool(self.on_send_file_cb(peer, path, digest))

        status_txt = (
            ("Envoyé • SHA-256 vérifié" if digest else "Envoyé") if ok else "Envoi interrompu"
        )
        msg = ChatMessage(
            sender="me",
            content=status_txt,
            timestamp=now,
            msg_type="file",
            file_name=name,
            sha256=digest,
            progress=100 if ok else 0,
            delivered=ok,
        )
        peer.messages.append(msg)
        self._render_messages(peer)
        self._refresh_contacts()

    @staticmethod
    def _sha256_file(path: str) -> str:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()


# ==============================================================================
# POINT D'ENTRÉE
# ==============================================================================

if __name__ == "__main__":
    def send_text_handler(peer: PeerContact, text: str) -> bool:
        print(f"[-> {peer.ip_address}] {text}")
        return True

    def send_file_handler(peer: PeerContact, file_path: str, sha256: str) -> bool:
        print(f"[FILE -> {peer.ip_address}] {file_path} ({sha256[:12]}...)")
        return True

    root = tk.Tk()
    app = MessagerLANApp(
        root,
        on_send_message=send_text_handler,
        on_send_file=send_file_handler,
    )
    root.mainloop()
