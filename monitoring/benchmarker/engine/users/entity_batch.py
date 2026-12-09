import asyncio
import itertools
from abc import abstractmethod
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from monitoring.benchmarker.configurations.users import BenchmarkUserName
from monitoring.benchmarker.engine.coordination import Coordinator
from monitoring.benchmarker.engine.operations import ExecutedOperation
from monitoring.benchmarker.engine.users.framework import VirtualUser


@dataclass
class EntityQueue:
    tokens: asyncio.Queue
    """True to create an entity, an entity returned by create_entity to delete it, None to stop the user taking it."""

    sequence: itertools.count = field(default_factory=itertools.count)
    """Counter shared by all users of the load."""

    created: list[Any] = field(default_factory=list)
    """Created entities not yet dispatched for deletion."""

    operations: int = 0
    """Successful creations and deletions."""

    stored: int = 0
    """Entities currently stored in the system under test."""


class EntityBatchUser(VirtualUser):
    """Virtual user creating and deleting entities taken from an EntityQueue."""

    def __init__(
        self,
        user_id: str,
        user_type_name: BenchmarkUserName,
        executor: ThreadPoolExecutor,
        coordinator: Coordinator,
        record_operation: Callable[[ExecutedOperation], None],
        queue: EntityQueue,
        max_attempts: int,
    ):
        super().__init__(
            user_id, user_type_name, executor, coordinator, record_operation
        )
        self.queue = queue
        self.max_attempts = max_attempts

    @abstractmethod
    async def create_entity(self) -> Any | None:
        """Attempt to create one entity; returns it if it exists in the system under test, None otherwise."""
        raise NotImplementedError()

    @abstractmethod
    async def delete_entity(self, entity: Any) -> bool:
        """Attempt to delete `entity`; returns True if it no longer exists in the system under test."""
        raise NotImplementedError()

    async def run_custom_workflow(self, stop_event: asyncio.Event) -> None:
        while not stop_event.is_set():
            token = await self.queue.tokens.get()
            if token is None:
                return
            for _ in range(self.max_attempts):
                if token is True:
                    entity = await self.create_entity()
                    if entity is not None:
                        self.queue.created.append(entity)
                        self.queue.stored += 1
                        break
                elif await self.delete_entity(token):
                    self.queue.stored -= 1
                    break
            else:
                raise RuntimeError(
                    f"{self.user_id} failed to {'create' if token is True else 'delete'} an entity after {self.max_attempts} attempts"
                )
            self.queue.operations += 1
            self.queue.tokens.task_done()

    async def cleanup(self) -> None:
        pass
