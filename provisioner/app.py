"""
CS2 Server Provisioner — установка CS2 + Metamod + MatchZy через SSH
"""
from flask import Flask, render_template, jsonify, request, Response
from server_provisioner import ServerProvisioner, SSHProvisionerError
import threading
import uuid
import json
import time
app = Flask(__name__, static_folder='static', template_folder='templates')

# Хранилище задач в памяти: task_id -> {status, logs, error}
_tasks: dict = {}


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/provision/start', methods=['POST'])
def start_provision():
    """Запустить установку в фоновом потоке, вернуть task_id"""
    data = request.json or {}

    if not data.get('host') or not data.get('username'):
        return jsonify({'error': "Поля 'host' и 'username' обязательны"}), 400
    if not data.get('password') and not data.get('key_path'):
        return jsonify({'error': "Укажите 'password' или 'key_path'"}), 400

    task_id = str(uuid.uuid4())
    _tasks[task_id] = {'status': 'running', 'logs': [], 'error': None}

    def run():
        logs = _tasks[task_id]['logs']

        def log(msg):
            logs.append(str(msg))

        try:
            provisioner = ServerProvisioner(
                host=data['host'],
                port=int(data.get('port', 22)),
                username=data['username'],
                password=data.get('password'),
                key_path=data.get('key_path'),
                sudo_password=data.get('sudo_password') or data.get('password'),
                cs2_dir=data.get('cs2_dir', '~/cs2server'),
                log_callback=log,
            )
            step = data.get('step', 'all')
            with provisioner:
                if step == 'steamcmd':
                    provisioner.install_steamcmd()
                elif step == 'cs2':
                    provisioner.install_cs2(steam_login=data.get('steam_login', 'anonymous'))
                elif step == 'metamod':
                    provisioner.install_metamod(metamod_url=data.get('metamod_url'))
                elif step == 'matchzy':
                    provisioner.install_matchzy(matchzy_version=data.get('matchzy_version'))
                elif step == 'check':
                    result = provisioner.check_installation()
                    log(json.dumps(result, ensure_ascii=False))
                else:
                    provisioner.provision_all(
                        steam_login=data.get('steam_login', 'anonymous'),
                        metamod_url=data.get('metamod_url'),
                        matchzy_version=data.get('matchzy_version'),
                    )
            _tasks[task_id]['status'] = 'done'
        except SSHProvisionerError as exc:
            _tasks[task_id]['status'] = 'error'
            _tasks[task_id]['error'] = str(exc)
        except Exception as exc:
            _tasks[task_id]['status'] = 'error'
            _tasks[task_id]['error'] = str(exc)

    threading.Thread(target=run, daemon=True).start()
    return jsonify({'task_id': task_id})


@app.route('/api/provision/stream/<task_id>')
def stream_logs(task_id):
    """SSE-поток логов задачи"""
    def generate():
        last_idx = 0
        while True:
            task = _tasks.get(task_id)
            if task is None:
                yield f"data: {json.dumps({'error': 'Задача не найдена'})}\n\n"
                return
            logs = task['logs']
            while last_idx < len(logs):
                yield f"data: {json.dumps({'log': logs[last_idx]})}\n\n"
                last_idx += 1
            if task['status'] != 'running':
                yield f"data: {json.dumps({'done': True, 'status': task['status'], 'error': task['error']})}\n\n"
                return
            time.sleep(0.3)

    return Response(generate(), mimetype='text/event-stream',
                    headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})


@app.route('/api/provision/status/<task_id>')
def task_status(task_id):
    """Текущий статус и все логи задачи"""
    task = _tasks.get(task_id)
    if task is None:
        return jsonify({'error': 'Задача не найдена'}), 404
    return jsonify({'status': task['status'], 'logs': task['logs'], 'error': task['error']})


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)

