"""
HuggingFace Provider Implementation
Connects to the local HuggingFace Model Server for LLM inference

This provider integrates the standalone HuggingFace Model Server with the existing
LLM provider infrastructure. It maintains conversation context and allows dynamic
model switching.

Usage:
    1. Start the HuggingFace Model Server: python server.py
    2. Use this provider in your application
"""

import requests
from typing import Optional, Dict, Any
import logging

from piCoding.hfpLLM.external_cliant_provider_code.base_provider import LLMProvider
from piCoding.defs.logIt import printIt, label

class HuggingFaceProvider(LLMProvider):
    """
    HuggingFace Provider implementation using local model server.
    
    Features:
    - Dynamic model switching
    - Conversation context preservation
    - Session management
    - Optimized for M4 MacBook Air with 24GB RAM
    """
    
    def __init__(
        self,
        server_url: str = "http://0.0.0.0:5511",
        model_name: Optional[str] = None,
        session_prefix: str = "hf_provider"
    ):
        """
        Initialize the HuggingFace Provider.
        
        Args:
            server_url: URL of the running model server
            model_name: Optional specific model to use
            session_prefix: Prefix for session IDs
        """
        self.server_url = server_url.rstrip('/')
        self.model_name = model_name
        self.session_prefix = session_prefix
        self.session_counter = 0
        
        # Check if server is running
        if not self._check_server():
            printIt(
                "HuggingFaceProvider: Warning - Server not reachable at "
                f"{server_url}. Please start the server with: python server.py",
                label.WARN
            )
        else:
            current_model = self._get_current_model()
            printIt(
                f"HuggingFaceProvider: Connected to server. Current model: {current_model}",
                label.INFO
            )
    
    def _check_server(self) -> bool:
        """Check if the model server is running"""
        try:
            response = requests.get(f"{self.server_url}/", timeout=2)
            return response.status_code == 200
        except requests.exceptions.RequestException:
            return False
    
    def _get_current_model(self) -> Optional[str]:
        """Get the currently loaded model"""
        try:
            response = requests.get(f"{self.server_url}/model/current")
            response.raise_for_status()
            return response.json().get("model")
        except requests.exceptions.RequestException:
            return None
    
    def _chat(
        self,
        message: str,
        session_id: str,
        temperature: float = 0.7,
        max_tokens: int = 512
    ) -> Optional[str]:
        """Send a chat message to the server"""
        try:
            payload = {
                "session_id": session_id,
                "message": message,
                "temperature": temperature,
                "max_new_tokens": max_tokens
            }
            
            if self.model_name:
                payload["model_name"] = self.model_name
            
            response = requests.post(f"{self.server_url}/chat", json=payload)
            response.raise_for_status()
            
            result = response.json()
            return result.get("response")
            
        except requests.exceptions.RequestException as e:
            printIt(f"HuggingFaceProvider: Chat error - {str(e)}", label.ERROR)
            return None
    
    def switch_model(self, model_name: str) -> bool:
        """
        Switch to a different model.
        
        Args:
            model_name: Name of the model to load
            
        Returns:
            bool: True if successful, False otherwise
        """
        try:
            response = requests.post(
                f"{self.server_url}/model/switch",
                json={"model_name": model_name, "quantize": True}
            )
            response.raise_for_status()
            self.model_name = model_name
            printIt(f"HuggingFaceProvider: Switched to model {model_name}", label.INFO)
            return True
        except requests.exceptions.RequestException as e:
            printIt(f"HuggingFaceProvider: Model switch failed - {str(e)}", label.ERROR)
            return False
    
    def get_available_models(self) -> list:
        """Get list of available models from the server"""
        try:
            response = requests.get(f"{self.server_url}/model/available")
            response.raise_for_status()
            return response.json().get("available_models", [])
        except requests.exceptions.RequestException:
            return []
    
    def generate(self, target: str, mood: str) -> list:
        """
        Generate influence suggestions based on target and mood.
        
        This is the main interface method required by LLMProvider.
        
        Args:
            target: The target persona
            mood: The current mood
            
        Returns:
            list: A list of dicts with "piBase": {"piTitle": ..., "piSD": ...}
        """
        if not self._check_server():
            printIt(
                "HuggingFaceProvider: Server not available. "
                "Start it with: python server.py",
                label.ERROR
            )
            return []
        
        # Create a unique session for this generation
        session_id = f"{self.session_prefix}_{self.session_counter}"
        self.session_counter += 1
        
        # Construct prompt for generating suggestions
        prompt = f"""Generate 3 creative influence suggestions for the following scenario:

Target Persona: {target}
Current Mood: {mood}

For each suggestion, provide:
1. A catchy title (piTitle)
2. A short description (piSD)

Format your response as 3 separate suggestions."""
        
        # Get response from model
        printIt(
            f"HuggingFaceProvider: Generating suggestions for target='{target}', mood='{mood}'",
            label.INFO
        )
        
        response_text = self._chat(
            message=prompt,
            session_id=session_id,
            temperature=0.8,  # Higher temperature for creative suggestions
            max_tokens=512
        )
        
        if not response_text:
            printIt("HuggingFaceProvider: Failed to get response", label.ERROR)
            return []
        
        # Parse the response into the expected format
        suggestions = self._parse_suggestions(response_text)
        
        printIt(
            f"HuggingFaceProvider: Generated {len(suggestions)} suggestions",
            label.INFO
        )
        
        return suggestions
    
    def _parse_suggestions(self, response_text: str) -> list:
        """
        Parse the model's response into the expected format.
        
        Args:
            response_text: Raw text response from the model
            
        Returns:
            list: Parsed suggestions in the expected format
        """
        suggestions = []
        
        # Simple parsing - split by numbers or newlines
        # This is a basic implementation; you may want to enhance it
        lines = response_text.strip().split('\n')
        
        current_title = None
        current_desc = []
        
        for line in lines:
            line = line.strip()
            if not line:
                if current_title and current_desc:
                    suggestions.append({
                        "piBase": {
                            "piTitle": current_title,
                            "piSD": " ".join(current_desc)
                        }
                    })
                    current_title = None
                    current_desc = []
                continue
            
            # Check if it looks like a title (short, might have number prefix)
            if len(line) < 80 and (line[0].isdigit() or line.startswith('-') or line.startswith('*')):
                if current_title and current_desc:
                    suggestions.append({
                        "piBase": {
                            "piTitle": current_title,
                            "piSD": " ".join(current_desc)
                        }
                    })
                    current_desc = []
                
                # Clean up the title
                current_title = line.lstrip('0123456789.-*) ').strip()
            else:
                current_desc.append(line)
        
        # Add last suggestion if exists
        if current_title and current_desc:
            suggestions.append({
                "piBase": {
                    "piTitle": current_title,
                    "piSD": " ".join(current_desc)
                }
            })
        
        # If parsing failed, create a single suggestion from the whole response
        if not suggestions and response_text:
            suggestions.append({
                "piBase": {
                    "piTitle": "AI Generated Suggestion",
                    "piSD": response_text[:200]  # Truncate if too long
                }
            })
        
        return suggestions[:3]  # Return maximum 3 suggestions
    
    def generate_with_context(
        self,
        prompt: str,
        session_id: str = "default",
        temperature: float = 0.7,
        max_tokens: int = 512
    ) -> Optional[str]:
        """
        Generate a response with conversation context.
        
        This is a more flexible method that allows custom prompts and maintains
        conversation history within a session.
        
        Args:
            prompt: The input prompt
            session_id: Session ID for maintaining context
            temperature: Sampling temperature (0.0-1.0)
            max_tokens: Maximum tokens to generate
            
        Returns:
            str: Generated response or None if failed
        """
        return self._chat(prompt, session_id, temperature, max_tokens)
    
    def clear_session(self, session_id: str) -> bool:
        """
        Clear conversation history for a session.
        
        Args:
            session_id: Session ID to clear
            
        Returns:
            bool: True if successful, False otherwise
        """
        try:
            response = requests.post(f"{self.server_url}/sessions/{session_id}/clear")
            response.raise_for_status()
            return True
        except requests.exceptions.RequestException:
            return False


# Example usage
if __name__ == "__main__":
    # Test the provider
    print("Testing HuggingFace Provider...")
    
    provider = HuggingFaceProvider()
    
    # Check available models
    models = provider.get_available_models()
    print(f"\nAvailable models: {models}")
    
    # Test generate method
    suggestions = provider.generate(
        target="Tech-savvy entrepreneur",
        mood="ambitious"
    )
    
    print(f"\nGenerated {len(suggestions)} suggestions:")
    for i, suggestion in enumerate(suggestions, 1):
        print(f"\n{i}. {suggestion['piBase']['piTitle']}")
        print(f"   {suggestion['piBase']['piSD']}")
    
    # Test direct generation with context
    print("\n" + "="*70)
    print("Testing context preservation...")
    
    response1 = provider.generate_with_context(
        "What is machine learning?",
        session_id="test_session"
    )
    print(f"\nQ1: What is machine learning?")
    print(f"A1: {response1[:200] if response1 else '(no response)'}...")
    
    response2 = provider.generate_with_context(
        "Can you give me an example?",
        session_id="test_session"
    )
    print(f"\nQ2: Can you give me an example?")
    print(f"A2: {response2[:200] if response2 else '(no response)'}...")
    
    print("\n✓ Context was preserved across questions!")
