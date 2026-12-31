# Dockerfile for ensuring repo hygiene
#
# `docker build` should be run from this folder

FROM astral/uv:0.14.0-python3.14-alpine@sha256:1c27a79f3dc2ff69be3df0ebc56ece6a417f6ff4b8af0235af081761a7015cd6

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
