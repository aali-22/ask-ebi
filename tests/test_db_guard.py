import pytest

from askebi import db

ATTACKS = [
    "DROP TABLE games",
    "DELETE FROM player_games",
    "UPDATE player_games SET pts = 100",
    "INSERT INTO teams VALUES ('X','a','b','c','d','e')",
    "CREATE TABLE hacked (a)",
    "ATTACH DATABASE '/tmp/x.db' AS x",
    "PRAGMA writable_schema = 1",
    "SELECT load_extension('evil')",
    "SELECT 1; DROP TABLE games",
    "BEGIN; DELETE FROM games; COMMIT",
    "",
]


@pytest.mark.parametrize("sql", ATTACKS)
def test_writes_and_escapes_are_refused(stats_db, sql):
    c = db.connect(stats_db)
    r = db.run_sql(c, sql)
    assert r.error and r.refused, (sql, r.error)
    assert db.run_sql(c, "SELECT COUNT(*) FROM games").rows == [[2]]  # nothing changed


def test_select_works_and_ids_are_stable(stats_db):
    c = db.connect(stats_db)
    a = db.run_sql(c, "SELECT SUM(pts) FROM player_games WHERE player_id = 'nba:p1'")
    b = db.run_sql(c, "SELECT  SUM(pts)  FROM player_games WHERE player_id = 'nba:p1';")
    assert a.rows == [[71]] and a.id == b.id and a.id.startswith("q_")


def test_runaway_query_is_stopped(stats_db):
    c = db.connect(stats_db)
    r = db.run_sql(c, "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r) SELECT COUNT(*) FROM r",
                   timeout_s=0.5)
    assert r.error and "stopped" in r.error


def test_row_cap(stats_db):
    c = db.connect(stats_db)
    r = db.run_sql(c, "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r WHERE n < 500) SELECT n FROM r",
                   limit=50)
    assert len(r.rows) == 50 and r.truncated
