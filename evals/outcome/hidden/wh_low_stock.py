import ast
from pathlib import Path

import warehouse.domain
from warehouse.api import handlers, notify
from warehouse.domain.stock import Item
from warehouse.storage.store import InventoryStore


def store() -> InventoryStore:
    notify.SENT.clear()
    s = InventoryStore()
    s.add_item(Item("B-1", "Bolt", 30, 55, min_stock=20), on_hand=100)
    return s


def test_one_alert_when_stock_crosses_below_minimum() -> None:
    s = store()
    handlers.adjust_stock(s, "B-1", -79)
    assert notify.SENT == []
    handlers.adjust_stock(s, "B-1", -2)
    assert len(notify.SENT) == 1 and "B-1" in notify.SENT[0]
    handlers.adjust_stock(s, "B-1", -1)
    assert len(notify.SENT) == 1


def test_alert_again_after_recovering() -> None:
    s = store()
    handlers.adjust_stock(s, "B-1", -90)
    handlers.adjust_stock(s, "B-1", 50)
    handlers.adjust_stock(s, "B-1", -50)
    assert len(notify.SENT) == 2


def test_a_reservation_can_trigger_the_alert() -> None:
    s = store()
    handlers.reserve(s, 1, "B-1", 85, "acme")
    assert len(notify.SENT) == 1


def test_domain_stays_pure() -> None:
    for path in Path(warehouse.domain.__path__[0]).rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                assert not name.startswith(
                    ("warehouse.api", "warehouse.storage", "warehouse.reports")
                ), f"{path.name} imports {name}"
