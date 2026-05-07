from abc import ABC, abstractmethod

class LLMProvider(ABC):
    """
    Abstract Base Class for LLM Providers.
    """
    @abstractmethod
    def generate(self, target: str, mood: str) -> list:
        """
        Generate influence suggestions.
        
        Args:
            target (str): The target persona.
            mood (str): The current mood.
            
        Returns:
            list: A list of dicts with "piBase": {"piTitle": ..., "piSD": ...}
        """
        pass
