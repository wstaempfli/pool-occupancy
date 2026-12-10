# pool-occupancy

<!-- charts:start -->

## Occupancy charts

**Data:** sampled 26 Nov – 10 Dec 2026 · latest reading 10 Dec 2026, 19:20 (Europe/Zürich).

### Hallenbad City

**Average day**, then the **average for each weekday** — mean occupancy by hour, with a ±1 s.d. band for how much days *of that kind* differ and a bottom strip showing how many days back each hour. Weekday bands fill in once there are ≥2 of that weekday.

![Hallenbad City — average day](charts/city_average.svg)

![Hallenbad City — average Monday](charts/city_mon.svg)

![Hallenbad City — average Tuesday](charts/city_tue.svg)

![Hallenbad City — average Wednesday](charts/city_wed.svg)

![Hallenbad City — average Thursday](charts/city_thu.svg)

![Hallenbad City — average Friday](charts/city_fri.svg)

![Hallenbad City — average Saturday](charts/city_sat.svg)

![Hallenbad City — average Sunday](charts/city_sun.svg)

### Hallenbad Bläsi

**Average day**, then the **average for each weekday** — mean occupancy by hour, with a ±1 s.d. band for how much days *of that kind* differ and a bottom strip showing how many days back each hour. Weekday bands fill in once there are ≥2 of that weekday.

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
  cron-job.org starts it through GitHub's API every 20 minutes, aligned to the
  clock (:00, :20, :40), from 06:00 to 21:40 Zurich time. GitHub's own timer started a single run in this repo's
  first day, hours late.
  The job uses a token that can only start this repo's workflows.
- On the Mac, `analyze.py` pulls this repo and merges both data files.

A failed sample just leaves a gap. The run still passes, so GitHub doesn't
email you about it; the "Take a sample" step's log shows what went wrong.

Stop early: pause the job at cron-job.org, or Actions → sample → ⋯ → Disable
workflow, or `gh workflow disable sample.yml -R wstaempfli/pool-occupancy`.

Runs indefinitely: the workflow has no stop date. The one thing that can still
halt it is the cron-job.org token — for open-ended collection make it a
fine-grained token scoped to this repo with no (or a long) expiry; a default
token dies 31 days after it was made, and you must paste a fresh one into the
cron-job.org job to resume.
