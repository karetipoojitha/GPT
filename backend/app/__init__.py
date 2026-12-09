"""MoodGPT backend package."""
import os

# Set before any Hugging Face import (LangChain may import transformers too):
# we intentionally run without PyTorch, so silence that notice.
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
