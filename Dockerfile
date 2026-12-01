FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 APP_ENV=production HF_HUB_DISABLE_IMPLICIT_TOKEN=1 HF_HUB_DISABLE_TELEMETRY=1 TRACEFIND_MODEL_CACHE=/app/.model-cache
RUN useradd --create-home --uid 1000 appuser
WORKDIR /app
COPY requirements-lock.txt .
RUN pip install --no-cache-dir -r requirements-lock.txt
COPY --chown=appuser:appuser tracefind ./tracefind
COPY --chown=appuser:appuser data ./data
COPY --chown=appuser:appuser static ./static
RUN mkdir /app/.model-cache && chown appuser:appuser /app/.model-cache
USER appuser
# Cache only the pinned public model in the image; no user data or credentials.
RUN python -c "from tracefind.encoder import load_encoder; load_encoder()"
EXPOSE 7860
CMD ["sh", "-c", "uvicorn tracefind.app:app --host 0.0.0.0 --port ${PORT:-7860} --workers 1 --no-access-log"]
