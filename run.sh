#!/usr/bin/env bash
# Starts the website at http://localhost:8010
cd "$(dirname "$0")"
exec .venv/bin/uvicorn windsurf.main:app --host 127.0.0.1 --port "${PORT:-8010}" --reload
