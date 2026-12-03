"""NFL stadium locations and roof types, keyed by nflverse `stadium_id` (games.csv).

Coordinates are to about 1 km, plenty for a weather forecast. Roof:
  outdoor     - weather applies
  retractable - weather applies only if the roof is open (nflverse `roof` says "open"/"closed"
                after the fact; before kickoff it's unknown, so flags say "roof may close")
  dome        - never flagged
A stadium missing here gets no flag (the page says so), rather than a guess.
"""

STADIUMS: dict[str, tuple[float, float, str, str]] = {
    # id: (lat, lon, roof, name)
    "ATL97": (33.755, -84.401, "retractable", "Mercedes-Benz Stadium"),
    "ATL00": (33.758, -84.401, "dome", "Georgia Dome"),
    "BAL00": (39.278, -76.623, "outdoor", "M&T Bank Stadium"),
    "BOS00": (42.091, -71.264, "outdoor", "Gillette Stadium"),
    "BUF00": (42.774, -78.787, "outdoor", "Highmark Stadium"),
    "BUF01": (42.774, -78.787, "outdoor", "Highmark Stadium (new)"),
    "CAR00": (35.226, -80.853, "outdoor", "Bank of America Stadium"),
    "CHI98": (41.862, -87.617, "outdoor", "Soldier Field"),
    "CIN00": (39.095, -84.516, "outdoor", "Paycor Stadium"),
    "CLE00": (41.506, -81.700, "outdoor", "Huntington Bank Field"),
    "DAL00": (32.748, -97.093, "retractable", "AT&T Stadium"),
    "DEN00": (39.744, -105.020, "outdoor", "Empower Field at Mile High"),
    "DET00": (42.340, -83.046, "dome", "Ford Field"),
    "GNB00": (44.501, -88.062, "outdoor", "Lambeau Field"),
    "HOU00": (29.685, -95.411, "retractable", "NRG Stadium"),
    "IND00": (39.760, -86.164, "retractable", "Lucas Oil Stadium"),
    "JAX00": (30.324, -81.637, "outdoor", "EverBank Stadium"),
    "KAN00": (39.049, -94.484, "outdoor", "Arrowhead Stadium"),
    "LAX01": (33.953, -118.339, "dome", "SoFi Stadium"),
    "LAX97": (33.864, -118.261, "outdoor", "StubHub Center"),
    "LAX99": (34.014, -118.288, "outdoor", "Los Angeles Memorial Coliseum"),
    "LVR00": (36.091, -115.184, "dome", "Allegiant Stadium"),
    "MIA00": (25.958, -80.239, "outdoor", "Hard Rock Stadium"),
    "MIN01": (44.974, -93.258, "dome", "U.S. Bank Stadium"),
    "MIN98": (44.976, -93.225, "outdoor", "Huntington Bank Stadium"),
    "MIN00": (44.974, -93.258, "dome", "Metrodome"),
    "NAS00": (36.166, -86.771, "outdoor", "Nissan Stadium"),
    "NOR00": (29.951, -90.081, "dome", "Caesars Superdome"),
    "NYC01": (40.814, -74.074, "outdoor", "MetLife Stadium"),
    "OAK00": (37.752, -122.201, "outdoor", "Oakland Coliseum"),
    "PHI00": (39.901, -75.168, "outdoor", "Lincoln Financial Field"),
    "PHO00": (33.528, -112.263, "retractable", "State Farm Stadium"),
    "PIT00": (40.447, -80.016, "outdoor", "Acrisure Stadium"),
    "SDG00": (32.783, -117.120, "outdoor", "Qualcomm Stadium"),
    "SEA00": (47.595, -122.332, "outdoor", "Lumen Field"),
    "SFO01": (37.403, -121.970, "outdoor", "Levi's Stadium"),
    "STL00": (38.633, -90.188, "dome", "Edward Jones Dome"),
    "TAM00": (27.976, -82.503, "outdoor", "Raymond James Stadium"),
    "WAS00": (38.908, -76.865, "outdoor", "Northwest Stadium"),
    # International
    "LON00": (51.556, -0.280, "outdoor", "Wembley Stadium"),
    "LON01": (51.456, -0.341, "outdoor", "Twickenham Stadium"),
    "LON02": (51.604, -0.066, "outdoor", "Tottenham Hotspur Stadium"),
    "MEX00": (19.303, -99.150, "outdoor", "Estadio Azteca"),
    "GER00": (48.219, 11.625, "outdoor", "Allianz Arena"),
    "FRA00": (50.069, 8.645, "outdoor", "Deutsche Bank Park"),
    "SAO00": (-23.545, -46.474, "outdoor", "Arena Corinthians"),
    "MAD00": (40.453, -3.688, "retractable", "Santiago Bernabeu"),
    "DUB00": (53.361, -6.251, "outdoor", "Croke Park"),
    "BER00": (52.515, 13.239, "outdoor", "Olympiastadion Berlin"),
    "MEL00": (-37.820, 144.983, "outdoor", "Melbourne Cricket Ground"),
    "RIO00": (-22.912, -43.230, "outdoor", "Maracana"),
}


def stadium(stadium_id: str | None) -> tuple[float, float, str, str] | None:
    return STADIUMS.get(stadium_id or "")
