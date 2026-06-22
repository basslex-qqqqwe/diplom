"""Окно генерации MatchZy-конфигов по шаблонам."""

from __future__ import annotations

import customtkinter as ctk
from tkinter import messagebox

from match_config import (
    CS2_MAPS, MAP_SIDES, GENERATED_DIR, MTCHCFGS_DIR,
    build_config, config_to_json_text, default_hostname,
    list_templates, load_template, players_dict_to_rows,
    rows_to_players_dict, save_config,
)

FONT_UI = ("Segoe UI", 13)
FONT_HEAD = ("Segoe UI Semibold", 14)
FONT_SMALL = ("Segoe UI", 11)
FONT_MONO = ("Cascadia Code", 11)


class _PlayerRows(ctk.CTkFrame):
    """Динамический список steamid + ник."""

    def __init__(self, master, title: str, **kwargs):
        super().__init__(master, fg_color="transparent", **kwargs)
        self._rows: list[tuple[ctk.CTkEntry, ctk.CTkEntry]] = []

        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.pack(fill="x", pady=(0, 4))
        ctk.CTkLabel(hdr, text=title, font=FONT_HEAD).pack(side="left")
        ctk.CTkButton(hdr, text="+ Игрок", width=80, font=FONT_SMALL,
                      command=self._add_row).pack(side="right")

        self._body = ctk.CTkFrame(self, fg_color="transparent")
        self._body.pack(fill="x")

    def _add_row(self, steam_id: str = "", nick: str = ""):
        row = ctk.CTkFrame(self._body, fg_color=("#2a2a2e", "#2a2a2e"), corner_radius=6)
        row.pack(fill="x", pady=2)

        e_sid = ctk.CTkEntry(row, placeholder_text="SteamID64", width=200, font=FONT_SMALL)
        e_sid.pack(side="left", padx=(8, 4), pady=6)
        e_nick = ctk.CTkEntry(row, placeholder_text="Ник", font=FONT_SMALL)
        e_nick.pack(side="left", fill="x", expand=True, padx=4, pady=6)

        if steam_id:
            e_sid.insert(0, steam_id)
        if nick:
            e_nick.insert(0, nick)

        def remove():
            row.destroy()
            self._rows = [(a, b) for a, b in self._rows if a is not e_sid]

        ctk.CTkButton(row, text="✕", width=32, font=FONT_SMALL,
                      fg_color="transparent", hover_color="#b91c1c",
                      command=remove).pack(side="right", padx=6)

        self._rows.append((e_sid, e_nick))

    def set_players(self, players: dict[str, str]):
        for child in self._body.winfo_children():
            child.destroy()
        self._rows.clear()
        for sid, nick in players_dict_to_rows(players):
            self._add_row(sid, nick)
        if not self._rows:
            self._add_row()

    def get_players(self) -> dict[str, str]:
        return rows_to_players_dict(
            (e_sid.get(), e_nick.get()) for e_sid, e_nick in self._rows
        )


