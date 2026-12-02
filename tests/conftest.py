"""A tiny synthetic stats database with the real schema, so tests run anywhere (CI has no copy of the source data)."""
from __future__ import annotations

import sqlite3

import pytest

from askebi.data.build import INDEXES, SCHEMA


@pytest.fixture()
def stats_db(tmp_path):
    p = tmp_path / "askebi.db"
    c = sqlite3.connect(p)
    c.executescript(SCHEMA)
    c.executemany("INSERT INTO teams VALUES (?,?,?,?,?,?)", [
        ("GS", "Golden State", "Warriors", "Golden State Warriors", "West", "Pacific"),
        ("BOS", "Boston", "Celtics", "Boston Celtics", "East", "Atlantic")])
    c.executemany("INSERT INTO players VALUES (?,?,?,?,?,?,?)", [
        ("nba:p1", "Test Shooter", "T. Shooter", "GS", "2023-01-01", "2023-01-03", 2),
        ("nba:p2", "Test Big", "T. Big", "GS", "2023-01-01", "2023-01-03", 2)])
    c.executemany("INSERT INTO games (game_id, season, season_end_year, game_date, home_team, away_team, home_score, "
                  "away_score, winner, loser, margin, overtime_periods, home_max_lead, away_max_lead, flow_ok) "
                  "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", [
                      (1, "2022-23", 2023, "2023-01-01", "GS", "BOS", 110, 100, "GS", "BOS", 10, 0, 12, 3, 1),
                      (2, "2022-23", 2023, "2023-01-03", "BOS", "GS", 120, 118, "BOS", "GS", 2, 1, 8, 15, 1)])
    rows = [(1, "nba:p1", "Test Shooter", "GS", "BOS", 1, "2022-23", "2023-01-01", 1, 1, 36.0, 30, 5, 1, 4, 6, 1, 0, 2,
             2, 10, 20, 5, 11, 5, 6, 8, 1),
            (2, "nba:p1", "Test Shooter", "GS", "BOS", 0, "2022-23", "2023-01-03", 1, 1, 40.0, 41, 4, 0, 4, 3, 2, 0, 3,
             1, 14, 25, 7, 13, 6, 6, -2, 0),
            (1, "nba:p2", "Test Big", "GS", "BOS", 1, "2022-23", "2023-01-01", 1, 1, 30.0, 12, 11, 4, 7, 2, 0, 3, 1, 4,
             5, 9, 0, 0, 2, 4, 10, 1)]
    c.executemany(f"INSERT INTO player_games VALUES ({','.join('?' * 28)})", rows)
    c.executescript(INDEXES)
    c.commit()
    c.close()
    return p
