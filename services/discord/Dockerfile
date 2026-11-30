FROM debian:trixie-slim AS renderer
ADD --checksum=sha256:aaccb355f50183979b698bcce7467103a76261b5fa59f4972295842662a285fb https://download.blender.org/release/Blender5.1/blender-5.1.2-linux-x64.tar.xz /tmp/blender.tar.xz
RUN apt-get update && apt-get install -y --no-install-recommends xz-utils && mkdir /opt/blender && tar -xJf /tmp/blender.tar.xz -C /opt/blender --strip-components=1

FROM node:24.16.0-bookworm-slim AS claw
RUN npm install --prefix /opt/claw --omit=dev --no-audit --no-fund openclaw@2026.11.12 @openclaw/discord@2026.11.12
WORKDIR /tmp/viewer
COPY frontend/realistic_viewer/package*.json ./
RUN npm ci --omit=dev --no-audit --no-fund
FROM us-central1-docker.pkg.dev/archimind-town-vt/archimind/town:77547ac
USER root
COPY --from=claw /usr/local/bin/node /usr/local/bin/node
COPY --from=claw /opt/claw /opt/claw
RUN apt-get update && apt-get install -y --no-install-recommends libx11-6 libxrender1 libxi6 libxfixes3 libxkbcommon0 libsm6 libxxf86vm1 libxrandr2 libgl1 libegl1 libgomp1 weasyprint fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
COPY --from=renderer /opt/blender /opt/blender
RUN /opt/blender/blender -b --factory-startup --python-expr "import bpy, numpy; assert bpy.app.build_options.cycles"
RUN apt-get update && apt-get install -y --no-install-recommends ghostscript && rm -rf /var/lib/apt/lists/*
RUN python -m pip install --no-cache-dir discord.py==2.6.4
COPY src/archimind/ src/archimind/
COPY scripts/ scripts/
COPY frontend/realistic_viewer/ frontend/realistic_viewer/
COPY --from=claw /tmp/viewer/node_modules frontend/realistic_viewer/node_modules
COPY services/discord/ services/discord/
ENV PATH="/opt/claw/node_modules/.bin:${PATH}" ARCHIMIND_DISCORD_PLUGIN=/opt/claw/node_modules/@openclaw/discord ARCHIMIND_DISCORD_STATE=/tmp/claw TOWN_DB=/tmp/town-db TOWN_PDF_PRINTER=/usr/bin/weasyprint TOWN_BLENDER_BIN=/opt/blender/blender PORT=8914 HOME=/tmp/pilot-home
RUN mkdir /tmp/pilot-home && chown 65534:65534 /tmp/pilot-home
USER 65534
CMD ["python","-m","services.discord.launch"]
