"""Generic text classifier for Hugging Face models exported to ONNX.

Pipeline for one prediction:
    text --(HF tokenizer)--> token ids --(ONNX Runtime)--> logits
         --(softmax or sigmoid)--> probability per label

- softmax: labels are mutually exclusive (sentiment: exactly one of neg/neu/pos)
- sigmoid: multi-label, each label scored independently (GoEmotions emotions)
"""
from __future__ import annotations

import logging
import os
from typing import Literal

# Quieten Hugging Face before importing it: no symlink warning on Windows and
# no "PyTorch was not found" notice (we intentionally run without PyTorch).
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")

import numpy as np
import onnxruntime as ort
from huggingface_hub import hf_hub_download
from transformers import AutoConfig, AutoTokenizer

from app.core.exceptions import AnalysisError, ModelLoadError

logger = logging.getLogger(__name__)

Activation = Literal["softmax", "sigmoid"]

# RoBERTa models accept at most 512 tokens; longer text is truncated.
MAX_TOKENS = 512


def _softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - logits.max()  # subtract max for numerical stability
    exp = np.exp(shifted)
    return exp / exp.sum()


def _sigmoid(logits: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-logits))


class OnnxTextClassifier:
    """Loads a Hugging Face ONNX model once and classifies text with it."""

    def __init__(self, repo_id: str, onnx_file: str, activation: Activation) -> None:
        self.repo_id = repo_id
        self.activation = activation
        try:
            # Downloads on first use, then served from the local HF cache.
            model_path = hf_hub_download(repo_id, onnx_file)
            self.tokenizer = AutoTokenizer.from_pretrained(repo_id)
            config = AutoConfig.from_pretrained(repo_id)
            self.session = ort.InferenceSession(model_path, providers=["CPUExecutionProvider"])
        except Exception as exc:
            raise ModelLoadError(f"Could not load model '{repo_id}': {exc}") from exc

        # id2label maps output index -> label name, e.g. {0: 'negative', ...}
        self.labels: list[str] = [config.id2label[i] for i in range(len(config.id2label))]
        # Only feed inputs the ONNX graph actually declares.
        self._input_names = {inp.name for inp in self.session.get_inputs()}
        logger.info("Loaded model %s (%d labels)", repo_id, len(self.labels))

    def predict(self, text: str) -> dict[str, float]:
        """Return {label: probability} for a single text."""
        try:
            encoded = self.tokenizer(
                text, truncation=True, max_length=MAX_TOKENS, return_tensors="np"
            )
            feeds = {
                name: encoded[name].astype(np.int64)
                for name in ("input_ids", "attention_mask", "token_type_ids")
                if name in self._input_names and name in encoded
            }
            logits = self.session.run(None, feeds)[0][0]
        except Exception as exc:
            # Don't include the user's text in the error: it may be sensitive.
            raise AnalysisError(f"Inference failed for model '{self.repo_id}'") from exc

        probs = _softmax(logits) if self.activation == "softmax" else _sigmoid(logits)
        return {label: float(p) for label, p in zip(self.labels, probs)}
