"""Phase 1 environment check.

Confirms every required library imports and prints its version, and checks
that configuration loads. Run from the backend folder:

    python scripts/verify_setup.py
"""
import importlib
import os
import sys
from pathlib import Path

os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")

# Make `app` importable when run as a script.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

PACKAGES = [
    ("fastapi", "Web API framework"),
    ("uvicorn", "ASGI server"),
    ("pydantic", "Data validation"),
    ("pydantic_settings", "Env-based settings"),
    ("sqlalchemy", "SQLite ORM"),
    ("langchain", "LLM orchestration"),
    ("langchain_core", "LangChain core abstractions"),
    ("langchain_openai", "Azure OpenAI integration"),
    ("openai", "OpenAI / Azure SDK"),
    ("transformers", "HF tokenizers & model configs"),
    ("huggingface_hub", "Model downloads from the HF Hub"),
    ("onnxruntime", "Runs the ONNX models (replaces PyTorch)"),
    ("numpy", "Numeric arrays"),
    ("dotenv", ".env loader"),
]


def main() -> int:
    print(f"Python {sys.version.split()[0]}\n")
    failures = 0
    for module, purpose in PACKAGES:
        try:
            mod = importlib.import_module(module)
            version = getattr(mod, "__version__", "installed")
            print(f"  [OK]   {module:<18} {version:<14} {purpose}")
        except Exception as exc:  # noqa: BLE001 - report any import problem
            failures += 1
            print(f"  [FAIL] {module:<18} {'-':<14} {exc}")

    print()
    from app.core.config import get_settings

    settings = get_settings()
    print(f"  Settings loaded: app={settings.app_name}, env={settings.app_env}")
    print(f"  Azure OpenAI configured: {settings.azure_openai_configured}")
    # Demonstrates SecretStr: the key never prints in plain text.
    print(f"  Azure key (masked): {settings.azure_openai_api_key!r}")

    print("\nAll packages OK." if not failures else f"\n{failures} package(s) failed.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
