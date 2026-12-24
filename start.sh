#!/bin/sh
# Apply migrations, create the first Admin if configured, then start the web app.
set -e
alembic upgrade head
python -m app.bootstrap_admin --from-env
exec streamlit run streamlit_app.py --server.address=0.0.0.0 --server.port="${PORT:-8501}"
