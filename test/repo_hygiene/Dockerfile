# Dockerfile for ensuring repo hygiene
#
# `docker build` should be run from this folder

FROM astral/uv:0.13.16-python3.14-alpine@sha256:a8034f2b79bb144e1610ea22af69a0139202ac7f1a7fe41fa00bb3ca5ceb6f9f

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
