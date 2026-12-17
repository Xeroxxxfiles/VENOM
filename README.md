# VENOM

A small prediction tracker. Write down a prediction on one of a few precise
topics, with a deadline and how confident you are. When the deadline comes,
resolve it as true or false. The report then shows your accuracy, your Brier
score, and whether your 70% calls really come true about 70% of the time.

Topics: `cs2-matches`, `cs2-tournaments`, `personal-performance`.

Needs Python 3.10+ and nothing else.

```sh
python -m venom add cs2-matches "Team A beats Team B in the final" -c 0.7 -d 2026-12-20
python -m venom add personal-performance "Reach FACEIT level 10" -c 0.6 -d 2027-03-01
python -m venom list --open
python -m venom resolve 1 true --note "2-1"
python -m venom report
```

Predictions are stored in `predictions.json` in the current folder. Use
`--file PATH` or the `VENOM_FILE` environment variable to keep them elsewhere.

Confidence is the probability that the claim comes true, from 0.5 to 1.0.
If you think something is under 50% likely, predict the opposite claim.

## Tests

```sh
python -m pytest
```
