#!/usr/bin/env python3
"""Build assessment dashboard HTML from Excel report."""
import json
import re
import sys
from pathlib import Path

import pandas as pd
import numpy as np


def parse_duration(s):
    if pd.isna(s) or s == "-" or str(s).strip() == "-":
        return np.nan
    s = str(s).strip()
    total = 0
    m = re.search(r"(\d+)\s*mins?", s)
    if m:
        total += int(m.group(1)) * 60
    m = re.search(r"(\d+)\s*secs?", s)
    if m:
        total += int(m.group(1))
    return total if total > 0 else np.nan


def to_num(s):
    if pd.isna(s) or s == "-" or str(s).strip() == "-":
        return np.nan
    try:
        return float(s)
    except (TypeError, ValueError):
        return np.nan


def band_for(g):
    if g >= 27:
        return "Excellent"
    if g >= 24:
        return "Good"
    if g >= 20:
        return "Average"
    if g >= 15:
        return "Below Average"
    return "Critical"


def dur_bucket(sec):
    if pd.isna(sec):
        return None
    if sec < 600:
        return "<10 min"
    if sec < 1200:
        return "10-20 min"
    if sec < 1800:
        return "20-30 min"
    if sec < 2400:
        return "30-40 min"
    return "40+ min"


def parse_hour(s):
    if pd.isna(s) or s == "-":
        return None
    m = re.search(r"(\d{1,2}):(\d{2})\s*(AM|PM)", str(s), re.I)
    if not m:
        return None
    h = int(m.group(1))
    if m.group(3).upper() == "PM" and h != 12:
        h += 12
    if m.group(3).upper() == "AM" and h == 12:
        h = 0
    return h


