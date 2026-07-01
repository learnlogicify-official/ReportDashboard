#!/usr/bin/env python3
"""Build SSCET assessment dashboard from Excel/CSV report."""
import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
PARENT = ROOT.parent
TEMPLATE = ROOT / "dashboard-template.html"

COLLEGE = "Sri Shanmugha College of Engineering and Technology (SSCET)"
GRADE_MAX = 75

TOPIC_PATTERNS = [
    ("pseudo", r"Pseudocode\s*/\s*15", "Pseudocode", "PSD", 15),
    ("dbms", r"DBMS\s*/\s*10", "DBMS", "DBMS", 10),
    ("sql", r"SQL\s*/\s*10", "SQL", "SQL", 10),
    ("eng", r"English(?:\s+Ability)?\s*/\s*20", "English", "ENG", 20),
    ("verbal", r"Verbak\s+Ability\s*/\s*20", "Verbal Ability", "VERB", 20),
    ("coding", r"Coding\s*/\s*30", "Coding", "COD", 30),
]

ASSESSMENTS = {
    "assessment1": {
        "file": "SSCET - 2028 - Assessment Course-Assessment 1 - CSE CLUSTER-marks-per-section.xlsx",
        "title": "Assessment 1",
        "assessment": "CSE Cluster — Assessment 1",
        "date": "25 June 2026",
        "out_dir": "assessment1",
    },
    "assessment2": {
        "file": "SSCET - 2028 - Assessment Course-Assessment 2 - CSE CLUSTER-marks-per-section.csv",
        "title": "Assessment 2",
        "assessment": "CSE Cluster — Assessment 2",
        "date": "27 June 2026",
        "out_dir": "assessment2",
    },
    "assessment3": {
        "file": "SSCET - 2028 - Assessment Course-Assessment 3 - CSE CLUSTER-marks-per-section.csv",
        "title": "Assessment 3",
        "assessment": "CSE Cluster — Assessment 3",
        "date": "29 June 2026",
        "out_dir": "assessment3",
    },
}

PROGRAM_ORDER = ["CSE", "AI-DS", "IT", "CYBERSECURITY"]

# Elite Batch students — excluded from analytics and Top 60 selection
ELITE_BATCH_IDS = frozenset(
    {
        "E24CS073",
        "E24CS009",
        "E24CS029",
        "E24CS002",
        "E24CS077",
        "E24CS045",
        "E24CS015",
        "E24CS031",
        "E24CS019",
        "E24CS043",
        "E24CS061",
        "E24CS028",
        "E24CS083",
        "E24CS034",
        "E24CS080",
        "E24CS049",
        "E24CS004",
        "E24CS032",
        "E24IT054",
        "E24IT074",
        "E24IT009",
        "E24IT023",
        "E24IT004",
        "E24IT010",
        "E24IT069",
        "E24IT053",
        "E24IT046",
        "E24IT050",
        "E24IT017",
        "E24IT061",
        "E24IT057",
        "E24IT018",
        "E24IT052",
        "E24IT036",
        "E24IT051",
        "E24IT001",
        "E24IT082",
        "E24AI044",
        "E24AI078",
        "E24AI027",
        "E24AI053",
        "E24AI142",
        "E24AI005",
        "E24AI064",
        "E24AI143",
        "E24AI041",
        "E24AI017",
        "E24AI033",
        "E24AI021",
        "E24AI073",
    }
)


def extract_register(value: str) -> str:
    m = re.search(r"(e24(?:csle|ai|cy|it|cs)\d+)", str(value).lower())
    return m.group(1).upper() if m else ""


def is_elite_batch(*values: str) -> bool:
    for value in values:
        if not value or pd.isna(value):
            continue
        reg = extract_register(value)
        if reg in ELITE_BATCH_IDS:
            return True
        if str(value).strip().upper() in ELITE_BATCH_IDS:
            return True
    return False


def extract_program(email) -> str:
    e = str(email).lower()
    m = re.search(r"e24(csle|ai|cy|it|cs)", e)
    if not m:
        return "?"
    code = m.group(1)
    mapping = {
        "csle": "CSE",
        "cs": "CSE",
        "ai": "AI-DS",
        "cy": "CYBERSECURITY",
        "it": "IT",
    }
    return mapping.get(code, "?")


def program_label(code: str) -> str:
    return code


def load_report(path: Path) -> pd.DataFrame:
    if path.suffix.lower() == ".csv":
        return pd.read_csv(path)
    return pd.read_excel(path)


