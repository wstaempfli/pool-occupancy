# pool-occupancy

<!-- charts:start -->

## Occupancy charts

Auto-generated from `data/occupancy.csv` by `plots.py`, which runs on every sample — so these refresh whenever new data lands. Times are Europe/Zürich; occupancy is the headcount as a % of each pool's capacity (a soft cap, so a reading can top 100%).

### Hallenbad City

**Average day**, then the **average for each weekday** — mean occupancy by hour with a ±1 s.d. band (open hours only, so closed hours aren't averaged in). All eight cards share the same axes, so they read against each other.

![Hallenbad City — average day](charts/city_average.svg)

![Hallenbad City — average Monday](charts/city_mon.svg)

![Hallenbad City — average Tuesday](charts/city_tue.svg)

![Hallenbad City — average Wednesday](charts/city_wed.svg)

![Hallenbad City — average Thursday](charts/city_thu.svg)

![Hallenbad City — average Friday](charts/city_fri.svg)

![Hallenbad City — average Saturday](charts/city_sat.svg)

![Hallenbad City — average Sunday](charts/city_sun.svg)

### Hallenbad Bläsi

**Average day**, then the **average for each weekday** — mean occupancy by hour with a ±1 s.d. band (open hours only, so closed hours aren't averaged in). All eight cards share the same axes, so they read against each other.

![Hallenbad Bläsi — average day](charts/blaesi_average.svg)

![Hallenbad Bläsi — average Monday](charts/blaesi_mon.svg)

![Hallenbad Bläsi — average Tuesday](charts/blaesi_tue.svg)

![Hallenbad Bläsi — average Wednesday](charts/blaesi_wed.svg)

![Hallenbad Bläsi — average Thursday](charts/blaesi_thu.svg)

![Hallenbad Bläsi — average Friday](charts/blaesi_fri.svg)

![Hallenbad Bläsi — average Saturday](charts/blaesi_sat.svg)

![Hallenbad Bläsi — average Sunday](charts/blaesi_sun.svg)

<!-- charts:end -->

## How the collector works

Backup collector for the live visitor counts of Zurich's pools, mainly
Hallenbad City and Hallenbad Bläsi. The main collector runs on a Mac every 5
minutes; this repo keeps sampling from GitHub Actions while the Mac sleeps.

- `collect.py` takes one sample of the city's live counter and appends one row
  for every place it reports (33 of them; before 27 Nov 2026 only City and
  Bläsi) to `data/occupancy.csv`. It is the same script as on the Mac.
- `.github/workflows/sample.yml` runs it and commits the new rows. A job at
  cron-job.org starts it through GitHub's API every 20 minutes from 06:07 to
  21:47 Zurich time. GitHub's own timer started a single run in this repo's
  first day, hours late.
  The job uses a token that can only start this repo's workflows.
- After `STOP_AT` (26 Dec 2026) the next run switches the workflow off. The
  cron-job.org job expires at the same time.
- On the Mac, `analyze.py` pulls this repo and merges both data files.

A failed sample just leaves a gap. The run still passes, so GitHub doesn't
email you about it; the "Take a sample" step's log shows what went wrong.

Stop early: pause the job at cron-job.org, or Actions → sample → ⋯ → Disable
workflow, or `gh workflow disable sample.yml -R wstaempfli/pool-occupancy`.

Collect for longer: move `STOP_AT` in the workflow and the job's expiry date at
cron-job.org. The token expires 31 days after it was made, so make a new one
and paste it into the job. If the workflow already switched itself off, turn it
back on (Actions → sample → Enable workflow).