def build_data(excel_path: str, config: dict) -> dict:
    df = pd.read_excel(excel_path)
    col_t1 = config["col_topic1"]
    col_t2 = config["col_topic2"]
    topic_max = config.get("topic_max", 15)
    has_t3 = "col_topic3" in config
    gap_thresh = config.get("gap_threshold", 5 if topic_max == 15 else 3)

    df["grade"] = df["Grade/30.00"].apply(to_num)
    df["tsd"] = df[col_t1].apply(to_num)
    df["cc"] = df[col_t2].apply(to_num)
    if has_t3:
        df["br"] = df[config["col_topic3"]].apply(to_num)
    df["duration_sec"] = df["Duration"].apply(parse_duration)
    df["finished"] = df["Status"] == "Finished"
    df["program"] = df["Register Number"].str.extract(r"242([A-Z]{2})")[0]
    if has_t3:
        df["topic_gap"] = df[["tsd", "cc", "br"]].max(axis=1) - df[["tsd", "cc", "br"]].min(axis=1)
    else:
        df["topic_gap"] = df["cc"] - df["tsd"]

    c = df[df["finished"]].copy()
    c["band"] = c["grade"].apply(band_for)
    c["dur_bucket"] = c["duration_sec"].apply(dur_bucket)
    c["hour"] = c["Started"].apply(parse_hour)

    n = len(c)
    total = len(df)

    thresholds = []
    for thresh in [15, 18, 21, 24, 27]:
        cnt = int((c["grade"] >= thresh).sum())
        thresholds.append(
            {"threshold": thresh, "count": cnt, "pct": round(100 * cnt / n, 1) if n else 0}
        )

    score_range = topic_max + 1
    tsd_full = {str(i): int((c["tsd"] == i).sum()) for i in range(score_range)}
    cc_full = {str(i): int((c["cc"] == i).sum()) for i in range(score_range)}
    br_full = (
        {str(i): int((c["br"] == i).sum()) for i in range(score_range)} if has_t3 else None
    )

    dur_perf = (
        c.groupby("dur_bucket", observed=True)
        .agg(avg_grade=("grade", "mean"), count=("grade", "count"))
        .round(2)
        .reset_index()
    )
    dur_perf = dur_perf[dur_perf["dur_bucket"].notna()].to_dict("records")

    hour_stats = (
        c.groupby("hour")
        .agg(count=("grade", "count"), avg=("grade", "mean"))
        .round(2)
        .reset_index()
    )
    hour_performance = [
        {"hour": int(r["hour"]), "count": int(r["count"]), "avg": float(r["avg"])}
        for _, r in hour_stats.iterrows()
        if pd.notna(r["hour"])
    ]

    prog_stats = []
    for p in sorted(df["program"].dropna().unique()):
        sub = df[df["program"] == p]
        fin = sub[sub["finished"]]
        entry = {
            "program": p,
            "enrolled": int(len(sub)),
            "finished": int(len(fin)),
            "not_attempted": int((~sub["finished"]).sum()),
            "attempt_rate": round(100 * len(fin) / len(sub), 1) if len(sub) else 0,
            "avg_grade": round(fin["grade"].mean(), 2) if len(fin) else 0,
            "avg_tsd": round(fin["tsd"].mean(), 2) if len(fin) else 0,
            "avg_cc": round(fin["cc"].mean(), 2) if len(fin) else 0,
            "median_dur": round(fin["duration_sec"].median() / 60, 1) if len(fin) else 0,
        }
        if has_t3:
            entry["avg_br"] = round(fin["br"].mean(), 2) if len(fin) else 0
        prog_stats.append(entry)

    watch_list = []
    if has_t3:
        topics = [
            ("tsd", config["topic1_short"], config["topic1_name"]),
            ("cc", config["topic2_short"], config["topic2_name"]),
            ("br", config["topic3_short"], config["topic3_name"]),
        ]
        for _, r in c[c["topic_gap"] >= gap_thresh].sort_values("grade").iterrows():
            scores = {k: float(r[k]) for k, _, _ in topics}
            weakest = min(scores, key=scores.get)
            strongest = max(scores, key=scores.get)
            w_short = next(s for k, s, _ in topics if k == weakest)
            s_short = next(s for k, s, _ in topics if k == strongest)
            w_name = next(n for k, _, n in topics if k == weakest)
            watch_list.append(
                {
                    "reg": r["Register Number"],
                    "name": f"{r['First name']} {r['Last name']}",
                    "grade": float(r["grade"]),
                    "tsd": float(r["tsd"]),
                    "cc": float(r["cc"]),
                    "br": float(r["br"]),
                    "issue": f"{s_short} >> {w_short} — focus {w_name}",
                }
            )
    else:
        for _, r in c[(c["tsd"] - c["cc"]) >= gap_thresh].sort_values("grade").iterrows():
            watch_list.append(
                {
                    "reg": r["Register Number"],
                    "name": f"{r['First name']} {r['Last name']}",
                    "grade": float(r["grade"]),
                    "tsd": float(r["tsd"]),
                    "cc": float(r["cc"]),
                    "issue": f"{config['topic1_short']} >> {config['topic2_short']} — focus {config['topic2_name']}",
                }
            )
        for _, r in c[(c["cc"] - c["tsd"]) >= gap_thresh].sort_values("grade").iterrows():
            watch_list.append(
                {
                    "reg": r["Register Number"],
                    "name": f"{r['First name']} {r['Last name']}",
                    "grade": float(r["grade"]),
                    "tsd": float(r["tsd"]),
                    "cc": float(r["cc"]),
                    "issue": f"{config['topic2_short']} >> {config['topic1_short']} — focus {config['topic1_name']}",
                }
            )

    top15 = c.nlargest(15, "grade")
    bottom15 = c.nsmallest(15, "grade")

    def student_rows(frame):
        rows = []
        for _, x in frame.iterrows():
            row = [
                x["Register Number"],
                f"{x['First name']} {x['Last name']}",
                float(x["grade"]),
                float(x["tsd"]),
                float(x["cc"]),
            ]
            if has_t3:
                row.append(float(x["br"]))
            row.extend([x["Duration"], x["program"]])
            rows.append(row)
        return rows

    scatter = [
        {
            "x": round(row["duration_sec"] / 60, 1),
            "y": row["grade"],
            "gap": round(row["topic_gap"], 1),
        }
        for _, row in c.dropna(subset=["duration_sec"]).iterrows()
    ]

    q25, q75 = c["grade"].quantile(0.25), c["grade"].quantile(0.75)
    t1_mean, t2_mean = round(c["tsd"].mean(), 2), round(c["cc"].mean(), 2)
    t3_mean = round(c["br"].mean(), 2) if has_t3 else None
    if has_t3:
        strongest = c[["tsd", "cc", "br"]].idxmax(axis=1)
        stronger_t1 = int((strongest == "tsd").sum())
        stronger_t2 = int((strongest == "cc").sum())
        stronger_t3 = int((strongest == "br").sum())
    else:
        stronger_t2 = int((c["cc"] > c["tsd"]).sum())
        stronger_t1 = int((c["tsd"] > c["cc"]).sum())
        stronger_t3 = 0
        equal = int((c["tsd"] == c["cc"]).sum())

    cc_zero = int((c["cc"] == 0).sum())
    if has_t3:
        topic_keys = {"tsd": t1_mean, "cc": t2_mean, "br": t3_mean}
        zero_topic = min(topic_keys, key=topic_keys.get)
        topic_shorts = {
            "tsd": config["topic1_short"],
            "cc": config["topic2_short"],
            "br": config["topic3_short"],
        }
        topic_zero = int((c[zero_topic] == 0).sum())
        zero_topic_short = topic_shorts[zero_topic]
    else:
        topic_zero = cc_zero
        zero_topic_short = config["topic2_short"]
    critical = int((c["grade"] < 15).sum())
    rush = c[c["duration_sec"] < 300]

    ad_prog = next((p for p in prog_stats if p["program"] == "AD"), None)

    if has_t3:
        means = [
            (t1_mean, config["topic1_name"], config["topic1_short"], stronger_t1),
            (t2_mean, config["topic2_name"], config["topic2_short"], stronger_t2),
            (t3_mean, config["topic3_name"], config["topic3_short"], stronger_t3),
        ]
        stronger_entry = max(means, key=lambda x: x[0])
        weaker_entries = [m for m in means if m[1] != stronger_entry[1]]
        weaker_topic = min(weaker_entries, key=lambda x: x[0])
    else:
        stronger_entry = (
            (t2_mean, config["topic2_name"], config["topic2_short"], stronger_t2)
            if t2_mean > t1_mean
            else (t1_mean, config["topic1_name"], config["topic1_short"], stronger_t1)
        )
        weaker_topic = (
            (t1_mean, config["topic1_name"], config["topic1_short"], stronger_t1)
            if t2_mean > t1_mean
            else (t2_mean, config["topic2_name"], config["topic2_short"], stronger_t2)
        )

    meta = {
        "day": config["day"],
        "date": config["date"],
        "topic1_name": config["topic1_name"],
        "topic2_name": config["topic2_name"],
        "topic1_short": config["topic1_short"],
        "topic2_short": config["topic2_short"],
        "topics_line": config["topics_line"],
        "source_file": config["source_file"],
        "topic_count": 3 if has_t3 else 2,
        "topic_max": topic_max,
    }
    if has_t3:
        meta["topic3_name"] = config["topic3_name"]
        meta["topic3_short"] = config["topic3_short"]

    summary = {
            "total": total,
            "finished": n,
            "not_attempted": int((~df["finished"]).sum()),
            "completion_rate": round(100 * n / total, 1) if total else 0,
            "grade_mean": round(c["grade"].mean(), 2) if n else 0,
            "grade_median": float(c["grade"].median()) if n else 0,
            "grade_std": round(c["grade"].std(), 2) if n > 1 else 0,
            "grade_max": float(c["grade"].max()) if n else 0,
            "tsd_mean": t1_mean,
            "cc_mean": t2_mean,
            "tsd_pct": round(t1_mean / topic_max * 100, 1) if n else 0,
            "cc_pct": round(t2_mean / topic_max * 100, 1) if n else 0,
            "duration_mean": round(c["duration_sec"].mean() / 60, 1) if n else 0,
            "duration_median": round(c["duration_sec"].median() / 60, 1) if n else 0,
            "corr_grade_dur": round(c["grade"].corr(c["duration_sec"]), 3) if n > 2 else 0,
            "corr_tsd_cc": round(c["tsd"].corr(c["cc"]), 3) if n > 2 else 0,
            "q25": float(q25) if n else 0,
            "q75": float(q75) if n else 0,
            "pass_50": int((c["grade"] >= 15).sum()) if n else 0,
            "pass_80": int((c["grade"] >= 24).sum()) if n else 0,
        }
    if has_t3:
        summary["br_mean"] = t3_mean
        summary["br_pct"] = round(t3_mean / topic_max * 100, 1) if n else 0

    topic_compare = {
        "tsd_stronger": stronger_t1,
        "cc_stronger": stronger_t2,
    }
    if has_t3:
        topic_compare["br_stronger"] = stronger_t3
    else:
        topic_compare["equal"] = equal

    return {
        "meta": meta,
        "summary": summary,
        "bands": {k: int(v) for k, v in c["band"].value_counts().items()},
        "band_order": ["Excellent", "Good", "Average", "Below Average", "Critical"],
        "band_colors": {
            "Excellent": "#22c55e",
            "Good": "#3b82f6",
            "Average": "#94a3b8",
            "Below Average": "#f59e0b",
            "Critical": "#ef4444",
        },
        "thresholds": thresholds,
        "status": [
            {"label": "Completed", "value": n},
            {"label": "Not Attempted", "value": int((~df["finished"]).sum())},
        ],
        "grade_hist": {
            str(int(k)): int(v)
            for k, v in c["grade"].value_counts().sort_index(ascending=False).items()
        },
        "tsd_dist": tsd_full,
        "cc_dist": cc_full,
        "br_dist": br_full,
        "topic_compare": topic_compare,
        "dur_performance": dur_perf,
        "hour_performance": hour_performance,
        "programs": prog_stats,
        "top15": student_rows(top15),
        "bottom15": student_rows(bottom15),
        "scatter": scatter,
        "watch_list": watch_list,
        "flags": {
            "cc_zero": topic_zero,
            "zero_topic_short": zero_topic_short,
            "rush_attempts": len(rush),
            "rush_low": len(rush[rush["grade"] < 15]),
            "critical": critical,
            "topic_imbalance": len(watch_list),
        },
        "insights": {
            "stronger_topic": stronger_entry[1],
            "stronger_count": stronger_entry[3],
            "weaker_topic": weaker_topic[1],
            "weaker_mean": weaker_topic[0],
            "weaker_count": weaker_topic[3],
            "topic_gap_pts": round(stronger_entry[0] - weaker_topic[0], 2),
            "ad_attempt_rate": ad_prog["attempt_rate"] if ad_prog else 0,
            "ad_not_attempted": ad_prog["not_attempted"] if ad_prog else 0,
        },
    }