def detect_topics(df: pd.DataFrame) -> list:
    topics = []
    for key, pattern, name, short, mx in TOPIC_PATTERNS:
        col = next((c for c in df.columns if re.search(pattern, str(c), re.I)), None)
        if col:
            topics.append({"key": key, "col": col, "name": name, "short": short, "max": mx})
    if len(topics) < 4:
        raise ValueError(f"Expected 4 topic columns, found {len(topics)} in {list(df.columns)}")
    return topics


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


def build_elite_batch_section(elite_df: pd.DataFrame, topics: list, grade_max: int) -> dict:
    empty_summary = {
        "total": 0,
        "finished": 0,
        "not_attempted": 0,
        "completion_rate": 0,
        "grade_mean": 0,
        "grade_median": 0,
        "grade_max": 0,
        "grade_min": 0,
        "pass_60": 0,
        "pass_80": 0,
        "topic_means": {t["key"]: 0 for t in topics},
    }
    if elite_df.empty:
        return {"label": "Elite Batch", "students": [], "summary": empty_summary}

    finished = elite_df[elite_df["finished"]].copy()
    n = len(finished)
    total = len(elite_df)
    topic_means = {t["key"]: round(finished[t["key"]].mean(), 2) if n else 0 for t in topics}

    students = []
    for _, x in finished.sort_values("grade", ascending=False).iterrows():
        students.append(
            {
                "id": x["student_id"],
                "name": x["student_name"],
                "email": x["email"],
                "program": x["program_label"],
                "grade": float(x["grade"]),
                "scores": {t["key"]: float(x[t["key"]]) for t in topics},
                "duration": x["Duration"],
                "status": x["Status"],
            }
        )

    return {
        "label": "Elite Batch",
        "students": students,
        "summary": {
            "total": total,
            "finished": n,
            "not_attempted": int((~elite_df["finished"]).sum()),
            "completion_rate": round(100 * n / total, 1) if total else 0,
            "grade_mean": round(finished["grade"].mean(), 2) if n else 0,
            "grade_median": float(finished["grade"].median()) if n else 0,
            "grade_max": float(finished["grade"].max()) if n else 0,
            "grade_min": float(finished["grade"].min()) if n else 0,
            "pass_60": int((finished["grade"] >= grade_max * 0.6).sum()) if n else 0,
            "pass_80": int((finished["grade"] >= grade_max * 0.8).sum()) if n else 0,
            "topic_means": topic_means,
        },
    }


