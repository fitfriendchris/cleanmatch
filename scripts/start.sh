#!/usr/bin/env bash
mkdir -p ./data
uvicorn src.main:app --host 0.0.0.0 --port "${PORT:-8000}"
