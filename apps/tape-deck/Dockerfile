FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TAPE_DECK_HOST=0.0.0.0
WORKDIR /app
COPY pyproject.toml ./
COPY src/ ./src/
RUN python -m pip install --no-cache-dir '.[app]'
COPY apps/tape-deck/main.py apps/tape-deck/download.py apps/tape-deck/catalog.py apps/tape-deck/calendar_view.py apps/tape-deck/sql_workspace.py ./apps/tape-deck/
USER 1000:1000
EXPOSE 8080
CMD ["python", "/app/apps/tape-deck/main.py"]
