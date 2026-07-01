#!/usr/bin/env python3
"""Build JCT Pre Assessment dashboard from Excel report."""
import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
DEFAULT_EXCEL = ROOT.parent / "JCT Course - Pre Assessment.xlsx"
TEMPLATE = ROOT / "dashboard-template.html"

DEPT_SHORT = {
    "Artificial Intelligence and Data Science": "AI & DS",
    "Computer Science and Engineering": "CSE",
    "Electrical and Electronics Engineering": "EEE",
    "Electronics and Communication Engineering": "ECE",
    "Computer Science and Business Systems": "CSBS",
}

PA1_TOPICS = [
    {"key": "na", "col": "Numerical Ability /15.00", "name": "Numerical Ability", "short": "NA", "max": 15},
    {"key": "lr", "col": "Logical Reasoning /15.00", "name": "Logical Reasoning", "short": "LR", "max": 15},
    {"key": "eng", "col": "English ability /15.00", "name": "English Ability", "short": "ENG", "max": 15},
    {"key": "pseudo", "col": "Pseudocode /30.00", "name": "Pseudocode", "short": "PSD", "max": 30},
]

PA2_TOPICS = [
    {"key": "eng", "col": "English Ability /10.00", "name": "English Ability", "short": "ENG", "max": 10},
    {"key": "pseudo", "col": "Pseudocode /30.00", "name": "Pseudocode", "short": "PSD", "max": 30},
    {"key": "coding", "col": "Coding /60.00", "name": "Coding", "short": "COD", "max": 60},
]


def detect_profile(df: pd.DataFrame, excel_path: Path) -> dict:
    cols = set(df.columns)
    source_file = excel_path.name

    if "Grade/100.00" in cols or "Coding /60.00" in cols:
        return {
            "grade_max": 100,
            "grade_col": "Grade/100.00",
            "id_col": "Roll Number",
            "name_col": "Name",
            "title": "JCT Pre Assessment 2",
            "assessment": "Course Pre Assessment 2",
            "topics": PA2_TOPICS,
            "source_file": source_file,
        }

    return {
        "grade_max": 75,
        "grade_col": "Grade/75.00",
        "id_col": "First name",
        "name_col": "Last name",
        "title": "JCT Pre Assessment",
        "assessment": "Course Pre Assessment",
        "topics": PA1_TOPICS,
        "source_file": source_file,
    }


def extract_date(df: pd.DataFrame) -> str:
    if "Started" not in df.columns:
        return ""
    for val in df["Started"].dropna():
        match = re.search(r"(\d{1,2}\s+\w+\s+\d{4})", str(val))
        if match:
            return match.group(1)
    return ""


def parse_duration(s):
    if pd.isna(s) or s == "-" or str(s).strip() == "-":
        return np.nan
    s = str(s).strip()
    total = 0
    m = re.search(r"(\d+)\s*hours?", s, re.I)
    if m:
        total += int(m.group(1)) * 3600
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


def band_for(g, grade_max):
    if g >= grade_max * 0.9:
        return "Excellent"
    if g >= grade_max * 0.8:
        return "Good"
    if g >= grade_max * 0.7:
        return "Average"
    if g >= grade_max * 0.6:
        return "Below Average"
    return "Critical"


def dur_bucket(sec):
    if pd.isna(sec):
        return None
    if sec < 1200:
        return "<20 min"
    if sec < 2400:
        return "20-40 min"
    if sec < 3600:
        return "40-60 min"
    if sec < 4800:
        return "60-80 min"
    return "80+ min"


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


def pct_score(val, mx):
    return (val / mx * 100) if mx else 0


