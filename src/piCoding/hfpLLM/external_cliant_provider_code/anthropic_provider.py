import json
try:
    from anthropic import Anthropic  # type: ignore[import-untyped]
except ImportError as _anthropic_err:
    raise ImportError(
        "The 'anthropic' package is required for AnthropicProvider. "
        "Install it with: pip install anthropic"
    ) from _anthropic_err
from piCoding.defs.logIt import printIt, label
from piCoding.defs.config import config
from .base_provider import LLMProvider

class AnthropicProvider(LLMProvider):
    """
    Provider for Anthropic's Claude API (Sonnet 4).
    """
    def __init__(self):
        self.api_key = config("ANTHROPIC_API_KEY", default=None)
        print(f"[ANTHROPIC] API Key loaded: {'Yes (' + self.api_key[:10] + '...)' if self.api_key else 'No'}")
        # Allow override via LLM_MODEL or ANTHROPIC_MODEL, default to Sonnet 4
        self.model_name = config("LLM_MODEL", default=config("ANTHROPIC_MODEL", default="claude-sonnet-4-20250514"))
        self.client = None
        
        if self.api_key:
            try:
                self.client = Anthropic(api_key=self.api_key)
                printIt(f"AnthropicProvider: Configured with model '{self.model_name}'", label.INFO)
            except Exception as e:
                printIt(f"AnthropicProvider: Init Error: {e}", label.ERROR)
                print(f"[ANTHROPIC] Client init failed: {e}")
        else:
            printIt("AnthropicProvider: ANTHROPIC_API_KEY missing.", label.WARN)
            print("[ANTHROPIC] No API key available")

    def generate(self, target: str, mood: str) -> list:
        if not self.client:
            printIt("AnthropicProvider: No client available.", label.WARN)
            return []
            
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
        printIt(f"AnthropicProvider: Querying {self.model_name} for EXACTLY 3 influences...", label.INFO)

        try:
            message = self.client.messages.create(
                model=self.model_name,
                max_tokens=1500,  # Increased from 1000 to ensure enough space for 3 complete responses
                temperature=0.7,  # Add some creativity
                messages=[
                    {"role": "user", "content": prompt}
                ]
            )
            
            # Log raw response for debugging
            printIt(f"AnthropicProvider: Raw response received", label.DEBUG)
            
            text = message.content[0].text if message.content else ""
            
            # Log the extracted text (first 1000 chars for debugging)
            printIt(f"AnthropicProvider: Extracted text length: {len(text)} chars", label.INFO)
            printIt(f"AnthropicProvider: Text preview: {text[:200]}...", label.DEBUG)
            
            # Cleanup markdown if present
            if "```" in text:
                printIt("AnthropicProvider: Removing markdown code blocks", label.DEBUG)
                text = text.replace("```json", "").replace("```", "").strip()

            # Parse JSON
            data = json.loads(text)
            
            # Validate it's a list
            if not isinstance(data, list):
                printIt(f"AnthropicProvider: ERROR - Response is not a list: {type(data)}", label.ERROR)
                return []
            
            printIt(f"AnthropicProvider: Parsed JSON array with {len(data)} items", label.INFO)

            results = []
            for idx, item in enumerate(data):
                if not isinstance(item, dict):
                    printIt(f"AnthropicProvider: Skipping non-dict item at index {idx}", label.WARN)
                    continue
                    
                title = item.get("title", f"Untitled {idx+1}")
                description = item.get("description", "No description provided")
                
                printIt(f"AnthropicProvider: [{idx+1}] '{title}'", label.DEBUG)
                
                results.append({
                    "piBase": {
                        "piTitle": title,
                        "piSD": description,
                        "source": f"Anthropic ({self.model_name})" 
                    }
                })
            
            # Log warning if we got fewer than expected results
            if len(results) < 3:
                printIt(f"AnthropicProvider: WARNING - Only received {len(results)} results (expected 3)!", label.WARN)
                printIt(f"AnthropicProvider: Raw response was: {text[:500]}", label.WARN)
            elif len(results) > 3:
                printIt(f"AnthropicProvider: Got {len(results)} results, will use first 3", label.INFO)
                
            printIt(f"AnthropicProvider: Returning {len(results)} influences", label.INFO)
            return results
            
        except Exception as e:
            error_msg = str(e)
            printIt(f"AnthropicProvider: API Call failed: {e}", label.ERROR)
            
            # Check for rate limit error and return helpful message
            if "429" in error_msg or "rate_limit" in error_msg.lower():
                return [{
                    "piBase": {
                        "piTitle": "API Rate Limit Exceeded",
                        "piSD": "You have exceeded your Anthropic API rate limit. Please wait a moment before trying again or check your plan limits.",
                        "source": "System Error"
                    }
                }]
            
            # Check for authentication error
            if "401" in error_msg or "authentication" in error_msg.lower():
                return [{
                    "piBase": {
                        "piTitle": "API Authentication Failed",
                        "piSD": "Your Anthropic API key is invalid or missing. Please check your ANTHROPIC_API_KEY configuration.",
                        "source": "System Error"
                    }
                }]
            
            return []