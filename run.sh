#!/bin/bash
# One-command start for Mac/Linux: sets up the virtual environment, runs the tests, starts the app.
cd "$(dirname "$0")"
if [ ! -f .env ]; then echo "No .env found. Copy .env.example to .env and fill it in first."; exit 1; fi
if [ ! -d .venv ]; then python3 -m venv .venv; fi
source .venv/bin/activate
pip install -q -r requirements.txt
python -m unittest discover tests || exit 1
PORT=$(grep -E '^PORT=' .env | cut -d= -f2); PORT=${PORT:-5088}
echo ""
echo "Starting QuotaPulse at http://127.0.0.1:$PORT  (Ctrl+C to stop)"
(sleep 2 && open "http://127.0.0.1:$PORT" 2>/dev/null) &
python app.py
