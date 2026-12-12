FROM mcr.microsoft.com/playwright/python:v1.65.3-jammy

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir ".[watermark]"

ENV DOUBAO_HOME=/data/doubao \
    DOUBAO_OUTPUT=/data/output \
    DOUBAO_MODE=headless \
    PYTHONUNBUFFERED=1

VOLUME ["/data"]
EXPOSE 8787
CMD ["doubao-web2api", "serve", "--host", "0.0.0.0", "--port", "8787"]
