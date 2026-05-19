from keybert import KeyBERT
from transformers.pipelines import pipeline, AutoTokenizer
from transformers import AutoModel

from .base_nlp_keywords import BaseNlpKeywords

class Keybert(BaseNlpKeywords):
    def __init__(self, model, score_threshold):
        super().__init__()
        self.model = model
        self.warning_message = None
        if score_threshold is None:
            self.score_threshold = 0.0
        else:
            self.score_threshold = float(score_threshold)

    def get_keywords(self, text):
        try:
            # Try to use the specified model
            model = SentenceTransformer('all-MiniLM-L6-v2')
            embeddings = model.encode(text, convert_to_tensor=True)

            #model = AutoModel.from_pretrained(self.model, token = "***REMOVED***")
            #hf_model = pipeline("feature-extraction", model=model)
            kw_model = KeyBERT(model=hf_model)
            self.warning_message = None  # Clear any previous warning
        except Exception as e:
            print(f"Failed to load model {self.model}: {e}")
            print("Using default KeyBERT model instead")
            # Store the warning message for display
            self.warning_message = f"Failed to load model '{self.model}': {str(e)}. Using default KeyBERT model instead."
            # Fallback to default KeyBERT model
            kw_model = KeyBERT()
        
        keywords = kw_model.extract_keywords(text, keyphrase_ngram_range=(1, 4), stop_words='english', top_n=10)

        kws = []
        kws_insensitive = []

        for kw, score in keywords:
            print("Keyword:", kw, "Score:", score)
            if score >= self.score_threshold:
                super().add_kw_to_kws(kw, kws, kws_insensitive)

        return kws
