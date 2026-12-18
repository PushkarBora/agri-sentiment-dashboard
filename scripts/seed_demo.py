"""Fill the database with clearly-labelled DEMO rows so you can preview the dashboard
before the first live update finishes (e.g. while the transformer models download).

    python -m scripts.seed_demo          # add demo rows
    python -m scripts.seed_demo --clear  # remove them

Demo rows are flagged (is_demo=1); the dashboard shows a banner while they exist and the
first successful live update deletes them automatically.
"""
import random
import sys
from datetime import datetime, timedelta

from app import db, nlp
from app.fetchers import IST, article_id

SUBJECTS = ["Wheat procurement", "Kharif sowing", "Onion prices", "Rabi acreage", "Pulses output", "Monsoon rainfall",
            "Fertiliser supply", "Rice exports", "Dairy sector", "Cotton yield", "Millet mission", "Tomato prices",
            "Sugarcane crushing", "Soybean arrivals", "Agri credit", "Fisheries output", "Seed availability",
            "Horticulture production", "FPO network", "Mandi arrivals"]
POS = ["rises to record high", "improves sharply as farmers gain", "gets boost from new scheme",
       "grows strongly on good rains", "set to benefit lakhs of farmers", "recovers with higher yields"]
NEG = ["falls amid weak demand", "hit by unseasonal rain and crop damage", "slumps as farmers suffer losses",
       "under pressure due to drought fears", "declines sharply, worrying growers", "faces shortage concerns"]
NEU = ["data released for the week", "reviewed by the ministry", "to be discussed at state meeting",
       "estimates published", "update issued by officials", "figures announced for the season"]


def main():
    db.init_db()
    if "--clear" in sys.argv:
        with db.get_conn() as conn:
            n = conn.execute("DELETE FROM articles WHERE is_demo=1").rowcount
        print(f"Removed {n} demo rows"); return
    rng = random.Random(7)
    today = datetime.now(IST)
    rows = []
    for d in range(180):
        day = today - timedelta(days=d)
        mood = 0.15 * __import__("math").sin(d / 18) + rng.uniform(-0.08, 0.08)
        for _ in range(rng.randint(3, 9)):
            r = rng.random() + mood
            phrase = rng.choice(POS if r > 0.62 else NEG if r < 0.30 else NEU)
            title = f"[DEMO] {rng.choice(SUBJECTS)} {phrase}"
            title += f" ({day:%d %b})" if rng.random() < 0.5 else ""
            a = {"id": article_id(title + str(rng.random())), "title": title, "summary": "Demo headline for previewing the dashboard.",
                 "url": None, "source_id": "demo", "source": "Demo data", "source_group": "Demo",
                 "publisher": rng.choice(["Demo – Government", "Demo – Newspaper", "Demo – Market"]),
                 "published_at": (day - timedelta(hours=rng.randint(0, 20))).isoformat(timespec="seconds"),
                 "date": day.strftime("%Y-%m-%d"), "fetched_at": today.isoformat(timespec="seconds"),
                 "r_score": round(rng.uniform(0.81, 0.99), 3), "relevance_method": "demo", "is_demo": 1}
            a.update(nlp._vader_scores(title)); a.update(nlp._textblob_scores(title))
            base = a["vader_score"]
            for key, noise in (("finbert", 0.25), ("bert", 0.2), ("generalbert", 0.3)):
                s = max(-1, min(1, 0.8 * base + rng.uniform(-noise, noise)))
                pos, neg = max(0, s) * 0.9 + 0.05, max(0, -s) * 0.9 + 0.05
                a.update({f"{key}_score": round(pos - neg, 4), f"{key}_positive": round(pos, 3),
                          f"{key}_negative": round(neg, 3), f"{key}_neutral": round(max(0, 1 - pos - neg), 3),
                          f"{key}_label": nlp._label(pos - neg)})
            a.update(nlp.ensemble(a)); a["topic"] = nlp.topic_of(title)
            rows.append(a)
    print(f"Inserted {db.insert_articles(rows)} demo rows")


if __name__ == "__main__":
    main()
