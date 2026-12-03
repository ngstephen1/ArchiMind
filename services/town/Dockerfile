FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends blender && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY services/town/requirements.txt services/town/
RUN mkdir -p src/archimind && touch src/archimind/__init__.py && pip install --no-cache-dir -r services/town/requirements.txt
COPY src/archimind src/archimind
COPY frontend/realistic_viewer/town/materials/meadow-4k.jpg frontend/realistic_viewer/town/materials/
COPY services/town/serve.py services/town/serve.py
ENV TOWN_MODE=hosted PYTHONUNBUFFERED=1
USER 65534
CMD ["python", "services/town/serve.py"]
