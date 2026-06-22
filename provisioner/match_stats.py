"""Разбор и агрегация статистики матчей из CSV (формат MatchZy)."""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CSV = PROJECT_ROOT / "abibeki.csv"

SPECTATOR_TEAMS = {"spectator", "spectators"}

DISPLAY_COLUMNS = [
    ("name", "Игрок"),
    ("team", "Команда"),
    ("kills", "K"),
    ("deaths", "D"),
    ("assists", "A"),
    ("kd", "K/D"),
    ("damage", "Урон"),
    ("head_shot_kills", "HS"),
    ("adr", "ADR"),
    ("entry_wins", "Entry+"),
    ("utility_damage", "Утил"),
    ("enemies_flashed", "Флеш"),
]


@dataclass
class PlayerRow:
    matchid: int
    mapnumber: int
    steamid64: str
    team: str
    name: str
    kills: int = 0
    deaths: int = 0
    damage: int = 0
    assists: int = 0
    head_shot_kills: int = 0
    entry_wins: int = 0
    utility_damage: int = 0
    enemies_flashed: int = 0
    enemy5ks: int = 0
    enemy4ks: int = 0
    enemy3ks: int = 0
    v1_wins: int = 0
    v2_wins: int = 0
    cash_earned: int = 0

    @property
    def kd(self) -> float:
        return self.kills / self.deaths if self.deaths else float(self.kills)

    @property
    def adr(self) -> float:
        return float(self.damage)

    def is_spectator(self) -> bool:
        return self.team.lower() in SPECTATOR_TEAMS

    def to_display(self) -> dict:
        return {
            "name": self.name,
            "team": self.team,
            "kills": self.kills,
            "deaths": self.deaths,
            "assists": self.assists,
            "kd": f"{self.kd:.2f}",
            "damage": self.damage,
            "head_shot_kills": self.head_shot_kills,
            "adr": f"{self.adr:.0f}",
            "entry_wins": self.entry_wins,
            "utility_damage": self.utility_damage,
            "enemies_flashed": self.enemies_flashed,
        }


@dataclass
class TeamSummary:
    name: str
    kills: int = 0
    deaths: int = 0
    damage: int = 0
    players: int = 0

    @property
    def kd(self) -> float:
        return self.kills / self.deaths if self.deaths else float(self.kills)


@dataclass
class MatchSummary:
    matchid: int
    players: list[PlayerRow] = field(default_factory=list)
    teams: list[TeamSummary] = field(default_factory=list)
    mvp: PlayerRow | None = None

    @property
    def player_count(self) -> int:
        return len([p for p in self.players if not p.is_spectator()])


@dataclass
class TournamentSummary:
    players: list["LeaderboardEntry"] = field(default_factory=list)
    teams: list[TeamSummary] = field(default_factory=list)
    mvp: "LeaderboardEntry | None" = None
    matches: int = 0

    @property
    def player_count(self) -> int:
        return len(self.players)


