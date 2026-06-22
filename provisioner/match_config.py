"""Генерация MatchZy-конфигов по шаблонам из mtchcfgs/."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MTCHCFGS_DIR = PROJECT_ROOT / "mtchcfgs"
GENERATED_DIR = MTCHCFGS_DIR / "generated"

CS2_MAPS = [
    "de_ancient", "de_anubis", "de_dust2", "de_inferno", "de_mirage",
    "de_nuke", "de_overpass", "de_vertigo", "de_train",
]

MAP_SIDES = ["knife", "team1_ct", "team2_ct", "team1_t", "team2_t"]


def list_templates(directory: Path | str | None = None) -> list[str]:
    root = Path(directory) if directory else MTCHCFGS_DIR
    if not root.is_dir():
        return []
    names = sorted(
        p.stem for p in root.glob("*.json")
        if p.is_file() and p.parent.name != "generated"
    )
    return names


def load_template(name: str, directory: Path | str | None = None) -> dict:
    root = Path(directory) if directory else MTCHCFGS_DIR
    path = root / f"{name}.json"
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def players_dict_to_rows(players: dict[str, str]) -> list[tuple[str, str]]:
    return [(sid, nick) for sid, nick in players.items()]


def rows_to_players_dict(rows: list[tuple[str, str]]) -> dict[str, str]:
    result: dict[str, str] = {}
    for steam_id, nick in rows:
        sid = steam_id.strip()
        if sid:
            result[sid] = nick.strip() or sid
    return result


def build_config(
    template: dict,
    *,
    team1_name: str,
    team2_name: str,
    team1_players: dict[str, str],
    team2_players: dict[str, str],
    spectators: dict[str, str] | None = None,
    num_maps: int | None = None,
    maplist: list[str] | None = None,
    map_sides: list[str] | None = None,
    players_per_team: int | None = None,
    hostname: str | None = None,
    cvars: dict[str, str] | None = None,
) -> dict:
    cfg = copy.deepcopy(template)

    cfg.setdefault("team1", {})
    cfg.setdefault("team2", {})
    cfg["team1"]["name"] = team1_name
    cfg["team2"]["name"] = team2_name
    cfg["team1"]["players"] = team1_players
    cfg["team2"]["players"] = team2_players

    if spectators is not None:
        cfg.setdefault("spectators", {})
        cfg["spectators"]["players"] = spectators

    if num_maps is not None:
        cfg["num_maps"] = num_maps
    if maplist is not None:
        cfg["maplist"] = maplist
    if map_sides is not None:
        cfg["map_sides"] = map_sides
    if players_per_team is not None:
        cfg["players_per_team"] = players_per_team

    cfg.setdefault("cvars", {})
    if hostname:
        cfg["cvars"]["hostname"] = hostname
    if cvars:
        cfg["cvars"].update(cvars)

    return cfg


def default_hostname(team1: str, team2: str) -> str:
    return f"{team1} vs {team2}"


def save_config(config: dict, filename: str, directory: Path | str | None = None) -> Path:
    out_dir = Path(directory) if directory else GENERATED_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    name = filename if filename.endswith(".json") else f"{filename}.json"
    path = out_dir / name
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(config, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    return path


def config_to_json_text(config: dict) -> str:
    return json.dumps(config, ensure_ascii=False, indent=2)
