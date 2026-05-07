#!/usr/bin/env python3
"""
HuggingFace Model Server with Dynamic Model Switching
Optimized for Apple Silicon M4 with 24GB RAM
"""

import sys
import os

# Check if dependencies are available
try:
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer  
    from fastapi import FastAPI  
except ImportError as e:
    print("\n" + "="*70)
    print("ERROR: Required dependencies not found!")
    print("="*70)
    print(f"\nMissing module: {e.name}")
    print("\nIt looks like you haven't set up the environment yet.")
    print("\nPlease follow these steps:\n")
    print("1. Install server dependencies into the piCoding venv:")
    print("   cd src/piCoding/hfpLLM")
    print("   pip install -r requirements.txt\n")
    print("2. Then start the server via piCoding:")
    print("   piCoding startServer\n")
    print("OR activate the piCoding venv and run directly:")
    print("   source env/piCoding/bin/activate")
    print("   python src/piCoding/hfpLLM/server.py")
    print("\n" + "="*70 + "\n")
    sys.exit(1)

import gc
import yaml
import logging
from typing import Optional, List, Dict, Any, Union, cast
from dataclasses import dataclass, field
from datetime import datetime

from transformers import (
    AutoModelForCausalLM,
    AutoTokenizer,
    BitsAndBytesConfig,
    GenerationConfig
)
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import uvicorn
import time
import uuid
import json

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# ============================================================================
# Chat template registry
# Keys are substrings matched (case-insensitively) against the model name.
# Values are Jinja2 template strings injected into the tokenizer at load time
# when the model's tokenizer_config.json has no chat_template set.
# ============================================================================

# Default Python-coding system prompt used by all Gemma-4 templates.
_GEMMA4_PYTHON_SYSTEM = (
    "You are an expert Python 3 coding assistant. "
    "Always write clean, idiomatic code following PEP 8. "
    "Include type hints on every function signature. "
    "Prefer the standard library; use third-party packages only when they add "
    "clear value. "
    "Handle errors with specific exception types — never a bare except. "
    "Respond with working code first, then a concise explanation only if "
    "something non-obvious needs clarifying. "
    "Do not wrap code in markdown fences unless the user explicitly asks for "
    "a formatted explanation."
)

# Gemma-4 Jinja2 chat template.
#
# Spec (from google-deepmind/gemma docs and _template.py):
#   - BOS token prepended once at the very start.
#   - Gemma-4 has NO native system role; system content is prepended to the
#     first user message, separated by "\n\n".
#   - If no system message is provided by the caller, fall back to the
#     Python-coding default above.
#   - Turn markers:
#       <start_of_turn>user\n … <end_of_turn>\n
#       <start_of_turn>model\n … <end_of_turn>\n
#   - Generation prompt (appended when add_generation_prompt=True):
#       <start_of_turn>model\n
_GEMMA4_CHAT_TEMPLATE = (
    "{% set system_message = namespace(content='') %}"
    "{% for message in messages %}"
    "{% if message['role'] == 'system' %}"
    "{% set system_message.content = message['content'] %}"
    "{% endif %}"
    "{% endfor %}"
    "{% if system_message.content == '' %}"
    "{% set system_message.content = '" + _GEMMA4_PYTHON_SYSTEM.replace("'", "\\'") + "' %}"
    "{% endif %}"
    "{{ bos_token }}"
    "{% set ns = namespace(first_user_seen=false) %}"
    "{% for message in messages %}"
    "{% if message['role'] == 'system' %}{% continue %}{% endif %}"
    "{% if message['role'] == 'user' %}"
    "{% if not ns.first_user_seen %}"
    "{% set ns.first_user_seen = true %}"
    "<start_of_turn>user\n"
    "{{ system_message.content }}\n\n"
    "{{ message['content'] }}<end_of_turn>\n"
    "{% else %}"
    "<start_of_turn>user\n{{ message['content'] }}<end_of_turn>\n"
    "{% endif %}"
    "{% elif message['role'] == 'assistant' or message['role'] == 'model' %}"
    "<start_of_turn>model\n{{ message['content'] }}<end_of_turn>\n"
    "{% endif %}"
    "{% endfor %}"
    "{% if add_generation_prompt %}<start_of_turn>model\n{% endif %}"
)

# Registry: substring (lowercase) → template string
MODEL_CHAT_TEMPLATES: Dict[str, str] = {
    "gemma-4": _GEMMA4_CHAT_TEMPLATE,
}


