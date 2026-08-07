"""
Shawarmer FPL League Dashboard
==============================
Pulls a Fantasy Premier League *classic* private league and produces:
  - Overall standings
  - Weekly leaderboard (winner per finalized gameweek)
  - Monthly leaderboard (points summed over the gameweeks in a calendar month)
  - Pre-season roster view (before GW1, when standings are still empty)

Two modes (sidebar):
  - DEMO  : synthetic league so you can preview every view immediately.
  - LIVE  : real data from the public FPL API (works when deployed to
            Streamlit Cloud; the app needs outbound internet access).

Data notes:
  - Reading a classic league's standings needs NO authentication, only the
    league ID.
  - A gameweek is only treated as "official" once FPL marks it finished AND
    data_checked (bonus points settled). This avoids crowning the wrong winner.
  - "Monthly" is our own rule: gameweeks are mapped to a calendar month by
    their deadline date, then points are summed per manager within the month.
"""

import time
import random
import datetime as dt

import pandas as pd
import requests
import streamlit as st

FPL_BASE = "https://fantasy.premierleague.com/api"
HEADERS = {"User-Agent": "Mozilla/5.0 (ShawarmerFPL/1.0)"}

st.set_page_config(
    page_title="Shawarmer FPL League Dashboard",
    page_icon="⚽",
    layout="wide",
)

# ----------------------------------------------------------------------------
# LIVE DATA LAYER (FPL public API)
# ----------------------------------------------------------------------------

@st.cache_data(ttl=900, show_spinner=False)
def get_bootstrap():
    """General game data: gameweek deadlines + finished/data_checked flags."""
    r = requests.get(f"{FPL_BASE}/bootstrap-static/", headers=HEADERS, timeout=20)
    r.raise_for_status()
    return r.json()


@st.cache_data(ttl=900, show_spinner=False)
def get_league(league_id: int):
    """Classic league standings, following pagination (50 rows/page).
    Returns (league_name, results, new_entries).
    - results     : populated once the season is running
    - new_entries : populated pre-season (registered teams, no points yet)
    """
    results, new_entries, league_name, page = [], [], None, 1
    while True:
        r = requests.get(
            f"{FPL_BASE}/leagues-classic/{league_id}/standings/",
            params={"page_standings": page},
            headers=HEADERS,
            timeout=20,
        )
        r.raise_for_status()
        data = r.json()
        league_name = data["league"]["name"]
        results.extend(data["standings"]["results"])
        if page == 1:
            new_entries = data.get("new_entries", {}).get("results", [])
        if not data["standings"]["has_next"]:
            break
        page += 1
        if page > 60:          # safety cap ~3000 entries
            break
        time.sleep(0.3)        # be polite to the API
    return league_name, results, new_entries


@st.cache_data(ttl=900, show_spinner=False)
def get_history(entry_id: int):
    """Per-gameweek history for a single manager."""
    r = requests.get(f"{FPL_BASE}/entry/{entry_id}/history/", headers=HEADERS, timeout=20)
    r.raise_for_status()
    return r.json().get("current", [])


def gw_month_map(bootstrap):
    """Map gameweek id -> 'YYYY-MM (Month)' and collect finalized gameweeks."""
    month_map, finalized = {}, set()
    for ev in bootstrap["events"]:
        d = dt.datetime.fromisoformat(ev["deadline_time"].replace("Z", "+00:00"))
        month_map[ev["id"]] = d.strftime("%Y-%m (%B)")
        if ev["finished"] and ev["data_checked"]:
            finalized.add(ev["id"])
    return month_map, finalized


def build_points_matrix(entries, throttle=0.25):
    """For every manager, pull history and flatten to one row per (manager, GW).
    This is the expensive step: one request per manager. Cached + throttled.
    """
    rows = []
    n = len(entries)
    prog = st.progress(0.0, text="Pulling gameweek history…")
    for i, e in enumerate(entries):
        for gw in get_history(e["entry"]):
            rows.append({
                "entry": e["entry"],
                "team": e["entry_name"],
                "manager": e["player_name"],
                "event": gw["event"],
                "points": gw["points"],                       # gross GW points
                "transfer_cost": gw["event_transfers_cost"],
                "net_points": gw["points"] - gw["event_transfers_cost"],
            })
        prog.progress((i + 1) / n, text=f"Pulling gameweek history… {i+1}/{n}")
        time.sleep(throttle)
    prog.empty()
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------
# DEMO DATA (synthetic league so every view is populated immediately)
# ----------------------------------------------------------------------------

