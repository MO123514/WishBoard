"""Escape routes and shared rails for the STM32 sensor-node floorplan.

All offsets are in mil about U1. The bottom layer is reserved for return current.
The reference design is parametric in board size and module population.
"""
from .board import V, G, VIN, SDA, SCL, TX, RX, DIO, CLK, RST
from .router import RouteError, VIA, DRILL


def geometry(board, old_refs=()):
    by_ref = {c["ref"]: c for c in board["components"]}
    added = set(by_ref) - set(old_refs)
    x, y = (round(n) for n in by_ref["U1"]["at"])
    top = round(by_ref["J2"]["at"][1] - y, 3)
    bottom = round(y - by_ref["J1"]["at"][1], 3)
    lines, vias = [], []

    def pt(a, b):
        return [round(x + a, 3), round(y + b, 3)]

    def via(a, b):
        u, v = pt(a, b)
        vias.append(dict(net=G, x=u, y=v, drill=DRILL, diameter=VIA))

    def wire(net, *points, section=None):
        path = [pt(*p) for p in points]
        for a, b in zip(path, path[1:]):
            dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
            if dx + dy < 0.001:
                continue
            if min(dx, dy) > 0.001 and abs(dx - dy) > 0.001:
                raise RouteError(f"{net} 存在非 45° 走线 {a}–{b}")
            lines.append(dict(net=net, layer=1, a=a, b=b, section=section or net))

    if "U1" in added:
        # Programming and console break out towards the nearest edge.
        wire(CLK, (-90, 113), (-90, top))
        wire(DIO, (-64, 113), (-64, 215), (10, 289), (10, top))
        wire(TX, (90, -113), (90, -295), (60, -325), (60, -bottom))
        wire(RX, (115, -113), (115, -295), (160, -340), (160, -bottom))
        wire(RST, (13, -113), (13, -78), (43, -48), (260, -48),
             (260, 243), (110, 393), (110, top))
        # The reset turn is inside C5's pad. R3 reaches 3.3 V under the IC.
        wire(V, (-38, -113), (-38, 0), (-6, 32), (201, 32), section="bias")
        wire(G, (315, -48), (365, -48), section="reset_g")
        via(365, -48)

        # One parallel pair. Pullups land directly on the bus, power in the middle.
        wire(SCL, (-115, 113), (-590, 113))
        wire(SDA, (-115, -113), (-590, -113))
        wire(V, (-310, -54), (-310, 54), section="pull")
        wire(V, (-38, 0), (-665, 0), (-690, 25), (-690, 345), (-635, 400),
             (-250, 400), (-190, 460), (-190, top), section="bus")

        # The input, regulator and bulk capacitors form one short, wide current path.
        turn = min(120, bottom - 450)
        if 0 < bottom - 450 - turn < 22:
            turn -= 22
        wire(VIN, (-330, -384), (-330, -450), (-140-turn, -450),
             (-140, -450-turn), (-140, -bottom))
        wire(G, (-385, -450), (-435, -450), section="input_g")
        via(-435, -450)
        wire(V, (-364, -286), (-364, -194), (-330, -160),
             (-135, -160), (-94, -201), (-54, -201), section="output")
        wire(G, (-296, -286), (-296, -212), (-248, -212), section="reg_g")
        via(-248, -212)
        # Short parallel MCU bypass loop. No data trace cuts the ground plane.
        wire(V, (-38, -113), (-38, -158), (-54, -174), (-54, -302), section="mcu")
        wire(G, (-13, -113), (-13, -158), (2, -173), (2, -302), section="mcu_g")
        via(2, -251)

    if "U3" in added:
        wire(SCL, (-590, 113), (-640, 63), (-640, 39))
        wire(SDA, (-590, -113), (-640, -63), (-640, -39))
        wire(V, (-600, 0), (-600, 39), section="aht")
        wire(G, (-600, -39), (-600, -60), (-580, -80), (-485, -80), (-460, -55), section="aht_g")
        via(-522, -80)

    if "U4" in added:
        wire(SCL, (-590, 113), (-640, 163), (-640, 290))
        wire(SDA, (-590, -113), (-640, -163), (-730, -163), (-790, -103), (-790, 290))
        # Both VDD pads land on the existing 3.3 V spine.
        wire(G, (-740, 290), (-740, 122), section="light_g")
        via(-740, 122)

    if "D1" in added:
        wire("LED_IO", (115, 113), (164, 113), (230, 179))
        wire("LED_A", (290, 179), (390, 179))
        wire(G, (450, 179), (502, 179), section="led_g")
        via(502, 179)
    return {"lines": lines, "vias": vias}


def plan_copper(board, design, old_refs=(), *, analysis=None):
    """Size the whole tree, even if this operation writes only new branches."""
    from .widths import analyze
    result = analysis if analysis is not None else analyze(design, board)
    if result["issues"]:
        raise RouteError(" ".join(result["issues"]))
    tracks = geometry(board, old_refs)
    for t in tracks["lines"]:
        t["width"] = result["widths_mil"][t.pop("section")]
    return tracks
