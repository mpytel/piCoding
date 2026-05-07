#!/usr/bin/env python3
"""
Interactive CLI client for HuggingFace Model Server
"""

import sys
import os

# Check if dependencies are available
try:
    import requests
except ImportError:
    print("\n" + "="*70)
    print("ERROR: Required dependencies not found!")
    print("="*70)
    print("\nIt looks like you haven't set up the environment yet.")
    print("\nPlease follow these steps:\n")
    print("1. Install client dependencies into the piCoding venv:")
    print("   cd src/piCoding/hfpLLM")
    print("   pip install -r requirements.txt\n")
    print("2. Then start the chat client via piCoding:")
    print("   piCoding startChat\n")
    print("OR activate the piCoding venv and run directly:")
    print("   source env/piCoding/bin/activate")
    print("   python src/piCoding/hfpLLM/client.py")
    print("\n" + "="*70 + "\n")
    sys.exit(1)

import argparse
from typing import Optional
from datetime import datetime


class ChatClient:
    """Client for interacting with the model server"""
    
    def __init__(self, base_url: str = "http://0.0.0.0:5511", session_id: str = "default"):
        self.base_url = base_url.rstrip('/')
        self.session_id = session_id
        self.current_model = None
        
    def check_server(self) -> bool:
        """Check if server is running"""
        try:
            response = requests.get(f"{self.base_url}/", timeout=2)
            return response.status_code == 200
        except requests.exceptions.RequestException:
            return False
    
    def get_server_info(self) -> dict:
        """Get server information"""
        try:
            response = requests.get(f"{self.base_url}/")
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            print(f"Error: {e}")
            return {}
    
    def chat(
        self,
        message: str,
        model_name: Optional[str] = None,
        max_tokens: int = 512,
        temperature: float = 0.7
    ) -> Optional[dict]:
        """Send a chat message"""
        try:
            payload = {
                "session_id": self.session_id,
                "message": message,
                "max_new_tokens": max_tokens,
                "temperature": temperature
            }

            if model_name:
                payload["model_name"] = model_name

            response = requests.post(f"{self.base_url}/chat", json=payload)

            if not response.ok:
                try:
                    detail = response.json().get("detail", f"HTTP {response.status_code}")
                    if isinstance(detail, dict):
                        detail = detail.get("message", str(detail))
                except Exception:
                    detail = f"HTTP {response.status_code}"
                print(f"\n✗ {detail}")
                return None

            return response.json()
        except requests.exceptions.RequestException as e:
            print(f"Error: {e}")
            return None
    
    def switch_model(self, model_name: str) -> bool:
        """Switch to a different model"""
        try:
            payload = {"model_name": model_name, "quantize": True}
            # Large models can take a long time to download; use a generous timeout
            response = requests.post(
                f"{self.base_url}/model/switch", json=payload, timeout=7200
            )

            if response.ok:
                result = response.json()
                self.current_model = result.get("model")
                return True

            # Parse structured error returned by server
            try:
                detail = response.json().get("detail", {})
                if isinstance(detail, dict):
                    print(f"  Reason: {detail.get('error', 'unknown error')}")
                    fallback = detail.get("fallback_model")
                    if fallback:
                        print(f"  Rolled back to: {fallback}")
                        self.current_model = fallback
                    else:
                        print("  ⚠ No model is currently loaded on the server.")
                        self.current_model = None
                else:
                    print(f"  {detail}")
            except Exception:
                print(f"  HTTP {response.status_code}")
            return False
        except requests.exceptions.RequestException as e:
            print(f"Error switching model: {e}")
            return False
    
    def get_available_models(self) -> list:
        """Get list of available models"""
        try:
            response = requests.get(f"{self.base_url}/model/available")
            response.raise_for_status()
            return response.json().get("available_models", [])
        except requests.exceptions.RequestException as e:
            print(f"Error: {e}")
            return []
    
    def get_current_model(self) -> Optional[str]:
        """Get currently loaded model"""
        try:
            response = requests.get(f"{self.base_url}/model/current")
            response.raise_for_status()
            return response.json().get("model")
        except requests.exceptions.RequestException as e:
            print(f"Error: {e}")
            return None
    
    def list_sessions(self) -> list:
        """List all active sessions"""
        try:
            response = requests.get(f"{self.base_url}/sessions")
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            print(f"Error: {e}")
            return []
    
    def get_session_history(self) -> Optional[dict]:
        """Get history for current session"""
        try:
            response = requests.get(f"{self.base_url}/sessions/{self.session_id}")
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            if "404" in str(e):
                return None
            print(f"Error: {e}")
            return None
    
    def clear_session(self) -> bool:
        """Clear current session history"""
        try:
            response = requests.post(f"{self.base_url}/sessions/{self.session_id}/clear")
            response.raise_for_status()
            return True
        except requests.exceptions.RequestException as e:
            print(f"Error: {e}")
            return False
    
    def delete_session(self) -> bool:
        """Delete current session"""
        try:
            response = requests.delete(f"{self.base_url}/sessions/{self.session_id}")
            response.raise_for_status()
            return True
        except requests.exceptions.RequestException as e:
            print(f"Error: {e}")
            return False
    
    def toggle_kv_cache(self, enabled: bool) -> Optional[dict]:
        """Enable or disable KV cache for current session"""
        try:
            response = requests.post(
                f"{self.base_url}/sessions/{self.session_id}/kvcache",
                params={"enabled": enabled}
            )
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            print(f"Error: {e}")
            return None


