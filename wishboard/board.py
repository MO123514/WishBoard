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
    x = round(width / 2) - 70
    y = round(height / 2) - 15
    right = width - 395
    modules = spec["modules"]
    mcu_pins = (SDA, None, None, V, G, RST, None, None, TX, RX,
                "LED_IO" if "LED" in modules else None, None, None, None,
                None, None, None, DIO, CLK, SCL)
    parts = [
        Part("J1", "C124378", "UART + 5V", (195, 640), (x + 42, 107), (VIN, G, TX, RX)),
        Part("J2", "C124379", "SWD", (195, 440), (x - 10, height - 107), (V, DIO, CLK, RST, G)),
        Part("U1", "C529330", MCU, (550, 450), (x, y), mcu_pins),
        Part("U2", "C5446", "XC6206P332MR-G", (520, 660), (385, 300), (G, V, VIN)),
        Part("C1", "C19666", "4.7uF", (340, 610), (250, 298), (VIN, G)),
        Part("C2", "C19666", "4.7uF", (690, 610), (538, 335), (V, G)),
        Part("C3", "C14663", "100nF", (395, 310), (x - 50, y - 194), (V, G)),
        Part("C4", "C19666", "4.7uF", (560, 310), (x - 141, y - 258), (V, G)),
        Part("R1", "C23162", "4.7k", (910, 685), (x - 330, y + 45), (V, SCL)),
        Part("R2", "C23162", "4.7k", (910, 605), (x - 330, y - 45), (V, SDA)),
        Part("R3", "C25804", "10k", (155, 260), (x + 152, y - 194), (V, RST)),
        Part("C5", "C14663", "100nF", (155, 180), (x + 52, y - 275), (RST, G)),
    ]
    notes = [(76, 757, "01   POWER  /  5 V in, 3.3 V logic"), (335, 757, "02   REGULATOR  /  3V3"),
             (818, 757, "03   I2C1  /  100 kHz"), (76, 537, "04   SWD  /  VTref out"),
             (337, 561, "05   STM32G030  /  internal HSI"), (76, 321, "06   RESET"),
             (76, 113, "J1: regulated 5 V input. TX / RX are 3.3 V logic. Cross TX and RX at the adapter."),
             (76, 91, "J2: 1 VTref, 2 SWDIO, 3 SWCLK, 4 NRST, 5 GND. Do not power from VTref."),
             (76, 69, "I2C1: PB6 / PB7, AF6. USART2: PA2 / PA3, AF1. Leave shared GPIOs in analog mode.")]
    if "AHT20" in modules:
        parts += [Part("U3", "C2757850", "AHT20", (910, 435), (325, height - 332),
                       (None, V, SCL, SDA, G, None)),
                  Part("C6", "C14663", "100nF", (910, 350), (439, height - 340), (V, G))]
        notes.append((818, 531, "07   TEMPERATURE + RH  /  0x38"))
    if "VEML7700" in modules:
        parts += [Part("U4", "C504893", "VEML7700-TR", (910, 215), (right, height - 422),
                       (SCL, V, G, SDA)),
                  Part("C7", "C14663", "100nF", (1055, 215), (right + 8, height - 317), (V, G))]
        notes.append((818, 302, "08   AMBIENT LIGHT  /  0x10"))
    if "LED" in modules:
        parts += [Part("R4", "C21190", "1k", (397, 177), (right - 112, 317), ("LED_IO", "LED_A")),
                  Part("D1", "C2286", "KT-0603R", (600, 177), (right + 44, 317), ("LED_A", G))]
        notes.append((335, 239, "09   PA4  /  active-high indicator"))
    holes = [[a, b] for a in (130, round(width - 130, 3)) for b in (130, round(height - 130, 3))]
    return {"width": width, "height": height, "holes": holes, "hole_diameter": mil(3.2),
            "parts": [p.record() for p in parts], "notes": [list(n) for n in notes]}
