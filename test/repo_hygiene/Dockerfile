# Dockerfile for ensuring repo hygiene
#
# `docker build` should be run from this folder

FROM astral/uv:0.13.17-python3.14-alpine@sha256:cab54a0cebc90093b3b67c42a78b95f5ac1cc66432f1be96a59ae749029d6463

ADD . /app
WORKDIR /app

ENV UV_LINK_MODE=copy
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --compile-bytecode

# Ensure UV don't check dependencies or lock file, since we installed everything before
ENV UV_FROZEN=1

# Ensure the cache folder is present and writable by anyone
# (Some command run with limited privileges)
RUN mkdir -p /.cache/uv/ && chmod 777 /.cache/uv/

ENTRYPOINT ["uv", "run", "repo_hygiene.py"]