CONFIGS = {
    "day1": {
        "excel": "KPRCAS - Day 1 - Assessment Report.xlsx",
        "col_topic1": "Time, Speed and Distance /15.00",
        "col_topic2": "Clocks and Calendar /15.00",
        "topic1_name": "Time, Speed & Distance",
        "topic2_name": "Clocks & Calendar",
        "topic1_short": "TSD",
        "topic2_short": "CC",
        "topics_line": "Time, Speed & Distance (15) · Clocks & Calendar (15)",
        "date": "1 June 2026",
        "day": 1,
        "source_file": "KPRCAS - Day 1 - Assessment Report.xlsx",
        "out_dir": "day1",
    },
    "day2": {
        "excel": "KPRCAS - Day 2 - Assessment Report.xlsx",
        "col_topic1": "Time and Work /15.00",
        "col_topic2": "Data Arrangement /15.00",
        "topic1_name": "Time and Work",
        "topic2_name": "Data Arrangement",
        "topic1_short": "TAW",
        "topic2_short": "DA",
        "topics_line": "Time and Work (15) · Data Arrangement (15)",
        "date": "2 June 2026",
        "day": 2,
        "source_file": "KPRCAS - Day 2 - Assessment Report.xlsx",
        "out_dir": "day2",
    },
    "day3": {
        "excel": "KPRCAS - Day 3 - Assessment Report.xlsx",
        "col_topic1": "Permutation and Combination /10.00",
        "col_topic2": "Averages /10.00",
        "col_topic3": "Blood Relation /10.00",
        "topic1_name": "Permutation & Combination",
        "topic2_name": "Averages",
        "topic3_name": "Blood Relation",
        "topic1_short": "PnC",
        "topic2_short": "AVG",
        "topic3_short": "BR",
        "topics_line": "Permutation & Combination (10) · Averages (10) · Blood Relation (10)",
        "date": "3 June 2026",
        "day": 3,
        "topic_max": 10,
        "source_file": "KPRCAS - Day 3 - Assessment Report.xlsx",
        "out_dir": "day3",
    },
    "day4": {
        "excel": "KPRCAS - Day 4 - Assessment Report.xlsx",
        "col_topic1": "Probability /10.00",
        "col_topic2": "Order and Ranking /10.00",
        "col_topic3": "Data Sufficiency /10.00",
        "topic1_name": "Probability",
        "topic2_name": "Order and Ranking",
        "topic3_name": "Data Sufficiency",
        "topic1_short": "PROB",
        "topic2_short": "OR",
        "topic3_short": "DS",
        "topics_line": "Probability (10) · Order and Ranking (10) · Data Sufficiency (10)",
        "date": "4 June 2026",
        "day": 4,
        "topic_max": 10,
        "source_file": "KPRCAS - Day 4 - Assessment Report.xlsx",
        "out_dir": "day4",
    },
    "day5": {
        "excel": "KPRCAS - Day 5 - Assessment Report.xlsx",
        "col_topic1": "Mixtures and Alligations /10.00",
        "col_topic2": "Directions /10.00",
        "col_topic3": "Coding and Decoding /10.00",
        "topic1_name": "Mixtures & Alligations",
        "topic2_name": "Directions",
        "topic3_name": "Coding & Decoding",
        "topic1_short": "M&A",
        "topic2_short": "DIR",
        "topic3_short": "CD",
        "topics_line": "Mixtures & Alligations (10) · Directions (10) · Coding & Decoding (10)",
        "date": "5 June 2026",
        "day": 5,
        "topic_max": 10,
        "source_file": "KPRCAS - Day 5 - Assessment Report.xlsx",
        "out_dir": "day5",
    },
    "day6": {
        "excel": "KPRCAS - Day 6 - Assessment Report.xlsx",
        "col_topic1": "Data Interpretation /15.00",
        "col_topic2": "Number and Letter Series /15.00",
        "topic1_name": "Data Interpretation",
        "topic2_name": "Number & Letter Series",
        "topic1_short": "DI",
        "topic2_short": "NLS",
        "topics_line": "Data Interpretation (15) · Number & Letter Series (15)",
        "date": "6 June 2026",
        "day": 6,
        "source_file": "KPRCAS - Day 6 - Assessment Report.xlsx",
        "out_dir": "day6",
    },
}


