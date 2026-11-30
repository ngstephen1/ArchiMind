FROM node:24.16.0-bookworm-slim AS claw
RUN npm install --prefix /opt/claw --omit=dev --no-audit --no-fund openclaw@2026.11.12 @openclaw/discord@2026.11.12
WORKDIR /tmp/viewer
COPY frontend/realistic_viewer/package*.json ./
RUN npm ci --omit=dev --no-audit --no-fund
FROM us-central1-docker.pkg.dev/archimind-town-vt/archimind/town:77547ac
USER root
COPY --from=claw /usr/local/bin/node /usr/local/bin/node
COPY --from=claw /opt/claw /opt/claw
RUN apt-get update && apt-get install -y --no-install-recommends blender chromium fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
COPY src/archimind/ src/archimind/
COPY scripts/ scripts/
COPY frontend/realistic_viewer/ frontend/realistic_viewer/
COPY --from=claw /tmp/viewer/node_modules frontend/realistic_viewer/node_modules
COPY services/discord/ services/discord/
ENV PATH="/opt/claw/node_modules/.bin:${PATH}" ARCHIMIND_DISCORD_PLUGIN=/opt/claw/node_modules/@openclaw/discord ARCHIMIND_DISCORD_STATE=/tmp/claw TOWN_DB=/tmp/town-db TOWN_BLENDER_BIN=/usr/bin/blender PORT=8914 HOME=/tmp/pilot-home
RUN mkdir /tmp/pilot-home && chown 65534:65534 /tmp/pilot-home
USER 65534
CMD ["python","-m","services.discord.launch"]
