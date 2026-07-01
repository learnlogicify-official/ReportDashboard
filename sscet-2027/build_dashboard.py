#!/usr/bin/env python3
"""Build SSCET 2027 Batch A dashboards — 18 assessments with domain feedback."""
import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
PARENT = ROOT.parent
BASE_PATH = ""  # standalone deploy at sscet-dashboard-2027.vercel.app
COLLEGE = "Sri Shanmugha College of Engineering and Technology (SSCET)"
GRADE_MAX = 100


def app_link(path: str) -> str:
    base = BASE_PATH.rstrip("/")
    path = path if path.startswith("/") else f"/{path}"
    return f"{base}{path}" if base else path
DASHBOARD_TEMPLATE = ROOT / "dashboard-template.html"
COMBINED_TEMPLATE = ROOT / "combined-template.html"

DOMAIN_ALIASES = {
    "dbms - mcq": "DBMS",
    "dbms": "DBMS",
    "pseudocode": "Pseudocode",
    "pseidocode": "Pseudocode",
    "coding": "Coding",
    "computer fundamentals": "Computer Fundamentals",
    "programming challenges": "Coding",
}

DOMAIN_ORDER = [
    "DBMS",
    "Pseudocode",
    "Coding",
    "Computer Fundamentals",
]

FILE_RE = re.compile(
    r"SSCET - 2027 - Batch A-(\d{2}-\d{2}-\d{4}) - (Assessment(?: \d+)?)-(.+)\.csv$",
    re.I,
)


def load_report(path: Path) -> pd.DataFrame:
    return pd.read_csv(path)


def extract_register(value: str) -> str:
    m = re.search(r"(e23(?:csle|ai|cy|it|cs)\d+)", str(value).lower())
    return m.group(1).upper() if m else ""


def to_num(s):
    if pd.isna(s) or s == "-" or str(s).strip() == "-":
        return np.nan
    try:
        return float(s)
    except (TypeError, ValueError):
        return np.nan


def normalize_domain(name: str) -> str:
    key = re.sub(r"\s+", " ", name.strip().lower())
    return DOMAIN_ALIASES.get(key, name.strip())


def domain_short(domain: str) -> str:
    return {
        "DBMS": "DBMS",
        "Pseudocode": "PSD",
        "Coding": "COD",
        "Computer Fundamentals": "CF",
    }.get(domain, domain[:4].upper())


def parse_topic_column(col: str) -> dict | None:
    col = str(col).strip().strip('"')
    m = re.match(r"(.+?)\s*/\s*([\d.]+)\s*$", col)
    if not m:
        return None
    name = m.group(1).strip()
    mx = float(m.group(2))
    domain = normalize_domain(name)
    return {
        "col": col,
        "name": name,
        "domain": domain,
        "short": domain_short(domain),
        "max": mx,
        "key": re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_"),
    }


def discover_assessments(data_dir: Path) -> list[dict]:
    items = []
    for path in sorted(data_dir.glob("SSCET - 2027 - Batch A-*.csv")):
        m = FILE_RE.match(path.name)
        if not m:
            continue
        date_raw, title_part, suffix = m.group(1), m.group(2), m.group(3).lower()
        dt = datetime.strptime(date_raw, "%d-%m-%Y")
        slot = 0
        slot_m = re.search(r"assessment\s*(\d+)", title_part, re.I)
        if slot_m:
            slot = int(slot_m.group(1))
        items.append(
            {
                "file": path.name,
                "path": path,
                "date_raw": date_raw,
                "date": dt.strftime("%d %B %Y"),
                "date_sort": dt,
                "slot": slot,
                "title_part": title_part.strip(),
                "suffix": suffix,
            }
        )
    items.sort(key=lambda x: (x["date_sort"], x["slot"]))
    for i, item in enumerate(items, 1):
        item["num"] = i
        item["key"] = f"assessment{i:02d}"
        item["out_dir"] = f"assessment{i:02d}"
        label = item["title_part"] if item["slot"] else "Assessment"
        item["title"] = f"Assessment {i}"
        item["subtitle"] = f"{label} · {item['date']}"
    return items


