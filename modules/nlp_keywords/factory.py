from .keybert import Keybert
from .textrank import TextRank
from .spacy import Spacy

class NlpKeywordsFactory:
    @staticmethod
    def build(nlp_keywords_type, **kwargs):
        
        if "score_threshold" in kwargs:
            score_threshold = kwargs["score_threshold"]
        else:
            score_threshold = None
        
        if nlp_keywords_type == "keybert":
            model = kwargs.get("model", "distilbert-base-nli-mean-tokens")
            return Keybert(model, score_threshold)
        if nlp_keywords_type == "textrank":
            model = kwargs.get("model", "en_core_web_sm")
            return TextRank(model, score_threshold)
        if nlp_keywords_type == "spacy":
            model = kwargs.get("model", "en_core_web_sm")
            return Spacy(model, score_threshold)
        
        raise ValueError("Unknown nlp keywords type: " + nlp_keywords_type)