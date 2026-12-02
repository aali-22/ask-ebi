"""The 30 NBA teams: the abbreviation the source uses, full name, conference, division and the names people type."""
from __future__ import annotations

# abbr (as stored), espn_id, city, name, conference, division, aliases (lowercase)
TEAMS: list[tuple[str, int, str, str, str, str, tuple[str, ...]]] = [
    ("ATL", 1, "Atlanta", "Hawks", "East", "Southeast", ("atl", "hawks", "atlanta")),
    ("BOS", 2, "Boston", "Celtics", "East", "Atlantic", ("bos", "celtics", "boston", "celts", "cs")),
    ("BKN", 17, "Brooklyn", "Nets", "East", "Atlantic", ("bkn", "bk", "nets", "brooklyn")),
    ("CHA", 30, "Charlotte", "Hornets", "East", "Southeast", ("cha", "hornets", "charlotte")),
    ("CHI", 4, "Chicago", "Bulls", "East", "Central", ("chi", "bulls", "chicago")),
    ("CLE", 5, "Cleveland", "Cavaliers", "East", "Central", ("cle", "cavaliers", "cavs", "cleveland")),
    ("DAL", 6, "Dallas", "Mavericks", "West", "Southwest", ("dal", "mavericks", "mavs", "dallas")),
    ("DEN", 7, "Denver", "Nuggets", "West", "Northwest", ("den", "nuggets", "denver")),
    ("DET", 8, "Detroit", "Pistons", "East", "Central", ("det", "pistons", "detroit")),
    ("GS", 9, "Golden State", "Warriors", "West", "Pacific", ("gs", "gsw", "warriors", "golden state", "dubs")),
    ("HOU", 10, "Houston", "Rockets", "West", "Southwest", ("hou", "rockets", "houston")),
    ("IND", 11, "Indiana", "Pacers", "East", "Central", ("ind", "pacers", "indiana")),
    ("LAC", 12, "LA", "Clippers", "West", "Pacific", ("lac", "clippers", "clips", "la clippers", "los angeles clippers")),
    ("LAL", 13, "Los Angeles", "Lakers", "West", "Pacific", ("lal", "lakers", "la lakers", "los angeles lakers")),
    ("MEM", 29, "Memphis", "Grizzlies", "West", "Southwest", ("mem", "grizzlies", "grizz", "memphis")),
    ("MIA", 14, "Miami", "Heat", "East", "Southeast", ("mia", "heat", "miami")),
    ("MIL", 15, "Milwaukee", "Bucks", "East", "Central", ("mil", "bucks", "milwaukee")),
    ("MIN", 16, "Minnesota", "Timberwolves", "West", "Northwest", ("min", "timberwolves", "wolves", "minnesota")),
    ("NO", 3, "New Orleans", "Pelicans", "West", "Southwest", ("no", "nop", "pelicans", "pels", "new orleans")),
    ("NY", 18, "New York", "Knicks", "East", "Atlantic", ("ny", "nyk", "knicks", "new york")),
    ("OKC", 25, "Oklahoma City", "Thunder", "West", "Northwest", ("okc", "thunder", "oklahoma city")),
    ("ORL", 19, "Orlando", "Magic", "East", "Southeast", ("orl", "magic", "orlando")),
    ("PHI", 20, "Philadelphia", "76ers", "East", "Atlantic", ("phi", "76ers", "sixers", "philadelphia", "philly")),
    ("PHX", 21, "Phoenix", "Suns", "West", "Pacific", ("phx", "suns", "phoenix")),
    ("POR", 22, "Portland", "Trail Blazers", "West", "Northwest", ("por", "trail blazers", "blazers", "portland")),
    ("SAC", 23, "Sacramento", "Kings", "West", "Pacific", ("sac", "kings", "sacramento")),
    ("SA", 24, "San Antonio", "Spurs", "West", "Southwest", ("sa", "sas", "spurs", "san antonio")),
    ("TOR", 28, "Toronto", "Raptors", "East", "Atlantic", ("tor", "raptors", "raps", "toronto")),
    ("UTAH", 26, "Utah", "Jazz", "West", "Northwest", ("utah", "uta", "jazz")),
    ("WSH", 27, "Washington", "Wizards", "East", "Southeast", ("wsh", "was", "wizards", "washington")),
]

BY_ESPN_ID = {t[1]: t for t in TEAMS}
