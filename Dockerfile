FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY ui/ ./ui/
COPY migrations/ ./migrations/
COPY .streamlit/ ./.streamlit/
COPY data/sample_data.json ./data/sample_data.json
COPY alembic.ini streamlit_app.py start.sh ./

# Run as a normal user, not root
RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

EXPOSE 8501 8000

# Default: the Streamlit app. docker-compose starts the API with another command.
CMD ["sh", "start.sh"]
