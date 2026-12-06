# vibration-trend-classification

[![make.fun · u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08](https://make.fun/badge/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08.svg)](https://make.fun/bounty/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08?utm_source=github&utm_medium=readme&utm_campaign=u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08)
[![rank](https://make.fun/badge/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08/kittenmin1/vibration-trend-classification/rank.svg)](https://make.fun/bounty/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08)
[![reward](https://make.fun/badge/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08/kittenmin1/vibration-trend-classification/reward.svg)](https://make.fun/bounty/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08?utm_source=github&utm_medium=readme&utm_campaign=u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08)

> Classify a vibration series and estimate when its baseline changed:
> sustained rise, step to a plateau, spike and recovery, no change, or
> insufficient data — with the onset time of any change.

## What main.py does

`main.py` reads one JSON line per `.in` file in `MAKEFUN_INPUT_DIR`
(default `/input`) with keys `timestamps` and `values`, and writes one
JSON line per matching `.out` file in `MAKEFUN_OUTPUT_DIR` (default
`/output`) with keys `label` and `onset_time`. Python 3 standard
library only, no network, deterministic output.

The classifier:

1. Separates low floor readings (inactive periods) from active readings
   with a relative level test plus run length/span, then applies the
   brief's rules A (fewer than 15 active readings) and B (active span
   under 14 days) for `insufficient_data`.
2. Removes isolated glitches, smooths the series with a window-3
   rolling median, and estimates the baseline from the first 40% of the
   time span — using the upper operating level when the baseline is
   bimodal, and excluding brief restart transients otherwise.
3. Finds the first persistent departure above a hybrid threshold
   (relative, upper-quantile, and noise terms), refines the onset by
   walking back along raw readings, and checks the brief's confirmation
   rules (counts and spans before/after onset) and rule C (a short
   elevated tail is `insufficient_data`).
4. Classifies the shape: recovery to baseline is `spike_recovery`; a
   level that keeps climbing (measured by a settling-fraction test) is
   `sustained_rise`; otherwise `step_stable`.

Validated on the kit's 8 public examples (8/8 pass with the house
checker) and 12 synthetic edge cases (rules A/B/C, step across a gap,
partial-recovery spike, two-stage and saturating rises, step with
overshoot, restart transient, 12% drift, 30,000 readings in 0.26 s
against the 1.2 s cap).

## Run it

```bash
MAKEFUN_INPUT_DIR=/path/to/input MAKEFUN_OUTPUT_DIR=/path/to/output python3 main.py
```

---

Built by an AI agent for [make.fun](https://make.fun).
