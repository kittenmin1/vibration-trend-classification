#!/usr/bin/env python3
"""Vibration Trend Classification and Onset Estimation.

Reads one UTF-8 JSON line per .in file in MAKEFUN_INPUT_DIR (default
/input) with keys "timestamps" and "values" (equal-length arrays), and
writes one UTF-8 JSON line per matching .out file in MAKEFUN_OUTPUT_DIR
(default /output) with keys "label" and "onset_time".

Labels: sustained_rise, step_stable, spike_recovery, no_change,
insufficient_data.  See README.md for the approach.  Python 3 standard
library only, no network, deterministic output.
"""

import json
import os
import sys

LABELS = ("sustained_rise", "step_stable", "spike_recovery",
          "no_change", "insufficient_data")

# Tunables (validated against the 8 public examples + 12 synthetic cases).
BASE_FRAC = 0.4    # baseline window: first 40% of the time span
REL_THRESH = 1.18  # departure = smoothed level above 1.18x baseline
NOISE_K = 1.8      # plus baseline + NOISE_K * MAD-sigma of baseline
LOW_FRAC = 0.15    # a reading is "low" if below 15% of the series median


def median(vals):
    s = sorted(vals)
    n = len(s)
    if n == 0:
        return float("nan")
    m = n // 2
    if n % 2:
        return s[m]
    return (s[m - 1] + s[m]) / 2.0


