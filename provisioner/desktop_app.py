"""
CS2 Server Provisioner — Desktop GUI
customtkinter + paramiko: SSH → SteamCMD → CS2 → Metamod → MatchZy
"""

import customtkinter as ctk
import threading
import queue
import time
import json
import os
import paramiko
from server_provisioner import ServerProvisioner, SSHProvisionerError
from config_window import ConfigWindow
from stats_window import StatsWindow
from bracket_window import BracketWindow

SETTINGS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")

FONT_MONO = ("Cascadia Code", 12)
FONT_UI   = ("Segoe UI", 13)
FONT_HEAD = ("Segoe UI Semibold", 14)
FONT_SMALL= ("Segoe UI", 11)


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("CS2 Server Provisioner")
        self.geometry("1300x820")
        self.minsize(900, 600)

        self._log_queue: queue.Queue = queue.Queue()
        self._running = False
        self._screen_auto = False
        self._stop_event = threading.Event()
        self._screen_log_offset = 0
        self._config_win: ConfigWindow | None = None
        self._stats_win: StatsWindow | None = None
        self._bracket_win: BracketWindow | None = None

        self._build_ui()
        self._load_settings()
        self._poll_log()
        self._screen_poll()

    # ─────────────────────────── UI ───────────────────────────────────────────

    def _build_ui(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # ── Левая панель (форма подключения) ─────────────────────────────────
        sidebar = ctk.CTkScrollableFrame(self, width=270, corner_radius=0,
                                         fg_color=("#1c1c1e", "#1c1c1e"))
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(sidebar, text="Подключение к серверу",
                     font=FONT_HEAD).grid(row=0, column=0, padx=16, pady=(18, 10), sticky="w")

        fields_cfg = [
            ("Host / IP",         "host",        "192.168.1.100", False),
            ("SSH порт",          "port",        "22",            False),
            ("Пользователь",      "username",    "root",          False),
            ("SSH пароль",        "password",    "",              True),
            ("sudo пароль",       "sudo_pass",   "= SSH паролю",  True),
            ("SSH ключ (путь)",   "key_path",    "",              False),
            ("Директория CS2",    "cs2_dir",     "~/cs2server",   False),
            ("Steam login",       "steam_login", "anonymous",     False),
            ("Guard код (Steam)",  "guard_code",  "если не anonymous", False),
            ("GSLT токен",         "gslt",        "необязательно для локального запуска", False),
        ]
        self._fields = {}
        for i, (label, key, placeholder, secret) in enumerate(fields_cfg, start=1):
            ctk.CTkLabel(sidebar, text=label, font=FONT_SMALL,
                         text_color="gray").grid(row=i * 2 - 1, column=0,
                                                  padx=16, pady=(8, 0), sticky="w")
            entry = ctk.CTkEntry(sidebar, placeholder_text=placeholder,
                                  show="•" if secret else "", font=FONT_UI)
            entry.grid(row=i * 2, column=0, padx=16, pady=(2, 0), sticky="ew")
            self._fields[key] = entry

        # Дефолтные значения
        self._fields["port"].insert(0, "22")
        self._fields["cs2_dir"].insert(0, "~/cs2server")
        self._fields["steam_login"].insert(0, "anonymous")

        tools = ctk.CTkFrame(sidebar, fg_color="transparent")
        tools.grid(row=22, column=0, padx=16, pady=(16, 8), sticky="ew")
        tools.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(tools, text="Инструменты", font=FONT_HEAD).grid(
            row=0, column=0, sticky="w", pady=(0, 8))

        ctk.CTkButton(
            tools, text="Конфиги матчей", font=FONT_UI,
            fg_color="#6e40c9", hover_color="#8957e5",
            command=self._open_config_window,
        ).grid(row=1, column=0, sticky="ew", pady=3)

        ctk.CTkButton(
            tools, text="Статистика", font=FONT_UI,
            fg_color="#bc4c00", hover_color="#d97706",
            command=self._open_stats_window,
        ).grid(row=2, column=0, sticky="ew", pady=3)

        ctk.CTkButton(
            tools, text="Сетка + БД", font=FONT_UI,
            fg_color="#0e7490", hover_color="#0891b2",
            command=self._open_bracket_window,
        ).grid(row=3, column=0, sticky="ew", pady=3)

        ctk.CTkLabel(sidebar, text="").grid(row=30, column=0)  # отступ снизу

        # ── Правая область ───────────────────────────────────────────────────
        main = ctk.CTkFrame(self, corner_radius=0, fg_color="transparent")
        main.grid(row=0, column=1, sticky="nsew", padx=0, pady=0)
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(2, weight=1)  # log растягивается

        # -- Кнопки шагов
        btn_frame = ctk.CTkFrame(main, fg_color=("#1c1c1e", "#1c1c1e"), corner_radius=10)
        btn_frame.grid(row=0, column=0, sticky="ew", padx=14, pady=(14, 6))
        btn_frame.grid_columnconfigure((0, 1, 2, 3), weight=1)

        self._step_btns: dict[str, ctk.CTkButton] = {}
        steps = [
            ("1 · SteamCMD",   "steamcmd", "#1f6feb"),
            ("2 · CS2 Server", "cs2",      "#1f6feb"),
            ("3 · Metamod",    "metamod",  "#1f6feb"),
            ("4 · MatchZy + CS2Sharp", "matchzy", "#1f6feb"),
        ]
        for col, (label, step, color) in enumerate(steps):
            btn = ctk.CTkButton(btn_frame, text=label, font=FONT_UI,
                                 fg_color=color, hover_color="#388bfd",
                                 command=lambda s=step: self._run_step(s))
            btn.grid(row=0, column=col, padx=8, pady=12, sticky="ew")
            self._step_btns[step] = btn

        # -- Кнопки "всё" и "проверить"
        extra = ctk.CTkFrame(main, fg_color="transparent")
        extra.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 6))
        extra.grid_columnconfigure((0, 1, 2, 3), weight=1)

        self._btn_all = ctk.CTkButton(
            extra, text="▶  Установить всё (1–4)", font=FONT_UI,
            fg_color="#238636", hover_color="#2ea043",
            command=lambda: self._run_step("all"))
        self._btn_all.grid(row=0, column=0, padx=8, pady=4, sticky="ew")

        self._btn_smart = ctk.CTkButton(
            extra, text="⚡  Умная (пропуск готовых)", font=FONT_UI,
            fg_color="#1f6feb", hover_color="#388bfd",
            command=lambda: self._run_step("smart"))
        self._btn_smart.grid(row=0, column=1, padx=8, pady=4, sticky="ew")

        self._btn_check = ctk.CTkButton(
            extra, text="✓  Проверить установку", font=FONT_UI,
            fg_color="#6e40c9", hover_color="#8957e5",
            command=lambda: self._run_step("check"))
        self._btn_check.grid(row=0, column=2, padx=8, pady=4, sticky="ew")

        # Статус + кнопка очистки + кнопка СТОП
        status_row = ctk.CTkFrame(extra, fg_color="transparent")
        status_row.grid(row=0, column=3, padx=8, pady=4, sticky="ew")
        status_row.grid_columnconfigure(0, weight=1)

        self._status_label = ctk.CTkLabel(status_row, text="● Ожидание",
                                           text_color="gray", font=FONT_UI)
        self._status_label.grid(row=0, column=0, sticky="w")

        self._btn_stop = ctk.CTkButton(
            status_row, text="⏹ Стоп", width=75, font=FONT_SMALL,
            fg_color="#b91c1c", hover_color="#dc2626", state="disabled",
            command=self._stop_operation)
        self._btn_stop.grid(row=0, column=1, padx=(6, 0))

        ctk.CTkButton(status_row, text="Очистить", width=75, font=FONT_SMALL,
                       fg_color="transparent", border_width=1,
                       command=self._clear_log).grid(row=0, column=2, padx=(4, 0))

        # -- Лог
        self._log_box = ctk.CTkTextbox(main, font=FONT_MONO, wrap="none",
                                        fg_color="#010409", text_color="#b5c8db",
                                        scrollbar_button_color="#30363d",
                                        activate_scrollbars=True)
        self._log_box.grid(row=2, column=0, sticky="nsew", padx=14, pady=(0, 2))
        self._log_box.configure(state="disabled")
        # Разрешить выделение и Ctrl+C даже в disabled-режиме
        self._log_box.bind("<Control-c>", self._copy_selection)
        self._log_box.bind("<Control-C>", self._copy_selection)
        self._log_box.bind("<Button-1>", lambda e: self._log_box.focus_set())

        # -- Строка под логом: кнопка копировать всё
        log_actions = ctk.CTkFrame(main, fg_color="transparent")
        log_actions.grid(row=3, column=0, sticky="e", padx=14, pady=(0, 4))
        ctk.CTkButton(log_actions, text="Копировать всё", width=130, font=FONT_SMALL,
                       fg_color="transparent", border_width=1,
                       command=self._copy_all_log).pack(side="right")

        # -- Screen-панель
        screen_card = ctk.CTkFrame(main, corner_radius=10,
                                    fg_color=("#1c1c1e", "#1c1c1e"))
        screen_card.grid(row=4, column=0, sticky="ew", padx=14, pady=(0, 14))
        screen_card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(screen_card, text="Screen-сессии на сервере",
                     font=FONT_HEAD).grid(row=0, column=0, columnspan=5,
                                           padx=14, pady=(10, 6), sticky="w")

        self._screen_box = ctk.CTkTextbox(screen_card, height=72, font=FONT_MONO,
                                           fg_color="#010409", text_color="#b5c8db")
        self._screen_box.grid(row=1, column=0, columnspan=5, padx=14,
                               pady=(0, 6), sticky="ew")
        self._screen_box.configure(state="disabled")

        screen_btns = ctk.CTkFrame(screen_card, fg_color="transparent")
        screen_btns.grid(row=2, column=0, columnspan=5, padx=10, pady=(0, 10), sticky="w")

        ctk.CTkButton(screen_btns, text="Обновить список", font=FONT_SMALL,
                       width=140, command=self._refresh_screens).pack(side="left", padx=4)
        self._btn_screen_toggle = ctk.CTkButton(
            screen_btns, text="Запустить CS2", font=FONT_SMALL,
            fg_color="#238636", hover_color="#2ea043",
            width=175, command=self._toggle_cs2_screen)
        self._btn_screen_toggle.pack(side="left", padx=4)
        ctk.CTkButton(screen_btns, text="Вывод screen → лог", font=FONT_SMALL,
                       fg_color="#6e40c9", hover_color="#8957e5",
                       width=155, command=self._view_screen_log).pack(side="left", padx=4)

        self._screen_name = ctk.CTkEntry(screen_btns, placeholder_text="имя сессии",
                                          font=FONT_SMALL, width=130)
        self._screen_name.insert(0, "cs2")
        self._screen_name.pack(side="left", padx=4)

        self._auto_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(screen_btns, text="Авто-обновление", font=FONT_SMALL,
                         variable=self._auto_var,
                         command=self._toggle_auto).pack(side="left", padx=(12, 4))

    # ─────────────────────────── Доп. окна ────────────────────────────────────

    def _open_config_window(self):
        if self._config_win and self._config_win.winfo_exists():
            self._config_win.focus()
            return
        self._config_win = ConfigWindow(self)
        self._config_win.bind("<Destroy>", lambda _: setattr(self, "_config_win", None))

    def _open_stats_window(self):
        if self._stats_win and self._stats_win.winfo_exists():
            self._stats_win.focus()
            return
        self._stats_win = StatsWindow(self)
        self._stats_win.bind("<Destroy>", lambda _: setattr(self, "_stats_win", None))

    def _open_bracket_window(self):
        if self._bracket_win and self._bracket_win.winfo_exists():
            self._bracket_win.focus()
            return
        self._bracket_win = BracketWindow(self)
        self._bracket_win.bind("<Destroy>", lambda _: setattr(self, "_bracket_win", None))

    # ─────────────────────────── Лог ──────────────────────────────────────────

    def _copy_selection(self, event=None):
        try:
            text = self._log_box._textbox.get("sel.first", "sel.last")
            self.clipboard_clear()
            self.clipboard_append(text)
        except Exception:
            pass
        return "break"

    def _copy_all_log(self):
        text = self._log_box._textbox.get("1.0", "end")
        self.clipboard_clear()
        self.clipboard_append(text)

    def _append_log(self, text: str):
        self._log_box.configure(state="normal")
        self._log_box.insert("end", text + "\n")
        self._log_box.see("end")
        self._log_box.configure(state="disabled")

    def _clear_log(self):
        self._log_box.configure(state="normal")
        self._log_box.delete("1.0", "end")
        self._log_box.configure(state="disabled")
        self._set_status("idle")

    def _set_status(self, state: str):
        colors = {"idle": "gray", "running": "#d29922", "done": "#3fb950", "error": "#f85149"}
        labels = {"idle": "● Ожидание", "running": "● Выполняется...",
                  "done": "● Готово", "error": "● Ошибка"}
        self._status_label.configure(
            text=labels.get(state, state),
            text_color=colors.get(state, "gray"))

    def _poll_log(self):
        try:
            while True:
                self._append_log(self._log_queue.get_nowait())
        except queue.Empty:
            pass
        self.after(40, self._poll_log)

    # ─────────────────────────── Форма ────────────────────────────────────────

    def _get_params(self) -> dict:
        f = self._fields
        pw = f["password"].get().strip() or None
        sudo_pw = f["sudo_pass"].get().strip() or None
        return {
            "host":          f["host"].get().strip(),
            "port":          int(f["port"].get().strip() or "22"),
            "username":      f["username"].get().strip(),
            "password":      pw,
            "sudo_password": sudo_pw or pw,
            "key_path":      f["key_path"].get().strip() or None,
            "cs2_dir":       f["cs2_dir"].get().strip() or "~/cs2server",
            "steam_login":   f["steam_login"].get().strip() or "anonymous",
            "guard_code":    f["guard_code"].get().strip() or None,
            "gslt":          f["gslt"].get().strip() or None,
        }

    def _validate(self, p: dict) -> bool:
        if not p["host"]:
            self._log_queue.put("[!] Укажите хост / IP сервера"); return False
        if not p["username"]:
            self._log_queue.put("[!] Укажите имя пользователя"); return False
        if not p["password"] and not p["key_path"]:
            self._log_queue.put("[!] Укажите SSH пароль или путь к ключу"); return False
        return True

    def _set_buttons(self, enabled: bool):
        state = "normal" if enabled else "disabled"
        stop_state = "disabled" if enabled else "normal"
        for b in self._step_btns.values():
            b.configure(state=state)
        self._btn_all.configure(state=state)
        self._btn_smart.configure(state=state)
        self._btn_check.configure(state=state)
        self._btn_stop.configure(state=stop_state)

    def _stop_operation(self):
        if self._running:
            self._stop_event.set()
            self._log_queue.put("[!] Остановка операции...")

    # ─────────────────────────── Настройки ────────────────────────────────────

    def _save_settings(self):
        f = self._fields
        data = {
            "host":         f["host"].get().strip(),
            "port":         f["port"].get().strip(),
            "username":     f["username"].get().strip(),
            "password":     f["password"].get(),
            "sudo_pass":    f["sudo_pass"].get(),
            "key_path":     f["key_path"].get().strip(),
            "cs2_dir":      f["cs2_dir"].get().strip(),
            "steam_login":  f["steam_login"].get().strip(),
            "gslt":         f["gslt"].get().strip(),
            "screen_name":  self._screen_name.get().strip(),
            "screen_auto":  self._auto_var.get(),
        }
        try:
            with open(SETTINGS_FILE, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _load_settings(self):
        if not os.path.exists(SETTINGS_FILE):
            return
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except Exception:
            return
        for key in ("host", "port", "username", "password", "sudo_pass",
                "key_path", "cs2_dir", "steam_login", "guard_code", "gslt"):
            if key in data and data[key]:
                entry = self._fields[key]
                entry.delete(0, "end")
                entry.insert(0, data[key])
        if data.get("screen_name"):
            self._screen_name.delete(0, "end")
            self._screen_name.insert(0, data["screen_name"])
        self._auto_var.set(data.get("screen_auto", True))

    # ─────────────────────────── Провижининг ──────────────────────────────────

    def _run_step(self, step: str):
        if self._running:
            return
        p = self._get_params()
        if not self._validate(p):
            return
        self._save_settings()
        self._stop_event.clear()
        self._clear_log()
        self._running = True
        self._set_status("running")
        self._set_buttons(False)
        self._log_queue.put(f"[→] Запуск шага: {step}")
        self._log_queue.put(f"[→] Сервер: {p['username']}@{p['host']}:{p['port']}\n")
        threading.Thread(target=self._worker, args=(step, p), daemon=True).start()

    def _worker(self, step: str, p: dict):
        def log(msg): self._log_queue.put(str(msg))

        try:
            prov = ServerProvisioner(
                host=p["host"], port=p["port"], username=p["username"],
                password=p["password"], sudo_password=p["sudo_password"],
                key_path=p["key_path"], cs2_dir=p["cs2_dir"],
                log_callback=log,
                stop_event=self._stop_event,
                steam_guard_code=p["guard_code"],
            )
            with prov:
                if   step == "steamcmd": prov.install_steamcmd()
                elif step == "cs2":      prov.install_cs2(p["steam_login"])
                elif step == "metamod":  prov.install_metamod()
                elif step == "matchzy":  prov.install_matchzy()
                elif step == "check":
                    result = prov.check_installation()
                    log("")
                    for k, v in result.items():
                        icon = "✓" if v else "✗"
                        status = "установлен" if v else "НЕ найден"
                        log(f"  {icon}  {k:<12} {status}")
                elif step == "smart":
                    prov.provision_smart(steam_login=p["steam_login"])
                else:
                    prov.provision_all(steam_login=p["steam_login"])
            self.after(0, lambda: self._set_status("done"))
            log("\n[✓] Готово.")
        except SSHProvisionerError as e:
            log(f"\n[✗] Ошибка: {e}")
            self.after(0, lambda: self._set_status("error"))
        except Exception as e:
            log(f"\n[✗] Неожиданная ошибка: {e}")
            self.after(0, lambda: self._set_status("error"))
        finally:
            self._running = False
            self.after(0, lambda: self._set_buttons(True))

    # ─────────────────────────── Screen-сессии ────────────────────────────────

    def _ssh_quick(self, cmd: str, sudo_password: str = None) -> tuple[int, str]:
        """Быстрый SSH вызов (для screen-панели, в отдельном потоке)."""
        p = self._get_params()
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        kw = dict(hostname=p["host"], port=p["port"],
                  username=p["username"], timeout=10)
        if p["key_path"]:
            kw["key_filename"] = p["key_path"]
        elif p["password"]:
            kw["password"] = p["password"]
        try:
            client.connect(**kw)
            stdin, stdout, stderr = client.exec_command(cmd, timeout=30)
            if sudo_password and "sudo -S" in cmd:
                try:
                    stdin.write(sudo_password + "\n")
                    stdin.flush()
                    stdin.channel.shutdown_write()
                except Exception:
                    pass
            out = stdout.read().decode(errors="replace").strip()
            err = stderr.read().decode(errors="replace").strip()
            code = stdout.channel.recv_exit_status()
            return code, out or err
        except Exception as e:
            return -1, str(e)
        finally:
            client.close()

    def _refresh_screens(self):
        def run():
            code, out = self._ssh_quick("screen -ls 2>&1 || echo '(screen не установлен)'")
            self.after(0, lambda: self._show_screens(out))
        threading.Thread(target=run, daemon=True).start()

    def _show_screens(self, text: str):
        self._screen_box.configure(state="normal")
        self._screen_box.delete("1.0", "end")
        self._screen_box.insert("end", text or "(нет активных сессий)")
        self._screen_box.configure(state="disabled")

        session = self._screen_name.get().strip() or "cs2"
        self._sync_screen_toggle_button(text or "", session)

    def _sync_screen_toggle_button(self, text: str, session: str):
        active = self._is_screen_session_active(text, session)
        if active:
            self._btn_screen_toggle.configure(
                text="Остановить CS2",
                fg_color="#b91c1c",
                hover_color="#dc2626",
            )
        else:
            self._btn_screen_toggle.configure(
                text="Запустить CS2",
                fg_color="#238636",
                hover_color="#2ea043",
            )

    @staticmethod
    def _is_screen_session_active(screen_list_text: str, session: str) -> bool:
        marker = f".{session}"
        return marker in screen_list_text and "Detached" in screen_list_text or marker in screen_list_text and "Attached" in screen_list_text

    def _stop_cs2_screen(self):
        session = self._screen_name.get().strip() or "cs2"

        def run():
            self._log_queue.put(f"[screen] Остановка сессии '{session}'...")
            code, out = self._ssh_quick(f"screen -S {session} -X quit 2>&1 || true")
            if code == 0:
                self._log_queue.put(f"[screen] Сессия '{session}' остановлена.")
            else:
                self._log_queue.put(f"[screen] Ошибка остановки (код {code}): {out}")
            self._screen_log_offset = 0
            time.sleep(1)
            self._refresh_screens()
            if self._auto_var.get():
                self._poll_screen_log()

        threading.Thread(target=run, daemon=True).start()

    def _toggle_cs2_screen(self):
        session = self._screen_name.get().strip() or "cs2"

        def run():
            code, out = self._ssh_quick("screen -ls 2>&1 || true")
            if code >= 0 and self._is_screen_session_active(out, session):
                self.after(0, self._stop_cs2_screen)
            else:
                self.after(0, self._start_cs2_screen)

        threading.Thread(target=run, daemon=True).start()

    def _start_cs2_screen(self):
        p = self._get_params()
        cs2_dir = p["cs2_dir"]
        game_dir = f"{cs2_dir}/game"
        steamcmd_dir = "~/steamcmd"
        session = self._screen_name.get().strip() or "cs2"
        sudo_pw = p["sudo_password"]
        gslt = p["gslt"]

        def run():
            # Установить screen если нет
            code, _ = self._ssh_quick("which screen")
            if code != 0:
                self._log_queue.put("[screen] Устанавливаю screen...")
                install = (
                    "export DEBIAN_FRONTEND=noninteractive; "
                    "sudo -S -p '' apt-get install -y -q screen 2>/dev/null || "
                    "sudo -S -p '' yum install -y screen 2>/dev/null || true"
                )
                self._ssh_quick(install, sudo_password=sudo_pw)

            code, out = self._ssh_quick(f"test -x {game_dir}/cs2.sh && echo ok || echo missing")
            if code != 0 or "ok" not in out:
                self._log_queue.put(
                    f"[screen] Не найден исполняемый wrapper {game_dir}/cs2.sh. Проверьте установку CS2."
                )
                return

            # CS2 dedicated ожидает steamclient.so по пути ~/.steam/sdk64/steamclient.so.
            self._log_queue.put("[screen] Проверяю Steam SDK ссылки...")
            sdk_cmd = (
                "mkdir -p ~/.steam/sdk64 ~/.steam/sdk32 && "
                f"test -f {steamcmd_dir}/linux64/steamclient.so && "
                f"ln -sf {steamcmd_dir}/linux64/steamclient.so ~/.steam/sdk64/steamclient.so && "
                f"test -f {steamcmd_dir}/linux32/steamclient.so && "
                f"ln -sf {steamcmd_dir}/linux32/steamclient.so ~/.steam/sdk32/steamclient.so"
            )
            code, out = self._ssh_quick(sdk_cmd)
            if code != 0:
                self._log_queue.put(f"[screen] Не удалось подготовить steamclient.so: {out}")
                return

            # Убить старую сессию и запустить новую
            self._log_queue.put(f"[screen] Запуск сессии '{session}'...")
            self._ssh_quick(f"screen -S {session} -X quit 2>/dev/null; true")
            gslt_arg = f"+sv_setsteamaccount {gslt} " if gslt else ""
            start = (
                f"screen -dmS {session} bash -c '"
                f"cd {game_dir} ; "
                f"exec ./cs2.sh -dedicated -usercon -console -ip 0.0.0.0 -port 27015 "
                f"+map de_dust2 +game_alias competitive +exec server.cfg {gslt_arg}"
                f"2>&1 | tee {cs2_dir}/cs2.log'"
            )
            code, out = self._ssh_quick(start)
            if code == 0:
                self._log_queue.put(f"[screen] Сессия '{session}' создана.")
                time.sleep(3)
                code2, out2 = self._ssh_quick(f"screen -ls 2>&1 || true")
                if code2 >= 0 and self._is_screen_session_active(out2, session):
                    self._log_queue.put(f"[screen] Сервер CS2 запущен в сессии '{session}'.")
                    if self._auto_var.get() and self._screen_log_offset == 0:
                        self._poll_screen_log()
                else:
                    log_cmd = f"tail -80 {cs2_dir}/cs2.log 2>/dev/null || echo '(лог пуст)'"
                    _, log_out = self._ssh_quick(log_cmd)
                    self._log_queue.put(f"[screen] CS2 завершился сразу после старта. Последние строки лога:")
                    self._log_queue.put(log_out or "(лог пуст)")
            else:
                self._log_queue.put(f"[screen] Ошибка (код {code}): {out}")
            time.sleep(1)
            self._refresh_screens()
        threading.Thread(target=run, daemon=True).start()

    def _view_screen_log(self):
        p = self._get_params()
        cs2_dir = p["cs2_dir"]
        session = self._screen_name.get().strip() or "cs2"
        log_file = f"{cs2_dir}/cs2.log"
        cmd = (
            "python3 - <<'PY'\n"
            "from pathlib import Path\n"
            f"path = Path('{log_file}').expanduser()\n"
            "if path.exists():\n"
            "    data = path.read_text(errors='replace').splitlines()[-60:]\n"
            "    print(f'__SIZE__:{path.stat().st_size}')\n"
            "    print('\\n'.join(data))\n"
            "else:\n"
            "    print('__SIZE__:0')\n"
            "PY"
        )

        def run():
            code, out = self._ssh_quick(cmd)
            payload = out or ""
            size_line, _, text = payload.partition("\n")
            if size_line.startswith("__SIZE__:"):
                try:
                    self._screen_log_offset = int(size_line.split(":", 1)[1])
                except ValueError:
                    self._screen_log_offset = 0
            else:
                text = payload
                self._screen_log_offset = 0
            self._log_queue.put(f"\n{'─' * 50}")
            self._log_queue.put(f"  Лог сессии '{session}'")
            self._log_queue.put(f"{'─' * 50}")
            self._log_queue.put(text or "(лог пуст)")
            self._log_queue.put(f"{'─' * 50}\n")
        threading.Thread(target=run, daemon=True).start()

    def _poll_screen_log(self):
        p = self._get_params()
        cs2_dir = p["cs2_dir"]
        session = self._screen_name.get().strip() or "cs2"
        log_file = f"{cs2_dir}/cs2.log"

        def run():
            size_cmd = f"python3 - <<'PY'\nfrom pathlib import Path\npath = Path('{log_file}').expanduser()\nprint(path.stat().st_size if path.exists() else 0)\nPY"
            code, out = self._ssh_quick(size_cmd)
            if code != 0:
                return
            try:
                size = int((out or "0").strip() or "0")
            except ValueError:
                return

            if size <= 0:
                self._screen_log_offset = 0
                return

            if size < self._screen_log_offset:
                self._screen_log_offset = 0

            if size == self._screen_log_offset:
                return

            start_pos = self._screen_log_offset + 1
            read_cmd = (
                f"python3 - <<'PY'\n"
                "from pathlib import Path\n"
                f"path = Path('{log_file}').expanduser()\n"
                f"start = {start_pos}\n"
                "if path.exists():\n"
                "    with path.open('rb') as fh:\n"
                "        fh.seek(max(0, start - 1))\n"
                "        data = fh.read().decode(errors='replace')\n"
                "    print(data, end='')\n"
                "PY"
            )
            code, out = self._ssh_quick(read_cmd)
            if code != 0:
                return
            text = out or ""
            if not text.strip():
                return

            if self._screen_log_offset == 0:
                self._log_queue.put(f"\n{'─' * 50}")
                self._log_queue.put(f"  Авто-лог сессии '{session}'")
                self._log_queue.put(f"{'─' * 50}")
            self._log_queue.put(text.rstrip("\n"))
            if self._screen_log_offset == 0:
                self._log_queue.put(f"{'─' * 50}\n")

            self._screen_log_offset = size

        threading.Thread(target=run, daemon=True).start()


    # ─────────────────────────── Авто-обновление screen ─────────────────────────

    def _toggle_auto(self):
        self._save_settings()
        if not self._auto_var.get():
            self._screen_log_offset = 0
        else:
            self._refresh_screens()
            self._poll_screen_log()

    def _screen_poll(self):
        """Авто-обновление списка screen-сессий и cs2.log каждые 5 с."""
        if self._auto_var.get():
            host = self._fields["host"].get().strip()
            if host and not self._running:
                self._refresh_screens()
                self._poll_screen_log()
        self.after(5_000, self._screen_poll)


# ─────────────────────────── Точка входа ──────────────────────────────────────

if __name__ == "__main__":
    app = App()
    app.mainloop()
