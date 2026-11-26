# pool-occupancy

Backup collector for the live visitor counts of Hallenbad City and Hallenbad
Bläsi in Zurich. The main collector runs on a Mac every 5 minutes; this repo
keeps sampling from GitHub Actions while the Mac sleeps.

- `collect.py` takes one sample of the city's live counter and appends one row
  per pool to `data/occupancy.csv`. It is the same script as on the Mac.
- `.github/workflows/collect.yml` runs it about every 20 minutes between 06:00
  and 22:00 Zurich time and commits the new rows. After `STOP_AT`
  (26 Dec 2026), its next run switches the workflow off.
- On the Mac, `analyze.py` pulls this repo and merges both data files.

A failed sample just leaves a gap. The run still passes, so GitHub doesn't
email you about it; the "Take a sample" step's log shows what went wrong.

Stop early: Actions → collect → ⋯ → Disable workflow, or
`gh workflow disable collect.yml -R wstaempfli/pool-occupancy`.

Collect for longer: move `STOP_AT` in the workflow. If the workflow already
switched itself off, turn it back on (Actions → collect → Enable workflow).
