# Glossary

## Season names
'2025-26' is the season that started in October 2025. "This season" means the latest season in the snapshot
(2026-27). "Last season" is 2025-26. A season written as one year, like "the 2024 season", is ambiguous: say which
season you used ('2023-24', the one ending in 2024, is the common NBA convention).

## Rebounds
reb = oreb + dreb (offensive plus defensive rebounds).

## Double-double and triple-double
A double-double is 10 or more in at least two of pts, reb, ast, stl, blk in one game. A triple-double is 10 or more
in at least three of them.

## Points per game and other averages
Average over games the player actually played (played = 1). Season leaders usually need a minimum number of
games; say which minimum you used if you applied one.

## Field goal percentage
FG% = fgm / fga. 3P% = fg3m / fg3a. FT% = ftm / fta. Compute from totals over the period asked
(sum(fgm) / sum(fga)), not as an average of per-game percentages.

## True shooting percentage
TS% = pts / (2 * (fga + 0.44 * fta)). Computed from summed totals.

## Effective field goal percentage
eFG% = (fgm + 0.5 * fg3m) / fga.

## Plus-minus
plus_minus is the team's point differential while the player was on the court in that game.

## Comeback
A team "came back from N down" when it won after trailing by N or more: team_games.won = 1 and
team_games.max_deficit >= N. The deficit is measured at substitution boundaries, so the true largest deficit can be
a few points larger than recorded. Mention this when the threshold matters.

## Blowout
A game decided by 20 or more points (games.margin >= 20) unless the question defines it otherwise.

## Overtime
games.overtime_periods > 0. Period 5 is the first overtime.

## Played together
"Played in the same game for the same team": both have played = 1 in player_games with the same game_id and
team. "On the court together": they share a stint in stint_players (same game_id, stint_no and team). Use the second
when the question says on the court, on the floor, lineup or minutes together; say which meaning you used.

## Back-to-back
A team plays a back-to-back when it has games on two consecutive dates.

## Home and away
is_home = 1 for the home team. Neutral-site games are stored with a nominal home team.

## Starter
started = 1 when the player was in the starting lineup.

## Head-to-head
Games between two teams: rows of games where {home_team, away_team} is the pair.

## 30-point game
A game with pts >= 30 (likewise 40-point and 50-point games).

## Clutch
A game was in the clutch when the margin was 5 points or fewer at some point in the last five minutes of the fourth
quarter or in overtime. With this data: a stint in period 4 that ends at 420 seconds or later, or any stint in
period 5 or higher, whose running score (home_score_end, away_score_end) is within 5. Only games with flow_ok = 1.

## Winning streak
Consecutive wins in a team's game order (by game_date) within a season, unless the question spans seasons. A loss
ends it. Compute with window functions (gaps and islands): ROW_NUMBER over all games minus ROW_NUMBER over wins.

## Rest days
Days of rest before a game = days since the team's previous game minus 1 (a back-to-back is 0 days of rest). The first
game of a season has no rest value.

## Five-man lineup
The five players a team had on the court together in a stint. Lineup minutes add up stints with exactly that five
(group stint_players by game_id, stint_no and team).

## On-court point differential
Points scored minus points allowed while a player, pair or lineup was on the court: add up home_pts - away_pts over
their stints, with the sign flipped when the team was away.

## Halftime score
A team's points after two quarters: period_scores for periods 1 and 2 added together.