def band_for_pct(pct: float) -> str:
    if pct >= 90:
        return "Excellent"
    if pct >= 75:
        return "Good"
    if pct >= 60:
        return "Average"
    if pct >= 40:
        return "Needs Improvement"
    return "Critical"


def topic_feedback(score: float, mx: float, class_avg_pct: float | None) -> dict:
    pct = round(score / mx * 100, 1) if mx else 0
    band = band_for_pct(pct)
    vs = ""
    if class_avg_pct is not None:
        diff = pct - class_avg_pct
        if diff >= 10:
            vs = "Well above class average."
        elif diff >= 0:
            vs = "At or above class average."
        elif diff >= -10:
            vs = "Slightly below class average."
        else:
            vs = "Significantly below class average."
    actions = {
        "Excellent": "Maintain consistency and mentor peers.",
        "Good": "Strong foundation — aim for excellence with timed practice.",
        "Average": "Revise core concepts and solve more section-wise problems.",
        "Needs Improvement": "Priority revision area — review notes and seek mentor support.",
        "Critical": "Immediate intervention — revisit fundamentals and attend remedial sessions.",
    }
    text = f"{band} ({pct}% of {mx}). {vs} {actions[band]}".strip()
    return {"pct": pct, "band": band, "feedback": text}


def detect_topics(df: pd.DataFrame, grade_col: str) -> list[dict]:
    skip = {"Last name", "First name", "Email address", "Status", "Started", "Completed", "Duration", grade_col}
    topics = []
    for col in df.columns:
        if col in skip:
            continue
        parsed = parse_topic_column(col)
        if parsed:
            topics.append(parsed)
    if not topics:
        raise ValueError(f"No topic columns found in {list(df.columns)}")
    return topics


def build_assessment_data(cfg: dict) -> dict:
    df = load_report(cfg["path"])
    grade_col = next(c for c in df.columns if "Grade" in str(c))
    topics = detect_topics(df, grade_col)

    df["grade"] = df[grade_col].apply(to_num)
    for t in topics:
        df[t["key"]] = df[t["col"]].apply(to_num)
    df["finished"] = df["Status"] == "Finished"
    df["email"] = df["Email address"].astype(str).str.strip()
    df["register"] = df["email"].apply(extract_register)
    df["student_id"] = df["register"].where(df["register"] != "", df["First name"].astype(str))
    df["student_name"] = (
        df["First name"].astype(str).str.strip() + " " + df["Last name"].astype(str).str.strip()
    ).str.strip()

    finished = df[df["finished"]].copy()
    n = len(finished)
    total = len(df)

    topic_stats = []
    class_pcts = {}
    for t in topics:
        avg = round(finished[t["key"]].mean(), 2) if n else 0
        avg_pct = round(avg / t["max"] * 100, 1) if n and t["max"] else 0
        class_pcts[t["domain"]] = avg_pct
        topic_stats.append(
            {
                **t,
                "mean": avg,
                "mean_pct": avg_pct,
                "median": round(finished[t["key"]].median(), 2) if n else 0,
                "max_score": float(finished[t["key"]].max()) if n else 0,
                "zero_count": int((finished[t["key"]] == 0).sum()) if n else 0,
            }
        )

    student_feedback = []
    for _, row in finished.sort_values("grade", ascending=False).iterrows():
        topic_rows = []
        for t in topics:
            score = float(row[t["key"]]) if pd.notna(row[t["key"]]) else 0
            fb = topic_feedback(score, t["max"], class_pcts.get(t["domain"]))
            topic_rows.append(
                {
                    "domain": t["domain"],
                    "section": t["name"],
                    "score": score,
                    "max": t["max"],
                    "pct": fb["pct"],
                    "band": fb["band"],
                    "feedback": fb["feedback"],
                }
            )
        grade = float(row["grade"]) if pd.notna(row["grade"]) else 0
        weak = min(topic_rows, key=lambda x: x["pct"])
        strong = max(topic_rows, key=lambda x: x["pct"])
        overall = (
            f"Overall {grade}/{GRADE_MAX}. Strongest domain: {strong['domain']} ({strong['pct']}%). "
            f"Focus area: {weak['domain']} ({weak['pct']}%) — {weak['band']}."
        )
        student_feedback.append(
            {
                "id": row["student_id"],
                "name": row["student_name"],
                "email": row["email"],
                "grade": grade,
                "topics": topic_rows,
                "overall_feedback": overall,
            }
        )

    topic_domains = []
    seen = set()
    for t in topic_stats:
        if t["domain"] not in seen:
            seen.add(t["domain"])
            topic_domains.append(
                {
                    "domain": t["domain"],
                    "sections": [x for x in topic_stats if x["domain"] == t["domain"]],
                }
            )

    return {
        "meta": {
            "college": COLLEGE,
            "batch": "2027 Batch A",
            "title": cfg["title"],
            "subtitle": cfg["subtitle"],
            "date": cfg["date"],
            "assessment_num": cfg["num"],
            "assessment_key": cfg["key"],
            "grade_max": GRADE_MAX,
            "topics": topics,
            "topics_line": " · ".join(f"{t['name']} ({int(t['max'])})" for t in topics),
            "source_file": cfg["file"],
        },
        "summary": {
            "total": total,
            "finished": n,
            "not_attempted": int((~df["finished"]).sum()),
            "completion_rate": round(100 * n / total, 1) if total else 0,
            "grade_mean": round(finished["grade"].mean(), 2) if n else 0,
            "grade_median": float(finished["grade"].median()) if n else 0,
            "grade_max": float(finished["grade"].max()) if n else 0,
            "grade_min": float(finished["grade"].min()) if n else 0,
            "pass_60": int((finished["grade"] >= 60).sum()) if n else 0,
            "pass_80": int((finished["grade"] >= 80).sum()) if n else 0,
        },
        "topic_stats": topic_stats,
        "topic_domains": topic_domains,
        "student_feedback": student_feedback,
        "all_students": [
            {
                "id": r["student_id"],
                "name": r["student_name"],
                "email": r["email"],
                "grade": float(r["grade"]) if pd.notna(r["grade"]) else 0,
                "scores": {t["key"]: float(r[t["key"]]) if pd.notna(r[t["key"]]) else 0 for t in topics},
            }
            for _, r in finished.sort_values("grade", ascending=False).iterrows()
        ],
    }


