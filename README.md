# Shawarmer FPL League Dashboard

A Streamlit dashboard for a Fantasy Premier League **classic private league**.
Shows overall standings, a **weekly** leaderboard (winner per gameweek) and a
**monthly** leaderboard ("Manager of the Month"). Built to power a brand
engagement campaign (weekly/monthly prizes) on top of a private league.

## Run locally

```bash
pip install -r requirements.txt
streamlit run app.py
```

It opens in **Demo mode** by default, with a synthetic league so you can see
every view immediately — no league ID and no live season needed.

## Deploy on Streamlit Cloud (free)

1. Push `app.py` and `requirements.txt` to a GitHub repo.
2. Go to https://share.streamlit.io → **New app** → pick the repo/branch and
   set the main file to `app.py`.
3. Deploy. Streamlit Cloud has open internet access, so **Live mode** can reach
   the FPL API.

## Using Live mode

1. In the sidebar, switch **Data source** to *Live (FPL API)*.
2. Paste your **League ID** — open your league on the FPL website; the number in
   the URL `.../leagues/XXXXXX/standings/c` is the ID.
3. Before GW1 is finalized the app shows the **pre-season roster** (registered
   teams). Once the first gameweek is finished + data-checked, standings,
   weekly and monthly boards fill in automatically.

## How it works

- **Standings**: `/api/leagues-classic/{id}/standings/` — no login needed, just
  the league ID. Paginates 50 rows/page.
- **Per-gameweek points**: `/api/entry/{manager_id}/history/` per manager, used
  to build the weekly and monthly boards.
- **Gameweek calendar / finalization**: `/api/bootstrap-static/` gives each
  gameweek's deadline (for month grouping) and its `finished` / `data_checked`
  flags. Only finalized gameweeks count, so a winner never changes after it's
  announced.
- **Monthly** = sum of a manager's points across the gameweeks whose deadline
  falls in that calendar month.
- **Net vs gross** toggle: net subtracts transfer-hit costs (-4/-8); gross
  ignores them. Decide which the prize rules use.

## Notes for scaling

- Pulling per-manager history is one request per manager. Results are cached
  (15 min) and throttled. For a very large league, refresh only after a
  gameweek finalizes rather than live.
- The FPL API has a CORS policy, so it must be called server-side (which is
  exactly what Streamlit does) — not from a browser front-end.
