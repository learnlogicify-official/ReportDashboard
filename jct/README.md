# JCT College — Pre Assessment Dashboard

Interactive analytics dashboards for **JCT College of Engineering and Technology** course pre assessments.

**Live (Pre Assessment 1):** https://jct-dashboard-ruby.vercel.app

## Assessments

| Assessment | Marks | Topics | Output |
|------------|-------|--------|--------|
| Pre Assessment 1 | 75 | NA (15) · LR (15) · ENG (15) · PSD (30) | `index.html` |
| Pre Assessment 2 | 100 | ENG (10) · PSD (30) · Coding (60) | `pre-assessment-2/index.html` |

## Rebuild from Excel

Place the Excel report in the parent folder (`KPRCAS/`), then:

**Pre Assessment 1** (`JCT Course - Pre Assessment.xlsx`):

```bash
cd "/Users/nexacademy/Documents/KPRCAS/jct"
../.venv/bin/python build_dashboard.py
```

**Pre Assessment 2** (`JCT Assessment Course-Pre Assessment 2.xlsx`):

```bash
cd "/Users/nexacademy/Documents/KPRCAS/jct"
../.venv/bin/python build_dashboard.py "../JCT Assessment Course-Pre Assessment 2.xlsx" --out-dir pre-assessment-2
```

The build script auto-detects the assessment format from column headers.

## Local preview

```bash
cd "/Users/nexacademy/Documents/KPRCAS/jct"
python3 -m http.server 8081
```

Visit http://localhost:8081

## Deploy (separate from KPRCAS)

```bash
cd "/Users/nexacademy/Documents/KPRCAS/jct"
npx vercel deploy --prod
```