DEMO_MANAGERS = [
    ("El-Zoghby", "Sayed Elzoghby"),
    ("Abo lyala", "Ahmed Abolayla"),
    ("mo3mr", "Mohamed Amr"),
    ("sahlelemam", "Sahl Magdy"),
    ("FaZ3aaa", "Ahmed adel"),
    ("capitano", "khaled gamal"),
    ("Fenrer", "Mostafa Magdy"),
    ("Salah's Army", "Omar Tarek"),
    ("Kingz", "Youssef Ali"),
    ("Al Ahly FC", "Karim Hassan"),
    ("Shawarmania", "Mahmoud Sami"),
    ("The Pharaohs", "Amr Nabil"),
    ("Haaland Hub", "Ziad Fathy"),
    ("Bench Boost", "Tamer Wael"),
    ("Triple Captain", "Hossam Adel"),
]


@st.cache_data(show_spinner=False)
def demo_bundle(n_gws_played: int = 20, total_gws: int = 38, seed: int = 7):
    """Build a synthetic season: `n_gws_played` finalized gameweeks."""
    rng = random.Random(seed)

    # Distribute gameweeks across a realistic Aug->May calendar for month grouping
    start = dt.date(2025, 8, 15)
    deadlines = [start + dt.timedelta(days=7 * (gw - 1)) for gw in range(1, total_gws + 1)]
    month_map = {gw: deadlines[gw - 1].strftime("%Y-%m (%B)") for gw in range(1, total_gws + 1)}
    finalized = set(range(1, n_gws_played + 1))

    rows = []
    for eid, (team, manager) in enumerate(DEMO_MANAGERS, start=1000):
        skill = rng.uniform(-6, 8)  # persistent per-manager ability
        for gw in range(1, n_gws_played + 1):
            base = max(12, int(rng.gauss(50 + skill, 14)))
            cost = rng.choice([0, 0, 0, 0, 4, 4, 8])
            rows.append({
                "entry": eid, "team": team, "manager": manager, "event": gw,
                "points": base, "transfer_cost": cost, "net_points": base - cost,
            })
    df = pd.DataFrame(rows)
    entries_meta = [{"entry": 1000 + i, "entry_name": t, "player_name": m}
                    for i, (t, m) in enumerate(DEMO_MANAGERS)]
    return df, month_map, finalized, entries_meta, "Bet El 3ez League (DEMO)"


# ----------------------------------------------------------------------------
# AGGREGATIONS
# ----------------------------------------------------------------------------

def points_col(use_net: bool) -> str:
    return "net_points" if use_net else "points"


def overall_table(df, use_net):
    col = points_col(use_net)
    d = df.copy()
    d["hit_gw"] = (d["transfer_cost"] > 0).astype(int)   # 1 if this GW had a hit
    t = (d.groupby(["team", "manager"], as_index=False)
           .agg(**{"Total": (col, "sum"),
                   "Total Transfer Cost": ("transfer_cost", "sum"),
                   "Weeks with Penalty": ("hit_gw", "sum")})
           .sort_values("Total", ascending=False)
           .reset_index(drop=True))
    t.insert(0, "Rank", t.index + 1)
    return t


def weekly_table(df, gw, use_net):
    col = points_col(use_net)
    t = (df[df["event"] == gw][["team", "manager", col, "transfer_cost"]]
           .rename(columns={col: "GW Points", "transfer_cost": "Transfer Cost"})
           .sort_values("GW Points", ascending=False)
           .reset_index(drop=True))
    t.insert(0, "Rank", t.index + 1)
    return t


def monthly_table(df, month_map, month_label, use_net):
    col = points_col(use_net)
    d = df.copy()
    d["month"] = d["event"].map(month_map)
    d = d[d["month"] == month_label]
    d["hit_gw"] = (d["transfer_cost"] > 0).astype(int)
    t = (d.groupby(["team", "manager"], as_index=False)
           .agg(**{"Month Points": (col, "sum"),
                   "Total Transfer Cost": ("transfer_cost", "sum"),
                   "Weeks with Penalty": ("hit_gw", "sum")})
           .sort_values("Month Points", ascending=False)
           .reset_index(drop=True))
    t.insert(0, "Rank", t.index + 1)
    return t


# ----------------------------------------------------------------------------
# SIDEBAR / CONTROLS
# ----------------------------------------------------------------------------

st.sidebar.title("⚙️ Controls")
mode = st.sidebar.radio("Data source", ["Demo", "Live (FPL API)"], index=0)
use_net = st.sidebar.toggle("Use NET points (after transfer hits)", value=True,
                            help="Off = gross gameweek points, ignoring -4/-8 transfer costs.")

league_id = None
if mode == "Live (FPL API)":
    league_id = st.sidebar.text_input(
        "League ID",
        help="Open your league on the FPL site; the number in the URL "
             "(/leagues/XXXXXX/standings/c) is the league ID.",
        placeholder="e.g. 314159",
    )
    if st.sidebar.button("🔄 Refresh live data"):
        st.cache_data.clear()

st.sidebar.markdown("---")
st.sidebar.caption("Weekly/monthly boards use only gameweeks FPL has marked "
                   "**finished & data-checked**, so winners never change after "
                   "you announce them.")

