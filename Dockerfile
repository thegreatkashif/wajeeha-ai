FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN python -m pip install --no-cache-dir "aiohttp>=3.12,<4"
COPY dashboard/__init__.py dashboard/lan.html dashboard/lan.py ./dashboard/
USER 10001:10001
EXPOSE 8787
HEALTHCHECK --interval=20s --timeout=5s --start-period=5s --retries=3 \
  CMD ["python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:8787/healthz', timeout=3).read()"]
ENTRYPOINT ["python","-m","dashboard.lan","--bind","0.0.0.0"]