def _int(value: str, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def load_csv(path: Path | str | None = None) -> list[PlayerRow]:
    csv_path = Path(path) if path else DEFAULT_CSV
    rows: list[PlayerRow] = []
    with open(csv_path, encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for raw in reader:
            rows.append(PlayerRow(
                matchid=_int(raw.get("matchid")),
                mapnumber=_int(raw.get("mapnumber")),
                steamid64=raw.get("steamid64", ""),
                team=raw.get("team", ""),
                name=raw.get("name", ""),
                kills=_int(raw.get("kills")),
                deaths=_int(raw.get("deaths")),
                damage=_int(raw.get("damage")),
                assists=_int(raw.get("assists")),
                head_shot_kills=_int(raw.get("head_shot_kills")),
                entry_wins=_int(raw.get("entry_wins")),
                utility_damage=_int(raw.get("utility_damage")),
                enemies_flashed=_int(raw.get("enemies_flashed")),
                enemy5ks=_int(raw.get("enemy5ks")),
                enemy4ks=_int(raw.get("enemy4ks")),
                enemy3ks=_int(raw.get("enemy3ks")),
                v1_wins=_int(raw.get("v1_wins")),
                v2_wins=_int(raw.get("v2_wins")),
                cash_earned=_int(raw.get("cash_earned")),
            ))
    return rows


def get_match_ids(rows: list[PlayerRow]) -> list[int]:
    return sorted({r.matchid for r in rows})


def filter_match(rows: list[PlayerRow], matchid: int) -> list[PlayerRow]:
    return [r for r in rows if r.matchid == matchid]


def summarize_match(rows: list[PlayerRow], matchid: int) -> MatchSummary:
    players = [p for p in filter_match(rows, matchid) if not p.is_spectator()]
    players.sort(key=lambda p: (p.kills, p.damage), reverse=True)

    team_map: dict[str, TeamSummary] = {}
    for p in players:
        if p.team not in team_map:
            team_map[p.team] = TeamSummary(name=p.team)
        t = team_map[p.team]
        t.kills += p.kills
        t.deaths += p.deaths
        t.damage += p.damage
        t.players += 1

    teams = sorted(team_map.values(), key=lambda t: t.kills, reverse=True)
    mvp = players[0] if players else None
    return MatchSummary(matchid=matchid, players=players, teams=teams, mvp=mvp)


@dataclass
class LeaderboardEntry:
    name: str
    team: str
    matches: int
    maps: int
    kills: int
    deaths: int
    assists: int
    damage: int
    head_shot_kills: int
    entry_wins: int
    utility_damage: int
    enemies_flashed: int

    @property
    def kd(self) -> float:
        return self.kills / self.deaths if self.deaths else float(self.kills)

    @property
    def adr(self) -> float:
        return self.damage / self.maps if self.maps else 0.0

    @property
    def hs_percent(self) -> float:
        return (self.head_shot_kills * 100.0 / self.kills) if self.kills else 0.0


def build_leaderboard(rows: list[PlayerRow]) -> list[LeaderboardEntry]:
    agg: dict[str, dict] = defaultdict(
        lambda: {
            "name": "", "team": "", "matches": set(), "maps": 0,
            "kills": 0, "deaths": 0, "assists": 0, "damage": 0, "head_shot_kills": 0,
            "entry_wins": 0, "utility_damage": 0, "enemies_flashed": 0,
        }
    )
    for r in rows:
        if r.is_spectator():
            continue
        key = r.steamid64 or r.name
        a = agg[key]
        a["name"] = r.name
        a["team"] = r.team
        a["matches"].add(r.matchid)
        a["maps"] += 1
        a["kills"] += r.kills
        a["deaths"] += r.deaths
        a["assists"] += r.assists
        a["damage"] += r.damage
        a["head_shot_kills"] += r.head_shot_kills
        a["entry_wins"] += r.entry_wins
        a["utility_damage"] += r.utility_damage
        a["enemies_flashed"] += r.enemies_flashed

    entries = [
        LeaderboardEntry(
            name=v["name"],
            team=v["team"],
            matches=len(v["matches"]),
            maps=v["maps"],
            kills=v["kills"],
            deaths=v["deaths"],
            assists=v["assists"],
            damage=v["damage"],
            head_shot_kills=v["head_shot_kills"],
            entry_wins=v["entry_wins"],
            utility_damage=v["utility_damage"],
            enemies_flashed=v["enemies_flashed"],
        )
        for v in agg.values()
    ]
    entries.sort(key=lambda e: (e.kills, e.damage), reverse=True)
    return entries


def summarize_tournament(rows: list[PlayerRow]) -> TournamentSummary:
    entries = build_leaderboard(rows)
    team_map: dict[str, TeamSummary] = {}
    for r in rows:
        if r.is_spectator():
            continue
        team_name = r.team or "Unknown"
        if team_name not in team_map:
            team_map[team_name] = TeamSummary(name=team_name)
        t = team_map[team_name]
        t.kills += r.kills
        t.deaths += r.deaths
        t.damage += r.damage
        t.players += 1
    teams = sorted(team_map.values(), key=lambda t: (t.kills, t.damage), reverse=True)
    mvp = entries[0] if entries else None
    return TournamentSummary(
        players=entries,
        teams=teams,
        mvp=mvp,
        matches=len(get_match_ids(rows)),
    )


def build_category_tops(entries: list[LeaderboardEntry], top_n: int = 5) -> dict[str, list[LeaderboardEntry]]:
    def _take(sorted_entries: list[LeaderboardEntry]) -> list[LeaderboardEntry]:
        return sorted_entries[:top_n]

    return {
        "Фраги": _take(sorted(entries, key=lambda e: (e.kills, e.damage), reverse=True)),
        "K/D": _take(sorted(entries, key=lambda e: (e.kd, e.kills), reverse=True)),
        "ADR": _take(sorted(entries, key=lambda e: (e.adr, e.damage), reverse=True)),
        "Headshots": _take(sorted(entries, key=lambda e: (e.head_shot_kills, e.hs_percent), reverse=True)),
        "Entry Wins": _take(sorted(entries, key=lambda e: (e.entry_wins, e.kills), reverse=True)),
        "Utility Damage": _take(sorted(entries, key=lambda e: (e.utility_damage, e.damage), reverse=True)),
        "Enemies Flashed": _take(sorted(entries, key=lambda e: (e.enemies_flashed, e.utility_damage), reverse=True)),
    }
