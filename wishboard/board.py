"""Deterministic STM32G030 reference design. Schematic units, PCB mil, user mm."""
from dataclasses import dataclass

V, G, VIN = "VCC3V3", "GND", "VIN_5V"
SCL, SDA = "I2C_SCL", "I2C_SDA"
TX, RX, RST = "UART_TX", "UART_RX", "NRST"
DIO, CLK = "SWDIO", "SWCLK"
SENSORS = {"AHT20": 0x38, "VEML7700": 0x10}
MCU = "STM32G030F6P6TR"


def mil(mm):
    return round(mm / 0.0254, 3)


@dataclass(frozen=True)
class Part:
    ref: str
    code: str
    value: str
    sheet: tuple[int, int]
    at: tuple[float, float]
    pins: tuple[str | None, ...]

    def record(self):
        return {"ref": self.ref, "code": self.code, "value": self.value,
                "sheet": list(self.sheet), "at": list(self.at),
                "pins": {str(i): net for i, net in enumerate(self.pins, 1)}}


def circuit(spec):
    """Compile a validated specification into a connectivity contract."""
    width, height = (mil(n) for n in spec["size_mm"])
    x = round(width / 2) + 75
    y = round(height / 2)
    modules = spec["modules"]
    mcu_pins = (SDA, None, None, V, G, RST, None, None, TX, RX,
                "LED_IO" if "LED" in modules else None, None, None, None,
                None, None, None, DIO, CLK, SCL)
    parts = [
        Part("J1", "C124378", "UART + 5V", (180, 650), (x + 10, 110), (VIN, G, TX, RX)),
        Part("J2", "C124379", "SWD", (180, 455), (x + 10, height - 110), (V, CLK, DIO, RST, G)),
        Part("U1", "C529330", MCU, (530, 470), (x, y), mcu_pins),
        Part("U2", "C5446", "XC6206P332MR-G", (540, 675), (x - 330, y - 335), (G, V, VIN)),
        Part("C1", "C19666", "4.7uF", (390, 645), (x - 357.56, y - 450), (VIN, G)),
        Part("C2", "C19666", "4.7uF", (685, 645), (x - 330, y - 212), (V, G)),
        Part("C3", "C14663", "100nF", (425, 355), (x - 26, y - 201), (V, G)),
        Part("C4", "C19666", "4.7uF", (625, 355), (x - 26, y - 302), (V, G)),
        Part("R1", "C23162", "4.7k", (960, 675), (x - 310, y + 83.34), (V, SCL)),
        Part("R2", "C23162", "4.7k", (960, 605), (x - 310, y - 83.34), (V, SDA)),
        Part("R3", "C25804", "10k", (155, 285), (x + 230.34, y + 32), (V, RST)),
        Part("C5", "C14663", "100nF", (155, 235), (x + 287.56, y - 48), (RST, G)),
    ]
    notes = [(52, 165, "J1   5 V regulated input  /  TX and RX are 3.3 V logic. Cross at adapter."),
             (52, 140, "J2   1 REF   2 CLK   3 IO   4 NRST   5 GND.  REF is a voltage sense output."),
             (52, 115, "I2C1   PB6 / PB7   AF6   100 kHz   |   UART2   PA2 / PA3   AF1"),
             (52, 90, "Keep shared GPIOs in analog mode. Leave the sensor openings clear.")]
    frames = [
        ("J1", 45, 765, 225, 190, "01   INPUT   /   5 V + UART"),
        ("U2", 285, 765, 480, 190, "02   REGULATOR   /   3.3 V"),
        ("R1", 780, 765, 345, 190, "03   I2C1   /   4.7 k pull-ups"),
        ("J2", 45, 560, 225, 190, "04   DEBUG   /   SWD"),
        ("U1", 285, 560, 480, 255, "05   STM32G030   /   internal HSI"),
        ("R3", 45, 355, 225, 150, "06   RESET   /   active low"),
    ]
    if "AHT20" in modules:
        parts += [Part("U3", "C2757850", "AHT20", (955, 425), (x - 600, y),
                       (None, V, SCL, SDA, G, None)),
                  Part("C6", "C14663", "100nF", (955, 495), (x - 460, y - 27.56), (V, G))]
        frames.append(("U3", 780, 560, 345, 190, "07   TEMPERATURE + RH   /   0x38"))
    if "VEML7700" in modules:
        parts += [Part("U4", "C504893", "VEML7700-TR", (910, 265), (x - 715, y + 290),
                       (SCL, V, G, SDA)),
                  Part("C7", "C14663", "100nF", (1035, 265), (x - 717.56, y + 179), (V, G))]
        frames.append(("U4", 780, 355, 345, 150, "08   AMBIENT LIGHT   /   0x10"))
    if "LED" in modules:
        parts += [Part("R4", "C21190", "1k", (425, 240), (x + 260, y + 179), ("LED_IO", "LED_A")),
                  Part("D1", "C2286", "KT-0603R", (625, 240), (x + 420, y + 179), ("LED_A", G))]
        frames.append(("D1", 285, 290, 480, 85, "09   INDICATOR   /   PA4"))
    holes = [[a, b] for a in (130, round(width - 130, 3)) for b in (130, round(height - 130, 3))]
    rotations = {"U2": 90, "U3": 90, "C1": 180, "C6": 270, "C7": 180,
                 "R1": 90, "R2": 270, "D1": 180}
    sheet_angles = {"C1": 270, "C2": 270, "C3": 270, "C4": 270, "C5": 180, "D1": 180}
    records = [dict(p.record(), rotation=rotations.get(p.ref, 0),
                    sheet_angle=sheet_angles.get(p.ref, 0)) for p in parts]
    design = {"width": width, "height": height, "holes": holes, "hole_diameter": mil(3.2),
              "parts": records, "notes": [list(n) for n in notes], "frames": [list(f) for f in frames]}
    if "routing" in spec:
        design["routing"] = spec["routing"]
    if "width_locks" in spec:
        design["width_locks"] = spec["width_locks"]
    return design
