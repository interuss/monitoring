from typing import Optional

from implicitdict import ImplicitDict, StringBasedTimeDelta


class ResourceSamplingSpecification(ImplicitDict):
    """Sampling of container resources through the Docker Engine API."""

    docker_socket: str = "/var/run/docker.sock"

    compose_project: str
    """Docker Compose project of the sampled containers."""

    compose_services: list[str]
    """Docker Compose services of the sampled containers (exactly one container per service)."""

    period: StringBasedTimeDelta
    """Sample memory, CPU and I/O this often during the load."""

    disk_path: Optional[str]
    """If specified, measure allocated disk space of this path inside each container (`du -k`) when sampling at rest."""

    disk_depth: int = 1
    """Depth of subdirectories of disk_path reported."""
