import spacy
from collections import Counter
from .base_nlp_keywords import BaseNlpKeywords

class Spacy(BaseNlpKeywords):
    def __init__(self, model, score_threshold=None):
        super().__init__()
        self.model = model
        if score_threshold is None:
            self.score_threshold = 0.0
        else:
            self.score_threshold = float(score_threshold)
        
        # Load spaCy model
        try:
            self.nlp = spacy.load(self.model)
        except Exception as e:
            print(f"Failed to load spaCy model {self.model}: {e}")
            print("Trying to load default English model...")
            try:
                self.nlp = spacy.load("en_core_web_sm")
            except Exception as e2:
                print(f"Failed to load default model: {e2}")
                raise ValueError(f"Could not load any spaCy model. Original error: {e}")
    
    def get_keywords(self, text):
        try:
            # Process text with spaCy
            doc = self.nlp(text.lower())
            
            # POS tags for keyword extraction
            pos_tags = ['PROPN', 'ADJ', 'NOUN']
            
            # Extract tokens with relevant POS tags
            candidates = []
            for token in doc:
                if (token.pos_ in pos_tags and 
                    not token.is_stop and 
                    not token.is_punct and 
                    not token.is_space and
                    len(token.text) > 2):
                    candidates.append(token.lemma_)
            
            # Count frequency of candidates
            keyword_freq = Counter(candidates)
            
            kws = []
            kws_insensitive = []
            
            # Convert frequency counts to normalized scores
            max_freq = max(keyword_freq.values()) if keyword_freq else 1
            
            for keyword, freq in keyword_freq.most_common(20):  # Top 20 candidates
                score = freq / max_freq  # Normalize score between 0 and 1
                
                print(f"Keyword: {keyword}, Score: {score}")
                
                if score >= self.score_threshold:
                    super().add_kw_to_kws(keyword, kws, kws_insensitive)
            
            return kws
            
        except Exception as e:
            print(f"spaCy keyword extraction failed: {e}")
            return []