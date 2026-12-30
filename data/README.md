# Data

Frozen on purpose: no change upstream can move the model or the published numbers.

| File | What it is |
|---|---|
| `training.parquet` | 34,726 rows, one per teammate per absence, 2021-22 to 2025-26. The features and the minutes he then played |
| `habits.parquet` | 5,481 Questionable listings, and whether each was settled two hours before tip |
| `replay_nights.json` | The 82 past nights shown as replays. Fixed before their forecasts were rebuilt |
| `evidence.json` | Every measured result the site and README quote |

All four are rebuilt by `uv run python -m nextman freeze`, except the list of replay nights.

**Source and licence.** Derived from [sportsdataverse](https://github.com/sportsdataverse) data under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), originally published by NBA.com. The MIT licence in this repository covers the code, not these files.
