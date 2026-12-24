FROM python:3.13-slim
WORKDIR /srv
COPY pyproject.toml README.md LICENSE ./
COPY tresen tresen
COPY scripts scripts
RUN pip install --no-cache-dir ".[postgres]" && useradd --system tresen
USER tresen
EXPOSE 8000
HEALTHCHECK CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/healthz')"]
CMD ["uvicorn", "--factory", "tresen.app:create_app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