def build_data(report_path: str, config: dict) -> dict:
    df = load_report(Path(report_path))
    topics = detect_topics(df)
    grade_col = next(c for c in df.columns if "Grade" in str(c))

    df["grade"] = df[grade_col].apply(to_num)
    for t in topics:
        df[t["key"]] = df[t["col"]].apply(to_num)
    df["duration_sec"] = df["Duration"].apply(parse_duration)
    df["finished"] = df["Status"] == "Finished"
    df["email"] = df["Email address"].astype(str).str.strip()
    df["register"] = df["email"].apply(extract_register)
    df["student_id"] = df["register"].where(df["register"] != "", df["First name"].astype(str))
    df["student_name"] = df["Last name"].astype(str).str.strip()
    df["program"] = df["email"].apply(extract_program)
    df["program_label"] = df["program"].apply(program_label)
    elite_mask = df.apply(lambda r: is_elite_batch(r["register"], r["email"], r["student_id"]), axis=1)
    elite_df = df[elite_mask].copy()
    df = df[~elite_mask].copy()
    elite_batch = build_elite_batch_section(elite_df, topics, GRADE_MAX)

    score_cols = [t["key"] for t in topics]
    df["topic_pct"] = df.apply(
        lambda r: max(pct_score(r[t["key"]], t["max"]) for t in topics)
        - min(pct_score(r[t["key"]], t["max"]) for t in topics),
        axis=1,
    )

    c = df[df["finished"]].copy()
    c["band"] = c["grade"].apply(lambda g: band_for(g, GRADE_MAX))
    c["dur_bucket"] = c["duration_sec"].apply(dur_bucket)
    c["hour"] = c["Started"].apply(parse_hour)

    n = len(c)
    total = len(df)

    topic_means = {t["key"]: round(c[t["key"]].mean(), 2) for t in topics}
    topic_pcts = {t["key"]: round(topic_means[t["key"]] / t["max"] * 100, 1) for t in topics}

    thresholds = []
    for pct in [50, 60, 70, 80, 90]:
        thresh = GRADE_MAX * pct / 100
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
                "program": r["program_label"],
                "grade": float(r["grade"]),
                "scores": {t["key"]: float(r[t["key"]]) for t in topics},
                "issue": f"{s['short']} >> {w['short']} — focus {w['name']}",
            }
        )

    prog_stats = []
    prog_order = {p: i for i, p in enumerate(PROGRAM_ORDER)}
    for prog in sorted(c["program"].dropna().unique(), key=lambda p: (prog_order.get(p, 99), p)):
        sub = df[df["program"] == prog]
        fin = sub[sub["finished"]]
        label = program_label(prog)
        entry = {
            "program": prog,
            "label": label,
            "enrolled": int(len(sub)),
            "finished": int(len(fin)),
            "not_attempted": int((~sub["finished"]).sum()),
            "attempt_rate": round(100 * len(fin) / len(sub), 1) if len(sub) else 0,
            "avg_grade": round(fin["grade"].mean(), 2) if len(fin) else 0,
            "median_dur": round(fin["duration_sec"].median() / 60, 1) if len(fin) else 0,
        }
        for t in topics:
            entry[f"avg_{t['key']}"] = round(fin[t["key"]].mean(), 2) if len(fin) else 0
        prog_stats.append(entry)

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

    def student_rows(frame):
        rows = []
        for _, x in frame.iterrows():
            rows.append(
                {
                    "id": x["student_id"],
                    "name": x["student_name"],
                    "email": x["email"],
                    "program": x["program_label"],
                    "grade": float(x["grade"]),
                    "scores": {t["key"]: float(x[t["key"]]) for t in topics},
                    "duration": x["Duration"],
                    "status": x["Status"],
                }
            )
        return rows

    all_finished = c.sort_values("grade", ascending=False)
    top15 = c.nlargest(15, "grade")
    bottom15 = c.nsmallest(15, "grade")

    scatter = [
        {
            "x": round(row["duration_sec"] / 60, 1),
            "y": row["grade"],
            "gap": round(row["topic_pct"], 1),
        }
        for _, row in c.dropna(subset=["duration_sec"]).iterrows()
    ]

    q25, q75 = c["grade"].quantile(0.25), c["grade"].quantile(0.75)
    critical = int((c["grade"] < GRADE_MAX * 0.6).sum())
    rush = c[c["duration_sec"] < 600]
    gap_scale = min(t["max"] for t in topics[:3])

    return {
        "meta": {
            "college": COLLEGE,
            "college_short": "SSCET",
            "title": config["title"],
            "assessment": config["assessment"],
            "assessment_key": config.get("assessment_key", ""),
            "date": config["date"],
            "grade_max": GRADE_MAX,
            "topics": topics,
            "topics_line": " · ".join(f"{t['name']} ({t['max']})" for t in topics),
            "source_file": Path(report_path).name,
            "elite_batch_excluded": len(ELITE_BATCH_IDS),
            "elite_batch_count": elite_batch["summary"]["total"],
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
            "pass_60": int((c["grade"] >= GRADE_MAX * 0.6).sum()) if n else 0,
            "pass_80": int((c["grade"] >= GRADE_MAX * 0.8).sum()) if n else 0,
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
            str(k): int(v)
            for k, v in c["grade"].value_counts().sort_index(ascending=False).items()
        },
        "topic_dists": topic_dists,
        "topic_winners": topic_winners,
        "dur_performance": dur_perf,
        "hour_performance": hour_performance,
        "programs": prog_stats,
        "all_students": student_rows(all_finished),
        "top15": student_rows(top15),
        "bottom15": student_rows(bottom15),
        "elite_batch": elite_batch,
        "scatter": scatter,
        "watch_list": watch_list,
        "flags": {
            "topic_zero": topic_zero,
            "zero_topic_short": zero_topic["short"],
            "zero_topic_name": zero_topic["name"],
            "rush_attempts": len(rush),
            "rush_low": len(rush[rush["grade"] < GRADE_MAX * 0.6]),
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
    return TEMPLATE.read_text(encoding="utf-8").replace("{{DATA_JSON}}", json.dumps(data, ensure_ascii=False))


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    targets = ASSESSMENTS.keys() if which == "all" else [which]

    for key in targets:
        cfg = {**ASSESSMENTS[key], "assessment_key": key}
        report = PARENT / cfg["file"]
        if not report.exists():
            print(f"Skip {key}: missing {report}")
            continue
        data = build_data(str(report), cfg)
        out_dir = ROOT / cfg["out_dir"]
        out_dir.mkdir(parents=True, exist_ok=True)
        html = render_html(data)
        (out_dir / "index.html").write_text(html, encoding="utf-8")
        (ROOT / f"dashboard-data-{key}.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
        (PARENT / f"SSCET-{cfg['title'].replace(' ', '')}-Dashboard.html").write_text(html, encoding="utf-8")
        print(f"Built {out_dir / 'index.html'} ({data['summary']['total']} students, {data['summary']['finished']} finished)")

    if which == "all":
        from build_combined import main as build_combined_main

        build_combined_main()


if __name__ == "__main__":
    main()
