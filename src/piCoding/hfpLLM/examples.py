#!/usr/bin/env python3
"""
Example script showing how to use the HuggingFace Model Server API programmatically
"""

import sys

# Check if dependencies are available
try:
    import requests
except ImportError:
    print("\n" + "="*70)
    print("ERROR: Required dependencies not found!")
    print("="*70)
    print("\nIt looks like you haven't set up the environment yet.")
    print("\nPlease follow these steps:\n")
    print("1. Run the setup script (first time only):")
    print("   cd /Users/primwind/proj/LLM/huggingface_provider_00")
    print("   bash setup.sh\n")
    print("2. Activate the virtual environment:")
    print("   source venv/bin/activate\n")
    print("3. Then run examples:")
    print("   python examples.py")
    print("\n" + "="*70 + "\n")
    sys.exit(1)

import time
from typing import Optional


class ModelServerClient:
    """Simple client wrapper for the model server API"""
    
    def __init__(self, base_url: str = "http://0.0.0.0:5511"):
        self.base_url = base_url.rstrip('/')
    
    def chat(self, message: str, session_id: str = "example", 
             model_name: Optional[str] = None, temperature: float = 0.7) -> dict:
        """Send a chat message"""
        payload = {
            "session_id": session_id,
            "message": message,
            "temperature": temperature
        }
        if model_name:
            payload["model_name"] = model_name
        
        response = requests.post(f"{self.base_url}/chat", json=payload)
        response.raise_for_status()
        return response.json()
    
    def switch_model(self, model_name: str) -> dict:
        """Switch to a different model"""
        response = requests.post(
            f"{self.base_url}/model/switch",
            json={"model_name": model_name, "quantize": True}
        )
        response.raise_for_status()
        return response.json()
    
    def get_session_history(self, session_id: str) -> dict:
        """Get conversation history for a session"""
        response = requests.get(f"{self.base_url}/sessions/{session_id}")
        response.raise_for_status()
        return response.json()
    
    def clear_session(self, session_id: str) -> dict:
        """Clear session history"""
        response = requests.post(f"{self.base_url}/sessions/{session_id}/clear")
        response.raise_for_status()
        return response.json()


def example_basic_chat():
    """Example 1: Basic chat interaction"""
    print("\n" + "="*70)
    print("Example 1: Basic Chat")
    print("="*70)
    
    client = ModelServerClient()
    
    # Send a message
    print("\nSending: 'What is Python?'")
    result = client.chat("What is Python?", session_id="example1")
    print(f"\nResponse from {result['model_used']}:")
    print(result['response'])
    
    # Follow-up question (context preserved)
    print("\nSending follow-up: 'What are its main features?'")
    result = client.chat("What are its main features?", session_id="example1")
    print(f"\nResponse:")
    print(result['response'])


def example_model_switching():
    """Example 2: Switching models while preserving context"""
    print("\n" + "="*70)
    print("Example 2: Model Switching with Context Preservation")
    print("="*70)
    
    client = ModelServerClient()
    session_id = "example2"
    
    # Start conversation with default model
    print("\nAsking with default model: 'Explain machine learning in one sentence'")
    result = client.chat(
        "Explain machine learning in one sentence",
        session_id=session_id
    )
    print(f"\nResponse from {result['model_used']}:")
    print(result['response'])
    
    # Switch to a different model
    print("\n\nSwitching to microsoft/phi-2...")
    try:
        client.switch_model("microsoft/phi-2")
        print("✓ Model switched successfully")
        
        # Continue conversation with new model (context preserved!)
        print("\nAsking follow-up with new model: 'Can you elaborate on that?'")
        result = client.chat(
            "Can you elaborate on that?",
            session_id=session_id
        )
        print(f"\nResponse from {result['model_used']}:")
        print(result['response'])
    except Exception as e:
        print(f"Note: Model switch failed (model might not be available): {e}")
        print("This is okay - it's just an example!")


def example_multiple_sessions():
    """Example 3: Managing multiple independent sessions"""
    print("\n" + "="*70)
    print("Example 3: Multiple Independent Sessions")
    print("="*70)
    
    client = ModelServerClient()
    
    # Session 1: Talk about Python
    print("\nSession 1 - Topic: Python")
    client.chat("I want to learn Python", session_id="python_session")
    result = client.chat("What should I learn first?", session_id="python_session")
    print(f"Response: {result['response'][:100]}...")
    
    # Session 2: Talk about JavaScript (completely independent)
    print("\nSession 2 - Topic: JavaScript")
    client.chat("I want to learn JavaScript", session_id="js_session")
    result = client.chat("What should I learn first?", session_id="js_session")
    print(f"Response: {result['response'][:100]}...")
    
    # Both sessions maintain their own context
    print("\nBoth sessions maintain independent contexts!")


def example_temperature_control():
    """Example 4: Controlling response creativity with temperature"""
    print("\n" + "="*70)
    print("Example 4: Temperature Control")
    print("="*70)
    
    client = ModelServerClient()
    question = "Write a creative story opening about a robot."
    
    # Low temperature (more deterministic, focused)
    print("\nLow temperature (0.3) - More focused:")
    result = client.chat(question, session_id="temp_low", temperature=0.3)
    print(result['response'][:150] + "...")
    
    time.sleep(1)  # Brief pause
    
    # High temperature (more creative, varied)
    print("\nHigh temperature (1.0) - More creative:")
    result = client.chat(question, session_id="temp_high", temperature=1.0)
    print(result['response'][:150] + "...")


def example_session_management():
    """Example 5: Session history and management"""
    print("\n" + "="*70)
    print("Example 5: Session Management")
    print("="*70)
    
    client = ModelServerClient()
    session_id = "managed_session"
    
    # Have a short conversation
    print("\nBuilding conversation history...")
    client.chat("Hello!", session_id=session_id)
    client.chat("What is AI?", session_id=session_id)
    client.chat("How does it work?", session_id=session_id)
    
    # Get history
    history = client.get_session_history(session_id)
    print(f"\nSession has {history['message_count']} messages")
    print("\nConversation history:")
    for msg in history['messages']:
        print(f"  {msg['role']}: {msg['content'][:50]}...")
    
    # Clear history
    print("\nClearing session history...")
    client.clear_session(session_id)
    print("✓ History cleared")


def main():
    """Run all examples"""
    print("\n" + "="*70)
    print("  HuggingFace Model Server - Usage Examples")
    print("="*70)
    print("\nMake sure the server is running: python server.py")
    print("\nStarting examples in 2 seconds...")
    time.sleep(2)
    
    try:
        # Run examples
        example_basic_chat()
        time.sleep(1)
        
        example_model_switching()
        time.sleep(1)
        
        example_multiple_sessions()
        time.sleep(1)
        
        example_temperature_control()
        time.sleep(1)
        
        example_session_management()
        
        print("\n" + "="*70)
        print("  All examples completed!")
        print("="*70 + "\n")
        
    except requests.exceptions.ConnectionError:
        print("\n❌ Error: Could not connect to server!")
        print("Please start the server first: python server.py\n")
    except Exception as e:
        print(f"\n❌ Error: {e}\n")


if __name__ == "__main__":
    main()