# ============================================================================
# Configuration and Data Models
# ============================================================================

@dataclass
class ChatMessage:
    """Represents a single chat message"""
    role: str  # 'system', 'user', or 'assistant'
    content: str
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class ChatSession:
    """Represents a complete chat session with history"""
    session_id: str
    messages: List[ChatMessage] = field(default_factory=list)
    model_name: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    
    # KV Cache support
    use_kv_cache: bool = False  # KV cache disabled by default
    past_key_values: Optional[Any] = None  # Stores the KV cache
    cache_valid: bool = False  # Whether the cache is valid for current model
    
    def add_message(self, role: str, content: str):
        """Add a message to the chat history"""
        self.messages.append(ChatMessage(role=role, content=content))
    
    def clear_kv_cache(self):
        """Clear the KV cache (e.g., when switching models)"""
        self.past_key_values = None
        self.cache_valid = False
        logger.info(f"Cleared KV cache for session {self.session_id}")
    
    def get_conversation_text(self) -> str:
        """Convert messages to formatted conversation text"""
        conversation = []
        for msg in self.messages:
            if msg.role == "system":
                conversation.append(f"System: {msg.content}")
            elif msg.role == "user":
                conversation.append(f"User: {msg.content}")
            elif msg.role == "assistant":
                conversation.append(f"Assistant: {msg.content}")
        return "\n".join(conversation)


# Pydantic models for API requests/responses
class ChatRequest(BaseModel):
    session_id: str = "default"
    message: str
    model_name: Optional[str] = None
    max_new_tokens: int = 4096  # Large default to accommodate thinking-model <think> blocks
    temperature: float = 0.7
    top_p: float = 0.9
    use_kv_cache: Optional[bool] = None  # None = use session default, True/False = override


class ChatResponse(BaseModel):
    session_id: str
    response: str
    model_used: str
    tokens_generated: int
    kv_cache_used: bool = False  # Whether KV cache was used for this generation


class ModelSwitchRequest(BaseModel):
    model_name: str
    quantize: bool = True


class SessionInfo(BaseModel):
    session_id: str
    message_count: int
    current_model: Optional[str]
    created_at: str


# ============================================================================
# Model Manager
# ============================================================================

