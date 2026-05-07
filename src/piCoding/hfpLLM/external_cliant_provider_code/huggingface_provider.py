import json
import requests
from piCoding.defs.logIt import printIt, label
from piCoding.defs.config import config
from .base_provider import LLMProvider

class HuggingFaceProvider(LLMProvider):
    """
    Provider for local HuggingFace Model Server.
    Connects to the FastAPI server running locally with dynamic model switching.
    """
    def __init__(self):
        # Get server URL from config, default to local server
        self.server_url = config("HUGGINGFACE_SERVER_URL", default="http://0.0.0.0:5511").rstrip('/')
        # Get preferred model from config if specified
        self.model_name = config("LLM_MODEL", default=config("HUGGINGFACE_MODEL", default=None))
        # Session prefix for this provider
        self.session_id = config("HUGGINGFACE_SESSION_ID", default="pi_provider")
        
        print(f"[HUGGINGFACE] Server URL: {self.server_url}")
        print(f"[HUGGINGFACE] Model: {self.model_name if self.model_name else 'Using server default'}")
        
        # Check if server is accessible
        self.server_available = self._check_server()
        
        if self.server_available:
            current_model = self._get_current_model()
            printIt(f"HuggingFaceProvider: Connected to server. Current model: {current_model}", label.INFO)
        else:
            printIt(f"HuggingFaceProvider: WARNING - Server not reachable at {self.server_url}", label.WARN)
            printIt("HuggingFaceProvider: Please start the server with: python server.py", label.WARN)
    
    def _check_server(self) -> bool:
        """Check if the model server is running"""
        try:
            response = requests.get(f"{self.server_url}/", timeout=2)
            return response.status_code == 200
        except requests.exceptions.RequestException:
            return False
    
    def _get_current_model(self) -> str:
        """Get the currently loaded model from server"""
        try:
            response = requests.get(f"{self.server_url}/model/current", timeout=2)
            response.raise_for_status()
            return response.json().get("model", "unknown")
        except requests.exceptions.RequestException:
            return "unknown"
    
    def _chat(self, message: str, temperature: float = 0.7, max_tokens: int = 1500) -> str:
        """Send a chat message to the server"""
        try:
            payload = {
                "session_id": self.session_id,
                "message": message,
                "temperature": temperature,
                "max_new_tokens": max_tokens
            }
            
            # Use specific model if configured
            if self.model_name:
                payload["model_name"] = self.model_name
            
            response = requests.post(
                f"{self.server_url}/chat",
                json=payload,
                timeout=600  # Allow up to 10 minutes (thinking models can be slow)
            )
            response.raise_for_status()
            
            result = response.json()
            return result.get("response", "")
            
        except requests.exceptions.Timeout:
            raise Exception("Request timed out - model may be loading or generation is taking too long")
        except requests.exceptions.ConnectionError:
            raise Exception(f"Cannot connect to server at {self.server_url}")
        except requests.exceptions.HTTPError as e:
            raise Exception(f"HTTP error: {e.response.status_code} - {e.response.text}")
        except Exception as e:
            raise Exception(f"Chat error: {str(e)}")

    def generate(self, target: str, mood: str) -> list:
        """
        Generate influence suggestions using the local HuggingFace model server.
        
        Args:
            target: The target persona or topic
            mood: The current mood
            
        Returns:
            list: A list of dicts with "piBase": {"piTitle": ..., "piSD": ...}
        """
        if not self.server_available:
            printIt("HuggingFaceProvider: Server not available", label.ERROR)
            return [{
                "piBase": {
                    "piTitle": "Server Not Running",
                    "piSD": f"The HuggingFace model server is not running at {self.server_url}. Please start it with: python server.py",
                    "source": "System Error"
                }
            }]
        
        # Construct prompt similar to Anthropic provider
        if target:
            base_prompt = f"Generate EXACTLY 3 specific and directly relevant influences ABOUT '{target}'.\n\nEach influence MUST be:\n- A specific topic, concept, book, historical event, person, or idea\n- DIRECTLY related to {target}\n- Interesting and insightful for someone exploring {target}"
        else:
            base_prompt = "Generate EXACTLY 3 distinct general influence topics (books, concepts, fields of study, or metaphors)"

        if mood:
            base_prompt += f"\n- Resonating with a '{mood}' mood."
        else:
            base_prompt += "."

        prompt = f"""You must return a JSON array containing EXACTLY 3 objects. Not 2, not 4, but precisely 3.

{base_prompt}

CRITICAL REQUIREMENTS:
1. Return EXACTLY 3 objects in a JSON array
2. Each object must have "title" and "description" keys
3. Title: short, specific name (max 8 words)
4. Description: 1-2 sentence explanation of relevance
5. Output ONLY the JSON array - no markdown, no explanations, no extra text

Required format (exactly 3 objects):
[
  {{"title": "First Influence Title", "description": "Detailed description explaining relevance."}},
  {{"title": "Second Influence Title", "description": "Detailed description explaining relevance."}},
  {{"title": "Third Influence Title", "description": "Detailed description explaining relevance."}}
]

Return exactly this format with 3 unique influences.
"""
        
        printIt(f"HuggingFaceProvider: Querying model for EXACTLY 3 influences (target='{target}', mood='{mood}')...", label.INFO)
        
        text = ""
        try:
            # Get response from model
            text = self._chat(
                message=prompt,
                temperature=0.7,
                max_tokens=1500
            )
            
            printIt(f"HuggingFaceProvider: Raw response received", label.DEBUG)
            printIt(f"HuggingFaceProvider: Extracted text length: {len(text)} chars", label.INFO)
            printIt(f"HuggingFaceProvider: Text preview: {text[:200]}...", label.DEBUG)
            
            # Cleanup markdown if present
            if "```" in text:
                printIt("HuggingFaceProvider: Removing markdown code blocks", label.DEBUG)
                text = text.replace("```json", "").replace("```", "").strip()
            
            # Try to find JSON in the response
            # Sometimes models add extra text before/after the JSON
            json_start = text.find('[')
            json_end = text.rfind(']')
            
            if json_start >= 0 and json_end > json_start:
                text = text[json_start:json_end+1]
                printIt(f"HuggingFaceProvider: Extracted JSON substring", label.DEBUG)
            
            # Parse JSON
            data = json.loads(text)
            
            # Validate it's a list
            if not isinstance(data, list):
                printIt(f"HuggingFaceProvider: ERROR - Response is not a list: {type(data)}", label.ERROR)
                return []
            
            printIt(f"HuggingFaceProvider: Parsed JSON array with {len(data)} items", label.INFO)
            
            results = []
            for idx, item in enumerate(data):
                if not isinstance(item, dict):
                    printIt(f"HuggingFaceProvider: Skipping non-dict item at index {idx}", label.WARN)
                    continue
                    
                title = item.get("title", f"Untitled {idx+1}")
                description = item.get("description", "No description provided")
                
                printIt(f"HuggingFaceProvider: [{idx+1}] '{title}'", label.DEBUG)
                
                results.append({
                    "piBase": {
                        "piTitle": title,
                        "piSD": description,
                        "source": f"HuggingFace ({self._get_current_model()})"
                    }
                })
            
            # Log warning if we got fewer than expected results
            if len(results) < 3:
                printIt(f"HuggingFaceProvider: WARNING - Only received {len(results)} results (expected 3)!", label.WARN)
                printIt(f"HuggingFaceProvider: Raw response was: {text[:500]}", label.WARN)
            elif len(results) > 3:
                printIt(f"HuggingFaceProvider: Got {len(results)} results, will use first 3", label.INFO)
                
            printIt(f"HuggingFaceProvider: Returning {len(results)} influences", label.INFO)
            return results
            
        except json.JSONDecodeError as e:
            printIt(f"HuggingFaceProvider: JSON Parse Error: {e}", label.ERROR)
            printIt(f"HuggingFaceProvider: Failed text: {text[:500]}", label.ERROR)
            return [{
                "piBase": {
                    "piTitle": "JSON Parse Error",
                    "piSD": f"The model returned invalid JSON. This can happen with smaller models. Try switching to a larger model or simplifying the request. Error: {str(e)}",
                    "source": "System Error"
                }
            }]
            
        except Exception as e:
            error_msg = str(e)
            printIt(f"HuggingFaceProvider: Generation failed: {e}", label.ERROR)
            
            # Check for connection error
            if "Cannot connect" in error_msg or "Connection" in error_msg:
                return [{
                    "piBase": {
                        "piTitle": "Server Connection Failed",
                        "piSD": f"Cannot connect to the HuggingFace server at {self.server_url}. Make sure the server is running with: python server.py",
                        "source": "System Error"
                    }
                }]
            
            # Check for timeout
            if "timeout" in error_msg.lower() or "timed out" in error_msg.lower():
                return [{
                    "piBase": {
                        "piTitle": "Request Timed Out",
                        "piSD": "The model is taking too long to respond. This can happen on first load or with large models. Try again or switch to a smaller model.",
                        "source": "System Error"
                    }
                }]
            
            # Generic error
            return [{
                "piBase": {
                    "piTitle": "Generation Error",
                    "piSD": f"An error occurred while generating influences: {error_msg}",
                    "source": "System Error"
                }
            }]
