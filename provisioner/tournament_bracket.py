"""Генерация single-elimination сетки и cfg матчей."""

from __future__ import annotations

import re
from pathlib import Path

from match_config import build_config, default_hostname, load_template, save_config


def _next_pow2(value: int) -> int:
    size = 1
    while size < value:
        size <<= 1
    return size


def generate_single_elimination(teams: list[dict]) -> list[list[dict]]:
    """Возвращает список раундов, каждый раунд — список матчей."""
    if len(teams) < 2:
        raise ValueError("Для генерации сетки нужно минимум 2 команды")

    ordered = sorted(teams, key=lambda t: (t.get("seed") is None, t.get("seed") or 99999, t["name"]))
    bracket_size = _next_pow2(len(ordered))
    slots: list[dict | None] = ordered + [None] * (bracket_size - len(ordered))

    rounds: list[list[dict]] = []
    current_slots = slots
    round_no = 1
    while len(current_slots) >= 2:
        matches: list[dict] = []
        next_slots: list[dict | None] = []
        for i in range(0, len(current_slots), 2):
            a = current_slots[i]
            b = current_slots[i + 1]
            bye_winner = a if b is None else (b if a is None else None)
            matches.append(
                {
                    "round": round_no,
                    "match": (i // 2) + 1,
                    "team1": a,
                    "team2": b,
                    "auto_winner": bye_winner,
                }
            )
            next_slots.append(bye_winner)  # если неизвестно, будет None
        rounds.append(matches)
        current_slots = next_slots
        round_no += 1
    return rounds


def bracket_to_text(rounds: list[list[dict]]) -> str:
    lines: list[str] = []
    for round_matches in rounds:
        if not round_matches:
            continue
        rno = round_matches[0]["round"]
        lines.append(f"Раунд {rno}")
        for m in round_matches:
            team1 = m["team1"]["name"] if m["team1"] else "BYE"
            team2 = m["team2"]["name"] if m["team2"] else "BYE"
            suffix = ""
            if m["auto_winner"]:
                suffix = f"  -> авто-проход: {m['auto_winner']['name']}"
            lines.append(f"  M{m['match']}: {team1} vs {team2}{suffix}")
        lines.append("")
    return "\n".join(lines).strip()


def _safe_name(raw: str) -> str:
    return re.sub(r"[^0-9A-Za-zА-Яа-я_-]+", "_", raw).strip("_") or "match"


def generate_configs_for_known_matches(
    rounds: list[list[dict]],
    *,
    template_name: str,
    num_maps: int,
    map_name: str,
    map_side: str,
    output_dir: Path | str | None = None,
) -> list[Path]:
    """Генерирует cfg для матчей, где обе команды известны."""
    tpl = load_template(template_name)
    paths: list[Path] = []
    for round_matches in rounds:
        for m in round_matches:
            team1 = m["team1"]
            team2 = m["team2"]
            if not team1 or not team2:
                continue
            maplist = [map_name] * max(1, num_maps)
            map_sides = [map_side] * len(maplist)
            cfg = build_config(
                tpl,
                team1_name=team1["name"],
                team2_name=team2["name"],
                team1_players=team1["players"],
                team2_players=team2["players"],
                spectators={},
                num_maps=max(1, num_maps),
                maplist=maplist,
                map_sides=map_sides,
                players_per_team=max(len(team1["players"]), len(team2["players"]), 5),
                hostname=default_hostname(team1["name"], team2["name"]),
            )
            fname = (
                f"bracket_r{m['round']}_m{m['match']}_"
                f"{_safe_name(team1['name'])}_vs_{_safe_name(team2['name'])}.json"
            )
            paths.append(save_config(cfg, fname, directory=output_dir))
    return paths
