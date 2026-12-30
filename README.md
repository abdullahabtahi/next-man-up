# Next Man Up

**When a star is ruled out, who deserves your attention?**

**[See tonight's games](https://abdullahabtahi.github.io/next-man-up/)**

An assistant coach hears that tonight's opponent has lost its star. He has minutes to brief his staff. Next Man Up shows him one thing: the names, sized by how likely each man is to play a lot more.

![Three screens: the answer, the detail behind one name, and what really happened](docs/images/live.png)

- **Bigger name:** better chance of 5+ extra minutes tonight.
- **Crossed-out number:** what past games promise him, when we don't believe it. The line is through the promise, never the man.
- **Orange ball:** the man left who usually runs the offense.
- **What happened?** The lights go out, and only the men who came through light up. Our misses are shown the same way.

## See it in a minute

1. [Open the site](https://abdullahabtahi.github.io/next-man-up/) and choose **Example night** near the bottom: Jalen Brunson is out, and the Knicks' names appear by size.
2. Tap a name for his minutes, or **back him** to put your own pick beside ours.
3. Tap **What happened?** Then try **Our worst miss**, because a tool you can trust shows those too.

## The finding

Many tools answer this with a "with or without" split: how a teammate did in past games the star missed. **When those games promise 9 extra minutes, he gets 4** (compared with games the star played). We checked 1,383 cases since 2023-24. Much of the gap is luck washing out: 42% of those promises rest on only one or two games. But even with five or more games behind it, 7.9 promised minutes became 4.5.

## How good is it?

Measured the way the live job works: only what was known at midnight Eastern, trained only on earlier seasons, over 2,285 real absences from 2023-24 to 2025-26.

| Way of picking three names | At least one came through |
|---|---|
| **Next Man Up** | **78%** |
| The three who usually play least, skipping men who sat out the last game | 75% |
| The three who usually play least | 72% |
| The three past games point to | 69% |
| Three at random | 60% |

The lead over the toughest of those is real but small: 3.6 points (95% range 2.2 to 5.1). Over past games it is 10 (8 to 12). With only one regular out it is 73%, against 69% for the toughest rule and 64% for past games. Our single biggest name came through 48% of the time, against 28% at random.

**The model is not the clever part.** A plain logistic regression on the same inputs [does just as well](research/results/rivals.txt). What the product adds is a chance that means what it says, an answer that is ready before the news, and proof of when it was made. Names we give 48% come through 52% of the time, and the worst of five groups is 4 points off.

**Where it is weaker**

- With one regular out, names come through a little less than they look (up to 7 points). With two or more out at once, more than they look (up to 13 points).
- A typical minutes forecast misses by 5.2 minutes. The plain ten-game average misses by 5.8.
- The ball goes to the right man 59% of the time, or 75% when he plays: at midnight we cannot know who else will sit.
- About 3 in 4 newly missing regulars are ruled out after midnight ([count](research/results/midnight.txt)). That is why every regular gets a sheet, and why a sheet can still list a man who is ruled out later.
- It lists only men with regular recent minutes. In 31% of absences the biggest jump came from someone not listed.
- Who is out often changes the list less than you would expect. On 13 of the first 30 live team-nights, the same man topped every sheet.
- The same three seasons were used to choose the inputs and to test them. Only the live record is a clean test.
- The 2,285 absences come from 1,832 team-nights, because some teams lost two or more regulars at once.
- It forecasts minutes, not matchups.
- No coach has tested it yet.

Every number here and on the site comes from [`data/evidence.json`](data/evidence.json), except the 9, the 4 and the 1,383 cases ([`research/splits.py`](research/splits.py)), the logistic regression ([`research/rivals.py`](research/rivals.py)) and the counts linked or explained above.

## How it works

The news often comes late. So instead of chasing it, one free job a day prepares a sheet for **every regular on every team playing**, as if he were out. The coach taps who is out, and the sheet is already there.

```
public data -> checks -> features -> forecast -> checks -> sealed ledger -> static site
                                                                 |
                                            next day: graded against the box score
```

- **No servers, no secrets, no cost.** GitHub Actions and Pages.
- **Forecasts are sealed before tip-off** in a [hash-chained ledger](ledger/README.md), then graded automatically. Misses count like hits.
- **Bad or late data stops the build.** The site keeps the last good sheets and shows their date.

The design, its limits and the ideas that failed are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## What is where

| Folder | What it holds |
|---|---|
| [`nextman/`](nextman) | The pipeline: fetch, check, forecast, seal, grade |
| [`site/`](site) | The page. Plain HTML, CSS and JavaScript, no build step |
| [`ledger/`](ledger) | Every sealed forecast, one file a day |
| [`data/`](data) | Frozen past seasons and the measured evidence |
| [`research/`](research) | Short scripts that repeat the claims above |
| [`tests/`](tests) | Tests, plus 58 known mistakes put back on purpose to prove the tests catch them |

## Run it

Needs [uv](https://docs.astral.sh/uv/).

```bash
uv sync
```

```bash
uv run python -m nextman build
```

```bash
uv run python -m nextman score
```

```bash
uv run python -m http.server -d site 8000
```

Then open http://localhost:8000.

- Tests: `uv run pytest`
- Check the ledger: `uv run python -m nextman verify`
- Rebuild the evidence from raw data: `uv run python -m nextman freeze`

## Related work

A November 2026 preprint, [Who Fills the Gap?](https://arxiv.org/abs/2611.34688) (Guan and Zhou), studies the same question. It finds that teammates with a similar role play slightly more, with no measurable gain in forecast accuracy.

## Licence and credits

Code: [MIT](LICENSE). Data: [sportsdataverse](https://github.com/sportsdataverse), CC BY 4.0, originally published by NBA.com. Type: Sofia Sans, [SIL Open Font License](site/fonts/OFL.txt). Independent and non-commercial. Not affiliated with, or endorsed by, the NBA or any team.