def print_banner():
    """Print welcome banner"""
    print("\n" + "="*70)
    print(" 🤗  HuggingFace Model Server - Interactive Chat Client")
    print("="*70)


def print_help():
    """Print help message"""
    print("\nAvailable commands:")
    print("  /help                 - Show this help message")
    print("  /model                - Show current model")
    print("  /models               - List available models")
    print("  /switch <model_name>  - Switch to a different model")
    print("  /kvcache <on|off>     - Enable/disable KV cache for faster responses")
    print("  /history              - Show conversation history")
    print("  /clear                - Clear conversation history")
    print("  /sessions             - List all active sessions")
    print("  /info                 - Show server information")
    print("  /quit or /exit        - Exit the client")
    print("\nTo chat, just type your message and press Enter!")


def format_message(role: str, content: str, model: Optional[str] = None, kv_cache_used: bool = False) -> str:
    """Format a message for display"""
    timestamp = datetime.now().strftime("%H:%M:%S")
    
    if role == "user":
        return f"\n[{timestamp}] You: {content}"
    elif role == "assistant":
        model_str = f" ({model})" if model else ""
        cache_str = " ⚡" if kv_cache_used else ""
        return f"\n[{timestamp}] Assistant{model_str}{cache_str}: {content}"
    else:
        return f"\n[{timestamp}] {role}: {content}"


