"""Loads the component contract exported from the frontend Studio registry."""

import copy
import json
from functools import lru_cache
from pathlib import Path

CONTRACT_PATH = Path(__file__).with_name("component-contract.v1.json")
SUPPORTED_MAJOR = "1"


@lru_cache(maxsize=1)
def load_contract() -> dict:
    contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    if contract.get("schema") != "prooflynk-studio-contract":
        raise RuntimeError(f"Unexpected component contract in {CONTRACT_PATH}")
    if str(contract.get("version", "")).split(".")[0] != SUPPORTED_MAJOR:
        raise RuntimeError(f"Unsupported component contract version {contract.get('version')}")
    return contract


def component_names() -> list[str]:
    return list(load_contract()["components"])


def get_component(name: str) -> dict | None:
    return load_contract()["components"].get(name)


def variant_ids(name: str) -> list[str]:
    component = get_component(name)
    return [v["id"] for v in component["variants"]] if component else []


def empty_props(name: str) -> dict:
    component = get_component(name)
    if component is None:
        raise KeyError(name)
    return {key: copy.deepcopy(prop["empty"]) for key, prop in component["properties"].items()}


def empty_item(name: str, key: str) -> dict:
    return copy.deepcopy(get_component(name)["properties"][key]["items"]["empty"])
