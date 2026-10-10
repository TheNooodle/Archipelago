import csv
from enum import Enum
from typing import Dict, List, NamedTuple

from . import resources
from .regions import region_table

class MinishootEventType(Enum):
    """The kind of in-game achievement an event represents."""
    Boss = "Boss"
    Encounter = "Encounter"
    Goal = "Goal"

class MinishootEventData(NamedTuple):
    """Data for a Minishoot event."""
    name: str
    ingame_description: str
    region: str
    logic_rule: str
    type: MinishootEventType

# Chosen completely arbitrarily. Is there a better way to do this?
event_base_id = 519347400

event_table: Dict[str, MinishootEventData] = {}
event_name_to_id: Dict[str, int] = {}
event_names_by_type: Dict[MinishootEventType, List[str]] = {event_type: [] for event_type in MinishootEventType}

def get_event_type(type_name: str) -> MinishootEventType:
    if type_name not in MinishootEventType.__members__:
        raise ValueError(f"Unknown event type: {type_name}")
    return MinishootEventType[type_name]

try:
    from importlib.resources import files
except ImportError:
    from importlib_resources import files  # noqa

with files(resources).joinpath('events.csv').open(encoding='utf-8-sig') as file:
    reader = csv.reader(file)
    for line, row in enumerate(reader):
        if line == 0:
            continue
        event_data = MinishootEventData(
            name=row[0],
            ingame_description=row[1],
            region=row[2],
            logic_rule=row[3],
            type=get_event_type(row[4])
        )
        if event_data.name in event_table:
            raise ValueError(f"Duplicate event name: {event_data.name}")
        if event_data.region not in region_table:
            raise ValueError(f"Event {event_data.name} references unknown region {event_data.region}")
        event_table[event_data.name] = event_data
        event_name_to_id[event_data.name] = event_base_id + line
        event_names_by_type[event_data.type].append(event_data.name)
