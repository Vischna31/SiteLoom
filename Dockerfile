FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_DEBUG=0 \
    SITELOOM_INLINE_WORKER=0 \
    DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost,web

RUN useradd --create-home --uid 10001 siteloom
WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY . /app
RUN mkdir -p /app/var/snapshots /app/var/static \
    && chown -R siteloom:siteloom /app

USER siteloom
EXPOSE 8000

CMD ["gunicorn", "siteloom.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2"]
