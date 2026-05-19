import spacy
from .base_nlp_keywords import BaseNlpKeywords

class TextRank(BaseNlpKeywords):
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
        
        # Add textrank pipeline component
        try:
            import pytextrank
            self.nlp.add_pipe("textrank")
        except ImportError:
            raise ImportError("pytextrank is required for TextRank keyword extraction. Install with: pip install pytextrank")
        except Exception as e:
            print(f"Warning: Could not add textrank pipe: {e}")
    
    def get_keywords(self, text):
        try:
            doc = self.nlp(text)
            
            kws = []
            kws_insensitive = []
            
            # Extract phrases and their ranks
            for phrase in doc._.phrases:
                keyword = phrase.text.strip()
                score = phrase.rank
                
                print(f"Keyword: {keyword}, Score: {score}")
                
                if score >= self.score_threshold:
                    super().add_kw_to_kws(keyword, kws, kws_insensitive)
            
            return kws
            
        except Exception as e:
            print(f"TextRank keyword extraction failed: {e}")
            return []