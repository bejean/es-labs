from keybert import KeyLLM
from keybert import KeyBERT
from transformers.pipelines import pipeline

from .base_nlp_keywords import BaseNlpKeywords

class Keyllm(BaseNlpKeywords):
    def __init__(self, llm_model, score_threshold, fallback_model=None):
        super().__init__()
        self.llm_model = llm_model or "gpt-3.5-turbo"
        self.fallback_model = fallback_model or "all-MiniLM-L6-v2"
        self.warning_message = None
        if score_threshold is None:
            self.score_threshold = 0.0
        else:
            self.score_threshold = float(score_threshold)

    def get_keywords(self, text):
        try:
            # Initialize KeyLLM with the specified LLM model
            kw_model = KeyLLM(llm=self.llm_model)
            self.warning_message = None  # Clear any previous warning
        except Exception as e:
            print(f"Failed to initialize KeyLLM with model {self.llm_model}: {e}")
            print("Falling back to KeyBERT model")
            # Store the warning message for display
            self.warning_message = f"Failed to initialize KeyLLM with model '{self.llm_model}': {str(e)}. Falling back to KeyBERT."
            # Fallback to KeyBERT
            return self._fallback_to_keybert(text)
        
        try:
            # Extract keywords using KeyLLM
            keywords = kw_model.extract_keywords(
                text, 
                keyphrase_ngram_range=(1, 4), 
                stop_words='english', 
                top_n=10
            )
        except Exception as e:
            print(f"Error during KeyLLM extraction: {e}")
            print("Falling back to KeyBERT")
            if not self.warning_message:  # Don't overwrite previous warning
                self.warning_message = f"Error during KeyLLM extraction: {str(e)}. Falling back to KeyBERT."
            return self._fallback_to_keybert(text)

        kws = []
        kws_insensitive = []

        # KeyLLM returns keywords with scores, similar to KeyBERT
        for kw, score in keywords:
            print("KeyLLM Keyword:", kw, "Score:", score)
            if score >= self.score_threshold:
                super().add_kw_to_kws(kw, kws, kws_insensitive)

        return kws
    
    def _fallback_to_keybert(self, text):
        """Fallback method using KeyBERT when KeyLLM fails"""
        try:
            # Try to use the specified fallback model
            hf_model = pipeline("feature-extraction", model=self.fallback_model)
            kw_model = KeyBERT(model=hf_model)
        except Exception as e:
            print(f"Failed to load fallback model {self.fallback_model}: {e}")
            print("Using default KeyBERT model instead")
            # Fallback to default KeyBERT model
            kw_model = KeyBERT()
        
        keywords = kw_model.extract_keywords(text, keyphrase_ngram_range=(1, 4), stop_words='english', top_n=10)

        kws = []
        kws_insensitive = []

        for kw, score in keywords:
            print("Fallback Keyword:", kw, "Score:", score)
            if score >= self.score_threshold:
                super().add_kw_to_kws(kw, kws, kws_insensitive)

        return kws