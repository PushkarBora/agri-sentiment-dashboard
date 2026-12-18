"""Relevance sorting (r_score), five-model sentiment scoring and the ensemble score.

Mirrors the two research scripts:
  * r_score.py  -> zero-shot BART-MNLI, labels ["agriculture", "non agriculture"], cutoff 0.8
  * scored.py   -> FinBERT, DistilRoBERTa (financial), Cardiff RoBERTa, VADER, TextBlob
and adds one ensemble score per headline.

Note on the transformer scores: each is computed as P(positive) - P(negative), in [-1, 1].
(The original scored.py used 2*P(top label) - 1 for FinBERT, which turns a confident
*negative* headline into a positive score, and 2*P(positive) - 1 for the other two,
which counts neutral as negative.)
"""
import math
import re
import threading

from . import config

_lock = threading.Lock()
_models = {}
_mode = None

# --------------------------------------------------------------------------- mode

def transformers_available():
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
        return True
    except Exception:
        return False


def active_mode():
    global _mode
    if _mode is None:
        if config.MODEL_MODE == "lite":
            _mode = "lite"
        elif config.MODEL_MODE == "full":
            _mode = "full"
        else:
            _mode = "full" if transformers_available() else "lite"
    return _mode


def _device():
    import torch
    return config.GPU_DEVICE if torch.cuda.is_available() else -1


def _pipe(key, task, model_name, **kw):
    with _lock:
        if key not in _models:
            from transformers import pipeline
            dev = _device()
            try:
                _models[key] = pipeline(task, model=model_name, device=dev, **kw)
            except Exception as exc:
                print(f"Could not load {model_name} on device {dev} ({exc}); falling back to CPU")
                _models[key] = pipeline(task, model=model_name, device=-1, **kw)
            print(f"Loaded {model_name}")
        return _models[key]

# --------------------------------------------------------------------------- relevance

AGRI_TERMS = """
agri agriculture agricultural agritech agronomy farm farms farmer farmers farming kisan krishi crop crops
kharif rabi zaid sowing harvest harvesting yield yields paddy rice wheat maize corn pulses dal gram tur arhar
moong urad chana soybean soyabean mustard groundnut oilseed oilseeds cotton jute sugarcane sugar millet millets
bajra jowar ragi barley horticulture fruit fruits vegetable vegetables onion onions potato potatoes tomato tomatoes
spices pepper cardamom turmeric chilli coffee tea rubber coconut arecanut cashew banana mango apple
fertiliser fertilizer fertilisers fertilizers urea dap potash seed seeds pesticide pesticides agrochemical agrochemicals
irrigation monsoon rainfall drought kvk icar msp procurement mandi mandis apmc fci enam e-nam agmarknet
livestock dairy milk cattle poultry fisheries fishery fish aquaculture animal husbandry veterinary
tractor tractors agri-tech fpo fpos cooperative cooperatives pm-kisan pmfby fasal bima kcc soil
food grain foodgrain foodgrains grains granary warehouse cold storage agri-exports apeda nafed ncdex
plantation organic natural farming locust pest crop-loss stubble sericulture apiculture beekeeping
""".split()
AGRI_SET = set(AGRI_TERMS)
WORD_RE = re.compile(r"[a-z][a-z\-]+")


def _keyword_score(text):
    words = WORD_RE.findall(text.lower())
    return sum(1 for w in words if w in AGRI_SET)


def relevance_lite(articles):
    for a in articles:
        score = 2 * _keyword_score(a["title"]) + _keyword_score(a.get("summary", ""))
        score += 1 if a.get("agri_feed") else 0
        a["r_score"] = round(min(0.99, 0.55 + 0.15 * score), 4) if score > 0 else 0.1
        a["relevance_method"] = "keyword"
    return articles


def relevance_full(articles):
    clf = _pipe("zeroshot", "zero-shot-classification", config.RELEVANCE_MODEL)
    titles = [a["title"] for a in articles]
    results = clf(titles, candidate_labels=config.RELEVANCE_LABELS, batch_size=config.ZERO_SHOT_BATCH)
    if isinstance(results, dict):
        results = [results]
    for a, res in zip(articles, results):
        a["r_score"] = round(float(dict(zip(res["labels"], res["scores"])).get("agriculture", 0.0)), 4)
        a["relevance_method"] = "zero-shot (BART-MNLI)"
    return articles


def filter_relevant(articles):
    if not articles:
        return []
    fn = relevance_full if active_mode() == "full" else relevance_lite
    fn(articles)
    return [a for a in articles if a["r_score"] > config.RELEVANCE_CUTOFF]

# --------------------------------------------------------------------------- topics