def build_combined(assessments: list[dict], assessment_data: dict[str, dict]) -> dict:
    cohort_emails: set[str] = set()
    for cfg in assessments:
        df = load_report(cfg["path"])
        cohort_emails.update(df["Email address"].dropna().astype(str).str.strip().str.lower())

    domain_series: dict[str, list] = defaultdict(list)
    day_summaries = []
    for cfg in assessments:
        data = assessment_data[cfg["key"]]
        s = data["summary"]
        day_summaries.append(
            {
                "num": cfg["num"],
                "key": cfg["key"],
                "title": cfg["title"],
                "subtitle": cfg["subtitle"],
                "date": cfg["date"],
                "topics": data["meta"]["topics_line"],
                "finished": s["finished"],
                "total": s["total"],
                "completion_rate": s["completion_rate"],
                "mean": s["grade_mean"],
                "median": s["grade_median"],
                "pass_60": s["pass_60"],
                "pass_80": s["pass_80"],
                "link": app_link(f"/{cfg['out_dir']}/"),
            }
        )
        for t in data["topic_stats"]:
            domain_series[t["domain"]].append(
                {
                    "assessment_num": cfg["num"],
                    "assessment_key": cfg["key"],
                    "date": cfg["date"],
                    "section": t["name"],
                    "max": t["max"],
                    "class_avg": t["mean"],
                    "class_avg_pct": t["mean_pct"],
                }
            )

    domain_analysis = []
    for domain in DOMAIN_ORDER:
        entries = domain_series.get(domain, [])
        if not entries:
            continue
        domain_analysis.append(
            {
                "domain": domain,
                "short": domain_short(domain),
                "attempts": len(entries),
                "avg_class_pct": round(np.mean([e["class_avg_pct"] for e in entries]), 1),
                "timeline": entries,
            }
        )
    for domain, entries in domain_series.items():
        if domain in DOMAIN_ORDER:
            continue
        domain_analysis.append(
            {
                "domain": domain,
                "short": domain_short(domain),
                "attempts": len(entries),
                "avg_class_pct": round(np.mean([e["class_avg_pct"] for e in entries]), 1),
                "timeline": entries,
            }
        )

    students: dict[str, dict] = {}
    for cfg in assessments:
        data = assessment_data[cfg["key"]]
        for sf in data["student_feedback"]:
            email = sf["email"].lower()
            if email not in students:
                students[email] = {
                    "id": sf["id"],
                    "name": sf["name"],
                    "email": sf["email"],
                    "assessments_done": 0,
                    "grades": {},
                    "assessment_feedback": [],
                    "domain_records": defaultdict(list),
                }
            students[email]["assessments_done"] += 1
            students[email]["grades"][cfg["num"]] = sf["grade"]
            students[email]["assessment_feedback"].append(
                {
                    "num": cfg["num"],
                    "key": cfg["key"],
                    "title": cfg["title"],
                    "date": cfg["date"],
                    "grade": sf["grade"],
                    "topics": sf["topics"],
                    "overall_feedback": sf["overall_feedback"],
                    "link": app_link(f"/{cfg['out_dir']}/"),
                }
            )
            for t in sf["topics"]:
                students[email]["domain_records"][t["domain"]].append(
                    {
                        "assessment_num": cfg["num"],
                        "date": cfg["date"],
                        "section": t["section"],
                        "score": t["score"],
                        "max": t["max"],
                        "pct": t["pct"],
                        "band": t["band"],
                        "feedback": t["feedback"],
                    }
                )

    student_profiles = []
    for st in students.values():
        domain_summary = []
        for domain in DOMAIN_ORDER + [d for d in st["domain_records"] if d not in DOMAIN_ORDER]:
            recs = st["domain_records"].get(domain, [])
            if not recs:
                continue
            avg_pct = round(np.mean([r["pct"] for r in recs]), 1)
            band = band_for_pct(avg_pct)
            weak = min(recs, key=lambda x: x["pct"])
            domain_summary.append(
                {
                    "domain": domain,
                    "attempts": len(recs),
                    "avg_pct": avg_pct,
                    "band": band,
                    "feedback": (
                        f"{domain}: {band} across {len(recs)} attempt(s), average {avg_pct}%. "
                        f"Lowest: {weak['section']} on {weak['date']} ({weak['pct']}%). "
                        f"Review {domain} fundamentals and practise section-wise."
                    ),
                    "records": recs,
                }
            )
        grades = st["grades"]
        student_profiles.append(
            {
                "id": st["id"],
                "name": st["name"],
                "email": st["email"],
                "assessments_done": st["assessments_done"],
                "series_avg": round(np.mean(list(grades.values())), 2) if grades else 0,
                "series_total": round(sum(grades.values()), 1),
                "domain_summary": domain_summary,
                "assessment_feedback": sorted(st["assessment_feedback"], key=lambda x: x["num"]),
            }
        )
    student_profiles.sort(key=lambda x: (x["assessments_done"], x["series_avg"]), reverse=True)

    attempted = [s for s in student_profiles if s["assessments_done"] > 0]
    all_done = [s for s in student_profiles if s["assessments_done"] == len(assessments)]

    return {
        "meta": {
            "title": "SSCET 2027 Batch A — 18-Assessment Series",
            "college": COLLEGE,
            "batch": "2027 Batch A",
            "period": f"{assessments[0]['date']} – {assessments[-1]['date']}",
            "total_assessments": len(assessments),
            "grade_max": GRADE_MAX,
            "series_max": GRADE_MAX * len(assessments),
        },
        "series": {
            "cohort_size": len(cohort_emails),
            "students_attempted": len(students),
            "students_all": len(all_done),
            "all_pct": round(100 * len(all_done) / len(cohort_emails), 1) if cohort_emails else 0,
            "series_mean": round(np.mean([d["mean"] for d in day_summaries]), 2),
            "series_completion_avg": round(np.mean([d["completion_rate"] for d in day_summaries]), 1),
        },
        "assessments": day_summaries,
        "domain_analysis": domain_analysis,
        "students": student_profiles,
    }


