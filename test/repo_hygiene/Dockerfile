# Dockerfile for ensuring repo hygiene
#
# `docker build` should be run from this folder

FROM astral/uv:0.13.14-python3.14-alpine@sha256:391728278e8079b78de0bba6243061f7bc469a668a8c2e598a02df508a923f7e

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
