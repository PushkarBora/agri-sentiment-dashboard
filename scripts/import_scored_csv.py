"""Import the monthly CSVs produced by your existing scored.py (scored/<SOURCE>/<YEAR>/<MM>.csv)
into the dashboard database, so the historical series shows up in the charts.

Example (from the project root):
    python -m scripts.import_scored_csv --root "D:/work/scored/TET" --source-id tet --source-name "The Economic Times"

Transformer scores are recomputed as P(positive) - P(negative) from the stored probability
columns, then the ensemble score is calculated with the same weights as the live pipeline.
"""
import argparse
import glob
import math
import os

import pandas as pd

from app import db, nlp
from app.fetchers import article_id


def _num(v):
    try:
        f = float(v)
        return None if math.isnan(f) else f
    except (TypeError, ValueError):
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="folder such as scored/TET")
    ap.add_argument("--source-id", required=True)
    ap.add_argument("--source-name", required=True)
    ap.add_argument("--group", default="Newspaper")
    args = ap.parse_args()

    db.init_db()
    files = sorted(glob.glob(os.path.join(args.root, "*", "*.csv")))
    print(f"Found {len(files)} monthly files")
    total = 0
    for path in files:
        df = pd.read_csv(path)
        cols = {c.lower(): c for c in df.columns}
        get = lambda row, *names: next((row[cols[n]] for n in names if n in cols and pd.notna(row[cols[n]])), None)
        rows = []
        for _, r in df.iterrows():
            title = get(r, "title")
            if not isinstance(title, str) or not title.strip():
                continue
            d = str(get(r, "date") or "")[:10]
            if len(d) != 10:
                yy, mm = path.replace("\\", "/").split("/")[-2], os.path.basename(path)[:2]
                d = f"{yy}-{mm}-01"
            a = {
                "id": article_id(title), "title": title.strip(),
                "summary": str(get(r, "description", "summary", "body") or "")[:600],
                "url": get(r, "link", "url"), "source_id": args.source_id, "source": args.source_name,
                "source_group": args.group, "publisher": args.source_name,
                "published_at": d + "T00:00:00+05:30", "date": d, "fetched_at": None,
                "r_score": _num(get(r, "r_score")), "relevance_method": "zero-shot (BART-MNLI)", "is_demo": 0,
            }
            for key in ("finbert", "bert", "generalbert"):
                pos, neu, neg = (_num(get(r, f"{key}_{x}")) for x in ("positive", "neutral", "negative"))
                a.update({f"{key}_positive": pos, f"{key}_neutral": neu, f"{key}_negative": neg,
                          f"{key}_label": get(r, f"{key}_label")})
                a[f"{key}_score"] = round(pos - neg, 4) if pos is not None and neg is not None else None
            for c in ("vader_score", "vader_label", "vader_positive", "vader_neutral", "vader_negative",
                      "textblob_score", "textblob_label", "textblob_subjectivity"):
                v = get(r, c)
                a[c] = v if c.endswith("label") else _num(v)
            a.update(nlp.ensemble(a))
            a["topic"] = nlp.topic_of(title + " " + a["summary"])
            rows.append(a)
        n = db.insert_articles(rows)
        total += n
        print(f"  {path}: {n} imported")
    print(f"Done. {total} articles imported.")


if __name__ == "__main__":
    main()
