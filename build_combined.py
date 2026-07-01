#!/usr/bin/env python3
"""Build KPRCAS 6-day combined series dashboard."""
import json
import sys
from pathlib import Path

import pandas as pd
import numpy as np

from build_dashboard import CONFIGS, build_data, to_num

ROOT = Path(__file__).parent
TEMPLATE = ROOT / "combined-template.html"


def load_day_records(cfg: dict, data: dict) -> pd.DataFrame:
    df = pd.read_excel(ROOT / cfg["excel"])
    df["grade"] = df["Grade/30.00"].apply(to_num)
    df["finished"] = df["Status"] == "Finished"
    df["program"] = df["Register Number"].str.extract(r"242([A-Z]{2})")[0]
    df["day"] = cfg["day"]
    return df


def build_combined() -> dict:
    day_summaries = []
    all_frames = []

    for key in ["day1", "day2", "day3", "day4", "day5", "day6"]:
        cfg = CONFIGS[key]
        excel = ROOT / cfg["excel"]
        if not excel.exists():
            continue
        data = build_data(str(excel), cfg)
        df = load_day_records(cfg, data)
        all_frames.append(df)
        s = data["summary"]
        day_summaries.append(
            {
                "day": cfg["day"],
                "date": cfg["date"],
                "topics": cfg["topics_line"],
                "topic1": cfg["topic1_short"],
                "topic2": cfg["topic2_short"],
                "topic3": cfg.get("topic3_short"),
                "finished": s["finished"],
                "not_attempted": s["not_attempted"],
                "completion_rate": s["completion_rate"],
                "mean": s["grade_mean"],
                "median": s["grade_median"],
                "std": s["grade_std"],
                "max": s["grade_max"],
                "pass_50": s["pass_50"],
                "pass_80": s["pass_80"],
                "link": f"/day{cfg['day']}/",
            }
        )

    combined = pd.concat(all_frames, ignore_index=True)
    cohort_regs = set()
    for key in CONFIGS:
        excel = ROOT / CONFIGS[key]["excel"]
        if excel.exists():
            d = pd.read_excel(excel)
            cohort_regs.update(d["Register Number"].dropna())

    students = {}
    for reg in cohort_regs:
        sub = combined[combined["Register Number"] == reg]
        if sub.empty:
            continue
        row = sub.iloc[0]
        grades = {}
        for _, r in sub[sub["finished"]].iterrows():
            grades[int(r["day"])] = float(r["grade"])
        students[reg] = {
            "reg": reg,
            "name": f"{row['First name']} {row['Last name']}",
            "program": row["program"] if pd.notna(row["program"]) else "?",
            "grades": grades,
            "days_done": len(grades),
            "total": round(sum(grades.values()), 1),
            "avg": round(sum(grades.values()) / len(grades), 2) if grades else 0,
        }

    student_list = list(students.values())
    participation = {}
    for s in student_list:
        participation[s["days_done"]] = participation.get(s["days_done"], 0) + 1
    participation_funnel = [
        {"days": d, "count": participation.get(d, 0), "pct": round(100 * participation.get(d, 0) / len(cohort_regs), 1)}
        for d in range(6, -1, -1)
    ]

    all_six = [s for s in student_list if s["days_done"] == 6]
    all_six_avg = round(np.mean([s["avg"] for s in all_six]), 2) if all_six else 0

    programs = sorted({s["program"] for s in student_list if s["program"] != "?"})
    prog_stats = []
    for p in programs:
        ps = [s for s in student_list if s["program"] == p]
        day_breakdown = []
        for d in range(1, 7):
            fin = combined[(combined["program"] == p) & (combined["day"] == d) & (combined["finished"])]
            enrolled = combined[(combined["program"] == p) & (combined["day"] == d)]
            day_breakdown.append(
                {
                    "day": d,
                    "finished": int(len(fin)),
                    "enrolled": int(len(enrolled)),
                    "attempt_rate": round(100 * len(fin) / len(enrolled), 1) if len(enrolled) else 0,
                    "avg_grade": round(fin["grade"].mean(), 2) if len(fin) else 0,
                }
            )
        prog_stats.append(
            {
                "program": p,
                "students": len(ps),
                "all_six": sum(1 for s in ps if s["days_done"] == 6),
                "series_avg": round(np.mean([s["avg"] for s in ps if s["days_done"] > 0]), 2) if ps else 0,
                "days": day_breakdown,
            }
        )

    top_series = sorted(
        [s for s in student_list if s["days_done"] >= 3],
        key=lambda x: (x["days_done"], x["avg"]),
        reverse=True,
    )[:20]

    all_six_top = sorted(all_six, key=lambda x: x["avg"], reverse=True)[:15]

    declining = []
    for s in student_list:
        if s["days_done"] < 3:
            continue
        days = sorted(s["grades"].keys())
        first_half = np.mean([s["grades"][d] for d in days[: len(days) // 2]])
        second_half = np.mean([s["grades"][d] for d in days[len(days) // 2 :]])
        if second_half < first_half - 3:
            declining.append({**s, "drop": round(first_half - second_half, 1)})

    declining.sort(key=lambda x: x["drop"], reverse=True)

    missing = sorted(
        [s for s in student_list if s["days_done"] < 6],
        key=lambda x: x["days_done"],
    )[:25]
    for s in missing:
        s["missing_days"] = [d for d in range(1, 7) if d not in s["grades"]]

    improving = []
    for s in student_list:
        if s["days_done"] < 3:
            continue
        days = sorted(s["grades"].keys())
        first_half = np.mean([s["grades"][d] for d in days[: len(days) // 2]])
        second_half = np.mean([s["grades"][d] for d in days[len(days) // 2 :]])
        if second_half > first_half + 3:
            improving.append({**s, "gain": round(second_half - first_half, 1)})
    improving.sort(key=lambda x: x["gain"], reverse=True)

    best_day = max(day_summaries, key=lambda x: x["mean"])
    worst_day = min(day_summaries, key=lambda x: x["mean"])
    best_completion = max(day_summaries, key=lambda x: x["completion_rate"])
    worst_completion = min(day_summaries, key=lambda x: x["completion_rate"])

    series_mean = round(np.mean([d["mean"] for d in day_summaries]), 2)
    series_completion = round(np.mean([d["completion_rate"] for d in day_summaries]), 1)

    return {
        "meta": {
            "title": "KPRCAS 6-Day Series",
            "college": "KPRCAS",
            "period": "1–6 June 2026",
            "total_days": len(day_summaries),
        },
        "series": {
            "cohort_size": len(cohort_regs),
            "students_attempted": len(student_list),
            "students_all_six": len(all_six),
            "all_six_pct": round(100 * len(all_six) / len(cohort_regs), 1),
            "all_six_avg": all_six_avg,
            "series_mean": series_mean,
            "series_completion_avg": series_completion,
            "total_assessments": sum(d["finished"] for d in day_summaries),
        },
        "days": day_summaries,
        "participation_funnel": participation_funnel,
        "programs": prog_stats,
        "top_series": top_series,
        "all_six_top": all_six_top,
        "declining": declining[:15],
        "improving": improving[:15],
        "missing": missing,
        "insights": {
            "best_day": best_day["day"],
            "best_day_mean": best_day["mean"],
            "worst_day": worst_day["day"],
            "worst_day_mean": worst_day["mean"],
            "best_completion_day": best_completion["day"],
            "best_completion_rate": best_completion["completion_rate"],
            "worst_completion_day": worst_completion["day"],
            "worst_completion_rate": worst_completion["completion_rate"],
            "participation_drop": round(day_summaries[0]["finished"] - day_summaries[-1]["finished"]),
        },
    }


def render_html(data: dict) -> str:
    template = TEMPLATE.read_text(encoding="utf-8")
    return template.replace("{{DATA_JSON}}", json.dumps(data, ensure_ascii=False))


def main():
    data = build_combined()
    html = render_html(data)
    out_dir = ROOT / "combined"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    (ROOT / "dashboard-data-combined.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    (ROOT / "KPRCAS-Combined-Assessment-Dashboard.html").write_text(html, encoding="utf-8")
    print(f"Built {out_dir / 'index.html'}")


if __name__ == "__main__":
    main()
