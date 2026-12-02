# Schema

The stats database is SQLite. Every table holds NBA regular-season games only. Team codes are the source's
abbreviations (GS, NO, NY, SA, UTAH, WSH, not GSW, NOP, NYK, SAS, UTA, WAS). Seasons are text like '2025-26';
`season_end_year` is the year the season ends (2026 for '2025-26'). Dates are US Eastern game dates, 'YYYY-MM-DD'.

## teams
One row per franchise. Columns: team (code, e.g. 'GS'), city, name ('Warriors'), full_name ('Golden State Warriors'),
conference ('East' or 'West'), division.

## players
One row per player who appears in any box score. Columns: player_id (e.g. 'nba:p3975'), name ('Stephen Curry'),
short_name ('S. Curry'), last_team (team code of their latest game), first_game_date, last_game_date,
games_played (games with minutes). A few players have no name in the source; their name is NULL.

## games
One row per game. Columns: game_id, season, season_end_year, game_date, tipoff_utc, home_team, away_team,
home_score, away_score, winner, loser (team codes), margin (absolute final margin), overtime_periods (0 when the game
ended in regulation), home_max_lead, away_max_lead (largest lead each side held, measured at substitution
boundaries; NULL when flow_ok = 0), flow_ok (1 when the lineup data adds up to the final score).

## team_games
One row per team per game (two per game). Columns: game_id, team, opponent, is_home (1 home, 0 away), season,
game_date, pts, opp_pts, won (1/0), margin (pts - opp_pts, negative in a loss), fga, fta, oreb, tov, fg3a,
max_lead (largest lead this team held), max_deficit (largest deficit this team faced). A comeback win is
won = 1 with a large max_deficit.

## player_games
One row per player per game, including players who did not play (played = 0, stats NULL). Columns: game_id,
player_id, player_name, team, opponent, is_home, season, game_date, started (1/0), played (1/0), minutes, pts, reb,
oreb, dreb, ast, stl, blk, tov, pf, fgm, fga, fg3m, fg3a, ftm, fta, plus_minus, team_won (1 if the player's team won).
Averages per game use rows with played = 1.

## period_scores
Points per team per period, derived from the lineup data (only games with flow_ok = 1). Columns: game_id, team,
period (1-4 are quarters, 5 and up are overtimes), pts.

## stints
A stint is a stretch of play with no substitution. Columns: game_id, stint_no (0, 1, 2 ... in order), period,
start_sec, end_sec (seconds elapsed in the period), seconds (length), home_pts, away_pts (scored during the stint),
home_score_end, away_score_end (running score at the end of the stint).

## stint_players
Who was on the court in each stint: game_id, stint_no, team, player_id (five rows per team per stint). Two players
were on the court together when they share a (game_id, stint_no) with the same team. Join to stints for seconds.