TOPICS = {
    "Markets & Prices": "price prices mandi mandis msp procurement market markets ncdex futures inflation rate rates trading trader traders demand supply auction".split(),
    "Policy & Schemes": "scheme schemes policy government ministry minister cabinet budget pm-kisan pmfby subsidy subsidies mission yojana bill act loan waiver kcc credit".split(),
    "Crops & Production": "crop crops harvest sowing acreage yield production output kharif rabi paddy wheat rice pulses oilseeds cotton sugarcane millet".split(),
    "Weather & Climate": "monsoon rain rainfall drought flood floods heatwave climate weather imd cyclone frost el nino".split(),
    "Inputs & Technology": "fertiliser fertilizer urea dap seed seeds pesticide tractor technology drone drones digital ai research icar variety varieties irrigation".split(),
    "Trade & Exports": "export exports import imports trade tariff duty apeda shipment shipments".split(),
    "Livestock & Fisheries": "dairy milk livestock cattle poultry fish fisheries aquaculture animal veterinary".split(),
}


def topic_of(text):
    words = set(WORD_RE.findall(text.lower()))
    best, best_n = "General Agriculture", 0
    for name, kws in TOPICS.items():
        n = sum(1 for k in kws if k in words)
        if n > best_n:
            best, best_n = name, n
    return best

# --------------------------------------------------------------------------- sentiment

def _label(score):
    if score is None:
        return None
    if score >= config.LABEL_THRESHOLD:
        return "positive"
    if score <= -config.LABEL_THRESHOLD:
        return "negative"
    return "neutral"


def _run_hf(key, texts):
    pipe = _pipe(key, "text-classification", config.SENTIMENT_MODELS[key], top_k=None)
    out = []
    for i in range(0, len(texts), config.TRANSFORMER_BATCH):
        batch = texts[i:i + config.TRANSFORMER_BATCH]
        out.extend(pipe(batch, batch_size=len(batch), truncation=True))
    return out


def _hf_fields(key, res):
    if isinstance(res, dict):
        res = [res]
    probs = {d["label"].lower(): float(d["score"]) for d in res}
    pos, neu, neg = probs.get("positive", 0.0), probs.get("neutral", 0.0), probs.get("negative", 0.0)
    return {
        f"{key}_positive": round(pos, 4), f"{key}_neutral": round(neu, 4), f"{key}_negative": round(neg, 4),
        f"{key}_score": round(pos - neg, 4),
        f"{key}_label": max(probs, key=probs.get) if probs else None,
    }


_vader = None


def _vader_scores(text):
    global _vader
    if _vader is None:
        from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
        _vader = SentimentIntensityAnalyzer()
    s = _vader.polarity_scores(text)
    return {"vader_score": s["compound"], "vader_label": _label(s["compound"]),
            "vader_positive": s["pos"], "vader_neutral": s["neu"], "vader_negative": s["neg"]}


def _textblob_scores(text):
    from textblob import TextBlob
    s = TextBlob(text).sentiment
    lab = "positive" if s.polarity > 0 else "negative" if s.polarity < 0 else "neutral"
    return {"textblob_score": round(s.polarity, 4), "textblob_label": lab,
            "textblob_subjectivity": round(s.subjectivity, 4)}


def ensemble(row):
    """Weighted mean of the available model scores, plus model agreement."""
    num = den = 0.0
    used, labels = [], []
    for key, w in config.ENSEMBLE_WEIGHTS.items():
        v = row.get(f"{key}_score")
        if v is None or (isinstance(v, float) and math.isnan(v)):
            continue
        num += w * v
        den += w
        used.append(key)
        labels.append(_label(v))
    if not den:
        return {"ensemble_score": None, "ensemble_label": None, "agreement": None, "models_used": ""}
    score = round(num / den, 4)
    lab = _label(score)
    return {"ensemble_score": score, "ensemble_label": lab,
            "agreement": round(sum(1 for l in labels if l == lab) / len(labels), 3),
            "models_used": ",".join(used)}


def score_articles(articles):
    if not articles:
        return articles
    texts = [a["title"] for a in articles]  # headlines, as in scored.py
    if active_mode() == "full":
        for key in config.SENTIMENT_MODELS:
            try:
                for a, res in zip(articles, _run_hf(key, texts)):
                    a.update(_hf_fields(key, res))
            except Exception as exc:
                print(f"Model {key} failed: {exc}")
    for a in articles:
        a.update(_vader_scores(a["title"]))
        a.update(_textblob_scores(a["title"]))
        a.update(ensemble(a))
        a["topic"] = topic_of(a["title"] + " " + a.get("summary", ""))
    return articles
