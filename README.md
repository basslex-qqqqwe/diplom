# CS2 Server Provisioner

Минимальный гайд по запуску desktop-приложения.

## Требования

- Python 3.10+
- Доступ к SSH-серверу (для установки/управления CS2)

## Установка

Из корня проекта:

### Windows (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r provisioner\requirements.txt
```

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r provisioner/requirements.txt
```

## Запуск

Из корня проекта:

### Windows

```powershell
python provisioner\desktop_app.py
```

### Linux / macOS

```bash
python3 provisioner/desktop_app.py
```

## Что где

- Шаблоны матчей: `mtchcfgs/`
- Сгенерированные cfg: `mtchcfgs/generated/`
- CSV статистики по умолчанию: `abibeki.csv`
- Локальные настройки GUI: `provisioner/settings.json`