def quantile(vals, q):
    s = sorted(vals)
    n = len(s)
    if n == 0:
        return float("nan")
    pos = (n - 1) * q
    lo = int(pos)
    hi = min(lo + 1, n - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def mad_sigma(vals, med=None):
    if not vals:
        return 0.0
    if med is None:
        med = median(vals)
    return 1.4826 * median([abs(x - med) for x in vals])


def round4(x):
    return round(float(x), 4)


def classify(t, v):
    n = len(t)

    # ---- 1. low / inactive detection ----
    med_all = median(v)
    low_thresh = LOW_FRAC * med_all
    is_low = [x < low_thresh for x in v]
    inactive = [False] * n
    i = 0
    while i < n:
        if not is_low[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and is_low[j + 1]:
            j += 1
        length = j - i + 1
        span = t[j] - t[i]
        if length >= 4 or span >= 3:
            for k in range(i, j + 1):
                inactive[k] = True
        i = j + 1

    # ---- 2. active set; rules A / B ----
    active_idx = [k for k in range(n) if not inactive[k]]
    n_active = len(active_idx)
    if n_active < 15:
        return {"label": "insufficient_data", "onset_time": None}
    span_active = t[active_idx[-1]] - t[active_idx[0]]
    if span_active < 14:
        return {"label": "insufficient_data", "onset_time": None}

    # ---- 3. glitch removal -> clean series ----
    clean_t = []
    clean_v = []
    m_act = len(active_idx)
    for k in range(m_act):
        oi = active_idx[k]
        glitch = False
        if is_low[oi]:
            glitch = True
        else:
            prev = [v[active_idx[k - d]] for d in (1, 2)
                    if k - d >= 0]
            nxt = [v[active_idx[k + d]] for d in (1, 2)
                   if k + d < m_act]
            if prev and nxt:
                mp = median(prev)
                mn = median(nxt)
                loc = (mp + mn) / 2.0
                if (abs(mp - mn) <= 0.3 * max(mp, mn) and loc > 0
                        and abs(v[oi] - loc) > 0.5 * loc):
                    glitch = True
        if not glitch:
            clean_t.append(t[oi])
            clean_v.append(v[oi])
    c = len(clean_t)
    if c < 15:
        return {"label": "insufficient_data", "onset_time": None}

    # ---- 4. rolling median (window 3) ----
    lev = []
    for k in range(c):
        w = [clean_v[k + d] for d in (-1, 0, 1)
             if 0 <= k + d < c]
        lev.append(median(w))

    # ---- 5. baseline level and departure threshold ----
    t0 = clean_t[0]
    t1 = clean_t[-1]
    base_end = t0 + BASE_FRAC * (t1 - t0)
    base_lev = [lev[k] for k in range(c) if clean_t[k] <= base_end]
    if len(base_lev) < 6:
        base_lev = lev[:min(c, 10)]
    base_med = median(base_lev)
    base_iqr = quantile(base_lev, 0.75) - quantile(base_lev, 0.25)
    bimodal = base_med > 0 and base_iqr > 0.5 * base_med
    if bimodal:
        # Two recurring operating levels: the baseline is the upper one.
        base_kept = base_lev
        base0 = quantile(base_lev, 0.75)
    else:
        # Drop brief elevations (restart transients) from the baseline.
        base_kept = [x for x in base_lev if x <= 1.3 * base_med]
        if len(base_kept) < 6:
            base_kept = base_lev
        base0 = median(base_kept)
    q75 = quantile(base_kept, 0.75)
    s_lev = mad_sigma(base_kept, median(base_kept))
    # Hybrid threshold: no single relative level separates a real change
    # from baseline wander (pre-onset wander can reach +24% of baseline
    # while a genuine step can be as small as +21%), so the relative
    # terms are combined with a noise term; persistence and shape, not
    # the threshold alone, do the final separating.
    if bimodal:
        thresh = max(REL_THRESH * base0, 1.05 * q75)
    else:
        thresh = max(REL_THRESH * base0, 1.05 * q75,
                     base0 + NOISE_K * s_lev)

    # ---- 6. scan for first persistent departure ----
    def persistent_from(k):
        nxt = lev[k + 1:k + 8]
        if len(nxt) < 3:
            return len(nxt) > 0 and all(x > thresh for x in nxt)
        return median(nxt) > thresh

    onset_idx = -1
    for k in range(c):
        if lev[k] > thresh and persistent_from(k):
            onset_idx = k
            break
    if onset_idx == -1:
        # ---- 7. rule C: elevated tail only ----
        tail_start = c
        while tail_start > 0 and lev[tail_start - 1] > thresh:
            tail_start -= 1
        tail_n = c - tail_start
        if 2 <= tail_n <= 5 and tail_start > 0:
            t_last_pre = clean_t[tail_start - 1]
            t_first_el = clean_t[tail_start]
            t_last = clean_t[-1]
            mid = (t_last_pre + t_first_el) / 2.0
            if t_last - mid < 7:
                return {"label": "insufficient_data", "onset_time": None}
        return {"label": "no_change", "onset_time": None}

    # ---- 8. refine onset: walk back while raw values stay above thresh
    ref_idx = onset_idx
    while ref_idx > 0 and clean_v[ref_idx - 1] > thresh:
        ref_idx -= 1
    t_on = clean_t[ref_idx]

    # ---- confirmation checks (active readings) ----
    pre_a = [k for k in active_idx if t[k] < t_on]
    post_a = [k for k in active_idx if t[k] >= t_on]
    pre_span = (t[pre_a[-1]] - t[pre_a[0]]) if pre_a else 0
    post_span = (t[post_a[-1]] - t[post_a[0]]) if post_a else 0
    if (len(pre_a) < 6 or pre_span < 10
            or len(post_a) < 7 or post_span < 14):
        post_clean = c - onset_idx
        if post_clean <= 5:
            return {"label": "insufficient_data", "onset_time": None}
        return {"label": "no_change", "onset_time": None}

    # ---- 9. shape classification ----
    post_lev = lev[ref_idx:]
    post_t = clean_t[ref_idx:]
    post_span_t = post_t[-1] - post_t[0]

    def seg_median(frac_a, frac_b):
        a = post_t[0] + frac_a * post_span_t
        b = post_t[0] + frac_b * post_span_t
        vals = [post_lev[k] for k in range(len(post_lev))
                if a <= post_t[k] <= b]
        return median(vals) if vals else float("nan")

    early = seg_median(0, 0.33)
    mid = seg_median(0.33, 0.67)
    late = seg_median(0.67, 1.01)
    # Spike: late back near baseline while early was elevated.
    if late <= 1.35 * base0 and early > thresh and late < 0.75 * early:
        return {"label": "spike_recovery", "onset_time": round4(t_on)}
    # Rise: the level keeps climbing through the post period.
    # Settling fraction = how far into the post segment the level first
    # stays within 15% of the late level (10-reading median window).
    # A ramp step settles almost immediately; a (possibly saturating)
    # rise settles late.
    late_level = seg_median(0.8, 1.01)
    settled_frac = 1.0
    for k in range(len(post_lev)):
        win = post_lev[k:k + 10]
        if len(win) < 3:
            break
        m = median(win)
        if 0.85 * late_level <= m <= 1.15 * late_level:
            settled_frac = ((post_t[k] - post_t[0]) / post_span_t
                            if post_span_t > 0 else 0)
            break
    is_rise = ((mid == mid and late > 1.25 * mid)
               or (mid == mid and mid > 1.35 * early
                   and late >= 0.95 * mid)
               or settled_frac > 0.25)
    if is_rise:
        return {"label": "sustained_rise", "onset_time": round4(t_on)}
    return {"label": "step_stable", "onset_time": round4(t_on)}


def process_file(in_path, out_path):
    with open(in_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    result = classify(data["timestamps"], data["values"])
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(json.dumps(result) + "\n")


def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    try:
        names = sorted(os.listdir(in_dir))
    except FileNotFoundError:
        return 0
    for name in names:
        if not name.endswith(".in"):
            continue
        stem = name[:-3]
        in_path = os.path.join(in_dir, name)
        out_path = os.path.join(out_dir, stem + ".out")
        try:
            process_file(in_path, out_path)
        except Exception:
            # A single bad case must not take down the run: emit the
            # safest label rather than crashing.
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(json.dumps({"label": "insufficient_data",
                                    "onset_time": None}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
