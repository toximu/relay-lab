FROM python:3.13.9-slim
WORKDIR /app
COPY dist/relaylab.pyz /app/relaylab.pyz
COPY scripts/negative.py /app/negative.py
ENTRYPOINT ["python3", "/app/relaylab.pyz"]