def interactive_mode(client: ChatClient):
    """Run interactive chat mode"""
    print_banner()
    
    # Check server
    if not client.check_server():
        print("\n❌ Error: Server is not running!")
        print("Please start the server first with: python server.py")
        return
    
    # Get server info
    info = client.get_server_info()
    current_model = info.get("current_model", "unknown")
    device = info.get("device", "unknown")
    
    print(f"\n✓ Connected to server")
    print(f"✓ Current model: {current_model}")
    print(f"✓ Device: {device}")
    print(f"✓ Session ID: {client.session_id}")
    print("\nType /help for available commands")
    print("="*70 + "\n")
    
    while True:
        try:
            user_input = input("You: ").strip()
            
            if not user_input:
                continue
            
            # Handle commands
            if user_input.startswith('/'):
                parts = user_input.split(maxsplit=1)
                command = parts[0].lower()
                arg = parts[1] if len(parts) > 1 else None
                
                if command in ['/quit', '/exit']:
                    print("\nGoodbye! 👋\n")
                    break
                
                elif command == '/help':
                    print_help()
                
                elif command == '/model':
                    model = client.get_current_model()
                    print(f"\nCurrent model: {model}")
                
                elif command == '/models':
                    models = client.get_available_models()
                    print("\nAvailable models:")
                    for i, model in enumerate(models, 1):
                        print(f"  {i}. {model}")
                
                elif command == '/switch':
                    if not arg:
                        print("Usage: /switch <model_name>")
                    else:
                        print(f"\nSwitching to {arg}...")
                        if client.switch_model(arg):
                            print(f"✓ Successfully switched to {arg}")
                        else:
                            print(f"✗ Failed to switch to {arg}")
                            if client.current_model:
                                print(f"  Continuing with: {client.current_model}")
                            else:
                                print("  ⚠ No model available — chat will fail until a model is loaded.")
                
                elif command == '/history':
                    history = client.get_session_history()
                    if not history or not history.get('messages'):
                        print("\nNo conversation history yet.")
                    else:
                        print(f"\nConversation history ({history['message_count']} messages):")
                        print("-" * 70)
                        for msg in history['messages']:
                            role = msg['role'].capitalize()
                            content = msg['content']
                            print(f"\n{role}: {content}")
                        print("-" * 70)
                
                elif command == '/clear':
                    if client.clear_session():
                        print("\n✓ Conversation history cleared")
                    else:
                        print("\n✗ Failed to clear history")
                
                elif command == '/kvcache':
                    if not arg:
                        print("Usage: /kvcache <on|off>")
                        print("\nKV Cache speeds up longer conversations by reusing computed attention.")
                        print("Benefits: 5-10x faster after first few messages")
                        print("Note: Cache is cleared when switching models")
                    else:
                        arg_lower = arg.lower()
                        if arg_lower in ['on', 'enable', 'true', '1']:
                            result = client.toggle_kv_cache(True)
                            if result:
                                print("\n✓ KV cache enabled")
                                print("  Future messages will be faster!")
                            else:
                                print("\n✗ Failed to enable KV cache")
                        elif arg_lower in ['off', 'disable', 'false', '0']:
                            result = client.toggle_kv_cache(False)
                            if result:
                                print("\n✓ KV cache disabled")
                            else:
                                print("\n✗ Failed to disable KV cache")
                        else:
                            print("\nInvalid argument. Use: /kvcache on  or  /kvcache off")
                
                elif command == '/sessions':
                    sessions = client.list_sessions()
                    if not sessions:
                        print("\nNo active sessions")
                    else:
                        print(f"\nActive sessions ({len(sessions)}):")
                        for session in sessions:
                            print(f"  • {session['session_id']}: "
                                  f"{session['message_count']} messages, "
                                  f"model: {session.get('current_model', 'none')}")
                
                elif command == '/info':
                    info = client.get_server_info()
                    print("\nServer Information:")
                    print(f"  Service: {info.get('service')}")
                    print(f"  Version: {info.get('version')}")
                    print(f"  Current Model: {info.get('current_model')}")
                    print(f"  Device: {info.get('device')}")
                
                else:
                    print(f"\nUnknown command: {command}")
                    print("Type /help for available commands")
                
                continue
            
            # Regular chat message
            print("\nThinking...", end='', flush=True)
            response = client.chat(user_input)
            print("\r" + " "*20 + "\r", end='')  # Clear "Thinking..."
            
            if response:
                print(format_message(
                    "assistant",
                    response['response'],
                    response.get('model_used'),
                    response.get('kv_cache_used', False)
                ))
                # Show KV cache info on first use
                if response.get('kv_cache_used'):
                    print("  (⚡ = KV cache accelerated)")
            else:
                print("\n✗ Failed to get response")
        
        except KeyboardInterrupt:
            print("\n\nInterrupted. Type /quit to exit.\n")
        except EOFError:
            print("\n\nGoodbye! 👋\n")
            break
        except Exception as e:
            print(f"\n✗ Error: {e}")


def single_message_mode(client: ChatClient, message: str, model: Optional[str] = None):
    """Send a single message and exit"""
    if not client.check_server():
        print("Error: Server is not running!")
        sys.exit(1)
    
    response = client.chat(message, model_name=model)
    
    if response:
        print(response['response'])
    else:
        print("Error: Failed to get response", file=sys.stderr)
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="Interactive client for HuggingFace Model Server"
    )
    parser.add_argument(
        "--url",
        default="http://0.0.0.0:5511",
        help="Server URL (default: http://0.0.0.0:5511)"
    )
    parser.add_argument(
        "--session",
        default="default",
        help="Session ID (default: default)"
    )
    parser.add_argument(
        "--message",
        "-m",
        help="Send a single message and exit"
    )
    parser.add_argument(
        "--model",
        help="Model to use for the request"
    )
    
    args = parser.parse_args()
    
    client = ChatClient(base_url=args.url, session_id=args.session)
    
    if args.message:
        single_message_mode(client, args.message, args.model)
    else:
        interactive_mode(client)


if __name__ == "__main__":
    main()
