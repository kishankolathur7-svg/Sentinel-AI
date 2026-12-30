FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
ENV PYTHONPATH=/srv:/srv/backend
WORKDIR /srv

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./backend/app
COPY worker ./worker

RUN useradd --system sentinel && mkdir uploads && chown sentinel uploads
USER sentinel

CMD ["python", "-m", "worker.main"]