class ConfigWindow(ctk.CTkToplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("Генератор конфигов матчей")
        self.geometry("1100x720")
        self.minsize(800, 500)

        self._template_name: str | None = None
        self._updating = False

        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_left()
        self._build_right()
        self._reload_templates()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.transient(master)
        self.focus()

    def _on_close(self):
        self.destroy()

    def _build_left(self):
        left = ctk.CTkFrame(self, width=220, corner_radius=0, fg_color=("#1c1c1e", "#1c1c1e"))
        left.grid(row=0, column=0, sticky="nsew")
        left.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(left, text="Шаблоны mtchcfgs", font=FONT_HEAD).grid(
            row=0, column=0, padx=12, pady=(14, 8), sticky="w")

        self._tpl_list = ctk.CTkScrollableFrame(left, fg_color="transparent")
        self._tpl_list.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        self._tpl_btns: list[ctk.CTkButton] = []

        ctk.CTkButton(left, text="Обновить список", font=FONT_SMALL,
                      command=self._reload_templates).grid(
            row=2, column=0, padx=12, pady=(0, 12), sticky="ew")

    def _build_right(self):
        right = ctk.CTkScrollableFrame(self, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew", padx=12, pady=12)
        right.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(right, text="Параметры матча", font=FONT_HEAD).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))

        row = 1
        for label, attr, ph in [
            ("Имя файла", "_filename", "my_match"),
            ("Команда 1", "_team1_name", ""),
            ("Команда 2", "_team2_name", ""),
            ("Hostname", "_hostname", "авто: Team1 vs Team2"),
        ]:
            ctk.CTkLabel(right, text=label, font=FONT_SMALL,
                         text_color="gray").grid(row=row, column=0, sticky="w", pady=4)
            entry = ctk.CTkEntry(right, placeholder_text=ph, font=FONT_UI)
            entry.grid(row=row, column=1, sticky="ew", pady=4)
            setattr(self, attr, entry)
            row += 1

        self._team1_name.bind("<KeyRelease>", self._on_names_changed)
        self._team2_name.bind("<KeyRelease>", self._on_names_changed)

        maps_row = ctk.CTkFrame(right, fg_color="transparent")
        maps_row.grid(row=row, column=0, columnspan=2, sticky="ew", pady=4)
        maps_row.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(maps_row, text="Карты", font=FONT_SMALL,
                     text_color="gray").grid(row=0, column=0, sticky="w")
        self._maps_var = ctk.StringVar(value="de_mirage")
        self._maps_menu = ctk.CTkOptionMenu(
            maps_row, values=CS2_MAPS, variable=self._maps_var,
            command=lambda _: self._update_preview())
        self._maps_menu.grid(row=0, column=1, sticky="w", padx=(8, 0))
        row += 1

        opts = ctk.CTkFrame(right, fg_color="transparent")
        opts.grid(row=row, column=0, columnspan=2, sticky="ew", pady=4)
        ctk.CTkLabel(opts, text="Карт в серии", font=FONT_SMALL,
                     text_color="gray").pack(side="left")
        self._num_maps = ctk.CTkEntry(opts, width=50, font=FONT_UI)
        self._num_maps.insert(0, "1")
        self._num_maps.pack(side="left", padx=(8, 20))
        ctk.CTkLabel(opts, text="Сторона", font=FONT_SMALL,
                     text_color="gray").pack(side="left")
        self._side_var = ctk.StringVar(value="knife")
        ctk.CTkOptionMenu(opts, values=MAP_SIDES, variable=self._side_var,
                          command=lambda _: self._update_preview()).pack(side="left", padx=8)
        row += 1

        self._team1_players = _PlayerRows(right, "Игроки — команда 1")
        self._team1_players.grid(row=row, column=0, columnspan=2, sticky="ew", pady=8)
        row += 1

        self._team2_players = _PlayerRows(right, "Игроки — команда 2")
        self._team2_players.grid(row=row, column=0, columnspan=2, sticky="ew", pady=8)
        row += 1

        self._spec_players = _PlayerRows(right, "Наблюдатели")
        self._spec_players.grid(row=row, column=0, columnspan=2, sticky="ew", pady=8)
        row += 1

        ctk.CTkLabel(right, text="Предпросмотр JSON", font=FONT_HEAD).grid(
            row=row, column=0, columnspan=2, sticky="w", pady=(12, 6))
        row += 1

        self._preview = ctk.CTkTextbox(right, height=200, font=FONT_MONO,
                                        fg_color="#010409", text_color="#b5c8db")
        self._preview.grid(row=row, column=0, columnspan=2, sticky="nsew", pady=(0, 8))
        right.grid_rowconfigure(row, weight=1)
        row += 1

        actions = ctk.CTkFrame(right, fg_color="transparent")
        actions.grid(row=row, column=0, columnspan=2, sticky="ew")
        ctk.CTkButton(actions, text="Обновить предпросмотр", font=FONT_UI,
                      fg_color="#1f6feb", command=self._update_preview).pack(side="left", padx=(0, 8))
        ctk.CTkButton(actions, text="Сохранить конфиг", font=FONT_UI,
                      fg_color="#238636", command=self._save).pack(side="left")

        ctk.CTkLabel(actions, text=f"→ {GENERATED_DIR}", font=FONT_SMALL,
                     text_color="gray").pack(side="right")

    def _reload_templates(self):
        for btn in self._tpl_btns:
            btn.destroy()
        self._tpl_btns.clear()

        templates = list_templates()
        if not templates:
            ctk.CTkLabel(self._tpl_list, text="(папка mtchcfgs пуста)",
                         font=FONT_SMALL, text_color="gray").pack(anchor="w")
            return

        for name in templates:
            btn = ctk.CTkButton(
                self._tpl_list, text=name, font=FONT_SMALL, anchor="w",
                fg_color="transparent", hover_color="#2a2a2e",
                command=lambda n=name: self._load_template(n),
            )
            btn.pack(fill="x", pady=1)
            self._tpl_btns.append(btn)

        if templates:
            self._load_template(templates[0])

    def _load_template(self, name: str):
        self._template_name = name
        try:
            tpl = load_template(name)
        except Exception as exc:
            messagebox.showerror("Ошибка", f"Не удалось загрузить {name}: {exc}")
            return

        self._updating = True
        self._filename.delete(0, "end")
        self._filename.insert(0, name)

        self._team1_name.delete(0, "end")
        self._team1_name.insert(0, tpl.get("team1", {}).get("name", ""))

        self._team2_name.delete(0, "end")
        self._team2_name.insert(0, tpl.get("team2", {}).get("name", ""))

        hostname = tpl.get("cvars", {}).get("hostname", "")
        self._hostname.delete(0, "end")
        self._hostname.insert(0, hostname)

        maps = tpl.get("maplist", ["de_mirage"])
        if maps:
            self._maps_var.set(maps[0])

        self._num_maps.delete(0, "end")
        self._num_maps.insert(0, str(tpl.get("num_maps", len(maps))))

        sides = tpl.get("map_sides", ["knife"])
        if sides:
            self._side_var.set(sides[0])

        self._team1_players.set_players(tpl.get("team1", {}).get("players", {}))
        self._team2_players.set_players(tpl.get("team2", {}).get("players", {}))
        spec = tpl.get("spectators", {}).get("players", {})
        self._spec_players.set_players(spec)

        for btn in self._tpl_btns:
            if btn.cget("text") == name:
                btn.configure(fg_color="#1f6feb")
            else:
                btn.configure(fg_color="transparent")

        self._updating = False
        self._update_preview()

    def _on_names_changed(self, _event=None):
        if self._updating:
            return
        t1 = self._team1_name.get().strip()
        t2 = self._team2_name.get().strip()
        if t1 and t2:
            self._hostname.delete(0, "end")
            self._hostname.insert(0, default_hostname(t1, t2))
        self._update_preview()

    def _build_current_config(self) -> dict | None:
        if not self._template_name:
            return None
        try:
            tpl = load_template(self._template_name)
        except Exception:
            return None

        t1 = self._team1_name.get().strip()
        t2 = self._team2_name.get().strip()
        if not t1 or not t2:
            return None

        try:
            num_maps = int(self._num_maps.get().strip() or "1")
        except ValueError:
            num_maps = 1

        map_name = self._maps_var.get()
        maplist = [map_name] * max(1, num_maps)
        map_sides = [self._side_var.get()] * len(maplist)

        hostname = self._hostname.get().strip() or default_hostname(t1, t2)

        return build_config(
            tpl,
            team1_name=t1,
            team2_name=t2,
            team1_players=self._team1_players.get_players(),
            team2_players=self._team2_players.get_players(),
            spectators=self._spec_players.get_players(),
            num_maps=num_maps,
            maplist=maplist,
            map_sides=map_sides,
            players_per_team=max(
                len(self._team1_players.get_players()),
                len(self._team2_players.get_players()),
                tpl.get("players_per_team", 5),
            ),
            hostname=hostname,
        )

    def _update_preview(self):
        cfg = self._build_current_config()
        self._preview.configure(state="normal")
        self._preview.delete("1.0", "end")
        if cfg:
            self._preview.insert("end", config_to_json_text(cfg))
        else:
            self._preview.insert("end", "// Выберите шаблон и заполните команды")
        self._preview.configure(state="disabled")

    def _save(self):
        cfg = self._build_current_config()
        if not cfg:
            messagebox.showwarning("Внимание", "Заполните названия команд и выберите шаблон.")
            return

        p1 = self._team1_players.get_players()
        p2 = self._team2_players.get_players()
        if not p1 or not p2:
            messagebox.showwarning("Внимание", "Добавьте хотя бы одного игрока в каждую команду.")
            return

        filename = self._filename.get().strip() or self._template_name or "match"
        try:
            path = save_config(cfg, filename)
        except Exception as exc:
            messagebox.showerror("Ошибка", f"Не сохранить: {exc}")
            return

        messagebox.showinfo("Готово", f"Конфиг сохранён:\n{path}")
        self._update_preview()
