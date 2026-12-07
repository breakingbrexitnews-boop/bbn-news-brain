# BBN News Brain
Public page listing today's top 25 news contenders for Breaking Brexit News, scored by the desk picker weights (`weights.json`).
Rebuilt hourly 06:00-22:00 UK by GitHub Actions (`.github/workflows/build.yml`, runs `build.py`). Standard library only.
TICK / VETO buttons open a prefilled new issue (labels `pick` / `veto`) that Matt submits while signed in to GitHub.
Stories already on breakingbrexitnews.com (its public `/feed/`) and trans stories are dropped. No secrets live in this repo.