def render_html(template: Path, data: dict) -> str:
    return template.read_text(encoding="utf-8").replace("{{DATA_JSON}}", json.dumps(data, ensure_ascii=False))


def build_index_html(assessments: list[dict]) -> str:
    cards = [
        f"""<a class="card featured" href="{app_link('/combined/')}">
        <div class="tag">18-Assessment Series · Combined</div>
        <div class="title">Domain analysis & student feedback</div>
        <div class="topics">Topic-wise performance · Per-student domain feedback across all assessments</div>
        <div class="arrow">Open combined dashboard →</div>
      </a>"""
    ]
    for cfg in assessments:
        cards.append(
            f"""<a class="card" href="{app_link(f"/{cfg['out_dir']}/")}">
        <div class="tag">{cfg['title']} · {cfg['date']}</div>
        <div class="title">{cfg['subtitle']}</div>
        <div class="arrow">Open →</div>
      </a>"""
        )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>SSCET 2027 Batch A — Assessments</title>
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&display=swap" rel="stylesheet"/>
<style>
:root{{--bg:#f0f4fa;--surface:#fff;--border:#e2e8f0;--text:#0f172a;--muted:#64748b;--accent:#0D47A1}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:'DM Sans',system-ui,sans-serif;background:var(--bg);color:var(--text);padding:32px}}
.wrap{{max-width:960px;margin:0 auto}}
h1{{font-size:1.75rem;font-weight:700}}
.college{{color:var(--muted);margin:6px 0 24px}}
.cards{{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:16px}}
.card{{display:block;background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:20px;text-decoration:none;color:inherit}}
.card.featured{{grid-column:1/-1;border-color:var(--accent);background:linear-gradient(135deg,#E3F2FD,#fff)}}
.tag{{font-size:.72rem;font-weight:700;color:var(--accent);text-transform:uppercase}}
.title{{font-size:1rem;font-weight:600;margin:8px 0}}
.topics{{font-size:.82rem;color:var(--muted)}}
.arrow{{margin-top:12px;font-size:.85rem;font-weight:600;color:var(--accent)}}
.back{{display:inline-block;margin-bottom:16px;color:var(--accent);text-decoration:none;font-weight:600}}
</style>
</head>
<body>
<div class="wrap">
<h1>SSCET 2027 Batch A</h1>
<p class="college">{COLLEGE} · 18 assessments · 100 marks each</p>
<div class="cards">{''.join(cards)}</div>
</div>
</body>
</html>"""


def main():
    assessments = discover_assessments(PARENT)
    if not assessments:
        print("No SSCET 2027 Batch A CSV files found in", PARENT)
        sys.exit(1)

    assessment_data = {}
    for cfg in assessments:
        data = build_assessment_data(cfg)
        assessment_data[cfg["key"]] = data
        out_dir = ROOT / cfg["out_dir"]
        out_dir.mkdir(parents=True, exist_ok=True)
        html = render_html(DASHBOARD_TEMPLATE, data)
        (out_dir / "index.html").write_text(html, encoding="utf-8")
        (ROOT / f"dashboard-data-{cfg['key']}.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
        print(f"Built {out_dir.name} — {cfg['date']} ({data['summary']['finished']} finished)")

    combined = build_combined(assessments, assessment_data)
    combined_dir = ROOT / "combined"
    combined_dir.mkdir(parents=True, exist_ok=True)
    combined_html = render_html(COMBINED_TEMPLATE, combined)
    (combined_dir / "index.html").write_text(combined_html, encoding="utf-8")
    (ROOT / "dashboard-data-combined.json").write_text(json.dumps(combined, indent=2), encoding="utf-8")
    (ROOT / "index.html").write_text(build_index_html(assessments), encoding="utf-8")
    print(
        f"Built combined — {combined['series']['cohort_size']} cohort, "
        f"{len(combined['students'])} students, {len(combined['domain_analysis'])} domains"
    )


if __name__ == "__main__":
    main()
