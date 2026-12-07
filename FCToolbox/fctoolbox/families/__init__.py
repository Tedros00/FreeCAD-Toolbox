"""Registry of geometry generators, one per part family.

A family module provides:
    LABEL_PREFIX: short name used in object labels, e.g. "SHCS"
    build(params, length, thread_length, options) -> Part.Shape
        Local frame: seat (under-head) plane at z=0, axis along Z, head towards +Z.
    mate_edge(shape, params) -> "EdgeN": circular edge on the seat used for auto-mating
    auto_size(sizes, hole) -> size label   (sizes: [(label, base, params)])
"""
from importlib import import_module

_FAMILIES = {
    "socket_head_cap_screw": "fctoolbox.families.socket_head_cap_screw",
}


def get(name):
    if name not in _FAMILIES:
        raise KeyError(f"No generator for family '{name}'")
    return import_module(_FAMILIES[name])


def available():
    return list(_FAMILIES)
