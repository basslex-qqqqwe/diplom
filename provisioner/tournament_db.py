"""SQLite-хранилище участников турнира для генерации сетки."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "tournament.db"


def _connect(db_path: Path | str | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path else DEFAULT_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: Path | str | None = None) -> Path:
    path = Path(db_path) if db_path else DEFAULT_DB_PATH
    with _connect(path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS teams (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                tag TEXT,
                seed INTEGER
            );

            CREATE TABLE IF NOT EXISTS players (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                team_id INTEGER NOT NULL,
                steam_id TEXT NOT NULL,
                nickname TEXT NOT NULL,
                UNIQUE(team_id, steam_id),
                FOREIGN KEY(team_id) REFERENCES teams(id) ON DELETE CASCADE
            );
            """
        )
    return path


def reset_db(db_path: Path | str | None = None):
    with _connect(db_path) as conn:
        conn.execute("DELETE FROM players")
        conn.execute("DELETE FROM teams")


def import_teams_from_json(payload: str, db_path: Path | str | None = None) -> tuple[int, int]:
    """Импорт команд/игроков из JSON-строки.

    Ожидаемый формат:
    {
      "teams": [
        {
          "name": "Team A",
          "tag": "TA",
          "seed": 1,
          "players": [{"steam_id":"...", "nickname":"..."}]
        }
      ]
    }
    """
    data = json.loads(payload)
    teams = data.get("teams")
    if not isinstance(teams, list) or not teams:
        raise ValueError("JSON должен содержать непустой массив teams")

    teams_count = 0
    players_count = 0
    with _connect(db_path) as conn:
        for t in teams:
            name = str(t.get("name", "")).strip()
            if not name:
                raise ValueError("Каждая команда должна иметь поле name")

            tag = str(t.get("tag", "")).strip() or None
            seed_val = t.get("seed")
            seed = int(seed_val) if seed_val not in (None, "") else None
            players = t.get("players") or []
            if not isinstance(players, list) or not players:
                raise ValueError(f"Команда '{name}' должна содержать хотя бы одного игрока")

            row = conn.execute("SELECT id FROM teams WHERE name = ?", (name,)).fetchone()
            if row:
                team_id = int(row["id"])
                conn.execute("UPDATE teams SET tag = ?, seed = ? WHERE id = ?", (tag, seed, team_id))
                conn.execute("DELETE FROM players WHERE team_id = ?", (team_id,))
            else:
                cur = conn.execute(
                    "INSERT INTO teams(name, tag, seed) VALUES(?, ?, ?)",
                    (name, tag, seed),
                )
                team_id = int(cur.lastrowid)
                teams_count += 1

            for p in players:
                steam_id = str(p.get("steam_id", "")).strip()
                nickname = str(p.get("nickname", "")).strip()
                if not steam_id or not nickname:
                    raise ValueError(f"В команде '{name}' у игрока должны быть steam_id и nickname")
                conn.execute(
                    "INSERT INTO players(team_id, steam_id, nickname) VALUES(?, ?, ?)",
                    (team_id, steam_id, nickname),
                )
                players_count += 1
    return teams_count, players_count


def load_teams(db_path: Path | str | None = None) -> list[dict]:
    with _connect(db_path) as conn:
        teams_rows = conn.execute(
            "SELECT id, name, tag, seed FROM teams ORDER BY COALESCE(seed, 99999), name"
        ).fetchall()
        teams: list[dict] = []
        for t in teams_rows:
            players_rows = conn.execute(
                "SELECT steam_id, nickname FROM players WHERE team_id = ? ORDER BY nickname",
                (int(t["id"]),),
            ).fetchall()
            players = {str(p["steam_id"]): str(p["nickname"]) for p in players_rows}
            teams.append(
                {
                    "id": int(t["id"]),
                    "name": str(t["name"]),
                    "tag": str(t["tag"]) if t["tag"] is not None else "",
                    "seed": int(t["seed"]) if t["seed"] is not None else None,
                    "players": players,
                }
            )
    return teams
