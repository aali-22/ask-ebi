# Data coverage and limits

## What the data covers
Seasons covered: 2020-21, 2021-22, 2022-23, 2023-24, 2024-25, 2025-26 and 2026-27 (in progress). NBA regular-season
games from the first game of 2020-21 (2020-12-22) through the snapshot date (2026-11-30, early in 2026-27). Box scores for every player, lineup stints, and final scores. Source: ESPN game summaries, collected by the
EBI pipeline.

## What the data does not cover
No playoff (postseason) games, so no Finals or conference finals, and no play-in or preseason games. Nothing before the 2020-21 season. No shot locations or shot clock, no
play-by-play event text, no referees, attendance, arenas, salaries, contracts, injuries, awards or All-Star games,
no player heights, ages, birthplaces or colleges, no clothing, shoes or celebrations. No points, shots, assists or
rebounds by player per quarter or per minute: period scores are team totals, and individual stats exist only per
game. So "who scored the most fourth-quarter points" or "points in the clutch" for a player cannot be answered. No
shot types (dunks, corner threes, and-ones), no assist pairs (who assisted whom). A question that needs any of these
cannot be answered from this data.

## 2020-21 season length
2020-21 was a shortened 72-game season, so totals from that season are not directly comparable with 82-game seasons.

## How leads and deficits are measured
Largest leads come from the running score at the end of each stint (between substitutions), not every basket. In
the 24 games where the lineup data does not add up to the final score, flow_ok = 0 and the lead columns are NULL.

## Player names
Names come from ESPN and keep ESPN's spelling, suffixes included ("Jimmy Butler III"). Resolve names with
find_player rather than matching player_name text.

## Team codes and relocations
Codes follow the source: GS, NO, NY, SA, UTAH, WSH. Franchises are tracked by code, so a team keeps its history.

## NBA Cup championship games
The source counts the NBA Cup (in-season tournament) championship game as a regular-season game from 2023-24 on, so
the two finalists have 83 games that season and league totals include one extra game. Official standings leave it out.

## The current season
2026-27 is in progress at the snapshot date; its totals are partial.

## Ties and rounding
Report percentages to one decimal place and say how ties were broken when a ranking has ties.
