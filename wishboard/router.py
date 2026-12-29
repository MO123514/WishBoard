"""Conservative two-layer grid router for the supported small boards.

Coordinates are in mil. Revisions only grow a tree seeded with existing copper.
This is a proposal generator. Acceptance requires native DRC and zero ratlines.
"""
import heapq
import math

from .board import V, G, VIN, SDA, SCL, TX, RX, DIO, CLK, RST

PITCH = 5
GAP = 8.5
VIA = 26
DRILL = 12
ORDER = [V, TX, RX, DIO, CLK, SCL, SDA, RST, VIN, "LED_A", "LED_IO", G]


class RouteError(RuntimeError):
    pass


def _clamp(t):
    return min(1.0, max(0.0, t))


def _width(net):
    return 14 if net in (V, G, VIN) else 8


class Grid:
    def __init__(self, board, design, net):
        self.n = int(design["width"] / PITCH) + 1
        self.m = int(design["height"] / PITCH) + 1
        self.area = self.n * self.m
        self.net = net
        self.width = _width(net)
        self.block = bytearray(2 * self.area)
        self.veto = bytearray(self.area)
        for y in range(self.m):
            for x in range(self.n):
                if min(x, y, self.n - x - 1, self.m - y - 1) < 6:
                    i = y * self.n + x
                    self.block[i] = self.block[i + self.area] = self.veto[i] = 1
        for h in board["holes"]:
            # Keep copper clear of a 6 mm screw head even on the back side.
            self.box(h["x"], h["y"], 230, 230, 12, False)
        for comp in board["components"]:
            for pad in comp["pads"]:
                w, h = pad["shape"][1:3]
                if pad["angle"] % 180 == 90:
                    w, h = h, w
                self.box(pad["x"], pad["y"], w, h, pad["layer"], pad["net"] == net)
        for via in board["vias"]:
            self.via_guard(via)
        for trace in board["lines"]:
            if trace["net"] != net:
                self.track_guard(trace)

    def node(self, x, y, layer=1):
        return round(x / PITCH) + round(y / PITCH) * self.n + (layer - 1) * self.area

    def xy(self, i):
        return [(i % self.n) * PITCH, (i % self.area // self.n) * PITCH]

    def box(self, x, y, w, h, layer, same):
        clearance = GAP + self.width / 2
        guard = GAP + VIA / 2
        rx, ry = w/2 + guard, h/2 + guard
        for row in range(max(0, int((y-ry)/PITCH)), min(self.m, int((y+ry)/PITCH)+1)):
            dy = abs(row*PITCH - y) - h/2
            for col in range(max(0, int((x-rx)/PITCH)), min(self.n, int((x+rx)/PITCH)+1)):
                dx = abs(col*PITCH - x) - w/2
                dist = max(dx, 0)**2 + max(dy, 0)**2
                i = row * self.n + col
                if dist <= guard**2:
                    self.veto[i] = 1
                if not same and dist <= clearance**2:
                    if layer != 2:
                        self.block[i] = 1
                    if layer != 1:
                        self.block[i+self.area] = 1

    def via_guard(self, via):
        d = via["diameter"]
        self.box(via["x"], via["y"], d, d, 12, via["net"] == self.net)

    def track_guard(self, trace):
        x, y = trace["a"]
        u, v = trace["b"]
        dx, dy = u - x, v - y
        ll = max(dx*dx + dy*dy, 1)
        r = trace["width"]/2 + GAP
        near, far = (r + self.width/2)**2, (r + VIA/2)**2
        span = r + VIA/2
        for row in range(max(0, int((min(y,v)-span)/PITCH)), min(self.m, int((max(y,v)+span)/PITCH)+1)):
            for col in range(max(0, int((min(x,u)-span)/PITCH)), min(self.n, int((max(x,u)+span)/PITCH)+1)):
                px, py = col*PITCH-x, row*PITCH-y
                t = _clamp((px*dx+py*dy)/ll)
                dist = (px-t*dx)**2 + (py-t*dy)**2
                i = row*self.n + col
                if dist <= far:
                    self.veto[i] = 1
                if dist <= near:
                    self.block[i + (trace["layer"]-1)*self.area] = 1

    def copper_nodes(self, board):
        tree = set()
        for t in board["lines"]:
            if t["net"] != self.net:
                continue
            a, b = t["a"], t["b"]
            start, end = self.node(*a, t["layer"]), self.node(*b, t["layer"])
            if self.xy(start) != a or self.xy(end) != b:
                raise RouteError("旧走线不在受支持的网格上，请人工复核。")
            count = int(max(abs(a[0]-b[0]), abs(a[1]-b[1]))/PITCH)
            if count:
                step = (end - start) // count
                tree.update(start + i*step for i in range(count+1))
        for via in board["vias"]:
            if via["net"] == self.net:
                tree.update(self.node(via["x"], via["y"], k) for k in (1, 2))
        return tree

    def path(self, tree, goal):
        """Multi-source A* with octile cost, bend and via penalties."""
        n, area = self.n, self.area
        gx, gy = goal[0] % n, goal[0] % area // n

        def estimate(i):
            x, y = abs(i % n - gx), abs(i % area // n - gy)
            return 10*max(x,y) + 4*min(x,y)

        dist, pred, pending = {}, {}, []
        for i in sorted(tree):
            if not self.block[i]:
                dist[i] = 0
                heapq.heappush(pending, (estimate(i), 0, i, 0))
        moves = ((n,10), (1,10), (-n,10), (-1,10), (n-1,14), (n+1,14), (-n-1,14), (1-n,14))
        while pending:
            _, cost, i, prev = heapq.heappop(pending)
            if cost != dist[i]:
                continue
            if i in goal:
                path = [i]
                while i in pred:
                    i = pred[i]
                    path.append(i)
                return path[::-1]
            back = i >= area
            extra = 1 if back and self.net != G else 0
            for step, base in moves:
                nxt = i + step
                if self.block[nxt]:
                    continue
                trial = cost + base + extra + (27 if prev and prev != step else 0)
                if trial < dist.get(nxt, 10**12):
                    dist[nxt], pred[nxt] = trial, i
                    heapq.heappush(pending, (trial + estimate(nxt), trial, nxt, step))
            if self.veto[i % area]:
                continue
            nxt = i + area if not back else i - area
            trial = cost + (235 if self.net == G else 405)
            if not self.block[nxt] and trial < dist.get(nxt, 10**12):
                dist[nxt], pred[nxt] = trial, i
                heapq.heappush(pending, (trial + estimate(nxt), trial, nxt, 0))
        return None

    def emit(self, path, lines, vias):
        def segment(a, b):
            if a != b:
                lines.append({"net": self.net, "layer": 1 + a//self.area,
                              "a": self.xy(a), "b": self.xy(b), "width": self.width})

        origin = path[0]
        last = 0
        for a, b in zip(path, path[1:]):
            if last != b - a:
                segment(origin, a)
                origin = a
            if abs(b-a) == self.area:
                x, y = self.xy(a)
                via = {"net": self.net, "x": x, "y": y, "drill": DRILL, "diameter": VIA}
                vias.append(via)
                self.via_guard(via)
                origin = b
            last = b - a
        segment(origin, path[-1])


def route(board, design, old_refs=(), order=ORDER):
    """Return only new traces. Keep old traces immutable and approach them on-grid."""
    old = set(old_refs)
    copper = dict(board, lines=list(board["lines"]), vias=list(board["vias"]))
    clusters = {}
    for c in sorted(board["components"], key=lambda c: (c["ref"] != "U1", c["ref"])):
        for pad in c["pads"]:
            if pad["net"]:
                clusters.setdefault(pad["net"], []).append((c["ref"], pad))
    for net in dict.fromkeys([*order, *clusters]):
        pads = clusters.get(net, [])
        if not any(ref not in old for ref, _ in pads):
            continue
        grid = Grid(copper, design, net)
        tree = grid.copper_nodes(copper)
        todo = []
        for ref, pad in pads:
            layers = (1, 2) if pad["layer"] == 12 else (pad["layer"],)
            nodes = [grid.node(pad["x"], pad["y"], layer) for layer in layers]
            if ref in old:
                tree.update(nodes)
            else:
                todo.append((ref + "." + pad["num"], nodes))
        if not tree:
            tree.update(todo.pop(0)[1])
        while todo:
            def distance(item):
                x, y = grid.xy(item[1][0])
                return min(math.dist((x,y), grid.xy(i)) for i in tree)

            target = min(todo, key=distance)
            label, nodes = target
            path = grid.path(tree, nodes)
            if not path:
                raise RouteError(f"无法连接 {net} 的 {label}，请检查可用空间与锁定走线。")
            grid.emit(path, copper["lines"], copper["vias"])
            tree.update(path)
            tree.update(nodes)
            todo.remove(target)
    return {"lines": copper["lines"][len(board["lines"]):],
            "vias": copper["vias"][len(board["vias"]):]}
