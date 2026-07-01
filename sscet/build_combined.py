#!/usr/bin/env python3
"""Build SSCET 3-assessment combined dashboard with top 60 selection."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from build_dashboard import (
    ASSESSMENTS,
    COLLEGE,
    ELITE_BATCH_IDS,
    GRADE_MAX,
    PARENT,
    PROGRAM_ORDER,
    ROOT,
    build_data,
    extract_program,
    extract_register,
    is_elite_batch,
    load_report,
    program_label,
    to_num,
)

TEMPLATE = ROOT / "combined-template.html"
TOP_N = 60
SERIES_MAX = GRADE_MAX * 3


def load_assessment_frame(key: str, cfg: dict) -> pd.DataFrame:
    report = PARENT / cfg["file"]
    df = load_report(report)
    grade_col = next(c for c in df.columns if "Grade" in str(c))
    df["grade"] = df[grade_col].apply(to_num)
    df["finished"] = df["Status"] == "Finished"
    df["email"] = df["Email address"].astype(str).str.strip().str.lower()
    df["register"] = df["email"].apply(extract_register)
    df["student_id"] = df["register"].where(df["register"] != "", df["First name"].astype(str))
    df["student_name"] = df["Last name"].astype(str).str.strip()
    df["program"] = df["email"].apply(extract_program)
    df["assessment"] = key
    df["assessment_num"] = int(key.replace("assessment", ""))
    return df


def student_from_combined(combined: pd.DataFrame, email: str) -> dict:
    sub = combined[combined["email"] == email]
    row = sub.iloc[0]
    grades = {}
    for _, r in sub[sub["finished"]].iterrows():
        grades[int(r["assessment_num"])] = float(r["grade"])
    return {
        "id": row["student_id"],
        "name": row["student_name"],
        "email": email,
        "program": row["program"],
        "program_label": program_label(row["program"]),
        "grades": grades,
        "assessments_done": len(grades),
        "total": round(sum(grades.values()), 1),
        "avg": round(sum(grades.values()) / len(grades), 2) if grades else 0,
    }


def build_elite_batch_combined(combined_all: pd.DataFrame, elite_emails: set) -> dict:
    combined_elite = combined_all[
        combined_all.apply(lambda r: is_elite_batch(r["register"], r["email"], r["student_id"]), axis=1)
    ]
    students = [
        student_from_combined(combined_elite, email)
        for email in elite_emails
        if not combined_elite[combined_elite["email"] == email].empty
    ]
    students = sorted(students, key=lambda x: (x["assessments_done"], x["avg"], x["total"]), reverse=True)

    all_three = [s for s in students if s["assessments_done"] == 3]
    attempted = [s for s in students if s["assessments_done"] > 0]
    assessment_avgs = []
    for a in range(1, 4):
        fin = combined_elite[(combined_elite["assessment_num"] == a) & combined_elite["finished"]]
        assessment_avgs.append(
            {
                "assessment": a,
                "finished": int(len(fin)),
                "avg_grade": round(fin["grade"].mean(), 2) if len(fin) else 0,
            }
        )

    return {
        "label": "Elite Batch",
        "students": students,
        "summary": {
            "cohort_size": len(elite_emails),
            "students_attempted": len(attempted),
            "students_all_three": len(all_three),
            "all_three_pct": round(100 * len(all_three) / len(elite_emails), 1) if elite_emails else 0,
            "all_three_avg": round(np.mean([s["avg"] for s in all_three]), 2) if all_three else 0,
            "series_mean": round(np.mean([s["avg"] for s in attempted]), 2) if attempted else 0,
            "total_finishes": int(combined_elite["finished"].sum()),
            "assessments": assessment_avgs,
        },
    }


def build_combined() -> dict:
    day_summaries = []
    all_frames = []

    for key, cfg in ASSESSMENTS.items():
        report = PARENT / cfg["file"]
        if not report.exists():
            continue
        data = build_data(str(report), {**cfg, "assessment_key": key})
        df = load_assessment_frame(key, cfg)
        all_frames.append(df)
        s = data["summary"]
        day_summaries.append(
            {
                "num": cfg["out_dir"].replace("assessment", ""),
                "key": key,
                "title": cfg["title"],
                "date": cfg["date"],
                "topics": data["meta"]["topics_line"],
                "finished": s["finished"],
                "total": s["total"],
                "not_attempted": s["not_attempted"],
                "completion_rate": s["completion_rate"],
                "mean": s["grade_mean"],
                "median": s["grade_median"],
                "std": s["grade_std"],
                "max": s["grade_max"],
                "pass_60": s["pass_60"],
                "pass_80": s["pass_80"],
                "link": f"/sscet/{cfg['out_dir']}/",
            }
        )

    combined_all = pd.concat(all_frames, ignore_index=True)
    combined = combined_all[
        ~combined_all.apply(lambda r: is_elite_batch(r["register"], r["email"], r["student_id"]), axis=1)
    ].copy()

    cohort_emails = set()
    elite_emails = set()
    for key in ASSESSMENTS:
        report = PARENT / ASSESSMENTS[key]["file"]
        if report.exists():
            d = load_report(report)
            d["email"] = d["Email address"].dropna().astype(str).str.strip().str.lower()
            d["register"] = d["email"].apply(extract_register)
            elite_mask = d.apply(lambda r: is_elite_batch(r["register"], r["email"]), axis=1)
            cohort_emails.update(d[~elite_mask]["email"])
            elite_emails.update(d[elite_mask]["email"])

    students = {}
    for email in cohort_emails:
        sub = combined[combined["email"] == email]
        if sub.empty:
            continue
        students[email] = student_from_combined(combined, email)
    student_list = list(students.values())
    elite_batch = build_elite_batch_combined(combined_all, elite_emails)

    participation = {}
    for s in student_list:
        participation[s["assessments_done"]] = participation.get(s["assessments_done"], 0) + 1
    participation_funnel = [
        {
            "assessments": n,
            "count": participation.get(n, 0),
            "pct": round(100 * participation.get(n, 0) / len(cohort_emails), 1),
        }
        for n in range(3, -1, -1)
    ]

    all_three = [s for s in student_list if s["assessments_done"] == 3]
    all_three_avg = round(np.mean([s["avg"] for s in all_three]), 2) if all_three else 0

    programs = sorted(
        {s["program"] for s in student_list if s["program"] != "?"},
        key=lambda p: (PROGRAM_ORDER.index(p) if p in PROGRAM_ORDER else 99, p),
    )
    prog_stats = []
    for p in programs:
        ps = [s for s in student_list if s["program"] == p]
        assessment_breakdown = []
        for a in range(1, 4):
            fin = combined[
                (combined["program"] == p)
                & (combined["assessment_num"] == a)
                & (combined["finished"])
            ]
            enrolled = combined[(combined["program"] == p) & (combined["assessment_num"] == a)]
            assessment_breakdown.append(
                {
                    "assessment": a,
                    "finished": int(len(fin)),
                    "enrolled": int(len(enrolled)),
                    "attempt_rate": round(100 * len(fin) / len(enrolled), 1) if len(enrolled) else 0,
                    "avg_grade": round(fin["grade"].mean(), 2) if len(fin) else 0,
                }
            )
        prog_stats.append(
            {
                "program": p,
                "label": program_label(p),
                "students": len(ps),
                "all_three": sum(1 for s in ps if s["assessments_done"] == 3),
                "series_avg": round(np.mean([s["avg"] for s in ps if s["assessments_done"] > 0]), 2) if ps else 0,
                "assessments": assessment_breakdown,
            }
        )

    ranked = sorted(
        student_list,
        key=lambda x: (x["assessments_done"], x["avg"], x["total"]),
        reverse=True,
    )
    top60 = ranked[:TOP_N]

    all_students_detail = sorted(
        student_list,
        key=lambda x: (x["assessments_done"], x["avg"]),
        reverse=True,
    )

    declining = []
    for s in student_list:
        if s["assessments_done"] < 2:
            continue
        days = sorted(s["grades"].keys())
        first = np.mean([s["grades"][d] for d in days[: len(days) // 2 or 1]])
        second = np.mean([s["grades"][d] for d in days[len(days) // 2 :]])
        if second < first - 5:
            declining.append({**s, "drop": round(first - second, 1)})

    declining.sort(key=lambda x: x["drop"], reverse=True)

    improving = []
    for s in student_list:
        if s["assessments_done"] < 2:
            continue
        days = sorted(s["grades"].keys())
        first = np.mean([s["grades"][d] for d in days[: len(days) // 2 or 1]])
        second = np.mean([s["grades"][d] for d in days[len(days) // 2 :]])
        if second > first + 5:
            improving.append({**s, "gain": round(second - first, 1)})

    improving.sort(key=lambda x: x["gain"], reverse=True)

    missing = sorted(
        [s for s in student_list if s["assessments_done"] < 3],
        key=lambda x: (x["assessments_done"], x["avg"]),
    )
    for s in missing:
        s["missing_assessments"] = [a for a in range(1, 4) if a not in s["grades"]]

    best = max(day_summaries, key=lambda x: x["mean"])
    worst = min(day_summaries, key=lambda x: x["mean"])
    best_completion = max(day_summaries, key=lambda x: x["completion_rate"])
    worst_completion = min(day_summaries, key=lambda x: x["completion_rate"])

    series_mean = round(np.mean([d["mean"] for d in day_summaries]), 2)
    series_completion = round(np.mean([d["completion_rate"] for d in day_summaries]), 1)

    return {
        "meta": {
            "title": "SSCET CSE Cluster — 3-Assessment Series",
            "college": COLLEGE,
            "college_short": "SSCET",
            "period": "25–29 June 2026",
            "total_assessments": len(day_summaries),
            "grade_max": GRADE_MAX,
            "series_max": SERIES_MAX,
            "top_n": TOP_N,
            "elite_batch_excluded": len(ELITE_BATCH_IDS),
            "elite_batch_count": elite_batch["summary"]["cohort_size"],
        },
        "series": {
            "cohort_size": len(cohort_emails),
            "students_attempted": len(student_list),
            "students_all_three": len(all_three),
            "all_three_pct": round(100 * len(all_three) / len(cohort_emails), 1) if cohort_emails else 0,
            "all_three_avg": all_three_avg,
            "series_mean": series_mean,
            "series_completion_avg": series_completion,
            "total_finishes": sum(d["finished"] for d in day_summaries),
        },
        "assessments": day_summaries,
        "participation_funnel": participation_funnel,
        "programs": prog_stats,
        "top60": top60,
        "all_students": all_students_detail,
        "elite_batch": elite_batch,
        "all_three_top": sorted(all_three, key=lambda x: x["avg"], reverse=True)[:20],
        "declining": declining[:15],
        "improving": improving[:15],
        "missing": missing,
        "insights": {
            "best_assessment": best["title"],
            "best_mean": best["mean"],
            "worst_assessment": worst["title"],
            "worst_mean": worst["mean"],
            "best_completion": best_completion["title"],
            "best_completion_rate": best_completion["completion_rate"],
            "worst_completion": worst_completion["title"],
            "worst_completion_rate": worst_completion["completion_rate"],
            "participation_drop": round(day_summaries[0]["finished"] - day_summaries[-1]["finished"]),
        },
    }


def render_html(data: dict) -> str:
    return TEMPLATE.read_text(encoding="utf-8").replace("{{DATA_JSON}}", json.dumps(data, ensure_ascii=False))


def main():
    data = build_combined()
    html = render_html(data)
    out_dir = ROOT / "combined"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    (ROOT / "dashboard-data-combined.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    (PARENT / "SSCET-Combined-Assessment-Dashboard.html").write_text(html, encoding="utf-8")
    print(
        f"Built {out_dir / 'index.html'} "
        f"(cohort {data['series']['cohort_size']}, elite {data['elite_batch']['summary']['cohort_size']}, "
        f"top {data['meta']['top_n']} selected)"
    )


if __name__ == "__main__":
    main()