# ----------------------------------------------------------------------------
# LOAD DATA
# ----------------------------------------------------------------------------

df = pd.DataFrame()
month_map, finalized, entries_meta = {}, set(), []
league_name = "FPL League"
preseason = False
error = None

if mode == "Demo":
    df, month_map, finalized, entries_meta, league_name = demo_bundle()
else:
    if not league_id:
        st.info("👈 Enter your **League ID** in the sidebar to load live data, "
                "or switch to **Demo** to preview the dashboard now.")
        st.stop()
    try:
        league_name, results, new_entries = get_league(int(league_id))
        boot = get_bootstrap()
        month_map, finalized = gw_month_map(boot)
        if results:
            df = build_points_matrix(results)
            entries_meta = results
        else:
            preseason = True
            entries_meta = new_entries
    except Exception as e:  # noqa: BLE001
        error = str(e)

if error:
    st.error(f"Couldn't load the league. Check the ID / try Refresh.\n\n`{error}`")
    st.stop()

# ----------------------------------------------------------------------------
# HEADER + KPIs
# ----------------------------------------------------------------------------

st.title(f"⚽ {league_name}")
st.caption("Shawarmer FPL engagement dashboard — overall, weekly & monthly leaderboards.")

n_entries = len(entries_meta) if entries_meta else (df["entry"].nunique() if not df.empty else 0)
n_final = len(sorted(set(df["event"]) & finalized)) if not df.empty else 0

k1, k2, k3 = st.columns(3)
k1.metric("Registered teams", f"{n_entries:,}")
k2.metric("Finalized gameweeks", n_final)
k3.metric("Points basis", "Net (after hits)" if use_net else "Gross")

# ----------------------------------------------------------------------------
# PRE-SEASON VIEW
# ----------------------------------------------------------------------------

if preseason or df.empty:
    st.subheader("🟣 Pre-season — league is filling up")
    st.write("Standings will populate once Gameweek 1 is finalized. "
             "Here are the teams registered so far:")
    if entries_meta:
        roster = pd.DataFrame([
            {"Team": e.get("entry_name") or e.get("entry_name", ""),
             "Manager": e.get("player_name")
                        or f'{e.get("player_first_name","")} {e.get("player_last_name","")}'.strip()}
            for e in entries_meta
        ])
        st.dataframe(roster, use_container_width=True, hide_index=True)
        st.download_button("⬇️ Download roster (CSV)",
                           roster.to_csv(index=False).encode(),
                           file_name="league_roster.csv")
    st.info("Tip: switch to **Demo** in the sidebar to preview exactly what the "
            "weekly and monthly leaderboards will look like once the season starts.")
    st.stop()

# ----------------------------------------------------------------------------
# MAIN TABS
# ----------------------------------------------------------------------------

finalized_gws = sorted(set(df["event"]) & finalized)
tab_overall, tab_week, tab_month = st.tabs(["🏆 Overall", "📅 Weekly", "🗓️ Monthly"])

with tab_overall:
    t = overall_table(df, use_net)
    champ = t.iloc[0]
    st.success(f"🥇 Leading: **{champ['team']}** ({champ['manager']}) — {champ['Total']} pts")
    st.dataframe(t, use_container_width=True, hide_index=True)
    st.download_button("⬇️ Download standings (CSV)", t.to_csv(index=False).encode(),
                       file_name="overall_standings.csv")

with tab_week:
    if not finalized_gws:
        st.info("No finalized gameweek yet.")
    else:
        gw = st.selectbox("Gameweek", finalized_gws, index=len(finalized_gws) - 1,
                          format_func=lambda g: f"GW {g}")
        t = weekly_table(df, gw, use_net)
        w = t.iloc[0]
        st.success(f"🥇 GW{gw} winner: **{w['team']}** ({w['manager']}) — {w['GW Points']} pts")
        st.dataframe(t, use_container_width=True, hide_index=True)
        st.download_button("⬇️ Download this week (CSV)", t.to_csv(index=False).encode(),
                           file_name=f"gw{gw}_leaderboard.csv")

with tab_month:
    months = [m for m in dict.fromkeys(month_map[g] for g in finalized_gws)]
    if not months:
        st.info("No finalized month yet.")
    else:
        month_label = st.selectbox("Month", months, index=len(months) - 1)
        t = monthly_table(df, month_map, month_label, use_net)
        m = t.iloc[0]
        st.success(f"🥇 {month_label} — Manager of the Month: **{m['team']}** "
                   f"({m['manager']}) — {m['Month Points']} pts")
        st.dataframe(t, use_container_width=True, hide_index=True)
        st.download_button("⬇️ Download this month (CSV)", t.to_csv(index=False).encode(),
                           file_name=f"{month_label[:7]}_leaderboard.csv")