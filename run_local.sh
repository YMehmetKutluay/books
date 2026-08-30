#!/bin/zsh
# Local dev launcher for Book Dashboard.
#
# The system Python crashes under rosetta on this machine, so we run the venv
# Python via `arch -arm64` (its arm64 slice) which matches the installed wheels.
# Streamlit is pinned to localhost:8501 to match the registered OAuth redirect
# URI (http://localhost:8501).
exec arch -arm64 .venv/bin/python -m streamlit run app.py \
  --server.port 8501 \
  --server.address localhost \
  --server.headless true
