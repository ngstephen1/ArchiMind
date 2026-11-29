FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src/archimind src/archimind
COPY services/town/requirements.txt services/town/serve.py services/town/
RUN pip install --no-cache-dir -r services/town/requirements.txt
ENV TOWN_MODE=hosted PYTHONUNBUFFERED=1
USER 65534
CMD ["python", "services/town/serve.py"]
