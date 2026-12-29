# Next Man Up: technical architecture

**Status:** approved to build, December 29, 2026. Built locally first. Publishing (public repository, live site, contest entry) waits for the owner's yes.
**Cost:** $0. **Servers:** none. **Secrets:** none.

## The idea in one paragraph

The coach hears that a star is out before any public feed does. So we do not chase late news. Once a day we prepare a sheet for **every regular on every team playing tonight**, as if he were out. The coach says who is out, and his sheet is already there. That turns a real-time problem into a daily batch job, which is why it can be free, fast and hard to break.

## What the evidence decided

| Question | Finding | Decision |
|---|---|---|
| How fresh is the public data? | `sportsdataverse-data` refreshed once on December 28, at 12:33pm ET, with injury reports only up to midnight ET | One daily build, no polling |
| Can we read the NBA's own report? | A plain request works, but NBA.com's [terms](https://www.nba.com/termsofuse) restrict republishing its content, and the common tool disguises itself as a browser to get past blocks | Not used |
| Are midnight forecasts still honest? (`asof.py`) | Yes. Worst fifth 3.6 points off (limit 5). Three biggest names catch a riser 78% v 61% at random, over 2,283 sheets | Build on midnight data |
| Is it enough to prepare listed players? | **No.** Only 54% to 58% of newly missing stars were on the midnight report (needed 60%) | Prepare every regular, listed or not |

## Flow

```mermaid
flowchart LR
  A[Public dataset<br/>once a day] --> B[Fetch<br/>retry, checksum]
  B --> C{Contracts<br/>shape, range, freshness}
  C -- fail --> X[Stop. Site keeps the<br/>last good sheet and its date]
  C -- pass --> D[Features<br/>as known at midnight]
  D --> E[Train on past seasons<br/>and forecast]
  E --> F{Gates<br/>calibration, sanity}
  F -- fail --> X
  F -- pass --> G[Seal<br/>hash chain + signed proof]
  G --> H[Static site]
  A -. next day .-> S[Grade sealed forecasts] --> H
```

## Components

| Part | Job | Why this way |
|---|---|---|
| `nextman/sources.py` | Download four files, retry, record checksum and time | Every run can be traced to exact inputs |
| `nextman/contracts.py` | Check columns, ranges, duplicates, freshness | Bad data stops the build, never reaches a coach |
| `nextman/features.py` | One function builds features for training **and** tonight | No gap between what was tested and what runs |
| `nextman/model.py` | Chance of 5+ extra minutes, minutes, likely range | Same scikit-learn models as the evidence. Trained in seconds each run from seasons before this one, so there is no model file to go stale |
| `nextman/marks.py` | Don't chase, has the ball, what he does, when a team decides | Rules from the tested evidence |
| `nextman/ledger.py` | Append-only record; each entry holds the hash of the one before | Changing an old forecast breaks the chain |
| `nextman/score.py` | Next day, grade every sheet whose man really sat | Misses are published automatically |
| `site/` | Plain HTML, CSS, JS reading JSON | Nothing to run, nothing to break on judging day |
| `.github/workflows/` | Tests on every change; daily build and deploy | Free for public repositories |

## Proof that forecasts came first

Each day's file is hashed together with the previous day's hash, then GitHub's [artifact attestation](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations) signs it. Anyone can check that this repository's own workflow produced that file, unchanged, at that time. A sheet is only sealed if the build finishes before tip-off. Attestation needs a public repository, so until launch only the hash chain is active.

## Free hosting, compared

| Option | Verdict |
|---|---|
| **GitHub Actions + Pages** | **Chosen.** Free for public repositories, code, data, proof and site in one place, no card needed |
| Cloudflare Pages + Workers | Good fallback. A second account and a token to manage |
| AWS (S3, Lambda, CloudFront) | Not needed. A new free account closes after six months or when credits run out |

**Known limits.** GitHub schedules can start late or be dropped at busy times, so the job is tried three times a day, off the hour, and repeats are harmless: the first sealed forecast stands. Games that tip before the build get no sheet, and the page says so.

## Quality bar

- Python 3.12, `uv` lockfile, `ruff`, `pytest`, 80%+ coverage on `nextman/`.
- Tests that matter most: no information from after midnight leaks in; features equal the research code's on real nights; a tampered ledger is caught; stale or broken data stops the build.
- Workflows: actions pinned to exact commits, least permissions, no secrets.
- Site: WCAG 2.2 AA target, works at 320px, loads no third-party code.

## Milestones, each checked by an independent agent

| | Delivers | Passes when |
|---|---|---|
| **0** | This plan | A reviewer who did not write it finds no blocking flaw |
| **1** | Data, contracts, features, models, tests | Matches the evidence on real nights; reviewer fails to find a leak |
| **2** | Tonight's sheets, ledger, scorecard | A real slate builds from fresh data; tampering is caught; grading matches hand checks |
| **3** | Live site and workflows | A fresh reviewer uses it on phone and desktop, and QA finds no serious bug |

Rule for all four: a serious finding is fixed and rechecked before the next milestone starts.

## Risks

| Risk | Answer |
|---|---|
| Dataset stops or changes shape | Contracts stop the build; the site keeps the last good sheet with its date; last season's replays always work |
| Data terms | Only the CC BY 4.0 dataset is used, with credit, non-commercially. Its content still originates from the NBA, whose terms limit databases of regularly updated statistics. We publish forecasts and a few averages, not the data. The owner should read the terms before launch; this is not legal advice |
| Two regulars out together | Sizes run small (says 61%, happens 68%). The page says so when it applies |
| Few live results by January 5 | The scorecard shows its count and never borrows backtest numbers |
