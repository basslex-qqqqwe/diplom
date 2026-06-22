"""Окно статистики матчей из CSV."""

from __future__ import annotations

import customtkinter as ctk
from tkinter import filedialog, messagebox

from match_stats import (
    DEFAULT_CSV, DISPLAY_COLUMNS, LeaderboardEntry, TournamentSummary,
    build_category_tops, load_csv, summarize_tournament,
)

FONT_UI = ("Segoe UI", 13)
FONT_HEAD = ("Segoe UI Semibold", 14)
FONT_SMALL = ("Segoe UI", 11)
FONT_MONO = ("Cascadia Code", 11)
FONT_BOLD = ("Segoe UI Semibold", 12)

COL_WIDTHS = {
    "name": 140, "team": 120, "kills": 36, "deaths": 36, "assists": 36,
    "kd": 48, "damage": 56, "head_shot_kills": 36, "adr": 44,
    "entry_wins": 52, "utility_damage": 48, "enemies_flashed": 48,
}

MEDAL = ("🥇", "🥈", "🥉")


class StatsWindow(ctk.CTkToplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("Статистика матчей")
        self.geometry("1150x750")
        self.minsize(900, 550)

        self._csv_path = DEFAULT_CSV
        self._rows = []
        self._summary: TournamentSummary | None = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self._build_toolbar()
        self._build_summary_cards()
        self._build_tabs()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.transient(master)
        self.focus()
        self._load_data()

    def _on_close(self):
        self.destroy()

    def _build_toolbar(self):
        bar = ctk.CTkFrame(self, fg_color=("#1c1c1e", "#1c1c1e"), corner_radius=0)
        bar.grid(row=0, column=0, sticky="ew")
        bar.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(bar, text="Статистика", font=FONT_HEAD).grid(
            row=0, column=0, padx=16, pady=12)

        ctk.CTkLabel(
            bar,
            text="Режим: весь турнир (агрегация всего CSV)",
            font=FONT_SMALL,
            text_color="gray",
        ).grid(row=0, column=1, sticky="w", pady=12)

        ctk.CTkButton(bar, text="Открыть CSV…", font=FONT_SMALL, width=120,
                      command=self._pick_csv).grid(row=0, column=2, padx=8, pady=12)
        ctk.CTkButton(bar, text="Обновить", font=FONT_SMALL, width=90,
                      fg_color="#1f6feb", command=self._load_data).grid(
            row=0, column=3, padx=(0, 16), pady=12)

        self._file_label = ctk.CTkLabel(bar, text="", font=FONT_SMALL, text_color="gray")
        self._file_label.grid(row=1, column=0, columnspan=4, padx=16, pady=(0, 8), sticky="w")

    def _build_summary_cards(self):
        cards = ctk.CTkFrame(self, fg_color="transparent")
        cards.grid(row=1, column=0, sticky="ew", padx=16, pady=(8, 4))
        cards.grid_columnconfigure((0, 1, 2), weight=1)

        self._card_mvp = self._make_card(cards, "MVP турнира", "—", "#d29922", 0)
        self._card_teams = self._make_card(cards, "Топ команд", "—", "#1f6feb", 1)
        self._card_totals = self._make_card(cards, "Сводка турнира", "—", "#238636", 2)

    def _make_card(self, parent, title: str, value: str, accent: str, col: int):
        card = ctk.CTkFrame(parent, corner_radius=10, fg_color=("#1c1c1e", "#1c1c1e"))
        card.grid(row=0, column=col, padx=6, sticky="nsew")

        stripe = ctk.CTkFrame(card, height=3, fg_color=accent, corner_radius=2)
        stripe.pack(fill="x", padx=12, pady=(10, 0))

        ctk.CTkLabel(card, text=title, font=FONT_SMALL, text_color="gray").pack(
            anchor="w", padx=14, pady=(8, 0))
        val_lbl = ctk.CTkLabel(card, text=value, font=FONT_HEAD, justify="left",
                                wraplength=300)
        val_lbl.pack(anchor="w", padx=14, pady=(4, 14))
        return val_lbl

    def _build_tabs(self):
        self._tabview = ctk.CTkTabview(self, fg_color=("#161618", "#161618"))
        self._tabview.grid(row=2, column=0, sticky="nsew", padx=16, pady=(4, 16))

        self._tab_match = self._tabview.add("Турнирная таблица")
        self._tab_leader = self._tabview.add("Топы по категориям")

        self._tab_match.grid_columnconfigure(0, weight=1)
        self._tab_match.grid_rowconfigure(0, weight=1)
        self._tab_leader.grid_columnconfigure(0, weight=1)
        self._tab_leader.grid_rowconfigure(0, weight=1)

        self._match_table_host = ctk.CTkScrollableFrame(
            self._tab_match, fg_color="#010409", corner_radius=8)
        self._match_table_host.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)

        self._leader_table_host = ctk.CTkScrollableFrame(
            self._tab_leader, fg_color="#010409", corner_radius=8)
        self._leader_table_host.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)

    def _pick_csv(self):
        path = filedialog.askopenfilename(
            title="Выберите CSV со статистикой",
            filetypes=[("CSV", "*.csv"), ("Все файлы", "*.*")],
            initialdir=str(DEFAULT_CSV.parent),
        )
        if path:
            self._csv_path = path
            self._load_data()

    def _load_data(self):
        self._file_label.configure(text=f"Файл: {self._csv_path}")
        try:
            self._rows = load_csv(self._csv_path)
        except Exception as exc:
            messagebox.showerror("Ошибка", f"Не удалось прочитать CSV:\n{exc}")
            return

        if not self._rows:
            messagebox.showinfo("Пусто", "В файле нет данных о матчах.")
            return

        self._summary = summarize_tournament(self._rows)
        self._update_cards(self._summary)
        self._render_tournament_table(self._summary.players)
        self._render_category_tops(self._summary.players)

    def _update_cards(self, s: TournamentSummary):
        if s.mvp:
            mvp = s.mvp
            self._card_mvp.configure(
                text=f"{mvp.name} ({mvp.team})\n"
                     f"K/D/A: {mvp.kills}/{mvp.deaths}/{mvp.assists}  ·  "
                     f"K/D {mvp.kd:.2f}  ·  ADR {mvp.adr:.0f}")
        else:
            self._card_mvp.configure(text="—")

        if len(s.teams) >= 2:
            t1, t2 = s.teams[0], s.teams[1]
            self._card_teams.configure(
                text=f"{t1.name}: {t1.kills}K / {t1.deaths}D / {t1.damage} dmg\n"
                     f"{t2.name}: {t2.kills}K / {t2.deaths}D / {t2.damage} dmg")
        elif s.teams:
            t = s.teams[0]
            self._card_teams.configure(text=f"{t.name}: {t.kills}K / {t.deaths}D / {t.damage} dmg")
        else:
            self._card_teams.configure(text="—")

        total_k = sum(p.kills for p in s.players)
        total_d = sum(p.deaths for p in s.players)
        total_damage = sum(p.damage for p in s.players)
        self._card_totals.configure(
            text=f"Матчей: {s.matches}  ·  Игроков: {s.player_count}\n"
                 f"K: {total_k}  ·  D: {total_d}  ·  Damage: {total_damage}")

    def _render_table(self, host: ctk.CTkScrollableFrame, rows: list[dict],
                      rank: bool = False):
        for w in host.winfo_children():
            w.destroy()

        header = ctk.CTkFrame(host, fg_color="#161b22", corner_radius=0)
        header.pack(fill="x", pady=(0, 2))
        col = 0
        if rank:
            ctk.CTkLabel(header, text="#", font=FONT_BOLD, width=28,
                         text_color="#8b949e").grid(row=0, column=col, padx=4, pady=6)
            col += 1
        for key, title in DISPLAY_COLUMNS:
            w = COL_WIDTHS.get(key, 60)
            ctk.CTkLabel(header, text=title, font=FONT_BOLD, width=w,
                         text_color="#8b949e").grid(row=0, column=col, padx=2, pady=6)
            col += 1

        for i, row in enumerate(rows):
            bg = "#0d1117" if i % 2 == 0 else "#161b22"
            line = ctk.CTkFrame(host, fg_color=bg, corner_radius=0)
            line.pack(fill="x", pady=1)
            col = 0
            if rank:
                medal = MEDAL[i] if i < 3 else str(i + 1)
                ctk.CTkLabel(line, text=medal, font=FONT_UI, width=28).grid(
                    row=0, column=col, padx=4, pady=4)
                col += 1
            for j, (key, _) in enumerate(DISPLAY_COLUMNS):
                val = row.get(key, "")
                color = "#f0f6fc"
                if key == "kills" and int(row.get("kills", 0) or 0) >= 20:
                    color = "#3fb950"
                elif key == "deaths" and int(row.get("deaths", 0) or 0) >= 18:
                    color = "#f85149"
                w = COL_WIDTHS.get(key, 60)
                ctk.CTkLabel(line, text=str(val), font=FONT_SMALL, width=w,
                             text_color=color).grid(row=0, column=col, padx=2, pady=4)
                col += 1

    def _render_tournament_table(self, entries: list[LeaderboardEntry]):
        rows = []
        for e in entries:
            rows.append({
                "name": e.name,
                "team": e.team,
                "kills": e.kills,
                "deaths": e.deaths,
                "assists": e.assists,
                "kd": f"{e.kd:.2f}",
                "damage": e.damage,
                "head_shot_kills": e.head_shot_kills,
                "adr": f"{e.adr:.0f}",
                "entry_wins": e.entry_wins,
                "utility_damage": e.utility_damage,
                "enemies_flashed": e.enemies_flashed,
            })
        self._render_table(self._match_table_host, rows, rank=True)

    def _render_category_tops(self, entries: list[LeaderboardEntry]):
        for w in self._leader_table_host.winfo_children():
            w.destroy()

        tops = build_category_tops(entries, top_n=5)
        for category, top_entries in tops.items():
            block = ctk.CTkFrame(self._leader_table_host, fg_color="#161b22", corner_radius=8)
            block.pack(fill="x", padx=6, pady=6)
            ctk.CTkLabel(
                block, text=category, font=FONT_BOLD, text_color="#93c5fd"
            ).pack(anchor="w", padx=10, pady=(8, 2))

            if not top_entries:
                ctk.CTkLabel(block, text="(нет данных)", font=FONT_SMALL, text_color="#9ca3af").pack(
                    anchor="w", padx=10, pady=(0, 8)
                )
                continue

            for idx, player in enumerate(top_entries, start=1):
                medal = MEDAL[idx - 1] if idx <= 3 else f"{idx}."
                if category == "Фраги":
                    metric = f"{player.kills} K"
                elif category == "K/D":
                    metric = f"{player.kd:.2f}"
                elif category == "ADR":
                    metric = f"{player.adr:.0f}"
                elif category == "Headshots":
                    metric = f"{player.head_shot_kills} HS ({player.hs_percent:.0f}%)"
                elif category == "Entry Wins":
                    metric = f"{player.entry_wins}"
                elif category == "Utility Damage":
                    metric = f"{player.utility_damage}"
                else:
                    metric = f"{player.enemies_flashed}"

                ctk.CTkLabel(
                    block,
                    text=f"{medal} {player.name} [{player.team}] — {metric}",
                    font=FONT_SMALL,
                    text_color="#f0f6fc",
                ).pack(anchor="w", padx=10, pady=1)

            ctk.CTkLabel(block, text="", font=FONT_SMALL).pack(pady=(0, 4))
