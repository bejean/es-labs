from abc import ABC, abstractmethod

class BaseNlpKeywords(ABC):
    def __init__(self):
        pass
    
    @abstractmethod
    def get_keywords(self, text):
        pass

    def contains_alpha(self, text: str) -> bool:
        """
        Returns True if the given text contains at least one alphabetic character, False otherwise.
        :param text: The text to check
        :return: True if the text contains an alphabetic character, False otherwise
        """
        return any(c.isalpha() for c in text)

    def add_kw_to_kws(self, kw, kws, kws_insensitive):
        kw = kw.strip()
        if not kw:
            return

        special_chars = [
            "'",  # apostrophe droite (ASCII)
            "’",  # apostrophe typographique
            "‘",  # apostrophe ouvrante
            "“",  # guillemet double ouvrant
            "”",  # guillemet double fermant
            '"',  # guillemet droit (ASCII)
            "«",  # guillemet français ouvrant
            "»",  # guillemet français fermant
            "`",  # accent grave
            "´",  # accent aigu
            "‹",  # guillemet simple ouvrant
            "›",  # guillemet simple fermant
            "′",  # prime
            "″",  # double prime
            "-",
            ":",
        ]

        for special_char in special_chars:
            if special_char in kw:
                return

        if not self.contains_alpha(kw):
            return

        if kw.lower() not in kws_insensitive:
            kws.append(kw)
            kws_insensitive.append(kw.lower())
