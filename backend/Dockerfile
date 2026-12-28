FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./backend/app
COPY alembic.ini ./backend/
COPY migrations ./backend/migrations

# Do not run as root. The upload folder is the only place this user may write.
RUN useradd --system sentinel && mkdir uploads && chown sentinel uploads
USER sentinel

EXPOSE 8000
CMD ["uvicorn", "app.main:create_app", "--factory", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000"]
