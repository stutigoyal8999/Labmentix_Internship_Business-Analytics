# Demo script (10 minutes)

Preparation: PostgreSQL running, `conda activate bundesliga-env`, terminal in `Project-6`, the app started with `python -m streamlit run app/main.py`, the notebook open, and the diagrams open in `docs/`.

| Time | What I show | What I say |
|---|---|---|
| 0:00 to 0:45 | Title slide or README | Question: how strong is each Bundesliga team, how likely is each outcome of a season, and how big is home advantage? Data: 16 seasons, 2 leagues, 9,792 matches |
| 0:45 to 2:00 | `pipeline_flow.png` | The whole project runs with one command. Stages: extract, load, validate, quality gate, Elo, simulation. A failing ERROR rule closes the gate |
| 2:00 to 3:00 | `er_diagram.png` and `sql/01_schema.sql` | Star schema around `fact_match`. Constraints enforce integrity. Model tables and the two operational tables `etl_run_log` and `dq_results` |
| 3:00 to 4:30 | Terminal: `python -m src.pipeline` (incremental), then `etl_run_log` and `dq_results` in the notebook (Section 10) | Incremental mode: 4 files downloaded, 0 matches changed, models skipped. 19 rules: 12 pass, 7 WARN fail, and each WARN failure is a known source weakness. Mention exit code 2 for a closed gate |
| 4:30 to 5:15 | Terminal: `python -m pytest` | 54 tests, including a no-leakage test for Elo and tests for the gate and the watermark |
| 5:15 to 6:30 | Notebook: Q13a (53 unbeaten matches) and Q3c (ghost games) | The query reproduces Bayern's known record. Home win rate 45.7% before COVID, 39.9% in mostly empty stadiums, a hint and not proof (±5 points) |
| 6:30 to 7:15 | Notebook Section 8 or `docs/explain_q14_*.txt` | EXPLAIN ANALYZE on Q14: `Seq Scan` became `Bitmap Index Scan`, buffers 350 to 124. Different from Q7a, where a wrong row estimate needed a rewrite |
| 7:15 to 9:00 | App: Time Machine (2023/24, matchday 25), Match Predictor (Bayern vs Leverkusen), Title Race, Model Report Card | Leverkusen 95% title chance after matchday 25 although only 0.9% before the season. Elo and Poisson probabilities. Brier 0.6138 against 0.6506, calibrated |
| 9:00 to 9:30 | App: Data Health | The app shows the quality of its own data |
| 9:30 to 10:00 | Challenges and next steps | Biggest challenge: silent data problems (empty 2010/11 table, placeholder goals). Biggest weakness: no league-strength offset, so promoted teams are mis-rated (correlation 0.04). Next: add the offset |
