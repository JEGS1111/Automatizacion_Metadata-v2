# -*- coding: utf-8 -*-
"""Interfaz gráfica moderna (tema Morado Claro/Oscuro) para Metadata Archidhu."""
from __future__ import annotations

import os
import queue
import sys
import threading
import traceback
from datetime import datetime
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import build_catalog
import core
import dashboard

APP_DIR = os.path.dirname(os.path.abspath(__file__))
CATALOG_PATH = os.path.join(APP_DIR, "catalogo.xlsx")
PLANTILLAS_DIR = os.path.join(APP_DIR, "plantillas")

FONT_FAMILY = "Segoe UI" if sys.platform.startswith("win") else "DejaVu Sans"
MONO_FAMILY = "Consolas" if sys.platform.startswith("win") else "DejaVu Sans Mono"

THEMES: dict[str, dict[str, str]] = {
    "light": {
        "name": "light",
        "bg": "#F4F2FA",
        "card": "#FFFFFF",
        "card_alt": "#FAF8FF",
        "border": "#E4DDF5",
        "sidebar": "#1D1135",
        "sidebar_hover": "#2D1B52",
        "sidebar_active": "#7C3AED",
        "sidebar_text": "#EDE9FE",
        "sidebar_muted": "#A78BFA",
        "banner": "#5B21B6",
        "banner_accent": "#7C3AED",
        "banner_sub": "#DDD6FE",
        "primary": "#6D28D9",
        "primary_hover": "#5B21B6",
        "primary_text": "#FFFFFF",
        "secondary": "#EDE9FE",
        "secondary_hover": "#DDD6FE",
        "secondary_text": "#4C1D95",
        "text": "#1E1B4B",
        "muted": "#6B7280",
        "input_bg": "#FAF8FF",
        "input_fg": "#1E1B4B",
        "input_border": "#D8B4FE",
        "table_header": "#2B1954",
        "table_header_fg": "#FFFFFF",
        "row_even": "#FFFFFF",
        "row_odd": "#F8F6FF",
        "row_select": "#EDE9FE",
        "row_select_fg": "#3B0764",
        "log_bg": "#150E29",
        "log_fg": "#E9D5FF",
        "success": "#10B981",
        "success_soft": "#D1FAE5",
        "warning": "#F59E0B",
        "warning_soft": "#FEF3C7",
        "purple_soft": "#EDE9FE",
        "info": "#8B5CF6",
    },
    "dark": {
        "name": "dark",
        "bg": "#120D21",
        "card": "#1C1533",
        "card_alt": "#241B40",
        "border": "#332757",
        "sidebar": "#0C0818",
        "sidebar_hover": "#1A1230",
        "sidebar_active": "#7C3AED",
        "sidebar_text": "#F5F3FF",
        "sidebar_muted": "#9F7AEA",
        "banner": "#4C1D95",
        "banner_accent": "#6D28D9",
        "banner_sub": "#DDD6FE",
        "primary": "#7C3AED",
        "primary_hover": "#6D28D9",
        "primary_text": "#FFFFFF",
        "secondary": "#2B204A",
        "secondary_hover": "#392B61",
        "secondary_text": "#EDE9FE",
        "text": "#F5F3FF",
        "muted": "#A39BBF",
        "input_bg": "#150F28",
        "input_fg": "#F5F3FF",
        "input_border": "#4C3A7A",
        "table_header": "#2D1B59",
        "table_header_fg": "#F5F3FF",
        "row_even": "#1C1533",
        "row_odd": "#221A3D",
        "row_select": "#5B21B6",
        "row_select_fg": "#FFFFFF",
        "log_bg": "#0B0714",
        "log_fg": "#DDD6FE",
        "success": "#10B981",
        "success_soft": "#14382E",
        "warning": "#FBBF24",
        "warning_soft": "#3B2F13",
        "purple_soft": "#2E1F54",
        "info": "#A78BFA",
    },
}


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Automatización Metadata")
        self.root.geometry("1320x830")
        self.root.minsize(1120, 720)

        self.theme_mode = "light"
        self.colors = THEMES[self.theme_mode]
        self.style = ttk.Style(self.root)
        try:
            self.style.theme_use("clam")
        except tk.TclError:
            pass

        self.q: queue.Queue = queue.Queue()
        self.catalog = core.load_catalog(CATALOG_PATH)
        self.subseries: list[dict] = []
        self.lotes: list[dict] = []
        self.running = False
        self._plantilla_manual = False
        self.total_steps = 1
        self.current_steps = 0
        self.activities: list[tuple[str, str, str]] = [
            ("info", "Sistema iniciado y catálogo verificado", datetime.now().strftime("%H:%M")),
        ]

        # Variables principales (compatibles con versión anterior)
        self.v_catalogo = tk.StringVar(value=CATALOG_PATH)
        self.v_subserie = tk.StringVar()
        self.v_exp = tk.StringVar()
        self.v_doc = tk.StringVar()
        self.pdf_dirs: list[str] = []
        self._syncing_pdf_var = False
        self.v_pdf = tk.StringVar()
        self.v_pdf_resumen = tk.StringVar(value="Opcional · Modo Preliminar (sin CRC)")
        self.v_archidhu = tk.StringVar()
        self.v_plantilla = tk.StringVar(value=os.path.join(PLANTILLAS_DIR, "GENERICA.xlsx"))
        self.v_salida = tk.StringVar(value=os.path.join(APP_DIR, "salidas"))

        # Variables adicionales UI moderna
        self.v_plantilla_modo = tk.StringVar(value="Auto: GENERICA.xlsx")
        self.v_progreso_pct = tk.StringVar(value="0%")
        self.v_lotes_sel = tk.StringVar(value="0 lotes seleccionados")
        self.v_buscar_dash = tk.StringVar()
        self.v_filtro_subserie = tk.StringVar(value="Todas")
        self.v_buscar_lote = tk.StringVar()
        self.v_index_source = tk.StringVar(value="INDEXGO")
        self.v_modo_fud = tk.StringVar(value="todos")
        self.v_consolidar = tk.BooleanVar(value=True)
        self.v_exportar_sql = tk.BooleanVar(value=False)
        self.v_archidhu_label = tk.StringVar(value="🔗 Data Archidhu (opcional para cruce):")
        self._index_btns: dict[str, tk.Button] = {}
        self._fud_filter_btns: dict[str, tk.Button] = {}

        self.v_pdf.trace_add("write", self._on_v_pdf_changed)
        self.v_buscar_dash.trace_add("write", lambda *_: self._filtrar_dashboard())
        self.v_buscar_lote.trace_add("write", lambda *_: self._filtrar_listbox_lotes())

        self.active_page = "generar"
        self._nav_buttons: dict[str, tk.Button] = {}
        self._pages: dict[str, tk.Frame] = {}

        self._apply_ttk_styles()
        self._build_shell()
        self._llenar_subseries()
        self._cargar_dashboard()
        self._refresh_home_metrics()
        self._show_page("inicio")
        self._poll()

    # ------------------------------------------------------------------
    # Estilos TTK y Temas
    # ------------------------------------------------------------------
    def _apply_ttk_styles(self):
        c = self.colors
        self.root.configure(bg=c["bg"])

        self.style.configure(
            "Purple.TCombobox",
            fieldbackground=c["input_bg"],
            background=c["secondary"],
            foreground=c["input_fg"],
            arrowcolor=c["primary"],
            bordercolor=c["input_border"],
            lightcolor=c["input_border"],
            darkcolor=c["input_border"],
            padding=6,
        )
        self.style.map(
            "Purple.TCombobox",
            fieldbackground=[("readonly", c["input_bg"])],
            foreground=[("readonly", c["input_fg"])],
            selectbackground=[("readonly", c["input_bg"])],
            selectforeground=[("readonly", c["input_fg"])],
        )

        self.style.configure(
            "Purple.Horizontal.TProgressbar",
            troughcolor=c["secondary"],
            background=c["primary"],
            bordercolor=c["secondary"],
            lightcolor=c["banner_accent"],
            darkcolor=c["primary"],
            thickness=12,
        )

        self.style.configure(
            "Modern.Treeview",
            background=c["row_even"],
            fieldbackground=c["row_even"],
            foreground=c["text"],
            rowheight=32,
            borderwidth=0,
            font=(FONT_FAMILY, 9),
        )
        self.style.configure(
            "Modern.Treeview.Heading",
            background=c["table_header"],
            foreground=c["table_header_fg"],
            relief="flat",
            padding=(8, 8),
            font=(FONT_FAMILY, 9, "bold"),
        )
        self.style.map(
            "Modern.Treeview",
            background=[("selected", c["row_select"])],
            foreground=[("selected", c["row_select_fg"])],
        )
        self.style.map(
            "Modern.Treeview.Heading",
            background=[("active", c["primary"])],
            foreground=[("active", "#FFFFFF")],
        )

        self.style.configure(
            "Vertical.TScrollbar",
            background=c["secondary"],
            troughcolor=c["card"],
            arrowcolor=c["primary"],
            bordercolor=c["card"],
        )
        self.style.configure(
            "Horizontal.TScrollbar",
            background=c["secondary"],
            troughcolor=c["card"],
            arrowcolor=c["primary"],
            bordercolor=c["card"],
        )

    def _toggle_theme(self, *_):
        # Conservar estado actual antes de reconstruir la carcasa visual
        saved_page = self.active_page
        saved_sub_idx = self.cb_subserie.current() if hasattr(self, "cb_subserie") else 0
        saved_lote_ids = self._selected_lote_ids()
        saved_log = self.log.get("1.0", "end-1c") if hasattr(self, "log") else ""
        saved_estado = self.lbl_estado.cget("text") if hasattr(self, "lbl_estado") else "Listo"

        self.theme_mode = "dark" if self.theme_mode == "light" else "light"
        self.colors = THEMES[self.theme_mode]
        self._apply_ttk_styles()

        for child in self.root.winfo_children():
            child.destroy()

        self._nav_buttons.clear()
        self._pages.clear()
        self._build_shell()
        self._llenar_subseries(preserve_index=saved_sub_idx, preserve_manual=self._plantilla_manual)
        self._restore_selected_lotes(saved_lote_ids)
        self._refresh_pdf_listbox()
        if saved_log:
            self.log.insert("end", saved_log)
            self.log.see("end")
        self.lbl_estado.configure(text=saved_estado)
        self._cargar_dashboard()
        self._refresh_home_metrics()
        self._show_page(saved_page)

    # ------------------------------------------------------------------
    # Estructura Principal: Sidebar + Topbar + Páginas
    # ------------------------------------------------------------------
    def _build_shell(self):
        c = self.colors
        self.shell = tk.Frame(self.root, bg=c["bg"])
        self.shell.pack(fill="both", expand=True)

        # Sidebar izquierda
        self.sidebar = tk.Frame(self.shell, bg=c["sidebar"], width=235)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self._build_sidebar()

        # Área derecha principal
        self.main_area = tk.Frame(self.shell, bg=c["bg"])
        self.main_area.pack(side="left", fill="both", expand=True)

        # Barra superior minimalista
        self.topbar = tk.Frame(
            self.main_area,
            bg=c["card"],
            height=54,
            highlightbackground=c["border"],
            highlightthickness=1,
        )
        self.topbar.pack(fill="x")
        self.topbar.pack_propagate(False)
        self._build_topbar()

        # Contenedor de páginas
        self.content = tk.Frame(self.main_area, bg=c["bg"])
        self.content.pack(fill="both", expand=True, padx=18, pady=14)

        self.tab_home = tk.Frame(self.content, bg=c["bg"])
        self.tab_gen = tk.Frame(self.content, bg=c["bg"])
        self.tab_dash = tk.Frame(self.content, bg=c["bg"])
        self.tab_rules = tk.Frame(self.content, bg=c["bg"])

        self._pages = {
            "inicio": self.tab_home,
            "generar": self.tab_gen,
            "seguimiento": self.tab_dash,
            "reglas": self.tab_rules,
        }

        self._build_home()
        self._build_generacion()
        self._build_dashboard()
        self._build_reglas()

    def _build_sidebar(self):
        c = self.colors
        brand = tk.Frame(self.sidebar, bg=c["sidebar"], pady=20)
        brand.pack(fill="x", padx=18)

        # Emblema vectorial morado estilo UARIV
        logo = tk.Canvas(brand, width=54, height=54, bg=c["sidebar"], highlightthickness=0)
        logo.pack()
        logo.create_oval(3, 3, 51, 51, fill=c["sidebar_active"], outline="")
        logo.create_polygon(27, 13, 37, 29, 27, 25, 17, 29, fill="#FFFFFF", outline="")
        logo.create_polygon(16, 31, 27, 41, 38, 31, 27, 35, fill="#DDD6FE", outline="")

        tk.Label(
            brand,
            text="Automatización Metadata",
            bg=c["sidebar"],
            fg="#FFFFFF",
            font=(FONT_FAMILY, 11, "bold"),
        ).pack(pady=(8, 1))
        tk.Label(
            brand,
            text="Gestión Documental",
            bg=c["sidebar"],
            fg=c["sidebar_muted"],
            font=(FONT_FAMILY, 9),
        ).pack()

        tk.Frame(self.sidebar, bg=c["sidebar_hover"], height=1).pack(fill="x", padx=18, pady=(4, 14))

        nav_items = [
            ("inicio", "🏠   Inicio"),
            ("generar", "⚙️   Generar Metadata"),
            ("seguimiento", "📊   Seguimiento"),
            ("reglas", "🧩   Plantillas y Reglas"),
        ]
        for key, text in nav_items:
            btn = tk.Button(
                self.sidebar,
                text=text,
                anchor="w",
                padx=18,
                pady=11,
                bd=0,
                relief="flat",
                cursor="hand2",
                bg=c["sidebar"],
                fg=c["sidebar_text"],
                activebackground=c["sidebar_active"],
                activeforeground="#FFFFFF",
                font=(FONT_FAMILY, 10, "bold" if key == self.active_page else "normal"),
                command=lambda k=key: self._show_page(k),
            )
            btn.pack(fill="x", padx=12, pady=3)
            self._nav_buttons[key] = btn

        # Footer en sidebar con switch de Modo Oscuro
        footer = tk.Frame(self.sidebar, bg=c["sidebar"], pady=16)
        footer.pack(side="bottom", fill="x", padx=16)

        tk.Frame(footer, bg=c["sidebar_hover"], height=1).pack(fill="x", pady=(0, 12))
        row_sw = tk.Frame(footer, bg=c["sidebar"])
        row_sw.pack(fill="x")
        tk.Label(
            row_sw,
            text="Modo Oscuro",
            bg=c["sidebar"],
            fg=c["sidebar_text"],
            font=(FONT_FAMILY, 9, "bold"),
        ).pack(side="left")

        sw = tk.Canvas(row_sw, width=46, height=24, bg=c["sidebar"], highlightthickness=0, cursor="hand2")
        sw.pack(side="right")
        is_dark = self.theme_mode == "dark"
        pill_color = c["sidebar_active"] if is_dark else "#4B3B75"
        sw.create_oval(2, 2, 22, 22, fill=pill_color, outline="")
        sw.create_oval(24, 2, 44, 22, fill=pill_color, outline="")
        sw.create_rectangle(12, 2, 34, 22, fill=pill_color, outline="")
        knob_x = 25 if is_dark else 5
        sw.create_oval(knob_x, 4, knob_x + 16, 20, fill="#FFFFFF", outline="")
        sw.bind("<Button-1>", self._toggle_theme)

        tk.Label(
            footer,
            text="v2.0 · Motor Criptográfico CRC32",
            bg=c["sidebar"],
            fg=c["sidebar_muted"],
            font=(FONT_FAMILY, 8),
            anchor="w",
        ).pack(fill="x", pady=(10, 0))

    def _build_topbar(self):
        c = self.colors
        self.lbl_page_title = tk.Label(
            self.topbar,
            text="Automatización Metadata",
            bg=c["card"],
            fg=c["text"],
            font=(FONT_FAMILY, 12, "bold"),
        )
        self.lbl_page_title.pack(side="left", padx=20)

        right = tk.Frame(self.topbar, bg=c["card"])
        right.pack(side="right", padx=18)

        # Indicador "Sistema en línea"
        dot = tk.Canvas(right, width=10, height=10, bg=c["card"], highlightthickness=0)
        dot.pack(side="left", padx=(0, 6))
        dot.create_oval(1, 1, 9, 9, fill=c["success"], outline="")

        tk.Label(
            right,
            text="Sistema listo",
            bg=c["card"],
            fg=c["muted"],
            font=(FONT_FAMILY, 9, "bold"),
        ).pack(side="left", padx=(0, 14))

        self._make_button(
            right,
            "⚡ Ir a Generar",
            lambda: self._show_page("generar"),
            kind="secondary",
            padx=12,
            pady=4,
        ).pack(side="left")

    def _show_page(self, key: str):
        c = self.colors
        self.active_page = key
        titles = {
            "inicio": "Automatización Metadata · Resumen General",
            "generar": "Automatización Metadata · Procesamiento de Lotes",
            "seguimiento": "Automatización Metadata · Seguimiento de Lotes",
            "reglas": "Automatización Metadata · Plantillas y Reglas",
        }
        self.lbl_page_title.configure(text=titles.get(key, "Automatización Metadata"))

        for p_key, frame in self._pages.items():
            frame.pack_forget()
        self._pages[key].pack(fill="both", expand=True)

        for b_key, btn in self._nav_buttons.items():
            if b_key == key:
                btn.configure(bg=c["sidebar_active"], fg="#FFFFFF", font=(FONT_FAMILY, 10, "bold"))
            else:
                btn.configure(bg=c["sidebar"], fg=c["sidebar_text"], font=(FONT_FAMILY, 10))

        if key == "inicio":
            self._refresh_home_metrics()
        elif key == "seguimiento":
            self._cargar_dashboard()

    # ------------------------------------------------------------------
    # Componentes UI reutilizables
    # ------------------------------------------------------------------
    def _card(self, parent, padx=16, pady=14) -> tk.Frame:
        c = self.colors
        frame = tk.Frame(
            parent,
            bg=c["card"],
            highlightbackground=c["border"],
            highlightthickness=1,
            padx=padx,
            pady=pady,
        )
        return frame

    def _make_button(self, parent, text: str, command, kind: str = "primary", padx=16, pady=8) -> tk.Button:
        c = self.colors
        if kind == "primary":
            bg, hover, fg = c["primary"], c["primary_hover"], c["primary_text"]
        elif kind == "success":
            bg, hover, fg = c["success"], "#059669", "#FFFFFF"
        else:
            bg, hover, fg = c["secondary"], c["secondary_hover"], c["secondary_text"]

        btn = tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=hover,
            activeforeground=fg,
            bd=0,
            relief="flat",
            cursor="hand2",
            padx=padx,
            pady=pady,
            font=(FONT_FAMILY, 9, "bold"),
        )
        btn.bind("<Enter>", lambda _e: btn.configure(bg=hover) if str(btn["state"]) != "disabled" else None)
        btn.bind("<Leave>", lambda _e: btn.configure(bg=bg) if str(btn["state"]) != "disabled" else None)
        return btn

    def _make_entry(self, parent, textvariable: tk.StringVar, width: int = 40) -> tk.Entry:
        c = self.colors
        return tk.Entry(
            parent,
            textvariable=textvariable,
            width=width,
            bg=c["input_bg"],
            fg=c["input_fg"],
            insertbackground=c["input_fg"],
            relief="flat",
            highlightbackground=c["input_border"],
            highlightcolor=c["primary"],
            highlightthickness=1,
            font=(FONT_FAMILY, 9),
        )

    def _make_sql_button(self, parent) -> tk.Frame:
        """Botón compacto con logo SQL para abrir las plantillas de consulta."""
        c = self.colors
        box = tk.Frame(parent, bg=c["card"], cursor="hand2")
        badge = tk.Canvas(
            box,
            width=30,
            height=30,
            bg=c["card"],
            highlightthickness=0,
            cursor="hand2",
        )
        badge.pack(side="left")
        badge.create_oval(1, 1, 29, 29, fill="#2563EB", outline="")
        badge.create_text(15, 15, text="SQL", fill="#FFFFFF", font=(FONT_FAMILY, 7, "bold"))
        btn = tk.Button(
            box,
            text="Consultas SQL",
            command=self._abrir_sql_dialog,
            bg=c["secondary"],
            fg=c["secondary_text"],
            activebackground=c["secondary_hover"],
            activeforeground=c["secondary_text"],
            bd=0,
            relief="flat",
            cursor="hand2",
            padx=10,
            pady=4,
            font=(FONT_FAMILY, 8, "bold"),
        )
        btn.pack(side="left", padx=(4, 0))
        badge.bind("<Button-1>", lambda _event: self._abrir_sql_dialog())
        return box

    # ------------------------------------------------------------------
    # Página 1: INICIO (Dashboard Moderno con KPIs y Actividades)
    # ------------------------------------------------------------------
    def _build_home(self):
        c = self.colors
        f = self.tab_home

        # Hero Banner Morado con ilustración vectorial
        hero = tk.Frame(f, bg=c["banner"], highlightbackground=c["banner_accent"], highlightthickness=1)
        hero.pack(fill="x", pady=(0, 14))

        hero_left = tk.Frame(hero, bg=c["banner"], padx=26, pady=22)
        hero_left.pack(side="left", fill="both", expand=True)

        tk.Label(
            hero_left,
            text="¡Bienvenido!",
            bg=c["banner"],
            fg="#FFFFFF",
            font=(FONT_FAMILY, 20, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            hero_left,
            text="Sistema de Automatización Criptográfica y Metadata para Archidhu",
            bg=c["banner"],
            fg=c["banner_sub"],
            font=(FONT_FAMILY, 10),
            anchor="w",
        ).pack(fill="x", pady=(4, 14))

        cta_bar = tk.Frame(hero_left, bg=c["banner"])
        cta_bar.pack(anchor="w")
        btn_go = tk.Button(
            cta_bar,
            text="▶  Nuevo Proceso de Metadata",
            command=lambda: self._show_page("generar"),
            bg="#FFFFFF",
            fg=c["banner"],
            activebackground="#EDE9FE",
            activeforeground=c["banner"],
            bd=0,
            relief="flat",
            cursor="hand2",
            padx=16,
            pady=8,
            font=(FONT_FAMILY, 9, "bold"),
        )
        btn_go.pack(side="left", padx=(0, 10))

        btn_seg = tk.Button(
            cta_bar,
            text="📊  Ver Seguimiento",
            command=lambda: self._show_page("seguimiento"),
            bg=c["banner_accent"],
            fg="#FFFFFF",
            activebackground=c["primary"],
            activeforeground="#FFFFFF",
            bd=0,
            relief="flat",
            cursor="hand2",
            padx=14,
            pady=8,
            font=(FONT_FAMILY, 9, "bold"),
        )
        btn_seg.pack(side="left")

        # Ilustración decorativa a la derecha del banner (estilo mockup)
        art = tk.Canvas(hero, width=270, height=138, bg=c["banner"], highlightthickness=0)
        art.pack(side="right", padx=20, pady=8)
        art.create_oval(130, -20, 290, 140, fill=c["banner_accent"], outline="")
        # Documento / pantalla estilizada
        art.create_rectangle(75, 22, 185, 108, fill="#EDE9FE", outline="")
        art.create_rectangle(83, 30, 177, 44, fill="#7C3AED", outline="")
        art.create_rectangle(83, 52, 145, 58, fill="#A78BFA", outline="")
        art.create_rectangle(83, 64, 168, 70, fill="#C4B5FD", outline="")
        art.create_rectangle(83, 76, 155, 82, fill="#C4B5FD", outline="")
        art.create_rectangle(55, 108, 205, 117, fill="#DDD6FE", outline="")
        # Tarjeta flotante check CRC
        art.create_oval(172, 16, 214, 58, fill="#10B981", outline="")
        art.create_line(184, 38, 191, 45, 204, 29, fill="#FFFFFF", width=3)

        # Fila de 4 tarjetas KPI
        kpi_row = tk.Frame(f, bg=c["bg"])
        kpi_row.pack(fill="x", pady=(0, 14))
        for col_i in range(4):
            kpi_row.columnconfigure(col_i, weight=1, uniform="kpi")

        self.kpi_labels: dict[str, tk.Label] = {}
        kpis = [
            ("expedientes", "Expedientes Procesados", "#7C3AED", "📁"),
            ("avance", "Enviados a Cargar", "#10B981", "✓"),
            ("pendientes", "Pendientes de Enviar", "#F59E0B", "⏱"),
            ("lotes", "Lotes Registrados", "#8B5CF6", "📊"),
        ]
        for idx, (key, title, badge_color, symbol) in enumerate(kpis):
            card = self._card(kpi_row, padx=18, pady=16)
            card.grid(row=0, column=idx, sticky="nsew", padx=(0 if idx == 0 else 6, 0 if idx == 3 else 6))

            top = tk.Frame(card, bg=c["card"])
            top.pack(fill="x")
            icon_cv = tk.Canvas(top, width=40, height=40, bg=c["card"], highlightthickness=0)
            icon_cv.pack(side="left")
            icon_cv.create_oval(2, 2, 38, 38, fill=badge_color, outline="")
            icon_cv.create_text(20, 20, text=symbol, fill="#FFFFFF", font=(FONT_FAMILY, 13, "bold"))

            val_lbl = tk.Label(
                card,
                text="0",
                bg=c["card"],
                fg=c["text"],
                font=(FONT_FAMILY, 22, "bold"),
                anchor="w",
            )
            val_lbl.pack(fill="x", pady=(10, 2))
            tk.Label(
                card,
                text=title,
                bg=c["card"],
                fg=c["muted"],
                font=(FONT_FAMILY, 9),
                anchor="w",
            ).pack(fill="x")
            self.kpi_labels[key] = val_lbl

        # Sección inferior dividida: Últimas Actividades + Estado de Plantillas
        bottom = tk.Frame(f, bg=c["bg"])
        bottom.pack(fill="both", expand=True)
        bottom.columnconfigure(0, weight=3)
        bottom.columnconfigure(1, weight=2)
        bottom.rowconfigure(0, weight=1)

        act_card = self._card(bottom, padx=18, pady=16)
        act_card.grid(row=0, column=0, sticky="nsew", padx=(0, 7))

        hdr_act = tk.Frame(act_card, bg=c["card"])
        hdr_act.pack(fill="x", pady=(0, 10))
        tk.Label(
            hdr_act,
            text="Últimas Actividades y Lotes Recientes",
            bg=c["card"],
            fg=c["text"],
            font=(FONT_FAMILY, 11, "bold"),
        ).pack(side="left")
        link = tk.Label(
            hdr_act,
            text="Ver seguimiento →",
            bg=c["card"],
            fg=c["primary"],
            cursor="hand2",
            font=(FONT_FAMILY, 9, "bold"),
        )
        link.pack(side="right")
        link.bind("<Button-1>", lambda _e: self._show_page("seguimiento"))

        self.act_container = tk.Frame(act_card, bg=c["card"])
        self.act_container.pack(fill="both", expand=True)

        # Tarjeta derecha: Plantillas activas por Subserie
        sys_card = self._card(bottom, padx=18, pady=16)
        sys_card.grid(row=0, column=1, sticky="nsew", padx=(7, 0))

        tk.Label(
            sys_card,
            text="Enrutamiento Automático de Plantillas",
            bg=c["card"],
            fg=c["text"],
            font=(FONT_FAMILY, 11, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 10))

        resumen_plantillas = [
            ("⭐ FUD Inserciones (INDEXGO)", "FUD_INDIVIDUALES_CARGA.xlsx"),
            ("⭐ FUD Individual (INDEXAI)", "FUD_INDIVIDUALES_INDEXAI.xlsx"),
            ("⭐ FUD Nuevos (INDEXGO)", "FUD_INDIVIDUALES.xlsx"),
            ("SRI Reparaciones (Subserie 3)", "SRI_REPARACIONES.xlsx"),
            ("Órdenes de Pago (Subserie 9)", "ORDENES_PAGO.xlsx"),
            ("Otras Series / Respaldo", "GENERICA.xlsx"),
        ]
        for label, tpl_name in resumen_plantillas:
            row_f = tk.Frame(sys_card, bg=c["card_alt"], padx=10, pady=8, highlightbackground=c["border"], highlightthickness=1)
            row_f.pack(fill="x", pady=4)
            tk.Label(
                row_f,
                text=label,
                bg=c["card_alt"],
                fg=c["text"],
                font=(FONT_FAMILY, 9, "bold"),
            ).pack(side="left")
            tk.Label(
                row_f,
                text=tpl_name,
                bg=c["purple_soft"],
                fg=c["primary"],
                padx=8,
                pady=2,
                font=(FONT_FAMILY, 8, "bold"),
            ).pack(side="right")

        tk.Label(
            sys_card,
            text=f"Catálogo activo: {len(self.catalog)} lotes en {self.catalog['id_subserie'].nunique() if 'id_subserie' in self.catalog.columns else 0} subseries",
            bg=c["card"],
            fg=c["muted"],
            font=(FONT_FAMILY, 9),
            anchor="w",
        ).pack(fill="x", pady=(10, 0))

    def _add_activity(self, kind: str, message: str):
        self.activities.insert(0, (kind, message, datetime.now().strftime("%H:%M")))
        self.activities = self.activities[:8]

    def _refresh_home_metrics(self):
        c = self.colors
        try:
            df = dashboard.load()
        except Exception:
            df = None

        total_exp = 0
        total_env = 0
        total_pen = 0
        total_lotes = 0
        if df is not None and not df.empty:
            total_lotes = len(df)
            total_exp = sum(core.num(v) for v in df["EXPEDIENTES"])
            total_env = sum(core.num(v) for v in df["ENVIADAS A CARGAR"])
            total_pen = sum(core.num(v) for v in df["PENDIENTES DE ENVIAR"])

        pct = f"{round((total_env / total_exp) * 100)}%" if total_exp > 0 else f"{total_env:,}"
        if "expedientes" in self.kpi_labels:
            self.kpi_labels["expedientes"].configure(text=f"{total_exp:,}")
            self.kpi_labels["avance"].configure(text=pct if total_exp > 0 else "100%" if total_lotes == 0 else "0%")
            self.kpi_labels["pendientes"].configure(text=f"{total_pen:,}")
            self.kpi_labels["lotes"].configure(text=f"{total_lotes:,}")

        if hasattr(self, "act_container"):
            for w in self.act_container.winfo_children():
                w.destroy()

            items_to_show = list(self.activities)
            if df is not None and not df.empty and len(items_to_show) < 5:
                for _, r in df.tail(4).iloc[::-1].iterrows():
                    items_to_show.append(
                        (
                            "success",
                            f"Lote {r.get('ID_LOTE')} ({r.get('SUBSERIE')}) · {r.get('EXPEDIENTES')} expedientes",
                            r.get("METADATA") or "Generado",
                        )
                    )

            for kind, text, stamp in items_to_show[:6]:
                row = tk.Frame(self.act_container, bg=c["card"], pady=6)
                row.pack(fill="x")
                dot_color = c["success"] if kind == "success" else (c["warning"] if kind == "warn" else c["primary"])
                cv = tk.Canvas(row, width=12, height=12, bg=c["card"], highlightthickness=0)
                cv.pack(side="left", padx=(0, 10))
                cv.create_oval(2, 2, 10, 10, fill=dot_color, outline="")
                tk.Label(
                    row,
                    text=text,
                    bg=c["card"],
                    fg=c["text"],
                    font=(FONT_FAMILY, 9),
                    anchor="w",
                ).pack(side="left", fill="x", expand=True)
                tk.Label(
                    row,
                    text=stamp,
                    bg=c["card"],
                    fg=c["muted"],
                    font=(FONT_FAMILY, 8),
                ).pack(side="right")
                tk.Frame(self.act_container, bg=c["border"], height=1).pack(fill="x")

    # ------------------------------------------------------------------
    # Página 2: GENERAR METADATA (Formulario con Estilo)
    # ------------------------------------------------------------------
    def _build_generacion(self):
        c = self.colors
        f = self.tab_gen

        # Encabezado Morado estilo "Formulario con Estilo"
        banner = tk.Frame(f, bg=c["banner"], padx=20, pady=13)
        banner.pack(fill="x", pady=(0, 12))

        ic = tk.Canvas(banner, width=42, height=42, bg=c["banner"], highlightthickness=0)
        ic.pack(side="left", padx=(0, 14))
        ic.create_rectangle(2, 2, 40, 40, fill="#FFFFFF", outline="")
        ic.create_rectangle(10, 10, 26, 14, fill=c["primary"], outline="")
        ic.create_rectangle(10, 19, 32, 23, fill=c["banner_accent"], outline="")
        ic.create_rectangle(10, 28, 28, 32, fill=c["banner_accent"], outline="")

        b_txt = tk.Frame(banner, bg=c["banner"])
        b_txt.pack(side="left", fill="x", expand=True)
        tk.Label(
            b_txt,
            text="Automatización Metadata",
            bg=c["banner"],
            fg="#FFFFFF",
            font=(FONT_FAMILY, 13, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            b_txt,
            text="Complete las fuentes del lote · La plantilla Excel se selecciona automáticamente según la subserie",
            bg=c["banner"],
            fg=c["banner_sub"],
            font=(FONT_FAMILY, 9),
            anchor="w",
        ).pack(fill="x")

        # Badge indicador de plantilla activa
        badge_box = tk.Frame(banner, bg=c["banner"])
        badge_box.pack(side="right")
        self.lbl_tpl_badge = tk.Label(
            badge_box,
            textvariable=self.v_plantilla_modo,
            bg="#FFFFFF",
            fg=c["banner"],
            padx=12,
            pady=5,
            font=(FONT_FAMILY, 9, "bold"),
        )
        self.lbl_tpl_badge.pack(side="left")
        self.btn_reset_tpl = tk.Button(
            badge_box,
            text="↺ Auto",
            command=self._restablecer_plantilla_auto,
            bg=c["banner_accent"],
            fg="#FFFFFF",
            activebackground=c["primary"],
            activeforeground="#FFFFFF",
            bd=0,
            relief="flat",
            cursor="hand2",
            padx=8,
            pady=5,
            font=(FONT_FAMILY, 8, "bold"),
        )
        self.btn_reset_tpl.pack(side="left", padx=(6, 0))

        # Cuerpo en 2 columnas: Selección de Subserie/Lotes (Izquierda) + Rutas de Archivos (Derecha)
        grid_body = tk.Frame(f, bg=c["bg"])
        grid_body.pack(fill="x", pady=(0, 10))
        grid_body.columnconfigure(0, weight=5)
        grid_body.columnconfigure(1, weight=6)

        # Columna Izquierda
        left_card = self._card(grid_body, padx=16, pady=14)
        left_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        left_hdr = tk.Frame(left_card, bg=c["card"])
        left_hdr.pack(fill="x", pady=(0, 8))
        tk.Label(
            left_hdr,
            text="1. Catálogo, Subserie y Lotes",
            bg=c["card"],
            fg=c["primary"],
            font=(FONT_FAMILY, 10, "bold"),
            anchor="w",
        ).pack(side="left")

        idx_toggle = tk.Frame(left_hdr, bg=c["card"])
        idx_toggle.pack(side="right")
        tk.Label(idx_toggle, text="Origen:", bg=c["card"], fg=c["muted"], font=(FONT_FAMILY, 8, "bold")).pack(side="left", padx=(0, 4))
        self._index_btns = {}
        for src_key in ("INDEXGO", "INDEXAI"):
            b_idx = tk.Button(
                idx_toggle,
                text=src_key,
                command=lambda s=src_key: self._set_index_source(s),
                bd=0,
                relief="flat",
                cursor="hand2",
                padx=9,
                pady=2,
                font=(FONT_FAMILY, 8, "bold"),
            )
            b_idx.pack(side="left", padx=2)
            self._index_btns[src_key] = b_idx
        self._refresh_index_buttons()

        tk.Label(left_card, text="Archivo de Catálogo:", bg=c["card"], fg=c["text"], font=(FONT_FAMILY, 9, "bold"), anchor="w").pack(fill="x")
        cat_row = tk.Frame(left_card, bg=c["card"])
        cat_row.pack(fill="x", pady=(3, 8))
        self._make_entry(cat_row, self.v_catalogo).pack(side="left", fill="x", expand=True, ipady=4)
        self._make_button(cat_row, "...", self._buscar_catalogo, kind="secondary", padx=10, pady=4).pack(side="left", padx=4)
        self._make_button(cat_row, "↻ Actualizar", self._actualizar_catalogo, kind="secondary", padx=10, pady=4).pack(side="left")

        tk.Label(left_card, text="Serie / Subserie:", bg=c["card"], fg=c["text"], font=(FONT_FAMILY, 9, "bold"), anchor="w").pack(fill="x")
        self.cb_subserie = ttk.Combobox(
            left_card,
            textvariable=self.v_subserie,
            state="readonly",
            style="Purple.TCombobox",
            font=(FONT_FAMILY, 9),
        )
        self.cb_subserie.pack(fill="x", pady=(3, 8))
        self.cb_subserie.bind("<<ComboboxSelected>>", self._on_subserie)

        lote_hdr = tk.Frame(left_card, bg=c["card"])
        lote_hdr.pack(fill="x")
        tk.Label(lote_hdr, text="Lotes disponibles (multi-selección):", bg=c["card"], fg=c["text"], font=(FONT_FAMILY, 9, "bold")).pack(side="left")
        tk.Label(lote_hdr, textvariable=self.v_lotes_sel, bg=c["card"], fg=c["primary"], font=(FONT_FAMILY, 8, "bold")).pack(side="right")

        # Barra prioritaria de filtros por modalidad (Todos FUD / FUD Inserciones / FUD Nuevos)
        fud_mode_row = tk.Frame(left_card, bg=c["card"])
        fud_mode_row.pack(fill="x", pady=(4, 2))
        self._fud_filter_btns = {}
        for mode_key, default_lbl in (
            ("todos", "Todos FUD"),
            ("inserciones", "FUD Inserciones"),
            ("nuevos", "FUD Nuevos"),
        ):
            btn_m = tk.Button(
                fud_mode_row,
                text=default_lbl,
                command=lambda m=mode_key: self._set_modo_fud(m),
                bd=0,
                relief="flat",
                cursor="hand2",
                padx=9,
                pady=4,
                font=(FONT_FAMILY, 8, "bold"),
            )
            btn_m.pack(side="left", padx=(0, 4))
            self._fud_filter_btns[mode_key] = btn_m
        self._refresh_fud_filter_styles()

        # Filtro rápido de lotes por texto + selección masiva
        filter_lote_row = tk.Frame(left_card, bg=c["card"])
        filter_lote_row.pack(fill="x", pady=(3, 4))
        tk.Label(filter_lote_row, text="🔍", bg=c["card"], fg=c["muted"], font=(FONT_FAMILY, 9)).pack(side="left", padx=(0, 4))
        self._make_entry(filter_lote_row, self.v_buscar_lote, width=22).pack(side="left", fill="x", expand=True, ipady=2)
        self._make_button(filter_lote_row, "Marcar visibles", self._seleccionar_todos_lotes, kind="secondary", padx=8, pady=2).pack(side="left", padx=(6, 2))
        self._make_button(filter_lote_row, "Ninguno", self._limpiar_seleccion_lotes, kind="secondary", padx=8, pady=2).pack(side="left")

        frame_lotes = tk.Frame(left_card, bg=c["input_border"], padx=1, pady=1)
        frame_lotes.pack(fill="both", expand=True, pady=(2, 0))
        self.lb_lotes = tk.Listbox(
            frame_lotes,
            selectmode="extended",
            height=10,
            bg=c["input_bg"],
            fg=c["input_fg"],
            selectbackground=c["primary"],
            selectforeground="#FFFFFF",
            activestyle="none",
            bd=0,
            highlightthickness=0,
            exportselection=False,
            font=(FONT_FAMILY, 9),
        )
        sb = ttk.Scrollbar(frame_lotes, orient="vertical", command=self.lb_lotes.yview)
        self.lb_lotes.configure(yscrollcommand=sb.set)
        self.lb_lotes.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.lb_lotes.bind("<<ListboxSelect>>", self._actualizar_conteo_lotes)

        # Columna Derecha: Archivos y Carpetas
        right_card = self._card(grid_body, padx=16, pady=14)
        right_card.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        right_hdr = tk.Frame(right_card, bg=c["card"])
        right_hdr.pack(fill="x", pady=(0, 8))
        tk.Label(
            right_hdr,
            text="2. Fuentes de Datos y Destino",
            bg=c["card"],
            fg=c["primary"],
            font=(FONT_FAMILY, 10, "bold"),
            anchor="w",
        ).pack(side="left")
        self._make_sql_button(right_hdr).pack(side="right")

        self._archivo_moderno(right_card, "📄 Export EXPEDIENTE (DBeaver):", self.v_exp, "file", "Seleccione el export de expedientes")
        self._archivo_moderno(right_card, "📑 Export DOCUMENTO (DBeaver):", self.v_doc, "file", "Seleccione el export de documentos")
        self._selector_carpetas_pdf(right_card)
        self._archivo_moderno(right_card, self.v_archidhu_label, self.v_archidhu, "file", "Seleccione el export de Archidhu")
        self._archivo_moderno(right_card, "📋 Plantilla Excel del lote:", self.v_plantilla, "file", "Seleccione la plantilla del lote")
        self._archivo_moderno(right_card, "💾 Carpeta de salida:", self.v_salida, "dir", "Seleccione la carpeta de salida")

        # Barra de Acción + Progreso
        action_card = self._card(f, padx=16, pady=10)
        action_card.pack(fill="x", pady=(0, 10))

        self.btn_generar = self._make_button(
            action_card,
            "▶  Generar Metadata",
            self._generar,
            kind="primary",
            padx=20,
            pady=9,
        )
        self.btn_generar.pack(side="left")

        self._make_button(
            action_card,
            "↺  Limpiar",
            self._limpiar_formulario,
            kind="secondary",
            padx=12,
            pady=9,
        ).pack(side="left", padx=(8, 10))

        self.chk_consolidar = tk.Checkbutton(
            action_card,
            text="Consolidar lotes en un solo Excel",
            variable=self.v_consolidar,
            bg=c["card"],
            fg=c["text"],
            selectcolor=c["card_alt"],
            activebackground=c["card"],
            activeforeground=c["primary"],
            cursor="hand2",
            font=(FONT_FAMILY, 8, "bold"),
        )
        self.chk_consolidar.pack(side="left", padx=(0, 10))

        self.chk_sql = tk.Checkbutton(
            action_card,
            text="Exportar .sql auxiliar",
            variable=self.v_exportar_sql,
            bg=c["card"],
            fg=c["text"],
            selectcolor=c["card_alt"],
            activebackground=c["card"],
            activeforeground=c["primary"],
            cursor="hand2",
            font=(FONT_FAMILY, 8, "bold"),
        )
        self.chk_sql.pack(side="left", padx=(0, 14))

        prog_box = tk.Frame(action_card, bg=c["card"])
        prog_box.pack(side="left", fill="x", expand=True)

        prog_top = tk.Frame(prog_box, bg=c["card"])
        prog_top.pack(fill="x", pady=(0, 3))
        self.lbl_estado = tk.Label(
            prog_top,
            text="Listo para procesar",
            bg=c["card"],
            fg=c["text"],
            font=(FONT_FAMILY, 9, "bold"),
        )
        self.lbl_estado.pack(side="left")
        tk.Label(
            prog_top,
            textvariable=self.v_progreso_pct,
            bg=c["card"],
            fg=c["primary"],
            font=(FONT_FAMILY, 9, "bold"),
        ).pack(side="right")

        self.pb = ttk.Progressbar(
            prog_box,
            mode="determinate",
            style="Purple.Horizontal.TProgressbar",
        )
        self.pb.pack(fill="x")

        # Consola Log inferior
        log_card = self._card(f, padx=14, pady=10)
        log_card.pack(fill="both", expand=True)

        log_hdr = tk.Frame(log_card, bg=c["card"])
        log_hdr.pack(fill="x", pady=(0, 6))
        tk.Label(
            log_hdr,
            text="Consola de Ejecución y Validaciones QA",
            bg=c["card"],
            fg=c["text"],
            font=(FONT_FAMILY, 9, "bold"),
        ).pack(side="left")
        self._make_button(
            log_hdr,
            "Limpiar log",
            lambda: self.log.delete("1.0", "end"),
            kind="secondary",
            padx=8,
            pady=2,
        ).pack(side="right")

        log_body = tk.Frame(log_card, bg=c["log_bg"])
        log_body.pack(fill="both", expand=True)
        self.log = tk.Text(
            log_body,
            height=7,
            wrap="word",
            bg=c["log_bg"],
            fg=c["log_fg"],
            insertbackground="#FFFFFF",
            bd=0,
            padx=10,
            pady=8,
            font=(MONO_FAMILY, 9),
        )
        sbl = ttk.Scrollbar(log_body, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=sbl.set)
        self.log.pack(side="left", fill="both", expand=True)
        sbl.pack(side="right", fill="y")

    def _selector_carpetas_pdf(self, parent):
        c = self.colors
        block = tk.Frame(parent, bg=c["card"])
        block.pack(fill="x", pady=(4, 5))

        hdr = tk.Frame(block, bg=c["card"])
        hdr.pack(fill="x")
        tk.Label(
            hdr,
            text="📁 Carpetas PDFs finales por lote (opcional · vacío = Preliminar):",
            bg=c["card"],
            fg=c["text"],
            font=(FONT_FAMILY, 8, "bold"),
            anchor="w",
        ).pack(side="left")
        tk.Label(
            hdr,
            textvariable=self.v_pdf_resumen,
            bg=c["purple_soft"],
            fg=c["primary"],
            padx=7,
            pady=1,
            font=(FONT_FAMILY, 8, "bold"),
        ).pack(side="right")

        btn_bar = tk.Frame(block, bg=c["card"])
        btn_bar.pack(fill="x", pady=(3, 3))
        self._make_button(
            btn_bar,
            "📂 Elegir lotes de carpeta serie...",
            self._elegir_subcarpetas_serie,
            kind="primary",
            padx=10,
            pady=3,
        ).pack(side="left")
        self._make_button(
            btn_bar,
            "➕ Agregar carpeta",
            self._agregar_carpeta_pdf,
            kind="secondary",
            padx=9,
            pady=3,
        ).pack(side="left", padx=(5, 0))
        self._make_button(
            btn_bar,
            "✕ Quitar",
            self._quitar_carpeta_pdf,
            kind="secondary",
            padx=8,
            pady=3,
        ).pack(side="left", padx=(5, 0))
        self._make_button(
            btn_bar,
            "Limpiar",
            lambda: self._set_pdf_dirs([]),
            kind="secondary",
            padx=8,
            pady=3,
        ).pack(side="right")

        list_wrap = tk.Frame(block, bg=c["input_border"], padx=1, pady=1)
        list_wrap.pack(fill="x")
        self.lb_pdfs = tk.Listbox(
            list_wrap,
            selectmode="extended",
            height=3,
            bg=c["input_bg"],
            fg=c["input_fg"],
            selectbackground=c["primary"],
            selectforeground="#FFFFFF",
            activestyle="none",
            bd=0,
            highlightthickness=0,
            exportselection=False,
            font=(FONT_FAMILY, 8),
        )
        sb_p = ttk.Scrollbar(list_wrap, orient="vertical", command=self.lb_pdfs.yview)
        self.lb_pdfs.configure(yscrollcommand=sb_p.set)
        self.lb_pdfs.pack(side="left", fill="both", expand=True)
        sb_p.pack(side="right", fill="y")
        self._refresh_pdf_listbox()

    def _on_v_pdf_changed(self, *_):
        if self._syncing_pdf_var:
            return
        parsed = [os.path.normpath(str(p)) for p in core.split_pdf_roots(self.v_pdf.get())]
        self.pdf_dirs = parsed
        self._refresh_pdf_listbox()

    def _set_pdf_dirs(self, dirs: list[str], append: bool = False):
        combined = (list(self.pdf_dirs) + list(dirs)) if append else list(dirs)
        dedup: list[str] = []
        seen: set[str] = set()
        for raw in combined:
            if not raw or not str(raw).strip():
                continue
            norm_p = os.path.normpath(str(raw).strip())
            key = norm_p.lower() if os.name == "nt" else norm_p
            if key not in seen:
                seen.add(key)
                dedup.append(norm_p)
        self.pdf_dirs = dedup
        self._syncing_pdf_var = True
        try:
            self.v_pdf.set(";".join(self.pdf_dirs))
        finally:
            self._syncing_pdf_var = False
        self._refresh_pdf_listbox()

    def _refresh_pdf_listbox(self):
        n = len(self.pdf_dirs)
        self.v_pdf_resumen.set(
            f"{n} carpeta{'s' if n != 1 else ''} · Con CRC32"
            if n
            else "Opcional · Modo Preliminar (sin CRC)"
        )
        if not hasattr(self, "lb_pdfs"):
            return
        self.lb_pdfs.delete(0, "end")
        if not self.pdf_dirs:
            self.lb_pdfs.insert(
                "end",
                "  ℹ️ Sin carpetas PDF — Se validarán fechas/folios y estructura en Modo PRELIMINAR (sin SIZE/CRC32)",
            )
            self.lb_pdfs.itemconfig(0, fg=self.colors["muted"])
            return
        for path_str in self.pdf_dirs:
            base = os.path.basename(path_str.rstrip("/\\")) or path_str
            self.lb_pdfs.insert("end", f"📁 {base}   —   {path_str}")

    def _agregar_carpeta_pdf(self):
        init_dir = os.path.dirname(self.pdf_dirs[-1]) if self.pdf_dirs else APP_DIR
        elegida = filedialog.askdirectory(
            title="Seleccione una carpeta de PDFs (puede agregar varias)",
            initialdir=init_dir if os.path.isdir(init_dir) else APP_DIR,
        )
        if elegida:
            self._set_pdf_dirs([elegida], append=True)

    def _quitar_carpeta_pdf(self):
        if not self.pdf_dirs:
            return
        if hasattr(self, "lb_pdfs") and self.lb_pdfs.curselection():
            remove_idx = set(self.lb_pdfs.curselection())
            restantes = [p for i, p in enumerate(self.pdf_dirs) if i not in remove_idx]
        else:
            restantes = self.pdf_dirs[:-1]
        self._set_pdf_dirs(restantes, append=False)

    def _coincide_carpeta_con_lotes(self, folder_name: str, lotes_sel: list[dict]) -> bool:
        f_norm = core.norm(folder_name)
        f_short = core.norm(core.short_lote_name(folder_name))
        if not f_norm:
            return False
        for lote in lotes_sel:
            ln = core.norm(lote.get("lote_nombre", ""))
            ls = core.norm(core.short_lote_name(lote.get("lote_nombre", "")))
            targets = {x for x in (ln, ls) if x}
            if f_norm in targets or (f_short and f_short in targets):
                return True
        return False

    def _elegir_subcarpetas_serie(self):
        """Permite elegir una carpeta de Serie y marcar múltiples subcarpetas de Lotes de una sola vez."""
        init_dir = os.path.dirname(self.pdf_dirs[0]) if self.pdf_dirs else APP_DIR
        serie_dir = filedialog.askdirectory(
            title="Seleccione la carpeta de la Serie que contiene las carpetas de los Lotes",
            initialdir=init_dir if os.path.isdir(init_dir) else APP_DIR,
        )
        if not serie_dir:
            return
        self._mostrar_dialogo_subcarpetas(os.path.normpath(serie_dir))

    def _mostrar_dialogo_subcarpetas(self, serie_dir: str):
        c = self.colors
        try:
            entries = [
                os.path.join(serie_dir, name)
                for name in os.listdir(serie_dir)
                if os.path.isdir(os.path.join(serie_dir, name))
                and name not in {"$RECYCLE.BIN", "System Volume Information"}
            ]
        except OSError as exc:
            messagebox.showerror("Carpetas PDF", str(exc))
            return

        if not entries:
            # Si la carpeta elegida no tiene subcarpetas, se agrega directamente
            self._set_pdf_dirs([serie_dir], append=True)
            messagebox.showinfo(
                "Carpetas PDF",
                f"La carpeta seleccionada no contiene subcarpetas; se agregó directamente:\n{serie_dir}",
            )
            return

        subdirs = sorted(
            entries,
            key=lambda p: (core.num(os.path.basename(p), 999999), os.path.basename(p).lower()),
        )

        win = tk.Toplevel(self.root)
        win.title("Automatización Metadata · Seleccionar Lotes de Carpeta PDF")
        win.configure(bg=c["bg"])
        win.transient(self.root)
        win.grab_set()

        w, h = 680, 540
        x = self.root.winfo_rootx() + (self.root.winfo_width() - w) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - h) // 2
        win.geometry(f"{w}x{h}+{max(x, 30)}+{max(y, 30)}")

        hdr = tk.Frame(win, bg=c["banner"], padx=18, pady=12)
        hdr.pack(fill="x")
        tk.Label(
            hdr,
            text="Seleccionar Subcarpetas de Lotes PDF",
            bg=c["banner"],
            fg="#FFFFFF",
            font=(FONT_FAMILY, 12, "bold"),
            anchor="w",
        ).pack(fill="x")
        lbl_raiz = tk.Label(
            hdr,
            text=f"Serie: {serie_dir}",
            bg=c["banner"],
            fg=c["banner_sub"],
            font=(FONT_FAMILY, 8),
            anchor="w",
        )
        lbl_raiz.pack(fill="x", pady=(2, 0))

        body = tk.Frame(win, bg=c["card"], padx=16, pady=12, highlightbackground=c["border"], highlightthickness=1)
        body.pack(fill="both", expand=True, padx=14, pady=12)

        # Estado de carpetas marcadas en el diálogo
        existing_keys = {p.lower() if os.name == "nt" else p for p in self.pdf_dirs}
        checked: set[str] = {
            p for p in subdirs if (p.lower() if os.name == "nt" else p) in existing_keys
        }

        # Si ninguna estaba marcada aún y hay lotes seleccionados en el panel izquierdo, pre-marcar coincidencias
        source_lotes = getattr(self, "_visible_lotes", self.lotes)
        selected_lotes = [source_lotes[i] for i in self.lb_lotes.curselection() if i < len(source_lotes)]
        if not checked and selected_lotes:
            for p in subdirs:
                if self._coincide_carpeta_con_lotes(os.path.basename(p), selected_lotes):
                    checked.add(p)

        v_search = tk.StringVar()
        v_count = tk.StringVar()
        visible_paths: list[str] = []

        top_tools = tk.Frame(body, bg=c["card"])
        top_tools.pack(fill="x", pady=(0, 8))
        tk.Label(top_tools, text="🔍", bg=c["card"], fg=c["muted"], font=(FONT_FAMILY, 9)).pack(side="left")
        self._make_entry(top_tools, v_search, width=22).pack(side="left", padx=(4, 8), ipady=3, fill="x", expand=True)

        def refresh_list(*_):
            q = v_search.get().strip().lower()
            visible_paths.clear()
            lb_sub.delete(0, "end")
            for idx_item, p in enumerate(subdirs):
                name = os.path.basename(p)
                if q and q not in name.lower():
                    continue
                visible_paths.append(p)
                mark = "☑" if p in checked else "☐"
                lb_sub.insert("end", f"  {mark}   {name}")
                pos = len(visible_paths) - 1
                if p in checked:
                    lb_sub.itemconfig(pos, bg=c["purple_soft"], fg=c["primary"])
            v_count.set(f"{len(checked)} de {len(subdirs)} subcarpetas marcadas")

        def auto_marcar():
            cur_lotes = [source_lotes[i] for i in self.lb_lotes.curselection() if i < len(source_lotes)]
            if not cur_lotes:
                messagebox.showinfo(
                    "Auto-marcar",
                    "Primero seleccione uno o varios lotes en el panel izquierdo para marcar sus carpetas automáticamente.",
                    parent=win,
                )
                return
            matched = 0
            for p in subdirs:
                if self._coincide_carpeta_con_lotes(os.path.basename(p), cur_lotes):
                    checked.add(p)
                    matched += 1
            refresh_list()
            if matched == 0:
                messagebox.showinfo(
                    "Auto-marcar",
                    "No se encontraron subcarpetas con el mismo nombre de los lotes seleccionados; márquelas con un clic.",
                    parent=win,
                )

        def marcar_visibles():
            for p in visible_paths:
                checked.add(p)
            refresh_list()

        def desmarcar_todas():
            checked.clear()
            refresh_list()

        self._make_button(top_tools, "⚡ Auto-marcar lotes elegidos", auto_marcar, kind="secondary", padx=9, pady=4).pack(side="left", padx=2)
        self._make_button(top_tools, "Todas", marcar_visibles, kind="secondary", padx=8, pady=4).pack(side="left", padx=2)
        self._make_button(top_tools, "Ninguna", desmarcar_todas, kind="secondary", padx=8, pady=4).pack(side="left", padx=2)

        info_sub = tk.Frame(body, bg=c["card"])
        info_sub.pack(fill="x", pady=(0, 4))
        tk.Label(
            info_sub,
            text="Haz clic sobre cada carpeta de lote para marcarla o desmarcarla (solo se escanearán las marcadas):",
            bg=c["card"],
            fg=c["muted"],
            font=(FONT_FAMILY, 8),
        ).pack(side="left")
        tk.Label(info_sub, textvariable=v_count, bg=c["card"], fg=c["primary"], font=(FONT_FAMILY, 8, "bold")).pack(side="right")

        list_frame = tk.Frame(body, bg=c["input_border"], padx=1, pady=1)
        list_frame.pack(fill="both", expand=True)
        lb_sub = tk.Listbox(
            list_frame,
            selectmode="browse",
            bg=c["input_bg"],
            fg=c["input_fg"],
            selectbackground=c["secondary"],
            selectforeground=c["text"],
            activestyle="none",
            bd=0,
            highlightthickness=0,
            font=(FONT_FAMILY, 10),
        )
        sb_sub = ttk.Scrollbar(list_frame, orient="vertical", command=lb_sub.yview)
        lb_sub.configure(yscrollcommand=sb_sub.set)
        lb_sub.pack(side="left", fill="both", expand=True)
        sb_sub.pack(side="right", fill="y")

        def on_toggle_row(event):
            if not visible_paths:
                return
            idx = lb_sub.nearest(event.y)
            if 0 <= idx < len(visible_paths):
                target = visible_paths[idx]
                if target in checked:
                    checked.remove(target)
                else:
                    checked.add(target)
                yview = lb_sub.yview()
                refresh_list()
                lb_sub.yview_moveto(yview[0])

        lb_sub.bind("<ButtonRelease-1>", on_toggle_row)
        v_search.trace_add("write", refresh_list)
        refresh_list()

        footer = tk.Frame(win, bg=c["bg"], padx=14, pady=8)
        footer.pack(fill="x")

        def confirmar(append_mode: bool):
            ordered = [p for p in subdirs if p in checked]
            if not ordered:
                messagebox.showwarning("Carpetas PDF", "Marque al menos una subcarpeta de lote.", parent=win)
                return
            self._set_pdf_dirs(ordered, append=append_mode)
            win.destroy()

        def usar_raiz_completa():
            self._set_pdf_dirs([serie_dir], append=False)
            win.destroy()

        self._make_button(
            footer,
            "Usar carpeta raíz completa",
            usar_raiz_completa,
            kind="secondary",
            padx=10,
            pady=7,
        ).pack(side="left")

        self._make_button(
            footer,
            "Cancelar",
            win.destroy,
            kind="secondary",
            padx=12,
            pady=7,
        ).pack(side="right")
        self._make_button(
            footer,
            "➕ Añadir a la lista",
            lambda: confirmar(append_mode=True),
            kind="secondary",
            padx=12,
            pady=7,
        ).pack(side="right", padx=6)
        self._make_button(
            footer,
            "✓ Usar carpetas marcadas",
            lambda: confirmar(append_mode=False),
            kind="primary",
            padx=16,
            pady=7,
        ).pack(side="right")

    def _archivo_moderno(self, parent, label: str | tk.StringVar, var: tk.StringVar, kind: str, title: str):
        c = self.colors
        block = tk.Frame(parent, bg=c["card"])
        block.pack(fill="x", pady=3)
        lbl_kwargs = {"textvariable": label} if isinstance(label, tk.StringVar) else {"text": label}
        tk.Label(block, bg=c["card"], fg=c["text"], font=(FONT_FAMILY, 8, "bold"), anchor="w", **lbl_kwargs).pack(fill="x")
        row = tk.Frame(block, bg=c["card"])
        row.pack(fill="x", pady=(2, 0))
        self._make_entry(row, var).pack(side="left", fill="x", expand=True, ipady=4)
        cmd = self._buscar_archivo(var, kind, title)
        self._make_button(row, "Examinar", cmd, kind="secondary", padx=10, pady=4).pack(side="left", padx=(6, 0))

    def _buscar_archivo(self, var: tk.StringVar, kind: str, title: str):
        def cmd():
            if kind == "dir":
                value = filedialog.askdirectory(title=title)
            else:
                value = filedialog.askopenfilename(
                    title=title,
                    filetypes=[("Excel/CSV", "*.xlsx *.xlsm *.csv"), ("Todos", "*.*")],
                )
            if value:
                norm_val = os.path.normpath(value)
                var.set(norm_val)
                if var is self.v_plantilla:
                    self._plantilla_manual = True
                    self._actualizar_badge_plantilla()
        return cmd

    def _abrir_sql_dialog(self):
        """Muestra las consultas SQL reales para INDEXGO (4 pestañas) o INDEXAI (2 pestañas sin Archidhu)."""
        c = self.colors
        sel = self.cb_subserie.current() if hasattr(self, "cb_subserie") else -1
        if sel < 0 or sel >= len(self.subseries):
            messagebox.showwarning("SQL", "Seleccione una serie/subserie.")
            return

        sub = self.subseries[sel]
        id_sub = core.clean_id(sub.get("id_subserie", "")) or "10"
        source_lotes = getattr(self, "_visible_lotes", self.lotes)
        indices = list(self.lb_lotes.curselection()) if hasattr(self, "lb_lotes") else []
        chosen_lotes = [source_lotes[i] for i in indices if i < len(source_lotes)]
        if not chosen_lotes and source_lotes:
            chosen_lotes = [source_lotes[0]]

        lotes_csv = core.normalize_lotes([r.get("id_lote", 0) for r in chosen_lotes])
        if len(chosen_lotes) == 1:
            lote_resumen = f"Lote {lotes_csv} ({chosen_lotes[0].get('lote_nombre', '')})"
        else:
            lote_resumen = f"{len(chosen_lotes)} lotes seleccionados ({lotes_csv})"

        v_dlg_idx = tk.StringVar(value=self.v_index_source.get())

        win = tk.Toplevel(self.root)
        win.title("Automatización Metadata · Consultas SQL para DBeaver")
        win.geometry("1040x740")
        win.configure(bg=c["bg"])
        win.transient(self.root)
        win.grab_set()

        header = tk.Frame(win, bg=c["banner"], padx=18, pady=12)
        header.pack(fill="x")
        hdr_top = tk.Frame(header, bg=c["banner"])
        hdr_top.pack(fill="x")
        tk.Label(
            hdr_top,
            text="Consultas SQL listas para DBeaver",
            bg=c["banner"],
            fg="#FFFFFF",
            font=(FONT_FAMILY, 14, "bold"),
            anchor="w",
        ).pack(side="left")

        idx_box = tk.Frame(hdr_top, bg=c["banner"])
        idx_box.pack(side="right")
        dlg_idx_btns: dict[str, tk.Button] = {}

        detalle = f"{sub.get('serie', '')}  |  {sub.get('subserie', '')} (id_subserie={id_sub})  ·  {lote_resumen}"
        tk.Label(
            header,
            text=detalle,
            bg=c["banner"],
            fg=c["banner_sub"],
            font=(FONT_FAMILY, 9),
            anchor="w",
        ).pack(fill="x")
        v_subtitulo = tk.StringVar()
        tk.Label(
            header,
            textvariable=v_subtitulo,
            bg=c["banner"],
            fg=c["banner_sub"],
            font=(FONT_FAMILY, 8),
            anchor="w",
        ).pack(fill="x", pady=(2, 0))

        lote_row = tk.Frame(
            win,
            bg=c["card"],
            padx=16,
            pady=10,
            highlightbackground=c["border"],
            highlightthickness=1,
        )
        lote_row.pack(fill="x", padx=14, pady=(10, 6))
        tk.Label(
            lote_row,
            text="Lote(s) ID:",
            bg=c["card"],
            fg=c["text"],
            font=(FONT_FAMILY, 9, "bold"),
        ).pack(side="left")
        v_lote = tk.StringVar(value=lotes_csv)
        entry = tk.Entry(
            lote_row,
            textvariable=v_lote,
            width=22,
            bg=c["input_bg"],
            fg=c["input_fg"],
            insertbackground=c["input_fg"],
            relief="flat",
            highlightbackground=c["input_border"],
            highlightcolor=c["primary"],
            highlightthickness=1,
            font=(FONT_FAMILY, 10, "bold"),
        )
        entry.pack(side="left", padx=(8, 10), ipady=4)
        self._make_button(
            lote_row,
            "Aplicar lote(s)",
            lambda: aplicar(),
            kind="secondary",
            padx=12,
            pady=4,
        ).pack(side="left")
        btn_fuds = self._make_button(
            lote_row,
            "⚡ Rellenar IN (...) Archidhu desde Export",
            lambda: rellenar_fuds(),
            kind="secondary",
            padx=12,
            pady=4,
        )
        btn_fuds.pack(side="left", padx=(8, 0))

        status_var = tk.StringVar(value="")
        tk.Label(
            lote_row,
            textvariable=status_var,
            bg=c["card"],
            fg=c["success"],
            font=(FONT_FAMILY, 9, "bold"),
        ).pack(side="right")

        notebook = ttk.Notebook(win)
        notebook.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        texts: dict[str, tk.Text] = {}

        def _extract_auto_fuds() -> list[str]:
            if v_dlg_idx.get() == "INDEXAI":
                return []
            try:
                return core.extract_fuds_from_files(
                    id_sub,
                    chosen_lotes,
                    documento_path=self.v_doc.get() or None,
                    expediente_path=self.v_exp.get() or None,
                )
            except Exception:
                return []

        def rebuild_tabs():
            idx_src = core.normalize_index_source(v_dlg_idx.get())
            for k_btn, btn in dlg_idx_btns.items():
                active = k_btn == idx_src
                btn.configure(
                    bg="#FFFFFF" if active else c["banner_accent"],
                    fg=c["banner"] if active else "#FFFFFF",
                )
            if idx_src == "INDEXAI":
                v_subtitulo.set("Modo INDEXAI: FUD Individual nuevo (solo Expediente y Documento · no requiere Archidhu).")
                btn_fuds.pack_forget()
            else:
                v_subtitulo.set("Modo INDEXGO: soporta uno o varios lotes (ej. 32, 33) y rellenado automático de IN (...) para Archidhu.")
                if not btn_fuds.winfo_ismapped():
                    btn_fuds.pack(side="left", padx=(8, 0))

            for tab_id in notebook.tabs():
                notebook.forget(tab_id)
            texts.clear()

            auto_fuds = _extract_auto_fuds()
            cur_lotes = core.normalize_lotes(v_lote.get())
            templates = core.sql_templates_for(id_sub, cur_lotes, fuds=auto_fuds, index_source=idx_src)
            status_var.set(f"✓ {len(auto_fuds)} FUD(s) cargados en Archidhu" if auto_fuds else f"Origen activo: {idx_src}")

            for kind in core.sql_kinds_for(idx_src):
                tab = tk.Frame(notebook, bg=c["card"])
                notebook.add(tab, text=f"  {core.SQL_LABELS.get(kind, kind.title())}  ")
                body = tk.Frame(tab, bg=c["card"], padx=10, pady=10)
                body.pack(fill="both", expand=True)
                text = tk.Text(
                    body,
                    wrap="none",
                    bg=c["log_bg"],
                    fg=c["log_fg"],
                    insertbackground="#FFFFFF",
                    bd=0,
                    padx=10,
                    pady=8,
                    font=(MONO_FAMILY, 9),
                    undo=True,
                )
                yscroll = ttk.Scrollbar(body, orient="vertical", command=text.yview)
                xscroll = ttk.Scrollbar(body, orient="horizontal", command=text.xview)
                text.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
                text.grid(row=0, column=0, sticky="nsew")
                yscroll.grid(row=0, column=1, sticky="ns")
                xscroll.grid(row=1, column=0, sticky="ew")
                body.rowconfigure(0, weight=1)
                body.columnconfigure(0, weight=1)
                text.insert("1.0", templates.get(kind, ""))
                texts[kind] = text

                btn_row = tk.Frame(tab, bg=c["card"])
                btn_row.pack(fill="x", padx=10, pady=(0, 10))
                self._make_button(
                    btn_row,
                    "📋 Copiar consulta",
                    lambda k=kind: copiar(k),
                    kind="primary",
                    padx=14,
                    pady=5,
                ).pack(side="left")
                self._make_button(
                    btn_row,
                    "💾 Guardar plantilla",
                    lambda k=kind: guardar(k),
                    kind="secondary",
                    padx=12,
                    pady=5,
                ).pack(side="left", padx=(8, 0))

        for src_opt in ("INDEXGO", "INDEXAI"):
            b = tk.Button(
                idx_box,
                text=src_opt,
                command=lambda s=src_opt: (v_dlg_idx.set(s), rebuild_tabs()),
                bd=0,
                relief="flat",
                cursor="hand2",
                padx=10,
                pady=4,
                font=(FONT_FAMILY, 8, "bold"),
            )
            b.pack(side="left", padx=2)
            dlg_idx_btns[src_opt] = b

        def aplicar():
            raw_val = v_lote.get().strip()
            normalized = core.normalize_lotes(raw_val)
            if not raw_val or (normalized == "0" and "0" not in raw_val):
                messagebox.showwarning("SQL", "Indique uno o varios números de lote (ej. 56 o 32, 33).", parent=win)
                return
            v_lote.set(normalized)
            for kind_k, text in texts.items():
                if kind_k == "archidhu":
                    continue
                current = text.get("1.0", "end-1c")
                updated = core.apply_lote(current, normalized, id_subserie=id_sub)
                if updated != current:
                    text.delete("1.0", "end")
                    text.insert("1.0", updated)
            status_var.set(f"Lote(s) {normalized} aplicado(s)")

        def rellenar_fuds():
            if "archidhu" not in texts:
                return
            doc_p = self.v_doc.get().strip()
            exp_p = self.v_exp.get().strip()
            if (not doc_p or not os.path.isfile(doc_p)) and (not exp_p or not os.path.isfile(exp_p)):
                archivo = filedialog.askopenfilename(
                    title="Seleccione el Export DOCUMENTO o EXPEDIENTE para extraer los FUDs",
                    filetypes=[("Excel/CSV", "*.xlsx *.xlsm *.csv"), ("Todos", "*.*")],
                    parent=win,
                )
                if not archivo:
                    return
                doc_p = archivo

            ids_actuales = [int(x) for x in core.normalize_lotes(v_lote.get()).split(",") if x.strip().isdigit()]
            lotes_filtrar = [r for r in self.lotes if core.num(r.get("id_lote")) in set(ids_actuales)] or ids_actuales
            try:
                fuds = core.extract_fuds_from_files(
                    id_sub,
                    lotes_filtrar,
                    documento_path=doc_p or None,
                    expediente_path=exp_p or None,
                )
            except Exception as exc:
                messagebox.showerror("SQL Archidhu", str(exc), parent=win)
                return

            if not fuds:
                messagebox.showinfo(
                    "SQL Archidhu",
                    "No se encontraron números de expediente/FUD para los lotes indicados en ese archivo.",
                    parent=win,
                )
                return

            arch_widget = texts["archidhu"]
            updated_arch = core.apply_fuds(arch_widget.get("1.0", "end-1c"), fuds)
            arch_widget.delete("1.0", "end")
            arch_widget.insert("1.0", updated_arch)
            notebook.select(list(texts.keys()).index("archidhu"))
            status_var.set(f"✓ {len(fuds)} FUD(s) insertados en Archidhu")

        def copiar(kind: str):
            contenido = texts[kind].get("1.0", "end-1c").strip()
            if not contenido:
                return
            self.root.clipboard_clear()
            self.root.clipboard_append(contenido)
            self.root.update_idletasks()
            status_var.set(f"Copiado: {core.SQL_LABELS.get(kind, kind)}")
            self._add_activity(
                "success",
                f"Consulta SQL ({v_dlg_idx.get()} · {core.SQL_LABELS.get(kind, kind)}) copiada",
            )

        def guardar(kind: str):
            contenido = texts[kind].get("1.0", "end-1c").strip()
            if not contenido:
                return
            try:
                ruta = core.save_sql_template(id_sub, kind, contenido, index_source=v_dlg_idx.get())
            except Exception as exc:
                messagebox.showerror(
                    "SQL",
                    f"No se pudo guardar la plantilla:\n{exc}",
                    parent=win,
                )
                return
            status_var.set(f"Plantilla guardada ({v_dlg_idx.get()} · {core.SQL_LABELS.get(kind, kind)})")
            self._add_activity(
                "success",
                f"Plantilla SQL guardada en {os.path.basename(str(ruta))}",
            )

        def copiar_todo():
            partes = []
            for kind, widget in texts.items():
                partes.append(
                    f"-- ===== {core.SQL_LABELS.get(kind, kind).upper()} =====\n"
                    f"{widget.get('1.0', 'end-1c').strip()}"
                )
            self.root.clipboard_clear()
            self.root.clipboard_append("\n\n".join(partes))
            self.root.update_idletasks()
            status_var.set("Copiado: todas las consultas")

        rebuild_tabs()

        footer = tk.Frame(win, bg=c["bg"], padx=14, pady=10)
        footer.pack(fill="x")
        self._make_button(
            footer,
            "📋 Copiar todo",
            copiar_todo,
            kind="primary",
            padx=16,
            pady=7,
        ).pack(side="left")
        self._make_button(
            footer,
            "Cerrar",
            win.destroy,
            kind="secondary",
            padx=16,
            pady=7,
        ).pack(side="right")

    def _actualizar_badge_plantilla(self):
        nombre = os.path.basename(self.v_plantilla.get() or "GENERICA.xlsx")
        prefijo = "Manual" if self._plantilla_manual else "Auto"
        self.v_plantilla_modo.set(f"{prefijo}: {nombre}")

    def _refresh_index_buttons(self):
        c = self.colors
        cur = core.normalize_index_source(self.v_index_source.get())
        for key, btn in self._index_btns.items():
            active = key == cur
            btn.configure(
                bg=c["primary"] if active else c["secondary"],
                fg="#FFFFFF" if active else c["secondary_text"],
                activebackground=c["primary_hover"] if active else c["secondary_hover"],
                activeforeground="#FFFFFF" if active else c["secondary_text"],
            )
        if cur == "INDEXAI":
            self.v_archidhu_label.set("🔗 Data Archidhu (no requerido en INDEXAI — no es inserción):")
        else:
            self.v_archidhu_label.set("🔗 Data Archidhu (opcional para cruce):")

    def _set_index_source(self, source: str):
        self.v_index_source.set(core.normalize_index_source(source))
        self._refresh_index_buttons()
        if not self._plantilla_manual:
            self._sync_auto_template_preview()

    def _refresh_fud_filter_styles(self):
        c = self.colors
        current = self.v_modo_fud.get()
        is_fud = False
        if hasattr(self, "cb_subserie") and 0 <= self.cb_subserie.current() < len(self.subseries):
            is_fud = core.clean_id(self.subseries[self.cb_subserie.current()]["id_subserie"]) == "10"

        n_all = len(self.lotes)
        n_ins = sum(1 for r in self.lotes if core.is_insercion_name(r.get("lote_nombre", "")))
        n_new = n_all - n_ins
        labels = (
            {
                "todos": f"⭐ Todos FUD ({n_all})",
                "inserciones": f"📥 FUD Inserciones ({n_ins})",
                "nuevos": f"🆕 FUD Nuevos ({n_new})",
            }
            if is_fud
            else {
                "todos": f"Todos ({n_all})",
                "inserciones": f"Inserciones ({n_ins})",
                "nuevos": f"Nuevos ({n_new})",
            }
        )
        for key, btn in self._fud_filter_btns.items():
            active = key == current
            btn.configure(
                text=labels[key],
                bg=c["primary"] if active else c["secondary"],
                fg="#FFFFFF" if active else c["secondary_text"],
                activebackground=c["primary_hover"] if active else c["secondary_hover"],
                activeforeground="#FFFFFF" if active else c["secondary_text"],
            )

    def _set_modo_fud(self, modo: str):
        self.v_modo_fud.set(modo)
        self._refresh_fud_filter_styles()
        self._filtrar_listbox_lotes()
        if not self._plantilla_manual:
            self._sync_auto_template_preview()

    def _sync_auto_template_preview(self):
        if self._plantilla_manual:
            self._actualizar_badge_plantilla()
            return
        sel = self.cb_subserie.current() if hasattr(self, "cb_subserie") else -1
        if not (0 <= sel < len(self.subseries)):
            return
        id_sub = core.clean_id(self.subseries[sel]["id_subserie"])
        source_lotes = getattr(self, "_visible_lotes", self.lotes)
        chosen_indices = list(self.lb_lotes.curselection()) if hasattr(self, "lb_lotes") else []
        ref_lote = (
            source_lotes[chosen_indices[0]]
            if chosen_indices and chosen_indices[0] < len(source_lotes)
            else (source_lotes[0] if source_lotes else (self.lotes[0] if self.lotes else None))
        )
        modo = self.v_modo_fud.get()
        force_ins = True if modo == "inserciones" else (False if modo == "nuevos" else None)
        idx_src = core.normalize_index_source(self.v_index_source.get())
        if ref_lote is not None:
            ruta_auto = str(
                core.load_settings().template_for(
                    id_sub,
                    ref_lote.get("id_lote", 0),
                    lote_nombre=str(ref_lote.get("lote_nombre", "")),
                    force_insercion=force_ins if not chosen_indices else None,
                    index_source=idx_src,
                )
            )
        else:
            ruta_auto = str(
                core.load_settings().template_for(id_sub, 0, force_insercion=force_ins, index_source=idx_src)
            )
        if os.path.exists(ruta_auto):
            self.v_plantilla.set(os.path.normpath(ruta_auto))
        self._actualizar_badge_plantilla()

    def _restablecer_plantilla_auto(self):
        self._plantilla_manual = False
        self._sync_auto_template_preview()

    def _limpiar_formulario(self):
        if self.running:
            return
        self.v_exp.set("")
        self.v_doc.set("")
        self._set_pdf_dirs([])
        self.v_archidhu.set("")
        self._limpiar_seleccion_lotes()
        self._restablecer_plantilla_auto()
        self.pb.configure(value=0)
        self.v_progreso_pct.set("0%")
        self.lbl_estado.configure(text="Campos limpiados")

    def _seleccionar_todos_lotes(self):
        self.lb_lotes.select_set(0, "end")
        self._actualizar_conteo_lotes()

    def _limpiar_seleccion_lotes(self):
        self.lb_lotes.selection_clear(0, "end")
        self._actualizar_conteo_lotes()

    def _actualizar_conteo_lotes(self, *_):
        n = len(self.lb_lotes.curselection())
        self.v_lotes_sel.set(f"{n} lote{'s' if n != 1 else ''} seleccionado{'s' if n != 1 else ''}")
        if n > 0 and not self._plantilla_manual:
            self._sync_auto_template_preview()

    def _selected_lote_ids(self) -> set[str]:
        if not hasattr(self, "lb_lotes") or not hasattr(self, "_visible_lotes"):
            return set()
        return {
            core.clean_id(self._visible_lotes[i].get("id_lote"))
            for i in self.lb_lotes.curselection()
            if i < len(self._visible_lotes)
        }

    def _restore_selected_lotes(self, ids: set[str]):
        if not ids or not hasattr(self, "_visible_lotes"):
            return
        for idx, r in enumerate(self._visible_lotes):
            if core.clean_id(r.get("id_lote")) in ids:
                self.lb_lotes.selection_set(idx)
        self._actualizar_conteo_lotes()

    def _buscar_catalogo(self):
        p = filedialog.askopenfilename(title="Seleccione catalogo.xlsx", filetypes=[("Excel", "*.xlsx")])
        if p:
            self.v_catalogo.set(os.path.normpath(p))
            self.catalog = core.load_catalog(p)
            self._llenar_subseries()
            self._poblar_tabla_reglas()
            self._add_activity("info", f"Catálogo cargado: {os.path.basename(p)}")

    def _actualizar_catalogo(self):
        try:
            dest = build_catalog.build(self.v_catalogo.get())
            self.catalog = core.load_catalog(dest)
            self._llenar_subseries()
            self._poblar_tabla_reglas()
            self._add_activity("success", "Catálogo reconstruido desde fuentes METAS")
            messagebox.showinfo("Catálogo", f"Catálogo actualizado:\n{dest}")
        except Exception as e:
            messagebox.showerror("Catálogo", str(e))

    @staticmethod
    def _subserie_priority(item: dict) -> tuple[int, str, str]:
        id_sub = item.get("id_subserie", "")
        if id_sub == "10":
            rank = 0  # Prioridad máxima: FUD INDIVIDUALES
        elif id_sub == "3":
            rank = 1  # SRI REPARACIONES
        elif id_sub == "9":
            rank = 2  # ORDENES DE PAGO
        else:
            rank = 3
        return (rank, item.get("serie", ""), item.get("subserie", ""))

    def _llenar_subseries(self, preserve_index: int = 0, preserve_manual: bool = False):
        df = self.catalog
        if "id_subserie" not in df.columns:
            return
        items = []
        seen = set()
        for _, r in df.iterrows():
            id_sub_clean = core.clean_id(r.get("id_subserie", ""))
            key = (str(r.get("serie_nombre", "")), str(r.get("subserie_nombre", "")), id_sub_clean)
            if key in seen:
                continue
            seen.add(key)
            items.append({"serie": key[0], "subserie": key[1], "id_subserie": key[2]})
        self.subseries = sorted(items, key=self._subserie_priority)
        self.cb_subserie["values"] = [
            f"⭐ {x['serie']}  |  {x['subserie']}" if x["id_subserie"] == "10" else f"{x['serie']}  |  {x['subserie']}"
            for x in self.subseries
        ]
        if self.subseries:
            idx = preserve_index if 0 <= preserve_index < len(self.subseries) else 0
            self.cb_subserie.current(idx)
            self._on_subserie(preserve_manual=preserve_manual)

    def _on_subserie(self, *_, preserve_manual: bool = False):
        sel = self.cb_subserie.current()
        if sel < 0 or sel >= len(self.subseries):
            return
        id_sub = core.clean_id(self.subseries[sel]["id_subserie"])
        df = self.catalog[self.catalog["id_subserie"].map(core.clean_id) == id_sub]
        # En FUD Individuales ordenamos primero Inserciones (mayor frecuencia de envío) y luego Nuevos
        records = df.to_dict("records")
        if id_sub == "10":
            records.sort(
                key=lambda r: (
                    0 if core.is_insercion_name(r.get("lote_nombre", "")) else 1,
                    core.num(r.get("id_lote", 0)),
                )
            )
        self.lotes = records
        self.v_modo_fud.set("todos")
        self._refresh_fud_filter_styles()
        self._filtrar_listbox_lotes()

        if not preserve_manual:
            self._plantilla_manual = False
            self._sync_auto_template_preview()
        else:
            self._actualizar_badge_plantilla()

    def _filtrar_listbox_lotes(self):
        if not hasattr(self, "lb_lotes"):
            return
        q = self.v_buscar_lote.get().strip().lower()
        modo = self.v_modo_fud.get()
        self._visible_lotes = []
        self.lb_lotes.delete(0, "end")
        for r in self.lotes:
            es_ins = core.is_insercion_name(r.get("lote_nombre", ""))
            if modo == "inserciones" and not es_ins:
                continue
            if modo == "nuevos" and es_ins:
                continue
            id_sub = core.clean_id(r.get("id_subserie", ""))
            etiqueta_tipo = ("  [Inserción]" if es_ins else "  [Nuevo]") if id_sub == "10" else ""
            texto = f"{r.get('id_lote')}  -  {r.get('lote_nombre')}{etiqueta_tipo}"
            if not q or q in texto.lower():
                self._visible_lotes.append(r)
                self.lb_lotes.insert("end", texto)
        self._refresh_fud_filter_styles()
        self._actualizar_conteo_lotes()

    def _plantilla_para(self, lote: dict) -> str:
        """Usa la plantilla manual si el usuario la eligió; si no, resuelve automáticamente por subserie, modalidad y lote."""
        seleccionada = self.v_plantilla.get()
        if self._plantilla_manual and seleccionada and os.path.exists(seleccionada):
            return seleccionada
        id_sub = core.clean_id(lote.get("id_subserie", ""))
        id_lote = core.clean_id(lote.get("id_lote", "")) or "0"
        lote_nombre = str(lote.get("lote_nombre", ""))
        if not id_sub:
            return seleccionada
        idx_src = core.normalize_index_source(self.v_index_source.get())
        ruta = str(
            core.load_settings().template_for(
                id_sub,
                id_lote,
                lote_nombre=lote_nombre,
                index_source=idx_src,
            )
        )
        return os.path.normpath(ruta) if os.path.exists(ruta) else seleccionada

    def _detectar_lotes_desde_export(self, exp_path: str) -> list[dict]:
        """En modo INDEXAI permite detectar lotes directamente desde el Excel de EXPEDIENTE."""
        sel = self.cb_subserie.current() if hasattr(self, "cb_subserie") else 0
        id_sub = core.clean_id(self.subseries[sel]["id_subserie"]) if 0 <= sel < len(self.subseries) else "10"
        try:
            settings = core.load_settings()
            df = core.read_table(exp_path, required=set(sum(settings.alias_entrada.values(), [])))
            res = core.ColumnResolver(df, settings.alias_entrada)
            detected: list[dict] = []
            seen: set[tuple[int, str]] = set()
            has_id = res.has("id_lote")
            has_name = res.has("lote")
            id_s = res.series("id_lote") if has_id else None
            name_s = res.series("lote") if has_name else None
            for i in range(len(df)):
                lname = str(name_s.iloc[i]).strip() if name_s is not None else ""
                lid = core.num(id_s.iloc[i], 0) if id_s is not None else core.num(lname, 0)
                if not lid and not lname:
                    continue
                key = (lid, lname)
                if key in seen:
                    continue
                seen.add(key)
                detected.append(
                    {
                        "id_lote": lid or len(detected) + 1,
                        "lote_nombre": lname or f"LOTE {lid}",
                        "id_subserie": id_sub,
                    }
                )
            return detected
        except Exception:
            return []

    def _generar(self):
        if self.running:
            return
        source_lotes = getattr(self, "_visible_lotes", self.lotes)
        lotes = [source_lotes[i] for i in self.lb_lotes.curselection() if i < len(source_lotes)]
        idx_src = core.normalize_index_source(self.v_index_source.get())
        if not lotes and idx_src == "INDEXAI" and self.v_exp.get() and os.path.isfile(self.v_exp.get()):
            lotes = self._detectar_lotes_desde_export(self.v_exp.get())
        if not lotes:
            messagebox.showwarning("Validación", "Seleccione al menos un lote de la lista.")
            return
        for label, var in [
            ("Export de expedientes", self.v_exp),
            ("Export de documentos", self.v_doc),
            ("Plantilla", self.v_plantilla),
        ]:
            if not var.get() or not os.path.exists(var.get()):
                messagebox.showwarning("Validación", f"No existe {label}:\n{var.get()}")
                return
        pdf_folders = list(self.pdf_dirs) or [str(p) for p in core.split_pdf_roots(self.v_pdf.get())]
        for pdir in pdf_folders:
            if not os.path.isdir(pdir):
                messagebox.showwarning("Validación", f"No existe la carpeta de PDFs:\n{pdir}")
                return
        if not self.v_salida.get():
            messagebox.showwarning("Validación", "Indique una carpeta de salida.")
            return
        os.makedirs(self.v_salida.get(), exist_ok=True)

        es_preliminar = len(pdf_folders) == 0
        self.running = True
        self.btn_generar.configure(state="disabled")
        self.total_steps = max(len(lotes) * 3, 1)
        self.current_steps = 0
        self.pb.configure(maximum=self.total_steps, value=0)
        self.v_progreso_pct.set("0%")
        estado_msg = (
            f"Validando preliminar {len(lotes)} lote(s) (sin CRC)..."
            if es_preliminar
            else f"Procesando {len(lotes)} lote(s) con CRC32..."
        )
        self.lbl_estado.configure(text=estado_msg)
        t = threading.Thread(target=self._trabajar, args=(lotes, pdf_folders), daemon=True)
        t.start()

    def _nombre_consolidado(self, lotes: list[dict], preliminar: bool = False) -> str:
        ids = [int(float(str(l.get("id_lote")))) for l in lotes]
        rango = f"{ids[0]}" if len(ids) == 1 else f"{min(ids)}_{max(ids)}"
        pref = "METADATA_PRELIMINAR" if preliminar else "METADATA"
        subs = {core.clean_id(l.get("id_subserie", "")) for l in lotes}
        idx_src = core.normalize_index_source(self.v_index_source.get())
        if subs == {"10"}:
            if idx_src == "INDEXAI":
                return f"{pref}_FUD_INDIVIDUAL_INDEXAI_LOTE_{rango}.xlsx"
            all_ins = all(core.is_insercion_name(l.get("lote_nombre", "")) for l in lotes)
            all_new = all(not core.is_insercion_name(l.get("lote_nombre", "")) for l in lotes)
            if all_ins:
                return f"{pref}_FUD_INDIVIDUAL_INSERCIONES_LOTE_{rango}.xlsx"
            if all_new:
                return f"{pref}_FUD_INDIVIDUAL_NUEVOS_LOTE_{rango}.xlsx"
        return f"{pref}_CONSOLIDADO_LOTE_{rango}.xlsx"

    def _trabajar(self, lotes: list[dict], pdf_folders: list[str] | None = None):
        try:
            generados = []
            raw_results = []
            fallidos: list[str] = []
            self._fallidos_ultima_corrida = []
            active_pdfs = list(pdf_folders) if pdf_folders is not None else list(self.pdf_dirs)
            es_preliminar = len(active_pdfs) == 0
            idx_src = core.normalize_index_source(self.v_index_source.get())
            exportar_sql = bool(self.v_exportar_sql.get()) and idx_src != "INDEXAI"
            consolidar_salida = bool(self.v_consolidar.get() and len(lotes) > 1)
            cons_name = self._nombre_consolidado(lotes, preliminar=es_preliminar) if consolidar_salida else ""

            if es_preliminar:
                archivos_txt = "Metadata, Observaciones y SQL auxiliar" if exportar_sql else "únicamente los 2 archivos (Metadata + Observaciones)"
                self.q.put(
                    (
                        "log",
                        f"ℹ️ MODO PRELIMINAR [{idx_src}]: Sin carpetas PDF seleccionadas. Se generarán {archivos_txt} sin SIZE/CRC32.",
                    )
                )
            # Instancia única de MetadataGenerator: comparte en caché exports DBeaver, Archidhu, catálogo y PDFs/CRC32
            generator = core.MetadataGenerator(
                settings=core.load_settings(),
                log=lambda msg: self.q.put(("log", msg)),
            )
            for lote in lotes:
                try:
                    id_lote = int(float(str(lote.get("id_lote"))))
                except (TypeError, ValueError):
                    fallidos.append(f"Lote con ID inválido: {lote.get('id_lote')!r}")
                    continue
                plantilla = self._plantilla_para(lote)
                pref_lote = "METADATA_PRELIMINAR_LOTE" if es_preliminar else "METADATA_LOTE"
                salida_individual = os.path.join(
                    self.v_salida.get(),
                    f"{pref_lote}_{id_lote}.xlsx",
                )
                modo_tag = "PRELIMINAR SIN CRC" if es_preliminar else "FINAL CON CRC32"
                self.q.put(
                    (
                        "log",
                        f"=== Lote {id_lote} ({lote.get('lote_nombre')}) [{modo_tag}] | Plantilla: {os.path.basename(plantilla)} ===",
                    )
                )
                sub_hint = core.num(lote.get("id_subserie"), 10)
                req = core.GenerationRequest(
                    expediente_path=self.v_exp.get(),
                    documento_path=self.v_doc.get(),
                    id_lote=id_lote,
                    pdf_root=active_pdfs if active_pdfs else None,
                    template_path=plantilla,
                    output_path=salida_individual,
                    archidhu_path=(None if idx_src == "INDEXAI" else (self.v_archidhu.get() or None)),
                    catalog_path=self.v_catalogo.get(),
                    write_files=not consolidar_salida,
                    write_sql=exportar_sql,
                    index_source=idx_src,
                    id_subserie_hint=sub_hint,
                    lote_nombre_override=str(lote.get("lote_nombre", "")) if idx_src == "INDEXAI" else "",
                )
                try:
                    result_obj = generator.generate(req)
                except Exception as exc:
                    fallidos.append(f"Lote {id_lote}: {exc}")
                    self.q.put(("log", f"✗ Lote {id_lote} falló: {exc}"))
                    self.q.put(("step", 3))
                    continue
                raw_results.append(result_obj)
                stats_dict = result_obj.stats.to_dict()
                if consolidar_salida and cons_name:
                    stats_dict["metadata"] = cons_name
                dashboard.upsert(stats_dict)
                self.q.put(("step", 3))

                res = {
                    "metadata": str(result_obj.metadata_path),
                    "qa": str(result_obj.qa_path),
                    "sql": str(result_obj.sql_path) if result_obj.sql_path else "",
                    "stats": stats_dict,
                    "preliminar": es_preliminar,
                }
                generados.append(res)
                if not consolidar_salida:
                    sql_line = f"\n  SQL auxiliar: {res['sql']}" if res["sql"] else ""
                    self.q.put(
                        (
                            "log",
                            f"✓ Metadata: {res['metadata']}\n  Observaciones: {res['qa']}{sql_line}\n",
                        )
                    )

            if consolidar_salida and raw_results:
                cons_out = os.path.join(self.v_salida.get(), cons_name)
                tpl_override = self.v_plantilla.get() if self._plantilla_manual else None
                self.q.put(("log", f"=== Consolidando {len(raw_results)} lotes en archivos finales ==="))
                cons_obj = generator.consolidate(
                    raw_results,
                    cons_out,
                    template_path=tpl_override,
                    write_sql=exportar_sql,
                )
                cons_sql_line = (
                    f"★ 3) SQL auxiliar: {cons_obj.sql_path}\n" if cons_obj.sql_path else ""
                )
                self.q.put(
                    (
                        "log",
                        f"★ 1) Metadata cruzada: {cons_obj.metadata_path}\n"
                        f"★ 2) Observaciones QA: {cons_obj.qa_path}\n"
                        f"{cons_sql_line}",
                    )
                )
                generados.append(
                    {
                        "metadata": str(cons_obj.metadata_path),
                        "qa": str(cons_obj.qa_path),
                        "sql": str(cons_obj.sql_path) if cons_obj.sql_path else "",
                        "stats": cons_obj.stats.to_dict(),
                        "preliminar": es_preliminar,
                        "es_consolidado": True,
                    }
                )
            self._fallidos_ultima_corrida = fallidos
            if fallidos:
                resumen = " | ".join(fallidos)
                self.q.put(("log", f"Proceso terminado con {len(fallidos)} error(es): {resumen}"))
                if not generados:
                    self.q.put(("error", resumen))
                    return
            self.q.put(("done", generados))
        except Exception:
            self.q.put(("error", traceback.format_exc()))

    def _poll(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "log":
                    self.log.insert("end", str(payload) + "\n")
                    self.log.see("end")
                elif kind == "step":
                    self.current_steps += int(payload)
                    self.pb.configure(value=self.current_steps)
                    pct = min(100, round((self.current_steps / self.total_steps) * 100))
                    self.v_progreso_pct.set(f"{pct}%")
                elif kind == "done":
                    self.running = False
                    self.btn_generar.configure(state="normal")
                    self.v_progreso_pct.set("100%")
                    base_lotes = [g for g in payload if not g.get("es_consolidado")]
                    cons_items = [g for g in payload if g.get("es_consolidado")]
                    written_items = cons_items if cons_items else base_lotes
                    n_lotes = len(base_lotes)
                    n_archivos = sum(2 + (1 if g.get("sql") else 0) for g in written_items)
                    fallidos = list(getattr(self, "_fallidos_ultima_corrida", []))
                    sufijo = f" · {len(fallidos)} fallido(s)" if fallidos else ""
                    self.lbl_estado.configure(
                        text=f"Completado: {n_lotes} lote(s) · {n_archivos} archivos generados{sufijo}"
                    )
                    self._add_activity(
                        "warn" if fallidos else "success",
                        f"Metadata generada ({n_lotes} lote(s) · {n_archivos} archivos){sufijo}",
                    )
                    self._cargar_dashboard()
                    self._refresh_home_metrics()
                    self._mostrar_modal_exito(payload)
                elif kind == "error":
                    self.running = False
                    self.btn_generar.configure(state="normal")
                    self.lbl_estado.configure(text="Error en el proceso")
                    self.log.insert("end", payload + "\n")
                    self.log.see("end")
                    self._add_activity("warn", "Error durante generación (revisar consola)")
                    messagebox.showerror("Error", "Ocurrió un error. Revisa la consola de ejecución para ver el detalle.")
        except queue.Empty:
            pass
        self.root.after(200, self._poll)

    # Modal minimalista estilo "Proceso Completado"
    def _mostrar_modal_exito(self, generados: list[dict]):
        c = self.colors
        fallidos = list(getattr(self, "_fallidos_ultima_corrida", []))
        win = tk.Toplevel(self.root)
        win.title("Automatización Metadata · Proceso Completado")
        win.configure(bg=c["card"])
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()

        w, h = 420, 330 + (72 if fallidos else 0)
        x = self.root.winfo_rootx() + (self.root.winfo_width() - w) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - h) // 2
        win.geometry(f"{w}x{h}+{max(x, 40)}+{max(y, 40)}")

        body = tk.Frame(win, bg=c["card"], padx=28, pady=24)
        body.pack(fill="both", expand=True)

        cv = tk.Canvas(body, width=82, height=82, bg=c["card"], highlightthickness=0)
        cv.pack(pady=(4, 12))
        cv.create_oval(4, 4, 78, 78, fill=c["success"], outline="")
        cv.create_line(24, 43, 36, 55, 58, 29, fill="#FFFFFF", width=5, capstyle="round", joinstyle="round")

        es_prelim = any(g.get("preliminar") or g.get("stats", {}).get("preliminar") for g in generados)
        titulo_modal = "Preliminar Completado (Sin CRC)" if es_prelim else "Proceso Completado (Con CRC32)"
        tk.Label(
            body,
            text=titulo_modal,
            bg=c["card"],
            fg=c["text"],
            font=(FONT_FAMILY, 15, "bold"),
        ).pack()

        base_items = [g for g in generados if not g.get("es_consolidado")]
        has_cons = any(g.get("es_consolidado") for g in generados)
        total_exp = sum(int(g["stats"].get("expedientes", 0)) for g in base_items)
        extra_txt = " + 1 libro consolidado" if has_cons else ""
        hay_sql = any(g.get("sql") for g in generados)
        sql_txt = " Incluye el SQL auxiliar de verificación." if hay_sql else ""
        archivos_prelim = "Metadata, Observaciones y SQL auxiliar" if hay_sql else "únicamente 2 archivos (Metadata + Observaciones)"
        detalle_modal = (
            f"Validación preliminar de {len(base_items)} lote(s){extra_txt} ({total_exp:,} expedientes). "
            f"Se generaron {archivos_prelim}, sin SIZE/CRC32. Cuando valide las observaciones, agregue las carpetas PDF para calcular SIZE y CRC32."
            if es_prelim
            else f"Se procesaron {len(base_items)} lote(s){extra_txt} ({total_exp:,} expedientes) con SIZE y CRC32 finales.{sql_txt}"
        )
        tk.Label(
            body,
            text=detalle_modal,
            bg=c["card"],
            fg=c["muted"],
            font=(FONT_FAMILY, 9),
            wraplength=370,
        ).pack(pady=(6, 16))

        if fallidos:
            resumen_fallos = "\n".join(fallidos[:3])
            if len(fallidos) > 3:
                resumen_fallos += f"\n… y {len(fallidos) - 3} más (ver consola)"
            tk.Label(
                body,
                text=f"⚠ {len(fallidos)} lote(s) con error:\n{resumen_fallos}",
                bg=c["card"],
                fg=c["warning"],
                font=(FONT_FAMILY, 8),
                wraplength=370,
                justify="left",
            ).pack(pady=(0, 8))

        btns = tk.Frame(body, bg=c["card"])
        btns.pack()
        self._make_button(
            btns,
            "📂 Abrir salida",
            lambda: self._abrir_ruta(self.v_salida.get()),
            kind="secondary",
            padx=14,
            pady=8,
        ).pack(side="left", padx=6)
        self._make_button(
            btns,
            "✓  Aceptar",
            win.destroy,
            kind="success",
            padx=22,
            pady=8,
        ).pack(side="left", padx=6)

    def _abrir_ruta(self, ruta: str):
        if not ruta or not os.path.exists(ruta):
            return
        try:
            os.startfile(ruta)  # type: ignore[attr-defined]
        except AttributeError:
            messagebox.showinfo("Ruta de salida", ruta)

    # ------------------------------------------------------------------
    # Página 3: SEGUIMIENTO (Tabla Moderna con Búsqueda y Filtros)
    # ------------------------------------------------------------------
    def _build_dashboard(self):
        c = self.colors
        f = self.tab_dash
        self._dash_df_cache = None

        # Barra superior de búsqueda y acciones
        bar = self._card(f, padx=14, pady=12)
        bar.pack(fill="x", pady=(0, 12))

        search_wrap = tk.Frame(bar, bg=c["input_bg"], highlightbackground=c["input_border"], highlightthickness=1, padx=8, pady=2)
        search_wrap.pack(side="left")
        tk.Label(search_wrap, text="🔍", bg=c["input_bg"], fg=c["muted"], font=(FONT_FAMILY, 9)).pack(side="left")
        ent_s = tk.Entry(
            search_wrap,
            textvariable=self.v_buscar_dash,
            width=34,
            bg=c["input_bg"],
            fg=c["input_fg"],
            insertbackground=c["input_fg"],
            bd=0,
            font=(FONT_FAMILY, 9),
        )
        ent_s.pack(side="left", padx=6, ipady=4)

        tk.Label(bar, text="Subserie:", bg=c["card"], fg=c["muted"], font=(FONT_FAMILY, 9, "bold")).pack(side="left", padx=(14, 6))
        self.cb_filtro_dash = ttk.Combobox(
            bar,
            textvariable=self.v_filtro_subserie,
            state="readonly",
            width=26,
            style="Purple.TCombobox",
            values=["Todas"],
        )
        self.cb_filtro_dash.pack(side="left")
        self.cb_filtro_dash.bind("<<ComboboxSelected>>", lambda _e: self._filtrar_dashboard())

        actions = tk.Frame(bar, bg=c["card"])
        actions.pack(side="right")
        self._make_button(actions, "↻ Actualizar", self._cargar_dashboard, kind="secondary", padx=12, pady=6).pack(side="left", padx=3)
        self._make_button(actions, "✎ Editar celda", self._editar_celda, kind="secondary", padx=12, pady=6).pack(side="left", padx=3)
        self._make_button(actions, "📊 Abrir Excel", self._abrir_dashboard, kind="primary", padx=14, pady=6).pack(side="left", padx=3)

        # Tabla Treeview Moderna
        table_card = self._card(f, padx=10, pady=10)
        table_card.pack(fill="both", expand=True)

        info_row = tk.Frame(table_card, bg=c["card"])
        info_row.pack(fill="x", pady=(0, 6))
        tk.Label(
            info_row,
            text="Doble clic sobre FECHA ENTREGADA, ENVIADAS A CARGAR, CARGADAS EN ARCHIDHU o ESTADO - OBSERVACIONES para editar.",
            bg=c["card"],
            fg=c["muted"],
            font=(FONT_FAMILY, 8),
        ).pack(side="left")
        self.lbl_dash_count = tk.Label(
            info_row,
            text="0 registros",
            bg=c["purple_soft"],
            fg=c["primary"],
            padx=8,
            pady=2,
            font=(FONT_FAMILY, 8, "bold"),
        )
        self.lbl_dash_count.pack(side="right")

        frame = tk.Frame(table_card, bg=c["card"])
        frame.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(
            frame,
            columns=dashboard.COLUMNS,
            show="headings",
            height=20,
            style="Modern.Treeview",
        )
        self.tree.tag_configure("even", background=c["row_even"], foreground=c["text"])
        self.tree.tag_configure("odd", background=c["row_odd"], foreground=c["text"])

        for col_name in dashboard.COLUMNS:
            self.tree.heading(col_name, text=col_name)
            self.tree.column(col_name, width=115 if len(col_name) < 18 else 175, anchor="w")
        self.tree.column("ID_LOTE", width=80, anchor="center")
        self.tree.column("ESTADO - OBSERVACIONES", width=260, anchor="w")

        vsb = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="we")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)

        self.edit_col = None
        self.tree.bind("<Double-1>", self._on_doble_clic)

    def _cargar_dashboard(self):
        try:
            df = dashboard.load()
            self._dash_df_cache = df
            if hasattr(self, "cb_filtro_dash"):
                subs = sorted({str(v).strip() for v in df["SUBSERIE"] if str(v).strip()})
                self.cb_filtro_dash["values"] = ["Todas"] + subs
                if self.v_filtro_subserie.get() not in self.cb_filtro_dash["values"]:
                    self.v_filtro_subserie.set("Todas")
            self._filtrar_dashboard()
        except Exception as e:
            messagebox.showerror("Dashboard", str(e))

    def _filtrar_dashboard(self):
        if not hasattr(self, "tree"):
            return
        for item in self.tree.get_children():
            self.tree.delete(item)
        df = getattr(self, "_dash_df_cache", None)
        if df is None or df.empty:
            if hasattr(self, "lbl_dash_count"):
                self.lbl_dash_count.configure(text="0 registros")
            return

        q = self.v_buscar_dash.get().strip().lower()
        sub_f = self.v_filtro_subserie.get().strip()
        shown = 0
        for _, row in df.iterrows():
            if sub_f and sub_f != "Todas" and str(row.get("SUBSERIE", "")).strip() != sub_f:
                continue
            vals = [row.get(col_name, "") for col_name in dashboard.COLUMNS]
            if q and not any(q in str(v).lower() for v in vals):
                continue
            tag = "even" if shown % 2 == 0 else "odd"
            self.tree.insert("", "end", values=vals, tags=(tag,))
            shown += 1

        if hasattr(self, "lbl_dash_count"):
            self.lbl_dash_count.configure(text=f"{shown} registro{'s' if shown != 1 else ''}")

    def _abrir_dashboard(self):
        p = str(dashboard.ensure())
        self._abrir_ruta(p)

    def _celda_actual(self, column=None):
        item = self.tree.focus()
        if not item or not column:
            return None, None, None
        idx = dashboard.COLUMNS.index(column)
        values = self.tree.item(item, "values")
        return values[0], column, values[idx]

    def _editar_celda(self):
        if not self.edit_col:
            messagebox.showinfo("Seguimiento", "Haga doble clic en una celda manual de la tabla para editarla.")
            return
        id_lote, column, value = self._celda_actual(self.edit_col)
        if id_lote is None:
            messagebox.showinfo("Seguimiento", "Seleccione una fila.")
            return
        self._editar(id_lote, column, value)

    def _on_doble_clic(self, event):
        item = self.tree.identify_row(event.y)
        col = self.tree.identify_column(event.x)
        if not item or not col:
            return
        self.tree.focus(item)
        self.tree.selection_set(item)
        col_idx = int(col.replace("#", "")) - 1
        if 0 <= col_idx < len(dashboard.COLUMNS):
            self.edit_col = dashboard.COLUMNS[col_idx]
            id_lote, column, value = self._celda_actual(self.edit_col)
            self._editar(id_lote, column, value)

    def _editar(self, id_lote, column, value):
        if column not in dashboard.MANUAL_COLUMNS:
            messagebox.showinfo("Seguimiento", f"La columna '{column}' se calcula automáticamente.")
            return
        nuevo = simpledialog.askstring(
            "Editar seguimiento",
            f"{column} (Lote {id_lote}):",
            initialvalue=value,
            parent=self.root,
        )
        if nuevo is None:
            return
        try:
            dashboard.set_cell(id_lote, column, nuevo)
            self._cargar_dashboard()
            self._refresh_home_metrics()
        except Exception as e:
            messagebox.showerror("Seguimiento", str(e))

    # ------------------------------------------------------------------
    # Página 4: PLANTILLAS Y REGLAS (Referencia visual de configuración)
    # ------------------------------------------------------------------
    def _build_reglas(self):
        c = self.colors
        f = self.tab_rules

        top_card = self._card(f, padx=18, pady=14)
        top_card.pack(fill="x", pady=(0, 12))
        tk.Label(
            top_card,
            text="Mapa de Plantillas Excel por Serie / Subserie",
            bg=c["card"],
            fg=c["text"],
            font=(FONT_FAMILY, 12, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            top_card,
            text="Verifica plantilla automática, estilo de ruta y reglas QA por subserie (hoja DOCUMENTO ordenada por LOTE → INT_CAJA → INT_CARPETA → ORDEN_DOCUMENTO).",
            bg=c["card"],
            fg=c["muted"],
            font=(FONT_FAMILY, 9),
            anchor="w",
        ).pack(fill="x", pady=(3, 0))

        tbl_card = self._card(f, padx=12, pady=12)
        tbl_card.pack(fill="both", expand=True)

        cols = ("ID_SUBSERIE", "SERIE", "SUBSERIE", "CODIGO", "PLANTILLA_AUTO", "ESTILO_RUTA", "CRUZA_ARCHIDHU")
        self.tree_rules = ttk.Treeview(tbl_card, columns=cols, show="headings", style="Modern.Treeview", height=16)
        self.tree_rules.tag_configure("even", background=c["row_even"], foreground=c["text"])
        self.tree_rules.tag_configure("odd", background=c["row_odd"], foreground=c["text"])

        widths = {
            "ID_SUBSERIE": 95,
            "SERIE": 210,
            "SUBSERIE": 310,
            "CODIGO": 90,
            "PLANTILLA_AUTO": 210,
            "ESTILO_RUTA": 130,
            "CRUZA_ARCHIDHU": 130,
        }
        for col_name in cols:
            self.tree_rules.heading(col_name, text=col_name)
            self.tree_rules.column(col_name, width=widths[col_name], anchor="w" if col_name != "ID_SUBSERIE" else "center")

        vsb = ttk.Scrollbar(tbl_card, orient="vertical", command=self.tree_rules.yview)
        self.tree_rules.configure(yscrollcommand=vsb.set)
        self.tree_rules.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self._poblar_tabla_reglas()

    def _poblar_tabla_reglas(self):
        if not hasattr(self, "tree_rules"):
            return
        for item in self.tree_rules.get_children():
            self.tree_rules.delete(item)
        settings = core.load_settings()
        df = self.catalog
        if df.empty or "id_subserie" not in df.columns:
            return
        seen = set()
        rows = []
        for _, r in df.iterrows():
            id_sub = core.clean_id(r.get("id_subserie", ""))
            if not id_sub or id_sub in seen:
                continue
            seen.add(id_sub)
            if id_sub == "10":
                for force_ins, idx_mode, suffix_lbl, rank_key in (
                    (True, "INDEXGO", "FUD INDIVIDUALES (INSERCIONES · INDEXGO)", -3),
                    (False, "INDEXAI", "FUD INDIVIDUALES (INDEXAI · SIN ARCHIDHU)", -2),
                    (False, "INDEXGO", "FUD INDIVIDUALES (NUEVOS · INDEXGO)", -1),
                ):
                    merged = settings.merged_rules(id_sub, 0, force_insercion=force_ins, index_source=idx_mode)
                    tpl = settings.template_for(id_sub, 0, force_insercion=force_ins, index_source=idx_mode).name
                    codigo = str(merged.get("codigo_subserie") or core.clean_id(r.get("subserie_codigo", "")) or "N/A")
                    estilo = str(merged.get("ruta_archivo_style", "auto"))
                    cruza = "SÍ" if merged.get("cruzar_archidhu", True) else "NO"
                    rows.append((rank_key, id_sub, r.get("serie_nombre", ""), suffix_lbl, codigo, tpl, estilo, cruza))
                continue
            merged = settings.merged_rules(id_sub, 0)
            tpl = settings.template_for(id_sub, 0).name
            codigo = str(merged.get("codigo_subserie") or core.clean_id(r.get("subserie_codigo", "")) or "N/A")
            estilo = str(merged.get("ruta_archivo_style", "auto"))
            cruza = "SÍ" if merged.get("cruzar_archidhu", True) else "NO"
            rows.append((int(id_sub) if id_sub.isdigit() else 999, id_sub, r.get("serie_nombre", ""), r.get("subserie_nombre", ""), codigo, tpl, estilo, cruza))

        for idx, item in enumerate(sorted(rows, key=lambda x: x[0])):
            tag = "even" if idx % 2 == 0 else "odd"
            self.tree_rules.insert("", "end", values=item[1:], tags=(tag,))


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
