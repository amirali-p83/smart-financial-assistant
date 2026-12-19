from collections.abc import Callable, Iterator

import pytest
from sqlalchemy.orm import Session, sessionmaker

from tests.services.actors import Actor

pytestmark = pytest.mark.integration


@pytest.fixture
def make_actor(session_factory: sessionmaker[Session]) -> Iterator[Callable[[], Actor]]:
    actors: list[Actor] = []

    def factory() -> Actor:
        actor = Actor(session_factory)
        actors.append(actor)
        return actor

    yield factory
    for actor in actors:
        actor.close()


@pytest.fixture
def me(make_actor: Callable[[], Actor]) -> Actor:
    return make_actor()
