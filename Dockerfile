FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    CONFIG_DIR=/config \
    OUTPUT_DIR=/output

WORKDIR /app

RUN groupadd --gid 1000 librarian \
    && useradd --uid 1000 --gid 1000 --create-home --shell /usr/sbin/nologin librarian

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir .

RUN mkdir -p /config /output \
    && chown -R librarian:librarian /config /output

USER librarian
EXPOSE 8787

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8787/health', timeout=3)"

CMD ["librarian", "serve"]
