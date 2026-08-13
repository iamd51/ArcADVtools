from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Chapter, Character, Location, NodeCharacter, StoryNode


CHARACTER_SEPARATOR = re.compile(r"[、,，;；]+")


def parse_character_names(value: str) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for raw in CHARACTER_SEPARATOR.split(value or ""):
        name = raw.strip()
        if name and name not in seen:
            names.append(name)
            seen.add(name)
    return names


def backfill_project_resource_links(session: Session, project_id: str) -> None:
    chapters = session.scalars(select(Chapter).where(Chapter.project_id == project_id)).all()
    chapter_ids = [chapter.id for chapter in chapters]
    if not chapter_ids:
        return
    nodes = session.scalars(select(StoryNode).where(StoryNode.chapter_id.in_(chapter_ids))).all()
    characters = session.scalars(select(Character).where(Character.project_id == project_id)).all()
    locations = session.scalars(select(Location).where(Location.project_id == project_id)).all()
    character_by_name = {item.name.strip(): item.id for item in characters if item.name.strip()}
    location_by_name = {item.name.strip(): item.id for item in locations if item.name.strip()}
    linked_node_ids = set(session.scalars(select(NodeCharacter.node_id).where(NodeCharacter.node_id.in_([node.id for node in nodes])))) if nodes else set()

    for node in nodes:
        if not node.location_id and node.location.strip() in location_by_name:
            node.location_id = location_by_name[node.location.strip()]
        if node.id in linked_node_ids:
            continue
        for index, name in enumerate(parse_character_names(node.characters)):
            character_id = character_by_name.get(name)
            if character_id:
                session.add(NodeCharacter(node_id=node.id, character_id=character_id, sort_order=index + 1))
