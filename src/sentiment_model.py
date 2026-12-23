"""
The chosen sentiment model: cardiffnlp/twitter-roberta-base-sentiment-latest, used as is.
Chosen on the dev set (60%), confirmed on 97 unseen labels (60% 4-class, 71% pos/neg/other).

    from sentiment_model import SentimentModel
    m = SentimentModel(fast=True)          # fast=True: int8 + shorter inputs, for the live check
    labels, probs = m.predict(["love it", "too sticky"])

If transformers isn't installed (e.g. a quick local run), it falls back to the lexicon baseline.
"""
import time

MODEL_ID = "cardiffnlp/twitter-roberta-base-sentiment-latest"
MIXED_MIN = 0.25


def to_label(p):
    if p.get("positive", 0) >= MIXED_MIN and p.get("negative", 0) >= MIXED_MIN:
        return "Mixed"
    return {"positive": "Positive", "negative": "Negative", "neutral": "Neutral"}[max(p, key=p.get)]


class SentimentModel:
    def __init__(self, fast=False, max_length=None):
        self.max_length = max_length or (64 if fast else 128)
        self.backend = "lexicon"
        try:
            import torch
            from transformers import AutoModelForSequenceClassification, AutoTokenizer
        except ImportError:
            from label import sentiment
            self._lex = sentiment
            return
        torch.set_num_threads(max(1, torch.get_num_threads()))
        self.tok = AutoTokenizer.from_pretrained(MODEL_ID)
        model = AutoModelForSequenceClassification.from_pretrained(MODEL_ID).eval()
        if fast:  # dynamic int8: smaller and usually 2-3x faster on CPU, tiny accuracy cost
            model = torch.quantization.quantize_dynamic(model, {torch.nn.Linear}, dtype=torch.qint8)
        self.model, self.torch = model, torch
        self.names = [model.config.id2label[i].lower() for i in range(model.config.num_labels)]
        self.backend = "roberta-int8" if fast else "roberta"

    def predict(self, texts, batch_size=32):
        texts = [t if isinstance(t, str) and t.strip() else "." for t in texts]
        if self.backend == "lexicon":
            labels = [self._lex(t)[0] for t in texts]
            return labels, [{} for _ in texts]
        probs = []
        with self.torch.inference_mode():
            for i in range(0, len(texts), batch_size):
                enc = self.tok(texts[i:i + batch_size], padding=True, truncation=True,
                               max_length=self.max_length, return_tensors="pt")
                p = self.torch.softmax(self.model(**enc).logits, dim=-1).tolist()
                probs += [dict(zip(self.names, row)) for row in p]
        return [to_label(p) for p in probs], probs


def time_it(model, texts):
    start = time.time()
    labels, _ = model.predict(texts)
    return labels, time.time() - start
