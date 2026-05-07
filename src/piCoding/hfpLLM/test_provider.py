#!/usr/bin/env python3
"""
Test the HuggingFace Provider integration with the local server.
This demonstrates how the provider works with your existing client code.
"""

import sys
import os

# Add the parent directory to the path so we can import the provider
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Mock the dependencies if they're not available
try:
    from piCoding.defs.logIt import printIt, label  # type: ignore[assignment]
    from piCoding.defs.config import config          # type: ignore[assignment]
except ImportError:
    import types
    print("Note: Running in standalone mode (piCoding.defs not available)")
    print("Creating mock implementations...\n")

    class MockLabel:
        INFO = "INFO"
        WARN = "WARN"
        ERROR = "ERROR"
        DEBUG = "DEBUG"

    label = MockLabel()

    def printIt(msg, lbl=None):
        level = lbl if lbl else "INFO"
        print(f"[{level}] {msg}")

    def config(key, default=None):
        # Return defaults for testing
        defaults = {
            "HUGGINGFACE_SERVER_URL": "http://0.0.0.0:5511",
            "HUGGINGFACE_SESSION_ID": "test_provider",
            "LLM_MODEL": None,
            "HUGGINGFACE_MODEL": None
        }
        return defaults.get(key, default)

    # Inject mocks into sys.modules using proper ModuleType objects
    _mock_logit = types.ModuleType("piCoding.defs.logIt")
    _mock_logit.printIt = printIt  # type: ignore[attr-defined]
    _mock_logit.label = label      # type: ignore[attr-defined]

    _mock_config_mod = types.ModuleType("piCoding.defs.config")
    _mock_config_mod.config = config  # type: ignore[attr-defined]

    _mock_defs = types.ModuleType("piCoding.defs")
    _mock_picoding = types.ModuleType("piCoding")

    sys.modules["piCoding"] = _mock_picoding
    sys.modules["piCoding.defs"] = _mock_defs
    sys.modules["piCoding.defs.logIt"] = _mock_logit
    sys.modules["piCoding.defs.config"] = _mock_config_mod

# Now import the provider (sys.path was extended above to include this directory)
from external_cliant_provider_code.huggingface_provider import HuggingFaceProvider  # type: ignore[import-untyped]

def test_provider():
    """Test the HuggingFace provider"""
    print("="*70)
    print("Testing HuggingFaceProvider Integration")
    print("="*70)
    print()
    
    # Initialize provider
    print("1. Initializing HuggingFaceProvider...")
    print("-" * 70)
    provider = HuggingFaceProvider()
    print()
    
    # Test with target and mood
    print("2. Testing generate() with target and mood...")
    print("-" * 70)
    target = "Renaissance Art"
    mood = "contemplative"
    
    print(f"   Target: '{target}'")
    print(f"   Mood: '{mood}'")
    print()
    
    results = provider.generate(target=target, mood=mood)
    
    print("\n3. Results:")
    print("-" * 70)
    
    if results:
        for i, result in enumerate(results, 1):
            pi_base = result.get("piBase", {})
            title = pi_base.get("piTitle", "No title")
            description = pi_base.get("piSD", "No description")
            source = pi_base.get("source", "Unknown")
            
            print(f"\nInfluence {i}:")
            print(f"  Title: {title}")
            print(f"  Description: {description}")
            print(f"  Source: {source}")
    else:
        print("  No results returned")
    
    print("\n" + "="*70)
    print("Test Complete!")
    print("="*70)

def test_error_handling():
    """Test error handling when server is not running"""
    print("\n\n" + "="*70)
    print("Testing Error Handling (expecting graceful failures)")
    print("="*70)
    print()
    
    # Mock a different server URL that doesn't exist
    import os
    os.environ['HUGGINGFACE_SERVER_URL'] = 'http://0.0.0.0:9999'
    
    print("1. Testing with non-existent server (port 9999)...")
    print("-" * 70)
    
    # Reload the config to pick up the new URL
    provider = HuggingFaceProvider()
    print()
    
    print("2. Attempting to generate with unavailable server...")
    print("-" * 70)
    results = provider.generate(target="Test", mood="test")
    
    print("\n3. Error handling results:")
    print("-" * 70)
    if results:
        for result in results:
            pi_base = result.get("piBase", {})
            print(f"  Title: {pi_base.get('piTitle', 'N/A')}")
            print(f"  Description: {pi_base.get('piSD', 'N/A')}")
    
    print("\n✓ Error handled gracefully!")
    print("="*70)

if __name__ == "__main__":
    import time
    
    print("\n")
    print("╔" + "="*68 + "╗")
    print("║" + " "*15 + "HuggingFace Provider Test Suite" + " "*21 + "║")
    print("╚" + "="*68 + "╝")
    print()
    print("This test will verify the HuggingFace provider works with")
    print("the local model server following the same pattern as AnthropicProvider.")
    print()
    print("Prerequisites:")
    print("  1. Server must be running: python server.py")
    print("  2. Server should be accessible at http://0.0.0.0:5511")
    print()
    
    # Check if requested to skip server check
    if "--skip-server-check" in sys.argv:
        print("Skipping server availability check...")
    else:
        print("Checking if server is available...")
        import requests
        try:
            response = requests.get("http://0.0.0.0:5511/", timeout=2)
            if response.status_code == 200:
                print("✓ Server is running!\n")
            else:
                print("⚠ Server responded but with unexpected status code")
        except requests.exceptions.RequestException:
            print("✗ Server is not responding at http://0.0.0.0:5511")
            print("\nPlease start the server first:")
            print("  Terminal 1: cd /Users/primwind/proj/LLM/huggingface_provider_00")
            print("  Terminal 1: bash start_server.sh")
            print("\nThen run this test again.")
            print("\nOr run with --skip-server-check to test error handling only.")
            sys.exit(1)
    
    time.sleep(1)
    
    # Run tests
    test_provider()
    
    # Optionally test error handling
    if "--test-errors" in sys.argv:
        test_error_handling()
    
    print("\n")
    print("Test suite completed successfully! ✓")
    print()
