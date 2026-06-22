"use strict";

let _evtSource = null;

// ── Утилиты ──────────────────────────────────────────────────────────────────

function getFormData() {
  return {
    host: document.getElementById("f-host").value.trim(),
    port: parseInt(document.getElementById("f-port").value) || 22,
    username: document.getElementById("f-user").value.trim(),
    password: document.getElementById("f-pass").value || null,
    sudo_password: document.getElementById("f-sudo").value || null,
    key_path: document.getElementById("f-key").value.trim() || null,
    cs2_dir: document.getElementById("f-cs2dir").value.trim() || "~/cs2server",
    steam_login:
      document.getElementById("f-steamlogin").value.trim() || "anonymous",
  };
}

function validate(data) {
  if (!data.host) {
    alert("Укажите хост / IP сервера");
    return false;
  }
  if (!data.username) {
    alert("Укажите имя пользователя");
    return false;
  }
  if (!data.password && !data.key_path) {
    alert("Укажите пароль или путь к SSH-ключу");
    return false;
  }
  return true;
}

// ── Лог ──────────────────────────────────────────────────────────────────────

const logEl = () => document.getElementById("log-output");
const badgeEl = () => document.getElementById("status-badge");

function appendLog(text) {
  const el = logEl();
  el.textContent += text + "\n";
  el.scrollTop = el.scrollHeight;
}

function clearLog() {
  logEl().textContent = "";
  setStatus("idle");
}

function setStatus(state) {
  const badge = badgeEl();
  badge.className = "status-badge status-" + state;
  const labels = {
    idle: "Ожидание",
    running: "Выполняется...",
    done: "Готово",
    error: "Ошибка",
  };
  badge.textContent = labels[state] || state;
}

// ── Блокировка кнопок ────────────────────────────────────────────────────────

function setButtons(disabled) {
  document.querySelectorAll(".step-btn, .btn-all, .btn-check").forEach((b) => {
    b.disabled = disabled;
  });
}

// ── Основная функция ─────────────────────────────────────────────────────────

async function runStep(step) {
  const data = getFormData();
  if (!validate(data)) return;

  // Остановить предыдущий поток если есть
  if (_evtSource) {
    _evtSource.close();
    _evtSource = null;
  }

  clearLog();
  setStatus("running");
  setButtons(true);

  // Подсветить активную кнопку шага
  document.querySelectorAll(".step-btn").forEach((b) => {
    b.classList.remove("running", "done", "error");
  });
  const activeBtn = document.querySelector(
    `.step-btn[onclick="runStep('${step}')"]`,
  );
  if (activeBtn) activeBtn.classList.add("running");

  appendLog(`[→] Запуск шага: ${step}`);
  appendLog(`[→] Сервер: ${data.username}@${data.host}:${data.port}`);
  appendLog("");

  let taskId;
  try {
    const res = await fetch("/api/provision/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...data, step }),
    });
    const json = await res.json();
    if (!res.ok || json.error) {
      appendLog("[!] Ошибка: " + (json.error || res.statusText));
      setStatus("error");
      setButtons(false);
      if (activeBtn) {
        activeBtn.classList.remove("running");
        activeBtn.classList.add("error");
      }
      return;
    }
    taskId = json.task_id;
  } catch (e) {
    appendLog("[!] Сетевая ошибка: " + e.message);
    setStatus("error");
    setButtons(false);
    return;
  }

  // Подключиться к SSE-потоку
  _evtSource = new EventSource(`/api/provision/stream/${taskId}`);

  _evtSource.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    if (msg.log !== undefined) {
      appendLog(msg.log);
    }
    if (msg.done) {
      _evtSource.close();
      _evtSource = null;
      setButtons(false);
      if (msg.status === "done") {
        setStatus("done");
        appendLog("\n[✓] Шаг завершён успешно.");
        if (activeBtn) {
          activeBtn.classList.remove("running");
          activeBtn.classList.add("done");
        }
      } else {
        setStatus("error");
        appendLog("\n[✗] Ошибка: " + (msg.error || "неизвестная ошибка"));
        if (activeBtn) {
          activeBtn.classList.remove("running");
          activeBtn.classList.add("error");
        }
      }
    }
  };

  _evtSource.onerror = () => {
    if (_evtSource) {
      _evtSource.close();
      _evtSource = null;
    }
    // Если поток закрылся — проверяем статус через обычный запрос
    fetch(`/api/provision/status/${taskId}`)
      .then((r) => r.json())
      .then((t) => {
        if (t.status === "done") {
          setStatus("done");
          appendLog("\n[✓] Шаг завершён успешно.");
          if (activeBtn) {
            activeBtn.classList.remove("running");
            activeBtn.classList.add("done");
          }
        } else if (t.status === "error") {
          setStatus("error");
          appendLog("\n[✗] Ошибка: " + (t.error || ""));
          if (activeBtn) {
            activeBtn.classList.remove("running");
            activeBtn.classList.add("error");
          }
        }
        setButtons(false);
      })
      .catch(() => {
        setStatus("error");
        setButtons(false);
      });
  };
}
