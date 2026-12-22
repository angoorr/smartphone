# syntax=docker/dockerfile:1.7
ARG RUNTIME_BASE=runtime-base
FROM caddy:2.10.2-alpine@sha256:d8c17a862962def15cde69863a3a463f25a2664942eafd7bdbf050e9c3116b83 AS gateway
FROM nvidia/cuda:13.0.3-base-ubuntu24.04@sha256:97d085a7423ee18ec483a2878b9be2c976dc4ba908aef96518beb00e1899dcc4 AS system
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    PATH=/opt/venv/bin:$PATH COMFYUI_ROOT=/opt/ComfyUI
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl git python3 python3-venv python3-dev gcc g++ libgomp1 libglib2.0-0 libsndfile1 && rm -rf /var/lib/apt/lists/*

FROM system AS llama
RUN --mount=type=bind,source=scripts/install_llama.py,target=/tmp/install_llama.py \
    --mount=type=bind,source=manifest/llama-release.json,target=/tmp/llama-release.json \
    python3 /tmp/install_llama.py

FROM system AS notebook
RUN python3 -m venv /opt/jupyter && /opt/jupyter/bin/pip install --no-compile jupyterlab==4.6.5 jupyter-server==2.21.1 && /opt/jupyter/bin/pip check

FROM system AS assembled
WORKDIR /opt/ComfyUI
RUN git init -q && git fetch --depth=1 https://github.com/Comfy-Org/ComfyUI.git b1ad8eef27e0f997dafdf89c967608c42bb826ab \
    && git checkout --detach FETCH_HEAD && rm -rf .git
RUN --mount=type=bind,source=scripts/split_runtime.py,target=/tmp/split_runtime.py \
    --mount=type=bind,source=scripts/production_packs.py,target=/tmp/production_packs.py \
    --mount=type=bind,source=scripts/pack_archives.py,target=/tmp/pack_archives.py \
    --mount=type=bind,source=manifest/packs.json,target=/tmp/packs.json \
    --mount=type=bind,from=llama,source=/opt/llama,target=/tmp/llama-payload \
    --mount=type=bind,from=notebook,source=/opt/jupyter,target=/tmp/notebook-payload \
    --mount=type=bind,from=gateway,source=/usr/bin/caddy,target=/tmp/caddy-payload \
    python3 -m venv /opt/venv \
    && pip install --no-compile --index-url https://download.pytorch.org/whl/cu130 'torch==2.9.1' 'torchvision==0.24.1' 'torchaudio==2.9.1' \
    && printf 'torch==2.9.1\ntorchvision==0.24.1\ntorchaudio==2.9.1\ntransformers==4.57.6\nhuggingface-hub==0.36.2\ntokenizers==0.22.2\nopencv-python<0\nopencv-contrib-python<0\nopencv-contrib-python-headless<0\n' >/tmp/constraints \
    && pip install --no-compile -c /tmp/constraints -r requirements.txt \
    && python /tmp/production_packs.py \
    && pip install --no-compile -c /tmp/constraints -r requirements.txt -r /tmp/pack-requirements.txt \
    && pip check \
    && python -c 'import torch, torchvision, transformers, PIL, safetensors; assert torch.version.cuda == "13.0"' \
    && cd /opt/venv && find . -type f -print0 | sort -z | xargs -0 sha256sum > /runtime.SHA256 \
    && find . -printf '%P|%y|%m|%l\n' | sort > /runtime.layout && /usr/bin/python3 /tmp/split_runtime.py

FROM system AS runtime-base
COPY --from=assembled /opt/venv/ /opt/venv/
COPY --from=assembled /runtime-parts/0/ /opt/venv/
COPY --from=assembled /runtime-parts/1/ /opt/venv/
RUN --mount=type=bind,from=assembled,source=/runtime-parts/2,target=/tmp/venv-payload \
    --mount=type=bind,from=assembled,source=/runtime.SHA256,target=/tmp/runtime.SHA256 \
    --mount=type=bind,from=assembled,source=/runtime.layout,target=/tmp/runtime.layout \
    --mount=type=bind,from=assembled,source=/opt/ComfyUI,target=/tmp/comfy-payload \
    --mount=type=bind,from=llama,source=/opt/llama,target=/tmp/llama-payload \
    --mount=type=bind,from=notebook,source=/opt/jupyter,target=/tmp/notebook-payload \
    --mount=type=bind,from=gateway,source=/usr/bin/caddy,target=/tmp/caddy-payload \
    cp -a /tmp/venv-payload/. /opt/venv/ \
    && mkdir -p /opt/ComfyUI /opt/jupyter /opt/llama \
    && cp -a /tmp/llama-payload/. /opt/llama/ \
    && cp -a /tmp/comfy-payload/. /opt/ComfyUI/ \
    && cp -a /tmp/notebook-payload/. /opt/jupyter/ \
    && cp -a /tmp/caddy-payload /usr/local/bin/caddy \
    && cd /opt/venv && find . -printf '%P|%y|%m|%l\n' | sort | diff - /tmp/runtime.layout \
    && sha256sum --quiet -c /tmp/runtime.SHA256 && pip check \
    && /opt/llama/bin/llama-server --version

FROM scratch AS project-files
COPY input/ /opt/ComfyUI/input/
COPY workflows/Original.json /opt/ComfyUI/user/default/workflows/Original.json
COPY manifest/ /usr/local/share/runpod/
COPY scripts/ /usr/local/lib/elusarca-smartphone-v2/
COPY scripts/jupyter_entry.py /opt/jupyter/lib/python3.12/site-packages/jupyter_entry.py

FROM ${RUNTIME_BASE} AS app-base
ENV PATH=/opt/llama/bin:$PATH
EXPOSE 8188 8888
ENTRYPOINT ["/opt/venv/bin/python","/usr/local/lib/elusarca-smartphone-v2/start_services.py"]
FROM app-base AS runtime
COPY --from=project-files / /

FROM runtime AS browser
WORKDIR /opt/ComfyUI
COPY scripts/fixture_validate.py /opt/ComfyUI/custom_nodes/ElusarcaCI/__init__.py
RUN pip install playwright==1.56.0 && playwright install --with-deps chromium
ARG PREFLIGHT_RUN=local
RUN mkdir /evidence && python /usr/local/lib/elusarca-smartphone-v2/preflight.py /evidence "$PREFLIGHT_RUN"
FROM scratch AS evidence
COPY --from=browser /evidence/ /
FROM browser AS checked
RUN python /usr/local/lib/elusarca-smartphone-v2/require_preflight.py /evidence "$PREFLIGHT_RUN" \
    && mkdir /release && cp /evidence/result.json /release/preflight-result.json \
    && cp /evidence/api-smoke.json /release/api-smoke.json
FROM project-files AS release-files
COPY --from=checked /release/ /usr/local/share/runpod/
FROM app-base AS production
COPY --from=release-files / /

FROM production AS smoke-test
ARG PREFLIGHT_RUN=local
RUN /opt/venv/bin/python /usr/local/lib/elusarca-smartphone-v2/require_runtime.py "$PREFLIGHT_RUN" \
    && mkdir /smoke && printf 'PASS\n' > /smoke/status
FROM scratch AS smoke-evidence
COPY --from=smoke-test /smoke/ /
FROM production AS final
