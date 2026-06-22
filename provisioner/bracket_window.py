"""Окно генератора турнирной сетки с подключением к SQLite."""

from __future__ import annotations

import customtkinter as ctk
import tkinter as tk
from tkinter import messagebox

from match_config import CS2_MAPS, GENERATED_DIR, MAP_SIDES, list_templates
from tournament_bracket import (
    bracket_to_text,
    generate_configs_for_known_matches,
    generate_single_elimination,
)
from tournament_db import DEFAULT_DB_PATH, import_teams_from_json, init_db, load_teams, reset_db

FONT_UI = ("Segoe UI", 13)
FONT_HEAD = ("Segoe UI Semibold", 14)
FONT_SMALL = ("Segoe UI", 11)
FONT_MONO = ("Cascadia Code", 11)


class BracketWindow(ctk.CTkToplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("Турнирная сетка + БД")
        self.geometry("1180x760")
        self.minsize(900, 600)

        self._teams: list[dict] = []
        self._rounds: list[list[dict]] = []
        self._templates = list_templates()

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self._build_toolbar()
        self._build_import()
        self._build_output()

        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.transient(master)
        self.focus()

        init_db()
        self._load_from_db()

    def _build_toolbar(self):
        bar = ctk.CTkFrame(self, fg_color=("#1c1c1e", "#1c1c1e"), corner_radius=0)
        bar.grid(row=0, column=0, sticky="ew")
        for col in range(9):
            bar.grid_columnconfigure(col, weight=0)
        bar.grid_columnconfigure(8, weight=1)

        ctk.CTkLabel(bar, text="SQLite БД", font=FONT_SMALL, text_color="gray").grid(
            row=0, column=0, padx=(14, 6), pady=(12, 2), sticky="w"
        )
        self._db_path = ctk.CTkEntry(bar, font=FONT_SMALL, width=420)
        self._db_path.grid(row=0, column=1, columnspan=4, pady=(12, 2), sticky="w")
        self._db_path.insert(0, str(DEFAULT_DB_PATH))

        ctk.CTkButton(bar, text="Инициализировать БД", font=FONT_SMALL, width=145,
                      command=self._init_db).grid(row=0, column=5, padx=6, pady=(10, 2))
        ctk.CTkButton(bar, text="Очистить БД", font=FONT_SMALL, width=95,
                      fg_color="#b91c1c", hover_color="#dc2626",
                      command=self._clear_db).grid(row=0, column=6, padx=6, pady=(10, 2))
        ctk.CTkButton(bar, text="Загрузить из БД", font=FONT_SMALL, width=120,
                      command=self._load_from_db).grid(row=0, column=7, padx=(6, 14), pady=(10, 2))

        ctk.CTkLabel(bar, text="Шаблон cfg", font=FONT_SMALL, text_color="gray").grid(
            row=1, column=0, padx=(14, 6), pady=(6, 12), sticky="w"
        )
        tpl_values = self._templates or ["(нет шаблонов)"]
        self._tpl_var = ctk.StringVar(value=tpl_values[0])
        ctk.CTkOptionMenu(bar, values=tpl_values, variable=self._tpl_var, width=160).grid(
            row=1, column=1, pady=(6, 12), sticky="w"
        )

        ctk.CTkLabel(bar, text="Карта", font=FONT_SMALL, text_color="gray").grid(
            row=1, column=2, padx=(8, 4), pady=(6, 12), sticky="e"
        )
        self._map_var = ctk.StringVar(value=CS2_MAPS[0])
        ctk.CTkOptionMenu(bar, values=CS2_MAPS, variable=self._map_var, width=130).grid(
            row=1, column=3, pady=(6, 12), sticky="w"
        )

        ctk.CTkLabel(bar, text="Сторона", font=FONT_SMALL, text_color="gray").grid(
            row=1, column=4, padx=(8, 4), pady=(6, 12), sticky="e"
        )
        self._side_var = ctk.StringVar(value=MAP_SIDES[0])
        ctk.CTkOptionMenu(bar, values=MAP_SIDES, variable=self._side_var, width=130).grid(
            row=1, column=5, pady=(6, 12), sticky="w"
        )

        ctk.CTkLabel(bar, text="Bo", font=FONT_SMALL, text_color="gray").grid(
            row=1, column=6, padx=(8, 4), pady=(6, 12), sticky="e"
        )
        self._num_maps = ctk.CTkEntry(bar, width=44, font=FONT_SMALL)
        self._num_maps.insert(0, "1")
        self._num_maps.grid(row=1, column=7, pady=(6, 12), sticky="w")

        ctk.CTkLabel(bar, text=f"cfg -> {GENERATED_DIR}", font=FONT_SMALL, text_color="gray").grid(
            row=1, column=8, padx=(8, 14), pady=(6, 12), sticky="e"
        )

    def _build_import(self):
        imp = ctk.CTkFrame(self, fg_color="transparent")
        imp.grid(row=1, column=0, sticky="ew", padx=12, pady=(8, 6))
        imp.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(imp, text="Импорт участников (JSON)", font=FONT_HEAD).grid(
            row=0, column=0, sticky="w", pady=(0, 4)
        )
        self._json_box = ctk.CTkTextbox(
            imp, height=140, font=FONT_MONO, fg_color="#010409", text_color="#b5c8db"
        )
        self._json_box.grid(row=1, column=0, sticky="ew")
        self._json_box.insert(
            "1.0",
            '{\n'
            '  "teams": [\n'
            '    {"name":"Team A","tag":"TA","seed":1,\n'
            '     "players":[{"steam_id":"7656119...","nickname":"cap"}]},\n'
            '    {"name":"Team B","tag":"TB","seed":2,\n'
            '     "players":[{"steam_id":"7656119...","nickname":"frag"}]}\n'
            "  ]\n"
            "}\n",
        )

        actions = ctk.CTkFrame(imp, fg_color="transparent")
        actions.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        ctk.CTkButton(actions, text="Импортировать в БД", font=FONT_UI,
                      fg_color="#1f6feb", command=self._import_json).pack(side="left")
        ctk.CTkButton(actions, text="Сгенерировать сетку", font=FONT_UI,
                      fg_color="#238636", command=self._make_bracket).pack(side="left", padx=8)
        ctk.CTkButton(actions, text="Сгенерировать cfg для известных матчей", font=FONT_UI,
                      fg_color="#6e40c9", command=self._make_cfgs).pack(side="left")

    def _build_output(self):
        out = ctk.CTkFrame(self, fg_color="transparent")
        out.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 12))
        out.grid_columnconfigure((0, 1), weight=1)
        out.grid_rowconfigure(1, weight=1)
        out.grid_rowconfigure(3, weight=2)

        ctk.CTkLabel(out, text="Команды из БД", font=FONT_HEAD).grid(row=0, column=0, sticky="w", pady=(0, 4))
        ctk.CTkLabel(out, text="Турнирная сетка", font=FONT_HEAD).grid(row=0, column=1, sticky="w", pady=(0, 4))

        self._teams_box = ctk.CTkTextbox(out, font=FONT_MONO, fg_color="#010409", text_color="#b5c8db")
        self._teams_box.grid(row=1, column=0, sticky="nsew", padx=(0, 6))
        self._teams_box.configure(state="disabled")

        self._bracket_box = ctk.CTkTextbox(out, font=FONT_MONO, fg_color="#010409", text_color="#b5c8db")
        self._bracket_box.grid(row=1, column=1, sticky="nsew", padx=(6, 0))
        self._bracket_box.configure(state="disabled")

        ctk.CTkLabel(out, text="Визуализация сетки", font=FONT_HEAD).grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(10, 4)
        )

        canvas_wrap = ctk.CTkFrame(out, fg_color=("#0f1115", "#0f1115"), corner_radius=8)
        canvas_wrap.grid(row=3, column=0, columnspan=2, sticky="nsew")
        canvas_wrap.grid_columnconfigure(0, weight=1)
        canvas_wrap.grid_rowconfigure(0, weight=1)

        self._canvas = tk.Canvas(
            canvas_wrap,
            bg="#0f1115",
            highlightthickness=0,
            bd=0,
            xscrollincrement=16,
            yscrollincrement=16,
        )
        self._canvas.grid(row=0, column=0, sticky="nsew")

        self._scroll_y = ctk.CTkScrollbar(canvas_wrap, orientation="vertical", command=self._canvas.yview)
        self._scroll_y.grid(row=0, column=1, sticky="ns")
        self._scroll_x = ctk.CTkScrollbar(canvas_wrap, orientation="horizontal", command=self._canvas.xview)
        self._scroll_x.grid(row=1, column=0, sticky="ew")
        self._canvas.configure(yscrollcommand=self._scroll_y.set, xscrollcommand=self._scroll_x.set)

    def _db_path_value(self) -> str:
        return self._db_path.get().strip() or str(DEFAULT_DB_PATH)

    def _set_text(self, box: ctk.CTkTextbox, text: str):
        box.configure(state="normal")
        box.delete("1.0", "end")
        box.insert("end", text)
        box.configure(state="disabled")

    def _init_db(self):
        path = init_db(self._db_path_value())
        messagebox.showinfo("Готово", f"БД инициализирована:\n{path}")

    def _clear_db(self):
        if not messagebox.askyesno("Подтверждение", "Очистить все команды и игроков в БД?"):
            return
        reset_db(self._db_path_value())
        self._teams = []
        self._rounds = []
        self._set_text(self._teams_box, "")
        self._set_text(self._bracket_box, "")
        self._render_bracket_canvas()

    def _import_json(self):
        payload = self._json_box.get("1.0", "end").strip()
        if not payload:
            messagebox.showwarning("Внимание", "Поле JSON пустое.")
            return
        try:
            teams_count, players_count = import_teams_from_json(payload, self._db_path_value())
        except Exception as exc:
            messagebox.showerror("Ошибка импорта", str(exc))
            return
        self._load_from_db()
        messagebox.showinfo("Импорт завершён", f"Команд добавлено: {teams_count}\nИгроков добавлено: {players_count}")

    def _load_from_db(self):
        try:
            self._teams = load_teams(self._db_path_value())
        except Exception as exc:
            messagebox.showerror("Ошибка", f"Не удалось загрузить БД: {exc}")
            return

        lines: list[str] = []
        for idx, team in enumerate(self._teams, start=1):
            seed = team["seed"] if team["seed"] is not None else "-"
            lines.append(f"{idx:>2}. [{seed}] {team['name']} ({len(team['players'])} игроков)")
            for sid, nick in team["players"].items():
                lines.append(f"      {sid}  {nick}")
            lines.append("")
        self._set_text(self._teams_box, "\n".join(lines).strip() or "(пусто)")
        if not self._teams:
            self._rounds = []
            self._set_text(self._bracket_box, "")
            self._render_bracket_canvas()

    def _make_bracket(self):
        if len(self._teams) < 2:
            messagebox.showwarning("Недостаточно команд", "В БД должно быть минимум 2 команды.")
            return
        try:
            self._rounds = generate_single_elimination(self._teams)
        except Exception as exc:
            messagebox.showerror("Ошибка", str(exc))
            return
        self._set_text(self._bracket_box, bracket_to_text(self._rounds))
        self._render_bracket_canvas()

    def _make_cfgs(self):
        if not self._rounds:
            messagebox.showwarning("Нет сетки", "Сначала сгенерируйте турнирную сетку.")
            return
        if not self._templates:
            messagebox.showwarning("Нет шаблонов", "В папке mtchcfgs не найдено шаблонов.")
            return
        tpl = self._tpl_var.get().strip()
        if not tpl or tpl == "(нет шаблонов)":
            messagebox.showwarning("Нет шаблона", "Выберите шаблон cfg.")
            return
        try:
            num_maps = max(1, int(self._num_maps.get().strip() or "1"))
        except ValueError:
            messagebox.showwarning("Bo", "Поле Bo должно быть числом.")
            return

        try:
            paths = generate_configs_for_known_matches(
                self._rounds,
                template_name=tpl,
                num_maps=num_maps,
                map_name=self._map_var.get(),
                map_side=self._side_var.get(),
            )
        except Exception as exc:
            messagebox.showerror("Ошибка генерации", str(exc))
            return

        if not paths:
            messagebox.showinfo(
                "Нет известных пар",
                "Для текущей сетки не найдено матчей, где известны обе команды.\n"
                "Обычно это значит, что пока доступен только первый раунд с BYE."
            )
            return

        preview = "\n".join(str(p) for p in paths[:8])
        more = "" if len(paths) <= 8 else f"\n... и ещё {len(paths) - 8}"
        messagebox.showinfo("Готово", f"Сгенерировано cfg: {len(paths)}\n\n{preview}{more}")

    def _render_bracket_canvas(self):
        self._canvas.delete("all")
        if not self._rounds:
            self._canvas.create_text(
                20, 20, anchor="nw", text="Сетка ещё не сгенерирована.",
                fill="#9ca3af", font=("Segoe UI", 12, "italic")
            )
            self._canvas.configure(scrollregion=(0, 0, 600, 280))
            return

        col_step = 300
        card_w = 235
        card_h = 78
        margin_x = 28
        margin_y = 28
        base_step = 110

        coords: dict[tuple[int, int], tuple[float, float, float, float]] = {}
        max_y = 0.0

        # Карточки матчей.
        for r_idx, round_matches in enumerate(self._rounds):
            for m_idx, match in enumerate(round_matches):
                x = margin_x + r_idx * col_step
                y = margin_y + (((2 ** r_idx) - 1) * base_step / 2.0) + (m_idx * (2 ** r_idx) * base_step)
                x2 = x + card_w
                y2 = y + card_h
                coords[(r_idx, m_idx)] = (x, y, x2, y2)
                max_y = max(max_y, y2)

                self._canvas.create_rectangle(
                    x, y, x2, y2,
                    fill="#111827", outline="#374151", width=1
                )
                self._canvas.create_rectangle(
                    x, y, x2, y + 20,
                    fill="#1f2937", outline=""
                )

                self._canvas.create_text(
                    x + 8, y + 10,
                    anchor="w",
                    text=f"R{match['round']} · M{match['match']}",
                    fill="#93c5fd",
                    font=("Segoe UI", 10, "bold")
                )
                t1 = match["team1"]["name"] if match["team1"] else "BYE"
                t2 = match["team2"]["name"] if match["team2"] else "BYE"
                self._canvas.create_text(
                    x + 10, y + 33,
                    anchor="w",
                    text=t1,
                    fill="#e5e7eb",
                    font=("Segoe UI", 11, "bold")
                )
                self._canvas.create_text(
                    x + 10, y + 56,
                    anchor="w",
                    text=t2,
                    fill="#cbd5e1",
                    font=("Segoe UI", 11)
                )
                if match["auto_winner"]:
                    self._canvas.create_text(
                        x2 - 8, y + 10,
                        anchor="e",
                        text=f"auto: {match['auto_winner']['name']}",
                        fill="#22c55e",
                        font=("Segoe UI", 9, "italic")
                    )

        # Линии перехода между раундами.
        for r_idx in range(1, len(self._rounds)):
            current_round = self._rounds[r_idx]
            for m_idx, _ in enumerate(current_round):
                cur = coords.get((r_idx, m_idx))
                prev_top = coords.get((r_idx - 1, m_idx * 2))
                prev_bottom = coords.get((r_idx - 1, m_idx * 2 + 1))
                if not cur or not prev_top or not prev_bottom:
                    continue
                cur_left_x = cur[0]
                cur_mid_y = (cur[1] + cur[3]) / 2.0
                elbow_x = cur_left_x - 24
                prev_top_mid_y = (prev_top[1] + prev_top[3]) / 2.0
                prev_bottom_mid_y = (prev_bottom[1] + prev_bottom[3]) / 2.0
                prev_top_right_x = prev_top[2]
                prev_bottom_right_x = prev_bottom[2]

                self._canvas.create_line(
                    prev_top_right_x, prev_top_mid_y, elbow_x, prev_top_mid_y,
                    fill="#64748b", width=2
                )
                self._canvas.create_line(
                    prev_bottom_right_x, prev_bottom_mid_y, elbow_x, prev_bottom_mid_y,
                    fill="#64748b", width=2
                )
                self._canvas.create_line(
                    elbow_x, prev_top_mid_y, elbow_x, prev_bottom_mid_y,
                    fill="#64748b", width=2
                )
                self._canvas.create_line(
                    elbow_x, cur_mid_y, cur_left_x, cur_mid_y,
                    fill="#64748b", width=2
                )

        total_w = margin_x + len(self._rounds) * col_step + 40
        total_h = max(320, int(max_y + 40))
        self._canvas.configure(scrollregion=(0, 0, total_w, total_h))
