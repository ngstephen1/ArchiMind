FROM debian:bookworm-slim AS cycles
# The official x64 build contains the Open Image Denoise CPU kernels. Both
# packaged examples and the hosted worker use the Blender 4.3 material model.
ARG TARGETARCH
RUN mkdir -p /opt/blender && if [ "$TARGETARCH" = amd64 ]; then \
    apt-get update && apt-get install -y --no-install-recommends ca-certificates curl xz-utils && \
    curl --fail --location --retry 3 https://download.blender.org/release/Blender4.3/blender-4.3.2-linux-x64.tar.xz -o /tmp/blender.tar.xz && \
    echo '4da1c956673c0485e63054e563ee69198cc8f80d8157dd7592dffc8a6a5592e6  /tmp/blender.tar.xz' | sha256sum -c - && \
    tar -xJf /tmp/blender.tar.xz -C /opt/blender --strip-components=1 && rm /tmp/blender.tar.xz; \
    fi

FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends blender && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY services/town/requirements.txt services/town/
RUN mkdir -p src/archimind && touch src/archimind/__init__.py && pip install --no-cache-dir -r services/town/requirements.txt
COPY --from=cycles /opt/blender /opt/blender
ENV PATH="/opt/blender:${PATH}"
RUN apt-get update && apt-get install -y --no-install-recommends libsm6 fonts-wqy-zenhei && rm -rf /var/lib/apt/lists/* && blender --version
COPY src/archimind src/archimind
COPY frontend/realistic_viewer/town/materials/meadow-4k.jpg frontend/realistic_viewer/town/materials/
COPY services/town/serve.py services/town/serve.py
ENV TOWN_MODE=hosted PYTHONUNBUFFERED=1
USER 65534
CMD ["python", "services/town/serve.py"]