def render_html(data: dict, template_path: Path) -> str:
    template = template_path.read_text(encoding="utf-8")
    data_js = json.dumps(data, ensure_ascii=False)
    meta = data["meta"]
    return (
        template.replace("{{DATA_JSON}}", data_js)
        .replace("{{DAY}}", str(meta["day"]))
        .replace("{{TITLE}}", f"KPRCAS Day {meta['day']}")
        .replace("{{TOPICS_LINE}}", meta["topics_line"])
        .replace("{{DATE}}", meta["date"])
        .replace("{{TOPIC1_NAME}}", meta["topic1_name"])
        .replace("{{TOPIC2_NAME}}", meta["topic2_name"])
        .replace("{{TOPIC1_SHORT}}", meta["topic1_short"])
        .replace("{{TOPIC2_SHORT}}", meta["topic2_short"])
        .replace("{{SOURCE_FILE}}", meta["source_file"])
        .replace("{{T1_SHORT}}", meta["topic1_short"])
        .replace("{{T2_SHORT}}", meta["topic2_short"])
        .replace("{{T3_SHORT}}", meta.get("topic3_short", ""))
        .replace("{{T3_NAME}}", meta.get("topic3_name", ""))
        .replace("{{TOPIC_MAX}}", str(meta.get("topic_max", 15)))
    )


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    root = Path(__file__).parent
    template = root / "dashboard-template.html"

    targets = CONFIGS.keys() if which == "all" else [which]
    for key in targets:
        cfg = CONFIGS[key]
        excel = root / cfg["excel"]
        if not excel.exists():
            print(f"Skip {key}: missing {excel}")
            continue
        data = build_data(str(excel), cfg)
        out_dir = root / cfg["out_dir"]
        out_dir.mkdir(exist_ok=True)
        html = render_html(data, template)
        (out_dir / "index.html").write_text(html, encoding="utf-8")
        (root / f"dashboard-data-{key}.json").write_text(
            json.dumps(data, indent=2), encoding="utf-8"
        )
        if key == "day1":
            (root / "KPRCAS-Day1-Assessment-Dashboard.html").write_text(html, encoding="utf-8")
        elif key == "day2":
            (root / "KPRCAS-Day2-Assessment-Dashboard.html").write_text(html, encoding="utf-8")
        elif key == "day3":
            (root / "KPRCAS-Day3-Assessment-Dashboard.html").write_text(html, encoding="utf-8")
        elif key == "day4":
            (root / "KPRCAS-Day4-Assessment-Dashboard.html").write_text(html, encoding="utf-8")
        elif key == "day5":
            (root / "KPRCAS-Day5-Assessment-Dashboard.html").write_text(html, encoding="utf-8")
        elif key == "day6":
            (root / "KPRCAS-Day6-Assessment-Dashboard.html").write_text(html, encoding="utf-8")
        print(f"Built {out_dir / 'index.html'}")

    if which == "all":
        from build_combined import main as build_combined_main

        build_combined_main()


if __name__ == "__main__":
    main()
