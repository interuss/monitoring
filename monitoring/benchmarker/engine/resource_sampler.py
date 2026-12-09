import http.client
import json
import socket
import struct
from urllib.parse import quote

from monitoring.benchmarker.configurations.resource_sampling import (
    ResourceSamplingSpecification,
)
from monitoring.benchmarker.reports.report import ContainerResourceSample


class _UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, socket_path: str):
        super().__init__("localhost")
        self.socket_path = socket_path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(self.socket_path)


class DockerClient:
    def __init__(self, socket_path: str):
        self.socket_path = socket_path

    def request(self, method: str, path: str, body: dict | None = None) -> bytes:
        conn = _UnixHTTPConnection(self.socket_path)
        try:
            if body is None:
                conn.request(method, path)
            else:
                conn.request(
                    method,
                    path,
                    body=json.dumps(body),
                    headers={"Content-Type": "application/json"},
                )
            resp = conn.getresponse()
            data = resp.read()
        finally:
            conn.close()
        if resp.status >= 300:
            raise RuntimeError(
                f"Docker API {method} {path} returned {resp.status}: {data.decode(errors='replace')}"
            )
        return data

    def get_json(self, path: str):
        return json.loads(self.request("GET", path))

    def exec(self, container_id: str, cmd: list[str]) -> str:
        exec_id = json.loads(
            self.request(
                "POST",
                f"/containers/{container_id}/exec",
                {"AttachStdout": True, "AttachStderr": True, "Cmd": cmd},
            )
        )["Id"]
        raw = self.request(
            "POST", f"/exec/{exec_id}/start", {"Detach": False, "Tty": False}
        )
        streams = {1: b"", 2: b""}
        i = 0
        while i + 8 <= len(raw):
            stream, size = struct.unpack(">BxxxL", raw[i : i + 8])
            streams[stream] = streams.get(stream, b"") + raw[i + 8 : i + 8 + size]
            i += 8 + size
        exit_code = self.get_json(f"/exec/{exec_id}/json")["ExitCode"]
        if exit_code != 0:
            raise RuntimeError(
                f"`{' '.join(cmd)}` in container {container_id} exited with {exit_code}: {streams[2].decode(errors='replace')}"
            )
        return streams[1].decode()


class ResourceSampler:
    def __init__(self, spec: ResourceSamplingSpecification):
        self.spec = spec
        self.docker = DockerClient(spec.docker_socket)
        self.containers: dict[str, str] = {}
        for service in spec.compose_services:
            filters = json.dumps(
                {
                    "label": [
                        f"com.docker.compose.project={spec.compose_project}",
                        f"com.docker.compose.service={service}",
                    ]
                }
            )
            found = self.docker.get_json(f"/containers/json?filters={quote(filters)}")
            if len(found) != 1:
                raise ValueError(
                    f"Expected exactly 1 running container for service '{service}' of Docker Compose project '{spec.compose_project}', found {len(found)}"
                )
            self.containers[service] = found[0]["Id"]

    def _disk_bytes(self, container_id: str) -> dict[str, int]:
        out = self.docker.exec(
            container_id,
            ["du", "-k", "-d", str(self.spec.disk_depth), str(self.spec.disk_path)],
        )
        result = {}
        for line in out.splitlines():
            size_k, path = line.split("\t", 1)
            result[path] = int(size_k) * 1024
        return result

    def sample(self, with_disk: bool) -> list[ContainerResourceSample]:
        samples = []
        for service, container_id in self.containers.items():
            stats = self.docker.get_json(
                f"/containers/{container_id}/stats?stream=false&one-shot=true"
            )
            memory = stats["memory_stats"]
            io = stats["blkio_stats"].get("io_service_bytes_recursive") or []
            sample = ContainerResourceSample(
                container=service,
                memory_usage_bytes=memory["usage"],
                memory_anon_bytes=memory["stats"]["anon"],
                memory_file_bytes=memory["stats"]["file"],
                cpu_usage_ns=stats["cpu_stats"]["cpu_usage"]["total_usage"],
                io_read_bytes=sum(e["value"] for e in io if e["op"].lower() == "read"),
                io_write_bytes=sum(
                    e["value"] for e in io if e["op"].lower() == "write"
                ),
            )
            if with_disk and self.spec.disk_path:
                sample.disk_bytes = self._disk_bytes(container_id)
            samples.append(sample)
        return samples
