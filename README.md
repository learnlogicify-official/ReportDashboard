# KPRCAS Assessment Dashboards

Static analytics dashboards for the KPRCAS assessment series.

| Day | Topics | Live |
|-----|--------|------|
| Day 1 | Time, Speed & Distance · Clocks & Calendar | [/day1/](https://kprcas-dashboard.vercel.app/day1/) |
| Day 2 | Time and Work · Data Arrangement | [/day2/](https://kprcas-dashboard.vercel.app/day2/) |
| Day 3 | Permutation & Combination · Averages · Blood Relation | [/day3/](https://kprcas-dashboard.vercel.app/day3/) |
| Day 4 | Probability · Order and Ranking · Data Sufficiency | [/day4/](https://kprcas-dashboard.vercel.app/day4/) |
| Day 5 | Mixtures & Alligations · Directions · Coding & Decoding | [/day5/](https://kprcas-dashboard.vercel.app/day5/) |
| Day 6 | Data Interpretation · Number & Letter Series | [/day6/](https://kprcas-dashboard.vercel.app/day6/) |
| **Combined** | **6-day series analysis** | [/combined/](https://kprcas-dashboard.vercel.app/combined/) |

**Home:** https://kprcas-dashboard.vercel.app

## Rebuild from Excel

```bash
cd "/Users/nexacademy/Documents/KPRCAS"
.venv/bin/python build_dashboard.py all   # or day1 … day6 (includes combined)
.venv/bin/python build_combined.py        # combined only
npx vercel deploy --prod
```

## Local preview

```bash
cd "/Users/nexacademy/Documents/KPRCAS"
python3 -m http.server 8080
```

Then visit http://localhost:8080

## Deploy options

### Option A — Vercel (recommended)

```bash
cd "/Users/nexacademy/Documents/KPRCAS"
npx vercel --yes
```

Follow the prompts (login via browser on first run). Your site will get a `*.vercel.app` URL.

### Option B — Netlify Drop

1. Go to https://app.netlify.com/drop
2. Drag this folder (must contain `index.html`) onto the page
3. Copy the generated URL

### Option C — GitHub Pages

```bash
cd "/Users/nexacademy/Documents/KPRCAS"
git init
git add index.html vercel.json .gitignore README.md
git commit -m "Deploy KPRCAS Day 1 assessment dashboard"
# Create repo on github.com, then:
git remote add origin https://github.com/YOUR_USER/kprcas-dashboard.git
git branch -M main
git push -u origin main
```

In GitHub: **Settings → Pages → Source: Deploy from branch → main → / (root)**.

Site URL: `https://YOUR_USER.github.io/kprcas-dashboard/`
