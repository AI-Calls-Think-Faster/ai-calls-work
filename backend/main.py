"""Run from the repository root with python -m backend.main."""
from pathlib import Path

import uvicorn


if __name__ == "__main__":
    uvicorn.run("src.main:app", app_dir=str(Path(__file__).resolve().parent), host="127.0.0.1", port=8000)