def build_data(excel_path: str) -> dict:
    excel = Path(excel_path)
    df = pd.read_excel(excel)
    profile = detect_profile(df, excel)
    topics = profile["topics"]
    grade_max = profile["grade_max"]

    df["grade"] = df[profile["grade_col"]].apply(to_num)
    for t in topics:
        df[t["key"]] = df[t["col"]].apply(to_num)
    df["duration_sec"] = df["Duration"].apply(parse_duration)
    df["finished"] = df["Status"] == "Finished"
    df["student_id"] = df[profile["id_col"]].astype(str)
    df["student_name"] = df[profile["name_col"]].astype(str).str.strip()
    df["dept"] = df["Department"]
    df["dept_short"] = df["dept"].map(DEPT_SHORT).fillna(df["dept"])

    score_cols = [t["key"] for t in topics]
    df["topic_pct"] = df.apply(
        lambda r: max(pct_score(r[t["key"]], t["max"]) for t in topics)
        - min(pct_score(r[t["key"]], t["max"]) for t in topics),
        axis=1,
    )

    c = df[df["finished"]].copy()
    c["band"] = c["grade"].apply(lambda g: band_for(g, grade_max))
    c["dur_bucket"] = c["duration_sec"].apply(dur_bucket)
    c["hour"] = c["Started"].apply(parse_hour)

    n = len(c)
    total = len(df)

    topic_means = {t["key"]: round(c[t["key"]].mean(), 2) for t in topics}
    topic_pcts = {t["key"]: round(topic_means[t["key"]] / t["max"] * 100, 1) for t in topics}

    thresholds = []
    for pct in [50, 60, 70, 80, 90]:
        thresh = grade_max * pct / 100
        cnt = int((c["grade"] >= thresh).sum())
        thresholds.append(
            {"threshold": round(thresh, 1), "pct": pct, "count": cnt, "rate": round(100 * cnt / n, 1) if n else 0}
        )

    topic_dists = {}
    for t in topics:
        mx = t["max"]
        topic_dists[t["key"]] = {str(i): int((c[t["key"]] == i).sum()) for i in range(mx + 1)}

    strongest = c[score_cols].idxmax(axis=1)
    topic_winners = {t["key"]: int((strongest == t["key"]).sum()) for t in topics}

    means_ranked = sorted(
        [(topic_means[t["key"]], t["name"], t["short"], t["max"]) for t in topics],
        key=lambda x: x[0] / x[3],
        reverse=True,
    )
    strongest_topic = means_ranked[0]
    weakest_topic = means_ranked[-1]

    zero_topic = min(topics, key=lambda t: topic_means[t["key"]])
    topic_zero = int((c[zero_topic["key"]] == 0).sum())

    watch_list = []
    for _, r in c[c["topic_pct"] >= 35].sort_values("grade").iterrows():
        scores = {t["key"]: pct_score(r[t["key"]], t["max"]) for t in topics}
        weakest = min(scores, key=scores.get)
        strongest_k = max(scores, key=scores.get)
        w = next(t for t in topics if t["key"] == weakest)
        s = next(t for t in topics if t["key"] == strongest_k)
        watch_list.append(
            {
                "id": r["student_id"],
                "name": r["student_name"],
                "dept": r["dept_short"],
                "grade": float(r["grade"]),
                "scores": {t["key"]: float(r[t["key"]]) for t in topics},
                "issue": f"{s['short']} >> {w['short']} — focus {w['name']}",
            }
        )

    dept_stats = []
    for dept in sorted(c["dept"].dropna().unique()):
        sub = df[df["dept"] == dept]
        fin = sub[sub["finished"]]
        short = DEPT_SHORT.get(dept, dept[:12])
        entry = {
            "dept": dept,
            "short": short,
            "enrolled": int(len(sub)),
            "finished": int(len(fin)),
            "not_attempted": int((~sub["finished"]).sum()),
            "attempt_rate": round(100 * len(fin) / len(sub), 1) if len(sub) else 0,
            "avg_grade": round(fin["grade"].mean(), 2) if len(fin) else 0,
            "median_dur": round(fin["duration_sec"].median() / 60, 1) if len(fin) else 0,
        }
        for t in topics:
            entry[f"avg_{t['key']}"] = round(fin[t["key"]].mean(), 2) if len(fin) else 0
        dept_stats.append(entry)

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

    top15 = c.nlargest(15, "grade")
    bottom15 = c.nsmallest(15, "grade")

    def student_rows(frame):
        rows = []
        for _, x in frame.iterrows():
            rows.append(
                {
                    "id": x["student_id"],
                    "name": x["student_name"],
                    "dept": x["dept_short"],
                    "grade": float(x["grade"]),
                    "scores": {t["key"]: float(x[t["key"]]) for t in topics},
                    "duration": x["Duration"],
                }
            )
        return rows

    scatter = [
        {
            "x": round(row["duration_sec"] / 60, 1),
            "y": row["grade"],
            "gap": round(row["topic_pct"], 1),
        }
        for _, row in c.dropna(subset=["duration_sec"]).iterrows()
    ]

    q25, q75 = c["grade"].quantile(0.25), c["grade"].quantile(0.75)
    critical = int((c["grade"] < grade_max * 0.6).sum())
    rush = c[c["duration_sec"] < 600]

    gap_scale = min(t["max"] for t in topics[:3]) if len(topics) >= 3 else min(t["max"] for t in topics)

    return {
        "meta": {
            "college": "JCT College of Engineering and Technology",
            "title": profile["title"],
            "assessment": profile["assessment"],
            "date": extract_date(df) or "—",
            "grade_max": grade_max,
            "topics": topics,
            "topics_line": " · ".join(f"{t['name']} ({t['max']})" for t in topics),
            "source_file": profile["source_file"],
        },
        "summary": {
            "total": total,
            "finished": n,
            "not_attempted": int((~df["finished"]).sum()),
            "completion_rate": round(100 * n / total, 1) if total else 0,
            "grade_mean": round(c["grade"].mean(), 2) if n else 0,
            "grade_median": float(c["grade"].median()) if n else 0,
            "grade_std": round(c["grade"].std(), 2) if n > 1 else 0,
            "grade_max": float(c["grade"].max()) if n else 0,
            "grade_min": float(c["grade"].min()) if n else 0,
            "topic_means": topic_means,
            "topic_pcts": topic_pcts,
            "duration_mean": round(c["duration_sec"].mean() / 60, 1) if n else 0,
            "duration_median": round(c["duration_sec"].median() / 60, 1) if n else 0,
            "corr_grade_dur": round(c["grade"].corr(c["duration_sec"]), 3) if n > 2 else 0,
            "q25": float(q25) if n else 0,
            "q75": float(q75) if n else 0,
            "pass_60": int((c["grade"] >= grade_max * 0.6).sum()) if n else 0,
            "pass_80": int((c["grade"] >= grade_max * 0.8).sum()) if n else 0,
        },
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
        "topic_dists": topic_dists,
        "topic_winners": topic_winners,
        "dur_performance": dur_perf,
        "hour_performance": hour_performance,
        "departments": dept_stats,
        "top15": student_rows(top15),
        "bottom15": student_rows(bottom15),
        "scatter": scatter,
        "watch_list": watch_list,
        "flags": {
            "topic_zero": topic_zero,
            "zero_topic_short": zero_topic["short"],
            "zero_topic_name": zero_topic["name"],
            "rush_attempts": len(rush),
            "rush_low": len(rush[rush["grade"] < grade_max * 0.6]),
            "critical": critical,
            "topic_imbalance": len(watch_list),
        },
        "insights": {
            "stronger_topic": strongest_topic[1],
            "stronger_mean": strongest_topic[0],
            "stronger_max": strongest_topic[3],
            "weaker_topic": weakest_topic[1],
            "weaker_mean": weakest_topic[0],
            "weaker_max": weakest_topic[3],
            "topic_gap_pts": round(
                (strongest_topic[0] / strongest_topic[3] - weakest_topic[0] / weakest_topic[3]) * gap_scale,
                2,
            ),
        },
    }


def render_html(data: dict) -> str:
    template = TEMPLATE.read_text(encoding="utf-8")
    return template.replace("{{DATA_JSON}}", json.dumps(data, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description="Build JCT assessment dashboard from Excel")
    parser.add_argument("excel", nargs="?", default=str(DEFAULT_EXCEL), help="Path to Excel report")
    parser.add_argument(
        "--out-dir",
        default=str(ROOT),
        help="Output directory for index.html and dashboard-data.json",
    )
    args = parser.parse_args()

    excel = Path(args.excel)
    out_dir = Path(args.out_dir)
    if not excel.exists():
        print(f"Missing: {excel}")
        sys.exit(1)

    out_dir.mkdir(parents=True, exist_ok=True)
    data = build_data(str(excel))
    html = render_html(data)
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    (out_dir / "dashboard-data.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"Built {out_dir / 'index.html'} ({data['meta']['title']}, {data['summary']['total']} students)")


if __name__ == "__main__":
    main()