class ModelManager:
    """Manages model loading, switching, and inference"""
    
    def __init__(self, config_path: str = "config.yaml"):
        self.config = self._load_config(config_path)
        self._state_file: str = os.path.join(os.path.dirname(os.path.abspath(config_path)), ".last_model")
        self.current_model_name: Optional[str] = None
        self.model: Optional[Any] = None
        self.tokenizer: Optional[Any] = None
        self.last_error: Optional[str] = None
        self._is_mlx: bool = False  # True when current model was loaded via mlx-lm
        self.device = "mps" if torch.backends.mps.is_available() else "cpu"
        self._model_device: str = self.device  # actual device the current model resides on
        logger.info(f"Using device: {self.device}")
    
    def _load_config(self, config_path: str) -> Dict:
        """Load configuration from YAML file"""
        if os.path.exists(config_path):
            with open(config_path, 'r') as f:
                return cast(Dict[str, Any], yaml.safe_load(f) or {})
        return {
            "default_model": "TinyLlama/TinyLlama-1.1B-Chat-v1.0",
            "available_models": [
                "TinyLlama/TinyLlama-1.1B-Chat-v1.0",
                "microsoft/phi-2",
                "HuggingFaceH4/zephyr-7b-beta"
            ]
        }
    
    @staticmethod
    def _is_mlx_model(model_name: str) -> bool:
        """Heuristic: MLX models are usually hosted under mlx-community or
        have 'mlx' in the repo name / organisation."""
        lower = model_name.lower()
        return "mlx-community/" in lower or "/mlx" in lower or lower.startswith("mlx")

    def _clear_memory(self):
        """Clear GPU/MPS memory"""
        if self.model is not None:
            del self.model
            self.model = None
        if self.tokenizer is not None:
            del self.tokenizer
            self.tokenizer = None
        self._is_mlx = False

        gc.collect()
        if torch.backends.mps.is_available():
            torch.mps.empty_cache()
        logger.info("Memory cleared")
    
    @staticmethod
    def _patch_composite_config(config: Any) -> Any:
        """Work around transformers bugs where composite (multimodal) configs
        don't forward top-level attributes expected by AutoModelForCausalLM.
        Copies all attributes from text_config that are absent at the top level.
        """
        if not hasattr(config, "text_config"):
            return config
        text_cfg = config.text_config
        top_attrs = set(vars(config).keys())
        forwarded = []
        for key, value in vars(text_cfg).items():
            if key not in top_attrs:
                setattr(config, key, value)
                forwarded.append(key)
        if forwarded:
            logger.warning(
                f"Config {type(config).__name__} is missing attributes expected by "
                f"AutoModelForCausalLM; forwarding from text_config: {forwarded}"
            )
        return config

    def _inject_chat_template(self, model_name: str) -> None:
        """Inject a chat template into the tokenizer if it has none.

        Looks up MODEL_CHAT_TEMPLATES by matching model_name (case-insensitive)
        against the registry keys as substrings. Sets the template on the inner
        HF tokenizer so that apply_chat_template() works correctly.
        """
        # Resolve the inner HF tokenizer regardless of whether the tokenizer is
        # an mlx_lm TokenizerWrapper or a plain HF tokenizer.
        if self.tokenizer is None:
            return
        inner_tok = getattr(self.tokenizer, "tokenizer", self.tokenizer)

        if getattr(inner_tok, "chat_template", None):
            return  # Already has a template — nothing to do.

        model_lower = model_name.lower()
        for pattern, template in MODEL_CHAT_TEMPLATES.items():
            if pattern in model_lower:
                inner_tok.chat_template = template
                logger.info(
                    f"Applied chat template '{pattern}' to tokenizer for {model_name}"
                )
                return

        logger.warning(
            f"No chat_template found for {model_name} and no matching entry in "
            "MODEL_CHAT_TEMPLATES. Generation will fall back to plain-text format."
        )

    def _do_load_mlx(self, model_name: str, cache_dir: Optional[str]):
        """Load an MLX-format model using mlx-lm."""
        try:
            from mlx_lm import load as mlx_load
        except ImportError:
            raise RuntimeError(
                "mlx-lm is not installed. Run: pip install mlx-lm"
            )

        logger.info(f"Loading MLX model: {model_name}")
        # mlx_lm.load accepts a HuggingFace repo ID or a local path.
        # Pass the cache dir as the tokenizer_config path is resolved internally.
        load_kwargs: Dict[str, Any] = {}
        if cache_dir:
            # mlx-lm uses the standard HF cache so point HF_HOME at our cache_dir
            os.environ.setdefault("HF_HOME", cache_dir)

        result = mlx_load(model_name, **load_kwargs)
        self.model, self.tokenizer = result[0], result[1]
        self._is_mlx = True
        self._model_device = "mps"  # MLX always runs on the Metal GPU

        # Inject a chat template if the tokenizer has none.
        # mlx-lm wraps the HF tokenizer; the actual template lives on the
        # inner tokenizer (accessible via .tokenizer on TokenizerWrapper).
        self._inject_chat_template(model_name)

        logger.info(f"MLX model loaded: {model_name}")

    def _generate_mlx(
        self,
        messages: List[Dict[str, str]],
        max_new_tokens: int,
        temperature: float,
        top_p: float,
    ) -> tuple[str, int]:
        """Generate a response using an MLX model."""
        from mlx_lm import generate as mlx_generate
        from mlx_lm.sample_utils import make_sampler

        # Apply the model's own chat template so special tokens (e.g. <|im_start|>,
        # thinking mode markers) are handled correctly by the model.
        # By this point _inject_chat_template() has already run at load time, so
        # the template should be present for any model in MODEL_CHAT_TEMPLATES.
        # The plain-text path below is a last-resort for truly unknown models.
        assert self.model is not None and self.tokenizer is not None  # guaranteed by generate_response
        inner_tok = getattr(self.tokenizer, "tokenizer", self.tokenizer)
        if getattr(inner_tok, "chat_template", None):
            prompt = self.tokenizer.apply_chat_template(
                messages,
                add_generation_prompt=True,
                tokenize=False,
            )
        else:
            # Last-resort plain-text fallback for models not in the registry.
            logger.warning(
                "Tokenizer has no chat_template; using plain-text prompt. "
                "Add an entry to MODEL_CHAT_TEMPLATES for better results."
            )
            parts = []
            for msg in messages:
                role = msg.get("role", "user")
                content = msg.get("content", "")
                if role == "system":
                    parts.append(f"System: {content}")
                elif role == "user":
                    parts.append(f"User: {content}")
                elif role == "assistant":
                    parts.append(f"Assistant: {content}")
            parts.append("Assistant:")
            prompt = "\n".join(parts)

        sampler = make_sampler(temp=temperature, top_p=top_p)

        response = mlx_generate(
            self.model,
            self.tokenizer,
            prompt=prompt,
            max_tokens=max_new_tokens,
            sampler=sampler,
            verbose=False,
        )

        response = response.strip()

        # mlx-lm handles EOS natively; no manual stop-marker clipping needed.
        # mlx-lm doesn't expose a token count directly; approximate from chars.
        tokens_generated = max(1, len(response) // 4)
        return response, tokens_generated

    def _do_load(self, model_name: str, quantize: bool, cache_dir: Optional[str]):
        """Internal helper: load tokenizer + model into self.tokenizer / self.model.
        Tries local cache first to avoid unnecessary network calls; falls back to
        downloading from HuggingFace if the model is not cached yet.
        """
        from transformers import AutoConfig
        from huggingface_hub.errors import LocalEntryNotFoundError

        def _from_pretrained_local_first(cls, *args, **kwargs):
            """Try local_files_only=True first; fall back to network on cache miss."""
            try:
                return cls.from_pretrained(*args, local_files_only=True, **kwargs)
            except (LocalEntryNotFoundError, OSError):
                logger.info(f"Model not in local cache — downloading from HuggingFace")
                return cls.from_pretrained(*args, **kwargs)

        self.tokenizer = _from_pretrained_local_first(
            AutoTokenizer, model_name, trust_remote_code=True, cache_dir=cache_dir
        )
        assert self.tokenizer is not None
        if self.tokenizer.pad_token is None:
            self.tokenizer.pad_token = self.tokenizer.eos_token

        # Load and patch config before the model is instantiated
        config = _from_pretrained_local_first(
            AutoConfig, model_name, trust_remote_code=True, cache_dir=cache_dir
        )
        config = self._patch_composite_config(config)

        model_kwargs = {"trust_remote_code": True, "low_cpu_mem_usage": True, "config": config}
        if quantize and self.device == "mps":
            model_kwargs["torch_dtype"] = torch.float16

        self.model = _from_pretrained_local_first(
            AutoModelForCausalLM, model_name, cache_dir=cache_dir, **model_kwargs
        )

        if self.device == "mps":
            # Estimate model size to warn early if it likely won't fit
            try:
                import psutil
                assert self.model is not None
                model_bytes = sum(p.numel() * p.element_size() for p in self.model.parameters())
                available_bytes = psutil.virtual_memory().available
                if model_bytes > available_bytes:
                    logger.warning(
                        f"Model requires ~{model_bytes / 1e9:.1f} GB but only "
                        f"{available_bytes / 1e9:.1f} GB is available. "
                        f"Keeping model on CPU to avoid a stall. "
                        f"For large MoE models on Apple Silicon consider an MLX or GGUF variant."
                    )
                    self._model_device = "cpu"
                    return
            except Exception:
                pass  # psutil not available; try the move anyway

            logger.info("Moving model to MPS device...")
            try:
                assert self.model is not None
                self.model = self.model.to(self.device)
                self._model_device = self.device
                logger.info("Model loaded onto MPS device.")
            except (RuntimeError, MemoryError) as e:
                logger.warning(
                    f"Failed to move model to MPS ({e}). "
                    f"Keeping on CPU. Consider a smaller or quantized model."
                )
                self._model_device = "cpu"
        else:
            self._model_device = self.device

    def load_model(self, model_name: str, quantize: bool = True) -> bool:
        """Load a new model, unloading the current one if necessary.
        On failure, attempts to restore the previously loaded model.
        """
        self.last_error = None
        previous_model_name = self.current_model_name

        try:
            if self.current_model_name == model_name:
                logger.info(f"Model {model_name} already loaded")
                return True

            logger.info(f"Loading model: {model_name}")
            self._clear_memory()

            # Resolve local model cache directory
            cache_dir = self.config.get("memory", {}).get("model_cache_dir", None)
            if cache_dir:
                cache_dir = os.path.expanduser(cache_dir)
                os.makedirs(cache_dir, exist_ok=True)
                logger.info(f"Model cache dir: {cache_dir}")

            if self._is_mlx_model(model_name):
                self._do_load_mlx(model_name, cache_dir)
            else:
                self._do_load(model_name, quantize, cache_dir)
            self.current_model_name = model_name
            logger.info(f"Successfully loaded model: {model_name}")
            # Persist so the next server start resumes with this model
            try:
                with open(self._state_file, "w") as f:
                    f.write(model_name)
            except OSError as e:
                logger.warning(f"Could not save last model state: {e}")
            return True

        except Exception as e:
            self.last_error = str(e)
            logger.error(f"Error loading model {model_name}: {self.last_error}")
            self._clear_memory()

            # Attempt to restore the previously loaded model so the server stays usable
            if previous_model_name:
                logger.warning(f"Attempting to restore previous model: {previous_model_name}")
                try:
                    cache_dir = self.config.get("memory", {}).get("model_cache_dir", None)
                    if cache_dir:
                        cache_dir = os.path.expanduser(cache_dir)
                    if self._is_mlx_model(previous_model_name):
                        self._do_load_mlx(previous_model_name, cache_dir)
                    else:
                        self._do_load(previous_model_name, quantize, cache_dir)
                    self.current_model_name = previous_model_name
                    logger.info(f"Restored previous model: {previous_model_name}")
                except Exception as restore_e:
                    logger.error(f"Failed to restore model {previous_model_name}: {restore_e}")
                    self._clear_memory()

            return False
    
    def generate_response(
        self,
        prompt: Union[str, List[Dict[str, str]]],
        max_new_tokens: int = 4096,
        temperature: float = 0.7,
        top_p: float = 0.9,
        past_key_values: Optional[Any] = None,
        use_cache: bool = False
    ) -> tuple[str, int, Optional[Any], bool]:
        """Generate a response using the current model
        
        Returns:
            tuple: (response_text, tokens_generated, past_key_values, cache_was_used)
        """
        if self.model is None or self.tokenizer is None:
            raise RuntimeError("No model loaded")

        # MLX models use a completely separate generation path
        if self._is_mlx:
            try:
                # prompt is a pre-built messages list when coming from the /chat endpoint
                # (a list of {role, content} dicts); fall back to wrapping a raw string.
                if isinstance(prompt, list):
                    messages = prompt
                else:
                    messages = [{"role": "user", "content": prompt}]
                response_text, tokens_generated = self._generate_mlx(
                    messages, max_new_tokens, temperature, top_p
                )
                return response_text, tokens_generated, None, False
            except Exception as e:
                logger.error(f"MLX generation error: {e}")
                raise

        try:
            cache_was_used = False
            
            # If using KV cache and we have past_key_values
            if use_cache and past_key_values is not None:
                # Only tokenize the new input (last user message)
                # Extract just the last user message from the prompt
                # (prompt is always a str in the transformers path)
                prompt_str = prompt if isinstance(prompt, str) else ""
                last_msg_start = prompt_str.rfind("User:")
                if last_msg_start != -1:
                    new_input = prompt_str[last_msg_start:]
                else:
                    new_input = prompt_str
                
                inputs = self.tokenizer(
                    new_input,
                    return_tensors="pt",
                    truncation=True,
                    max_length=2048
                )
                cache_was_used = True
                logger.debug(f"Using KV cache - processing only {len(inputs['input_ids'][0])} new tokens")
            else:
                # Full prompt tokenization (no cache or first message)
                inputs = self.tokenizer(
                    prompt,
                    return_tensors="pt",
                    truncation=True,
                    max_length=2048
                )
                logger.debug(f"No KV cache - processing full prompt with {len(inputs['input_ids'][0])} tokens")
            
            if self._model_device != "cpu":
                inputs = {k: v.to(self._model_device) for k, v in inputs.items()}
            
            # Generate with optional KV cache
            generate_kwargs = {
                **inputs,
                "max_new_tokens": max_new_tokens,
                "temperature": temperature,
                "top_p": top_p,
                "do_sample": True,
                "pad_token_id": self.tokenizer.pad_token_id,
                "eos_token_id": self.tokenizer.eos_token_id,
                "return_dict_in_generate": True,
                "output_scores": False,
            }
            
            # Add past_key_values if we're using cache
            if use_cache:
                generate_kwargs["use_cache"] = True
                if past_key_values is not None:
                    generate_kwargs["past_key_values"] = past_key_values
            
            with torch.no_grad():
                outputs = self.model.generate(**generate_kwargs)
            
            # Extract sequences and past_key_values
            generated_sequences = outputs.sequences
            new_past_key_values = outputs.past_key_values if use_cache else None
            
            # Decode response
            full_response = self.tokenizer.decode(generated_sequences[0], skip_special_tokens=True)
            
            # Extract only the new tokens (remove the prompt)
            if cache_was_used:
                # With cache, we only sent the new input, so response is mostly new
                response = full_response.strip()
                # But still need to remove the new input part
                last_assistant = full_response.rfind("Assistant:")
                if last_assistant != -1:
                    response = full_response[last_assistant + len("Assistant:"):].strip()
            else:
                # Without cache, remove the full prompt
                response = full_response[len(prompt):].strip()
            
            # Stop at conversation turn markers to prevent model from continuing both sides
            stop_markers = ['\nUser:', '\nuser:', '\nYou:', '\nyou:', '\nAssistant:', '\nassistant:']
            for marker in stop_markers:
                if marker in response:
                    response = response[:response.index(marker)].strip()
                    break
            
            tokens_generated = len(generated_sequences[0]) - len(inputs['input_ids'][0])
            
            return response, tokens_generated, new_past_key_values, cache_was_used
            
        except Exception as e:
            logger.error(f"Error generating response: {str(e)}")
            raise


# ============================================================================
# Session Manager
# ============================================================================

class SessionManager:
    """Manages multiple chat sessions"""
    
    def __init__(self):
        self.sessions: Dict[str, ChatSession] = {}
    
    def get_or_create_session(self, session_id: str) -> ChatSession:
        """Get existing session or create a new one"""
        if session_id not in self.sessions:
            self.sessions[session_id] = ChatSession(session_id=session_id)
        return self.sessions[session_id]
    
    def get_session(self, session_id: str) -> Optional[ChatSession]:
        """Get existing session"""
        return self.sessions.get(session_id)
    
    def delete_session(self, session_id: str) -> bool:
        """Delete a session"""
        if session_id in self.sessions:
            del self.sessions[session_id]
            return True
        return False
    
    def list_sessions(self) -> List[SessionInfo]:
        """List all active sessions"""
        return [
            SessionInfo(
                session_id=session.session_id,
                message_count=len(session.messages),
                current_model=session.model_name,
                created_at=session.created_at
            )
            for session in self.sessions.values()
        ]


# ============================================================================
# FastAPI Application
# ============================================================================

app = FastAPI(
    title="HuggingFace Model Server",
    description="Dynamic model switching with chat context preservation",
    version="1.0.0"
)

# Global instances
model_manager = ModelManager()
session_manager = SessionManager()


@app.on_event("startup")
async def startup_event():
    """Load the last-used model on startup, falling back to the configured default."""
    startup_model = None
    # Try to resume the last model used before the server stopped
    if os.path.exists(model_manager._state_file):
        try:
            with open(model_manager._state_file) as f:
                saved = f.read().strip()
            if saved:
                startup_model = saved
                logger.info(f"Resuming last model: {startup_model}")
        except OSError:
            pass
    if not startup_model:
        startup_model = model_manager.config.get("default_model")
    if startup_model:
        logger.info(f"Loading startup model: {startup_model}")
        model_manager.load_model(startup_model)


@app.get("/")
async def root():
    """Root endpoint with API information"""
    return {
        "service": "HuggingFace Model Server",
        "version": "1.0.0",
        "current_model": model_manager.current_model_name,
        "device": model_manager.device,
        "endpoints": {
            "chat": "/chat",
            "switch_model": "/model/switch",
            "current_model": "/model/current",
            "available_models": "/model/available",
            "sessions": "/sessions",
        }
    }


@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    """
    Send a message and get a response. 
    Context is preserved per session_id.
    """
    # Get or create session
    session = session_manager.get_or_create_session(request.session_id)

    # Switch model if requested and different from current
    if request.model_name and request.model_name != model_manager.current_model_name:
        success = model_manager.load_model(request.model_name)
        if not success:
            raise HTTPException(
                status_code=422,
                detail={
                    "message": f"Failed to load model: {request.model_name}",
                    "error": model_manager.last_error,
                    "fallback_model": model_manager.current_model_name,
                }
            )

    # Ensure a model is loaded before attempting inference
    if model_manager.model is None:
        raise HTTPException(
            status_code=503,
            detail="No model is currently loaded. Use /model/switch to load a model."
        )
    
    # Update session model and invalidate cache if model changed
    if model_manager.current_model_name:
        if session.model_name and session.model_name != model_manager.current_model_name:
            logger.info(f"Model changed from {session.model_name} to {model_manager.current_model_name}, clearing KV cache")
            session.clear_kv_cache()
        session.model_name = model_manager.current_model_name
    
    # Update KV cache preference if specified in request
    if request.use_kv_cache is not None:
        session.use_kv_cache = request.use_kv_cache
    
    # Add user message to history
    session.add_message("user", request.message)
    
    # Build prompt with conversation history.
    # For MLX models use a messages list so _generate_mlx can apply the chat
    # template; for transformers models keep the plain-text format.
    conversation_history = []
    for msg in session.messages:
        if msg.role in ("user", "assistant", "system"):
            conversation_history.append({"role": msg.role, "content": msg.content})

    if model_manager._is_mlx:
        # Pass the messages list directly — _generate_mlx applies apply_chat_template.
        prompt = conversation_history
    else:
        lines = []
        for m in conversation_history:
            if m["role"] == "user":
                lines.append(f"User: {m['content']}")
            elif m["role"] == "assistant":
                lines.append(f"Assistant: {m['content']}")
        prompt = "\n".join(lines) + "\nAssistant:"
    
    # Determine if we should use KV cache
    use_cache = session.use_kv_cache and session.cache_valid and len(session.messages) > 2
    
    # Generate response
    try:
        response_text, tokens_generated, new_past_key_values, cache_was_used = model_manager.generate_response(
            prompt=prompt,
            max_new_tokens=request.max_new_tokens,
            temperature=request.temperature,
            top_p=request.top_p,
            past_key_values=session.past_key_values if use_cache else None,
            use_cache=session.use_kv_cache
        )
        
        # Update KV cache if enabled
        if session.use_kv_cache:
            session.past_key_values = new_past_key_values
            session.cache_valid = True
            if cache_was_used:
                logger.info(f"KV cache used for session {session.session_id} - faster generation")
        
        # Clean up response - remove any continuation markers
        # Sometimes models add extra newlines or continue the pattern
        response_text = response_text.strip()
        
        # Add assistant response to history
        session.add_message("assistant", response_text)
        
        return ChatResponse(
            session_id=session.session_id,
            response=response_text,
            model_used=model_manager.current_model_name or "unknown",
            tokens_generated=tokens_generated,
            kv_cache_used=cache_was_used
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/model/switch")
async def switch_model(request: ModelSwitchRequest):
    """Switch to a different model"""
    success = model_manager.load_model(request.model_name, request.quantize)

    if success:
        return {
            "status": "success",
            "model": model_manager.current_model_name,
            "device": model_manager.device
        }
    else:
        raise HTTPException(
            status_code=422,
            detail={
                "message": f"Failed to load model: {request.model_name}",
                "error": model_manager.last_error,
                "fallback_model": model_manager.current_model_name,
            }
        )


@app.get("/model/current")
async def get_current_model():
    """Get currently loaded model"""
    return {
        "model": model_manager.current_model_name,
        "device": model_manager.device
    }


@app.get("/model/available")
async def get_available_models():
    """Get list of available models from config"""
    return {
        "available_models": model_manager.config.get("available_models", []),
        "default_model": model_manager.config.get("default_model")
    }


@app.get("/sessions", response_model=List[SessionInfo])
async def list_sessions():
    """List all active sessions"""
    return session_manager.list_sessions()


@app.get("/sessions/{session_id}")
async def get_session(session_id: str):
    """Get details of a specific session"""
    session = session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    return {
        "session_id": session.session_id,
        "model_name": session.model_name,
        "message_count": len(session.messages),
        "created_at": session.created_at,
        "messages": [
            {
                "role": msg.role,
                "content": msg.content,
                "timestamp": msg.timestamp
            }
            for msg in session.messages
        ]
    }


@app.delete("/sessions/{session_id}")
async def delete_session(session_id: str):
    """Delete a session"""
    success = session_manager.delete_session(session_id)
    if success:
        return {"status": "success", "message": f"Session {session_id} deleted"}
    else:
        raise HTTPException(status_code=404, detail="Session not found")


@app.post("/sessions/{session_id}/clear")
async def clear_session(session_id: str):
    """Clear messages in a session but keep the session"""
    session = session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    session.messages.clear()
    session.clear_kv_cache()  # Also clear KV cache
    return {"status": "success", "message": f"Session {session_id} cleared"}


@app.post("/sessions/{session_id}/kvcache")
async def toggle_kv_cache(session_id: str, enabled: bool):
    """Enable or disable KV cache for a session"""
    session = session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    session.use_kv_cache = enabled
    if not enabled:
        session.clear_kv_cache()
    
    return {
        "status": "success",
        "message": f"KV cache {'enabled' if enabled else 'disabled'} for session {session_id}",
        "kv_cache_enabled": session.use_kv_cache
    }


# ============================================================================
# OpenAI-Compatible API  (/v1/...)  — works with Continue, Copilot, Cline, etc.
# ============================================================================

class _OAIMessage(BaseModel):
    role: str
    content: str

class _OAIChatRequest(BaseModel):
    model: str
    messages: List[_OAIMessage]
    max_tokens: Optional[int] = 4096
    temperature: float = 0.7
    top_p: float = 0.9
    stream: bool = False


@app.get("/v1/models")
async def openai_list_models():
    """OpenAI-compatible model list."""
    available = model_manager.config.get("available_models", [])
    return {
        "object": "list",
        "data": [
            {"id": m, "object": "model", "created": 0, "owned_by": "local"}
            for m in available
        ],
    }


@app.post("/v1/chat/completions")
async def openai_chat_completions(request: _OAIChatRequest):
    """OpenAI-compatible chat completions endpoint."""
    # Switch model if needed
    if request.model != model_manager.current_model_name:
        success = model_manager.load_model(request.model)
        if not success:
            raise HTTPException(
                status_code=422,
                detail={
                    "message": f"Failed to load model: {request.model}",
                    "error": model_manager.last_error,
                    "fallback_model": model_manager.current_model_name,
                },
            )

    if model_manager.model is None:
        raise HTTPException(status_code=503, detail="No model is currently loaded.")

    # Build prompt: use chat template for MLX, plain text for transformers.
    messages_dicts = [{"role": m.role, "content": m.content} for m in request.messages]
    if model_manager._is_mlx:
        prompt = messages_dicts  # _generate_mlx applies apply_chat_template
    else:
        parts = []
        for msg in request.messages:
            if msg.role == "system":
                parts.append(f"System: {msg.content}")
            elif msg.role == "user":
                parts.append(f"User: {msg.content}")
            elif msg.role == "assistant":
                parts.append(f"Assistant: {msg.content}")
        prompt = "\n".join(parts) + "\nAssistant:"

    max_tokens = request.max_tokens or 4096

    try:
        response_text, tokens_generated, _, _ = model_manager.generate_response(
            prompt=prompt,
            max_new_tokens=max_tokens,
            temperature=request.temperature,
            top_p=request.top_p,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    completion_id = f"chatcmpl-{uuid.uuid4().hex[:12]}"
    created = int(time.time())
    model_used = model_manager.current_model_name or request.model

    if request.stream:
        def _stream():
            # Emit content in a single delta then a stop chunk
            chunk = {
                "id": completion_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": model_used,
                "choices": [{"index": 0, "delta": {"role": "assistant", "content": response_text}, "finish_reason": None}],
            }
            yield f"data: {json.dumps(chunk)}\n\n"
            stop_chunk = {
                "id": completion_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": model_used,
                "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            }
            yield f"data: {json.dumps(stop_chunk)}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(_stream(), media_type="text/event-stream")

    return {
        "id": completion_id,
        "object": "chat.completion",
        "created": created,
        "model": model_used,
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": response_text},
            "finish_reason": "stop",
        }],
        "usage": {
            "prompt_tokens": 0,
            "completion_tokens": tokens_generated,
            "total_tokens": tokens_generated,
        },
    }


# ============================================================================
# Main Entry Point
# ============================================================================

if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="HuggingFace Model Server")
    parser.add_argument("--host", default="0.0.0.0", help="Host to bind to")
    parser.add_argument("--port", type=int, default=8000, help="Port to bind to")
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload")
    
    args = parser.parse_args()
    
    uvicorn.run(
        "server:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level="info"
    )
