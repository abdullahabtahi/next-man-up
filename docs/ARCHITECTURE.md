# Next Man Up: technical architecture

**Status:** approved to build, December 29, 2026. Built locally first. Publishing (public repository, live site, contest entry) waits for the owner's yes.
**Cost:** $0. **Servers:** none. **Secrets:** none.

## The idea in one paragraph

The coach hears that a star is out before any public feed does. So we do not chase late news. Once a day we prepare a sheet for **every regular on every team playing tonight**, as if he were out. The coach says who is out, and his sheet is already there. That turns a real-time problem into a daily batch job, which is why it can be free, fast and hard to break.

## What the evidence decided

| Question | Finding | Decision |
|---|---|---|
| Which data arrives in time? | The project's tidy files often land after tip-off: about one game in five would be missed. Its raw store landed by 8:26am ET on all 59 days checked in its commit log on December 29 | Read the [raw store](https://github.com/sportsdataverse/hoopR-nba-stats-raw) |
| Can we read the NBA's own report? | A plain request works, but NBA.com's [terms](https://www.nba.com/termsofuse) restrict republishing its content, and the common tool disguises itself as a browser | Not used |
| Are midnight forecasts honest? | Yes on average: worst fifth 3 points off. Three biggest names catch a riser 78% v 60% at random, 69% for past games and 72% for the three who usually play least, over 2,285 absences | Build on midnight data |
| Is it enough to prepare listed players? | **No.** Only 54% to 58% of newly missing regulars were on the midnight report at all (needed 60%), and 25% were already ruled out | Prepare every regular: 25+ usual minutes, played the last game |
| Does "has the ball" survive at midnight? | 59% if every call counts, because the man named is sometimes ruled out later. **75% when he plays** | Kept, and the page says "when he plays" |

## Flow

```mermaid
flowchart LR
  A[Raw public data<br/>about 8:15am ET] --> B[Fetch<br/>retry, checksum]
  B --> C{Contracts<br/>shape, range, freshness}
  C -- not there yet --> W[Try again in 30 minutes]
  C -- broken --> X[Stop. Site keeps the<br/>last good sheets and their date]
  C -- fine --> D[Features<br/>as known at midnight]
  F[(Frozen table<br/>past seasons)] --> E
  D --> E[Forecast<br/>one sheet per regular]
  E --> G{Sanity checks}
  G -- strange --> X
  G -- fine --> H[Seal<br/>hash chain + signature]
  H --> I[Static site]
  H -. next day .-> S[Grade against<br/>the box score] --> I
```

## Components

| Part | Job | Why this way |
|---|---|---|
| `sources.py` | Download, retry, checksum. A broken download never replaces a good file | Every run can be traced to exact inputs |
| `contracts.py`, `live.py` | Check and read today's files. Real tip times in UTC | Bad data stops the build. A name that cannot be matched is reported, never dropped quietly |
| `features.py` | One function builds features for training **and** tonight | It matched the research code on 7,847 of 7,847 rows of a real season |
| `frozen.py`, `data/` | Past seasons and the measured evidence, frozen in the repository | No upstream change can move the model or the numbers |
| `model.py` | Chance of 5+ extra minutes, minutes, likely range | Small scikit-learn models, trained in seconds on each run. Deep learning was not justified by 35,000 rows |
| `marks.py`, `habits.py` | Don't chase, has the ball, what he does, when a team decides | Simple rules, each tested |
| `tonight.py` | A sheet for every regular, and a reason for every game without one | |
| `ledger.py` | Append-only record; each entry holds the hash of the one before | |
| `score.py` | Grade every sheet whose man really sat | The rule is sealed with the forecast |
| `site/` | Plain HTML, CSS, JS reading JSON | Nothing to run, nothing to break on judging day |

## Proof that forecasts came first, and its limits

Each day's entry holds the forecasts, the checksum of every input, the code version, the grading rule and the hash of the previous day. Once the repository is public, GitHub [signs each entry](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations) to show this repository's own workflow made it.

- Before launch the chain proves nothing to outsiders: whoever holds the files could rebuild it.
- After launch, changing or removing a day is visible to anyone who kept a later hash or checks the signature.
- A missing latest day cannot be detected from the chain alone.
- The signature's time comes from a public log whose operators do not claim it is independently verifiable. We say "signed", not "proven to the minute".

## Grading

A sheet counts only if its man played 0 minutes. About 8% of sheets will ever count ([measured](../feasibility/lineupshock/out/midnight.txt)), some 4 or 5 a day, and sheets from the same team night are not independent. So the scorecard shows how many were graded beside every rate, always next to a random pick, and makes no claim below 100.

## Free hosting, compared

| Option | Verdict |
|---|---|
| **GitHub Actions + Pages** | **Chosen.** Free for public repositories, code, data, proof and site in one place, no card needed |
| Cloudflare Pages + Workers | Good fallback. A second account and a token to manage |
| AWS (S3, Lambda, CloudFront) | Not needed. A new free account closes after six months or when credits run out |

**Known limits.** GitHub schedules can start late or be dropped at busy times, so the job is tried every 30 minutes from 8:17am to 6:47pm Eastern, and repeats are harmless: the first sealed forecast stands. Games that tip before the build get no sheet, and the foot of the page names every game or team without one, with the reason.

## Quality bar

- Python 3.12, `uv` lockfile, `ruff`, `pytest`, 80%+ coverage on `nextman/`.
- Tests that matter most: no information from after midnight leaks in; features equal the research code's on real nights; a tampered ledger is caught; stale or broken data stops the build. Known mistakes are also put back into the code on purpose, to check that a test catches each one: `uv run python tests/break_it.py`.
- Workflows: actions pinned to exact commits, least permissions, no secrets.
- Site: WCAG 2.2 AA target, works at 320px, loads no third-party code.

## Milestones, each checked by an independent agent

| | Delivers | Passes when |
|---|---|---|
| **0** | This plan | A reviewer who did not write it finds no blocking flaw |
| **1 and 2** | Data, features, models, tonight's sheets, ledger, scorecard, tests | Matches the evidence on real nights; an independent tester finds no leak, tampering is caught, grading matches hand checks |
| **3** | Live site and workflows | A fresh reviewer uses it on phone and desktop, and QA finds no serious bug |

Rule for all: a serious finding is fixed and rechecked before the next milestone starts.

## Risks

| Risk | Answer |
|---|---|
| Dataset stops or changes shape | Contracts stop the build; the site keeps the last good sheet with its date; last season's replays always work |
| A game is moved after midnight | Its teams get no sheet and a warning. Every other game goes ahead |
| A team files no report by midnight | Usual on back-to-back nights. Its regulars still get sheets, and the page says others may be out too |
| Data terms | Only the CC BY 4.0 dataset is used, with credit, non-commercially. Its content still originates from the NBA, whose terms limit databases of regularly updated statistics. We publish forecasts and a few averages, not the data. The owner should read the terms before launch; this is not legal advice |
| One or several regulars out | With one out, the biggest names come through a little less than they look. With two or more, clearly more: 63% where the size says 51%. The page says so, and a sheet warns when another regular is already out |
| Teams change habits | "When does this team decide" passed on three past seasons. This season alone is too small to confirm it, so it is shown only for clear cases |
| Few live results by January 5 | The scorecard shows its count and never borrows backtest numbers |
