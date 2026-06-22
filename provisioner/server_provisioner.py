"""
Модуль автоматической установки CS2 сервера через SSH.
Шаги: SSH → SteamCMD → CS2 → Metamod → MatchZy
"""

import paramiko
import time
import re


# Актуальные ссылки для скачивания
METAMOD_URL = "https://github.com/alliedmodders/metamod-source/releases/download/2.0.0.1401/mmsource-2.0.0-git1401-linux.tar.gz"
MATCHZY_RELEASES_URL = "https://api.github.com/repos/shobhit-pathak/MatchZy/releases/latest"

# Путь установки CS2 по умолчанию
CS2_DEFAULT_DIR = "~/cs2server"
STEAMCMD_DIR = "~/steamcmd"


class SSHProvisionerError(Exception):
    pass


class ServerProvisioner:
    """
    Автоматическая установка CS2 + Metamod + MatchZy на удалённый Linux-сервер.
    """

    def __init__(self, host: str, port: int = 22, username: str = "root",
                 password: str = None, key_path: str = None,
                 sudo_password: str = None,
                 cs2_dir: str = CS2_DEFAULT_DIR,
                 log_callback=None,
                 stop_event=None,
                 steam_guard_code: str = None):
        """
        :param host:          IP или домен сервера
        :param port:          SSH-порт (по умолчанию 22)
        :param username:      Имя пользователя
        :param password:      SSH-пароль (если не используется ключ)
        :param key_path:      Путь к приватному SSH-ключу
        :param sudo_password: Пароль для sudo (если пользователь не root)
        :param cs2_dir:       Директория для установки CS2 на сервере
        :param log_callback:  Функция для вывода логов (по умолчанию print)
        """
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.key_path = key_path
        self.sudo_password = sudo_password
        self.cs2_dir = cs2_dir
        self._log = log_callback or print
        self._client: paramiko.SSHClient = None
        self._sudo = ""   # будет заполнено после connect()
        self._stop_event = stop_event  # threading.Event — установить чтобы прервать
        self.steam_guard_code = steam_guard_code

    # ─────────────────────────── SSH ───────────────────────────

    def connect(self):
        """Подключиться к серверу по SSH."""
        self._log(f"[SSH] Подключение к {self.host}:{self.port} ...")
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        connect_kwargs = dict(
            hostname=self.host,
            port=self.port,
            username=self.username,
            timeout=15,
        )
        if self.key_path:
            connect_kwargs["key_filename"] = self.key_path
        elif self.password:
            connect_kwargs["password"] = self.password
        else:
            raise SSHProvisionerError("Укажите password или key_path для подключения по SSH")

        client.connect(**connect_kwargs)
        self._client = client
        # Keepalive каждые 30 сек — не даёт SSH-соединению обрываться во время долгих команд
        self._client.get_transport().set_keepalive(30)
        self._log("[SSH] Подключение установлено.")
        # Определяем нужен ли sudo
        _, whoami, _ = self._run("id -u")
        if whoami.strip() == "0":
            self._sudo = ""          # уже root
        else:
            self._sudo = "sudo -S -p '' "  # обычный пользователь, пароль через stdin
            self._log(f"[SSH] Пользователь не root, будет использоваться sudo.")

    def disconnect(self):
        """Закрыть SSH-соединение."""
        if self._client:
            self._client.close()
            self._client = None
            self._log("[SSH] Соединение закрыто.")

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *_):
        self.disconnect()

    # ─────────────────────────── Helpers ───────────────────────────

    def _run(self, cmd: str, timeout: int = 300, get_pty: bool = False) -> tuple[int, str, str]:
        """
        Выполнить команду на сервере с построчным стримингом вывода в реальном времени.
        get_pty=True нужен для команд, которые проверяют наличие терминала (steamcmd).
        """
        if not self._client:
            raise SSHProvisionerError("SSH не подключён. Вызовите connect() сначала.")
        self._log(f"  $ {cmd}")
        stdin, stdout, stderr = self._client.exec_command(cmd, timeout=timeout, get_pty=get_pty)
        channel = stdout.channel

        def emit_lines(buffer: str, chunk: str, is_stdout: bool) -> str:
            text = buffer + chunk
            parts = re.split(r"(\r\n|\r|\n)", text)
            if len(parts) % 2 == 0:
                rest = ""
            else:
                rest = parts[-1]
                parts = parts[:-1]

            for index in range(0, len(parts), 2):
                line = parts[index].rstrip("\r\n")
                if line.strip():
                    self._log(f"    {line}")
                if is_stdout:
                    low = line.lower()
                    if get_pty and ("steam guard" in low or "two-factor" in low or
                                    "enter the current code" in low):
                        if self.steam_guard_code:
                            self._log("  [Steam Guard] Отправка кода...")
                            try:
                                stdin.write(self.steam_guard_code + "\n")
                                stdin.flush()
                            except Exception:
                                pass
                        else:
                            self._log("  [!] Steam Guard запрашивает код — заполните поле 'Guard код' в форме")
            return rest

        # Передать пароль sudo через stdin
        if "sudo -S" in cmd and self.sudo_password:
            try:
                count = cmd.count("sudo -S")
                for _ in range(count):
                    stdin.write(self.sudo_password + "\n")
                stdin.flush()
                if not get_pty:
                    stdin.channel.shutdown_write()
            except Exception:
                pass

        out_chunks = []
        err_chunks = []
        out_rest = ""
        err_rest = ""
        deadline = time.monotonic() + timeout if timeout else None

        while True:
            if self._stop_event and self._stop_event.is_set():
                channel.close()
                raise SSHProvisionerError("Операция остановлена пользователем.")

            made_progress = False

            if channel.recv_ready():
                chunk = channel.recv(4096).decode(errors="replace")
                if chunk:
                    made_progress = True
                    out_chunks.append(chunk)
                    out_rest = emit_lines(out_rest, chunk, is_stdout=True)

            if not get_pty and channel.recv_stderr_ready():
                chunk = channel.recv_stderr(4096).decode(errors="replace")
                if chunk:
                    made_progress = True
                    err_chunks.append(chunk)
                    err_rest = emit_lines(err_rest, chunk, is_stdout=False)

            if channel.exit_status_ready() and not channel.recv_ready() and (get_pty or not channel.recv_stderr_ready()):
                break

            if deadline and time.monotonic() > deadline:
                channel.close()
                raise SSHProvisionerError(
                    f"Команда превысила таймаут {timeout} сек: {cmd}"
                )

            if not made_progress:
                time.sleep(0.1)

        if out_rest.strip():
            self._log(f"    {out_rest}")
        if not get_pty and err_rest.strip():
            self._log(f"    {err_rest}")

        out = "".join(out_chunks).replace("\r\n", "\n").replace("\r", "\n").strip()
        err = "" if get_pty else "".join(err_chunks).replace("\r\n", "\n").replace("\r", "\n").strip()
        code = channel.recv_exit_status()
        return code, out, err

    def _run_or_raise(self, cmd: str, error_msg: str = None, timeout: int = 300,
                      get_pty: bool = False) -> str:
        code, out, err = self._run(cmd, timeout=timeout, get_pty=get_pty)
        if code != 0:
            msg = error_msg or f"Команда завершилась с кодом {code}"
            detail = (err or out or "(нет вывода)").strip()
            raise SSHProvisionerError(f"{msg}\n{detail}")
        return out

    # ─────────────────────────── Шаг 1: SteamCMD ───────────────────────────

    def install_steamcmd(self):
        """Установить SteamCMD на сервере."""
        self._log("\n[ШАГ 1] Установка SteamCMD...")

        # Определяем дистрибутив
        _, distro, _ = self._run("cat /etc/os-release | grep '^ID='")

        # Зависимости
        if "debian" in distro or "ubuntu" in distro:
            self._log("  Обнаружен Debian/Ubuntu, установка зависимостей...")
            self._run(f"{self._sudo}dpkg --add-architecture i386 2>/dev/null; {self._sudo}apt-get update -qq")
            self._run_or_raise(
                f"env DEBIAN_FRONTEND=noninteractive {self._sudo}apt-get install -y -qq "
                "lib32gcc-s1 lib32stdc++6 wget curl tar",
                "Не удалось установить зависимости (apt)",
                timeout=180
            )
        elif "centos" in distro or "rhel" in distro or "fedora" in distro:
            self._log("  Обнаружен RHEL/CentOS/Fedora, установка зависимостей...")
            self._run_or_raise(
                f"{self._sudo}yum install -y glibc.i686 libstdc++.i686 wget curl tar",
                "Не удалось установить зависимости (yum)",
                timeout=180
            )

        # Скачать и распаковать SteamCMD
        self._run_or_raise(f"mkdir -p {STEAMCMD_DIR}")
        self._run_or_raise(
            f"wget -q -O /tmp/steamcmd_linux.tar.gz "
            f"https://steamcdn-a.akamaihd.net/client/installer/steamcmd_linux.tar.gz",
            "Не удалось скачать SteamCMD",
            timeout=120
        )
        self._run_or_raise(
            f"tar -xzf /tmp/steamcmd_linux.tar.gz -C {STEAMCMD_DIR}",
            "Не удалось распаковать SteamCMD"
        )

        # CS2 dedicated ожидает steamclient.so в ~/.steam/sdk64 и ~/.steam/sdk32.
        self._run_or_raise(
            f"mkdir -p ~/.steam/sdk64 ~/.steam/sdk32 && "
            f"ln -sf {STEAMCMD_DIR}/linux64/steamclient.so ~/.steam/sdk64/steamclient.so && "
            f"ln -sf {STEAMCMD_DIR}/linux32/steamclient.so ~/.steam/sdk32/steamclient.so",
            "Не удалось подготовить Steam SDK ссылки для gameserver"
        )
        self._log("[ШАГ 1] SteamCMD установлен.")

    # ─────────────────────────── Шаг 2: CS2 ───────────────────────────

    def install_cs2(self, steam_login: str = "anonymous"):
        """
        Установить CS2 Dedicated Server через SteamCMD.
        AppID CS2 DS = 730.
        """
        self._log("\n[ШАГ 2] Установка CS2 Dedicated Server (это займёт время)...")
        self._run_or_raise(f"mkdir -p {self.cs2_dir}")

        # Первый запуск без аргументов — steamcmd обновит себя
        self._log("  Инициализация SteamCMD (само-обновление)...")
        self._run(f"{STEAMCMD_DIR}/steamcmd.sh +quit", timeout=180, get_pty=True)

        # Диагностика сети до попытки скачивания
        self._log("  Проверка сети до Steam CDN...")
        _, ping_out, _ = self._run(
            "curl -s --max-time 8 -o /dev/null -w '%{http_code} / time=%{time_total}s' "
            "https://api.steampowered.com/ 2>/dev/null || echo 'FAIL'"
        )
        self._log(f"    api.steampowered.com: {ping_out.strip()}")
        _, df_out, _ = self._run("df -h ~ 2>/dev/null | tail -1")
        self._log(f"    Диск: {df_out.strip()}")

        steamcmd_script = (
            f"+@sSteamCmdForcePlatformType linux "
            f"+force_install_dir {self.cs2_dir} "
            f"+login {steam_login} "
            f"+app_update 730 validate "
            f"+quit"
        )
        cmd = f"{STEAMCMD_DIR}/steamcmd.sh {steamcmd_script}"
        self._log("  Запуск установки CS2 (может занять 20–40 минут)...")

        # Стратегия повторов:
        #   code=0                       → успех
        #   code=8 + "Restarting"        → steamcmd само-обновился, повтор сразу
        #   code=8 + "0x202"/"unknown"   → Steam CDN throttling, повтор через 30 с
        #   остальное                    → немедленный выход
        MAX_RETRIES = 8
        THROTTLE_WAIT = 30  # секунд между попытками при CDN-ошибке
        code, out, err = 8, "", ""
        for attempt in range(MAX_RETRIES):
            code, out, err = self._run(cmd, timeout=7200, get_pty=True)
            if code == 0:
                break
            out_low = out.lower()
            if code == 8 and "restarting steamcmd" in out_low and "error!" not in out_low:
                self._log(f"  SteamCMD обновился, перезапуск ({attempt + 1}/{MAX_RETRIES})...")
                continue
            if "0x202" in out or "0x206" in out or "progress: 0.00" in out:
                if attempt + 1 < MAX_RETRIES:
                    self._log(f"  Очистка appcache SteamCMD...")
                    self._run("rm -rf ~/Steam/appcache/ 2>/dev/null; true")
                    self._log(
                        f"  Steam CDN throttling (попытка {attempt + 1}/{MAX_RETRIES}), "
                        f"ожидание {THROTTLE_WAIT} с..."
                    )
                    self._run(f"sleep {THROTTLE_WAIT}")
                    continue
            # Любая другая ошибка — выходим
            break

        if "fully installed" in out.lower() or code == 0:
            self._log("[ШАГ 2] CS2 успешно установлен.")
        elif "0x202" in out or "state is 0x" in out or "progress: 0.00" in out:
            _, df_out, _ = self._run("df -h ~ 2>/dev/null | tail -1")
            raise SSHProvisionerError(
                f"SteamCMD: Steam CDN не отдаёт файлы (0x202/throttling).\n"
                f"Возможные причины: нет места на диске, временная проблема Steam.\n"
                f"Свободное место: {df_out.strip()}\n"
                f"Попробуйте запустить шаг CS2 повторно через несколько минут."
            )
        else:
            raise SSHProvisionerError(f"SteamCMD завершился с ошибкой (код {code})")

    # ─────────────────────────── Шаг 3: Metamod ───────────────────────────

    def install_metamod(self, metamod_url: str = None):
        """
        Установить Metamod:Source в CS2.
        Автоматически определяет ссылку на последнюю dev-сборку с sourcemm.net.
        """
        self._log("\n[ШАГ 3] Установка Metamod:Source...")
        cs2_game_dir = f"{self.cs2_dir}/game/csgo"

        # Определить актуальную ссылку
        if metamod_url:
            url = metamod_url
        else:
            self._log("  Получение ссылки на последний Metamod с sourcemm.net...")
            _, listing, _ = self._run(
                "curl -LfsS --max-time 20 'https://www.sourcemm.net/downloads.php/?branch=master' 2>/dev/null",
                timeout=25
            )
            import re as _re
            matches = _re.findall(
                r'https://github\.com/alliedmodders/metamod-source/releases/download/[^"\']+mmsource-[^"\']+linux\.tar\.gz',
                listing
            )
            if matches:
                url = matches[0]
                self._log(f"  Metamod URL: {url}")
            else:
                url = METAMOD_URL
                self._log(f"  sourcemm.net недоступен, fallback: {url}")

        # Скачать архив без PTY/прогресса: curl надёжнее отрабатывает в SSH-канале
        self._run_or_raise(
            f"curl -LfsS --connect-timeout 20 --max-time 600 -o /tmp/metamod.tar.gz '{url}'",
            "Не удалось скачать Metamod:Source",
            timeout=620
        )

        # Создать директорию addons и распаковать
        self._run_or_raise(f"mkdir -p {cs2_game_dir}/addons")
        self._run_or_raise(
            f"tar -xzf /tmp/metamod.tar.gz -C {cs2_game_dir}",
            "Не удалось распаковать Metamod:Source"
        )

        # Прописать gameinfo.gi: добавить Game csgo/addons/metamod в SearchPaths
        gameinfo = f"{cs2_game_dir}/gameinfo.gi"
        code, content, _ = self._run(f"cat {gameinfo}")
        if code != 0:
            self._log(f"  [!] gameinfo.gi не найден: {gameinfo} — пропускаем патч")
        elif "metamod" not in content.lower():
            self._log("  Патчим gameinfo.gi для Metamod...")
            patch_cmd = (
                "python3 - <<'PY'\n"
                "from pathlib import Path\n"
                "import re\n"
                f"path = Path('{gameinfo}')\n"
                "content = path.read_text()\n"
                "if 'csgo/addons/metamod' not in content:\n"
                "    updated = re.sub(\n"
                "        r'(SearchPaths\\s*\\{\\s*\\n(?:[ \\t]*Game_LowViolence[^\\n]*\\n)?)',\n"
                "        r'\\1\\t\\t\\tGame\\t\\t\\tcsgo/addons/metamod\\n',\n"
                "        content,\n"
                "        count=1,\n"
                "    )\n"
                "    if updated == content:\n"
                "        updated = re.sub(\n"
                "            r'(SearchPaths\\s*\\{\\s*\\n)',\n"
                "            r'\\1\\t\\t\\tGame\\t\\t\\tcsgo/addons/metamod\\n',\n"
                "            content,\n"
                "            count=1,\n"
                "        )\n"
                "    path.write_text(updated)\n"
                "PY"
            )
            code2, _, err2 = self._run(patch_cmd)
            if code2 != 0:
                self._log(f"  [!] Не удалось запатчить gameinfo.gi: {err2}")
            else:
                self._log("  gameinfo.gi успешно патчен")
        else:
            self._log("  gameinfo.gi уже содержит metamod — пропускаем.")

        self._log("[ШАГ 3] Metamod:Source установлен.")

    # ─────────────────────────── Шаг 4: MatchZy ───────────────────────────

    def install_matchzy(self, matchzy_version: str = None):
        """
        Установить плагин MatchZy.
        Скачивает последний релиз с GitHub или конкретную версию.
        """
        self._log("\n[ШАГ 4] Установка MatchZy + CounterStrikeSharp...")
        cs2_game_dir = f"{self.cs2_dir}/game/csgo"

        # Получить ссылку на последний релиз
        if matchzy_version:
            zip_url = (
                f"https://github.com/shobhit-pathak/MatchZy/releases/download/"
                f"{matchzy_version}/MatchZy-{matchzy_version}-with-cssharp-linux.zip"
            )
        else:
            self._log("  Получаем Linux-релиз MatchZy с встроенным CounterStrikeSharp...")
            code, api_response, _ = self._run(
                "curl -s https://api.github.com/repos/shobhit-pathak/MatchZy/releases/latest",
                timeout=30
            )
            # Ищем Linux-архив со встроенным CounterStrikeSharp
            match = re.search(r'"browser_download_url":\s*"([^"]+with-cssharp-linux\.zip)"', api_response)
            if match:
                zip_url = match.group(1)
                self._log(f"  Найден релиз: {zip_url}")
            else:
                # Fallback — берём известную стабильную Linux-сборку со встроенным CSSharp
                zip_url = (
                    "https://github.com/shobhit-pathak/MatchZy/releases/download/"
                    "0.8.15/MatchZy-0.8.15-with-cssharp-linux.zip"
                )
                self._log(f"  GitHub API недоступен, используем fallback: {zip_url}")

        # Установить unzip если нет
        self._run(f"which unzip >/dev/null 2>&1 || {self._sudo}apt-get install -y -qq unzip || {self._sudo}yum install -y unzip")

        # Скачать и распаковать без PTY/прогресса: curl надёжнее отрабатывает в SSH-канале
        self._run_or_raise(
            f"curl -LfsS --connect-timeout 20 --max-time 300 -o /tmp/matchzy.zip '{zip_url}'",
            "Не удалось скачать MatchZy",
            timeout=320
        )
        self._run_or_raise(f"mkdir -p {cs2_game_dir}/addons")
        self._run_or_raise(
            f"unzip -o -q /tmp/matchzy.zip -d {cs2_game_dir}",
            "Не удалось распаковать MatchZy"
        )

        code_css, _, _ = self._run(f"test -d {cs2_game_dir}/addons/counterstrikesharp")
        code_plugin, _, _ = self._run(f"test -d {cs2_game_dir}/addons/counterstrikesharp/plugins/MatchZy")
        if code_css != 0 or code_plugin != 0:
            raise SSHProvisionerError(
                "Архив MatchZy распакован, но CounterStrikeSharp или плагин MatchZy не найдены в addons."
            )

        self._log("[ШАГ 4] MatchZy и CounterStrikeSharp установлены.")

    # ─────────────────────────── Полная установка ───────────────────────────

    def provision_all(self, steam_login: str = "anonymous",
                      metamod_url: str = None,
                      matchzy_version: str = None):
        """Полный цикл установки: SteamCMD → CS2 → Metamod → MatchZy."""
        self._log("=" * 50)
        self._log("Начало автоматического провижининга CS2 сервера")
        self._log("=" * 50)
        self.install_steamcmd()
        self.install_cs2(steam_login=steam_login)
        self.install_metamod(metamod_url=metamod_url)
        self.install_matchzy(matchzy_version=matchzy_version)
        self._log("\n" + "=" * 50)
        self._log("Провижининг завершён! CS2 + Metamod + MatchZy установлены.")
        self._log(f"Сервер находится в: {self.cs2_dir}")
        self._log("=" * 50)

    def provision_smart(self, steam_login: str = "anonymous",
                        metamod_url: str = None,
                        matchzy_version: str = None):
        """Умная установка: пропускает уже установленные компоненты."""
        self._log("=" * 50)
        self._log("Умный провижининг — проверка текущего состояния...")
        self._log("=" * 50)
        status = self.check_installation()
        steps = [
            ("steamcmd", "SteamCMD",  lambda: self.install_steamcmd()),
            ("cs2",      "CS2",       lambda: self.install_cs2(steam_login=steam_login)),
            ("metamod",  "Metamod",   lambda: self.install_metamod(metamod_url=metamod_url)),
            ("matchzy",  "MatchZy",   lambda: self.install_matchzy(matchzy_version=matchzy_version)),
        ]
        for key, name, install_fn in steps:
            if status.get(key):
                self._log(f"  ✓ {name} уже установлен — пропускаем.")
            else:
                self._log(f"  ✗ {name} не найден — устанавливаем...")
                install_fn()
        self._log("\n" + "=" * 50)
        self._log("Провижининг завершён!")
        self._log("=" * 50)

    # ─────────────────────────── Статус ───────────────────────────

    def check_installation(self) -> dict:
        """Проверить, что всё установлено корректно."""
        result = {}

        code, _, _ = self._run(f"test -f {STEAMCMD_DIR}/steamcmd.sh")
        result["steamcmd"] = code == 0

        code, _, _ = self._run(f"test -d {self.cs2_dir}/game")
        result["cs2"] = code == 0

        code, _, _ = self._run(f"test -d {self.cs2_dir}/game/csgo/addons/metamod")
        result["metamod"] = code == 0

        code, _, _ = self._run(f"test -d {self.cs2_dir}/game/csgo/addons/counterstrikesharp")
        result["cssharp"] = code == 0

        code, _, _ = self._run(f"test -d {self.cs2_dir}/game/csgo/addons/counterstrikesharp/plugins/MatchZy")
        result["matchzy"] = result["cssharp"] and code == 0

        return result
