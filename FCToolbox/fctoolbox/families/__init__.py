"""Registry of geometry generators, one per part family.

A family (module or object) provides:
    KIND: "screw", "bearing", "washer" or "nut" (decides how it mates)
    HAS_LENGTH: whether there is a Length choice besides Size
    OPTIONS: {property name: [choices]}, passed to build() as lower-cased keys
    LABEL_PREFIX: short name used in object labels, e.g. "SHCS"
    DEFAULT_D: nominal diameter offered when nothing else decides
    COLOR: shape colour
    build(params, length, thread_length, options) -> Part.Shape
        Local frame: mounting/seat plane at z=0, axis along Z, body (screw head) towards +Z.
    mate_edge(shape, params) -> "EdgeN": circular edge on the seat used for auto-mating
Screws also provide auto_size(sizes, hole).
Optional FIELDS: [(property, "int"|"float"|"enum"|"bore"|"width", default, choices, label)],
editable values besides Size (gears), passed to build() as lower-cased option keys. "width" is a
length chosen from the size's own "widths" table.
"""
from importlib import import_module

_FAMILIES = {
    "socket_head_cap_screw": "socket_head_cap_screw",
    "ball_bearing": "bearings:ball_bearing",
    "thrust_ball_bearing": "bearings:thrust_ball_bearing",
    "roller_bearing": "bearings:roller_bearing",
    "thrust_roller_bearing": "bearings:thrust_roller_bearing",
    "tapered_roller_bearing": "bearings:tapered_roller_bearing",
    "spherical_roller_bearing": "bearings:spherical_roller_bearing",
    "plain_washer": "washers:plain_washer",
    "spring_washer": "washers:spring_washer",
    "toothed_washer": "washers:toothed_washer",
    "conical_washer": "washers:conical_washer",
    "square_washer": "washers:square_washer",
    "hex_bolt": "hex_fasteners:hex_bolt",
    "hex_nut": "hex_fasteners:hex_nut",
    "square_nut": "hex_fasteners:square_nut",
    "spur_gear": "gears:spur_gear",
    "helical_gear": "gears:helical_gear",
    "internal_gear": "gears:internal_gear",
    "rack_gear": "gears:rack_gear",
    "bevel_gear": "gears:bevel_gear",
    "bevel_pinion": "gears:bevel_pinion",
    "miter_gear": "gears:miter_gear",
    "crown_gear": "crown_gear:crown_gear",
    "roller_sprocket": "sprockets:roller_sprocket",
    "strand_sprocket": "sprockets:strand_sprocket",
    "silent_sprocket": "sprockets:silent_sprocket",
    "timing_pulley": "timing_pulley:timing_pulley",
}


def get(name):
    if name not in _FAMILIES:
        raise KeyError(f"No generator for family '{name}'")
    module, _, attr = _FAMILIES[name].partition(":")
    mod = import_module(f"{__name__}.{module}")
    return getattr(mod, attr) if attr else mod


def available():
    return list(_FAMILIES)
