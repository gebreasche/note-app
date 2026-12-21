"""Slides as plain drawing instructions: every shape already placed in points on the slide, with its fill, line and text
styles resolved (layout/master/theme inheritance is done by the readers).  slide_render draws this."""
from dataclasses import dataclass, field


@dataclass
class Fill:
    kind: str = "solid"                 # solid | grad | image
    color: str = "#000000"
    alpha: float = 1.0
    stops: list = field(default_factory=list)       # [(position 0..1, "#rrggbb")]
    angle: float = 90.0                 # gradient direction in degrees (0 = left to right, 90 = top to bottom)
    image: bytes = b""


@dataclass
class Line:
    width: float = 0.75
    color: str = "#000000"
    dash: str = ""                      # "" solid | dash | dot | dashdot
    head: str = ""                      # arrow at the start: "" | arrow | oval | diamond
    tail: str = ""                      # ... at the end
    alpha: float = 1.0


@dataclass
class Run:
    text: str
    size: float = 18.0
    b: bool = False
    i: bool = False
    u: bool = False
    s: bool = False
    color: str = "#000000"
    font: str = ""
    base: int = 0                       # percent: >0 superscript, <0 subscript
    link: str = ""
    caps: bool = False


@dataclass
class Para:
    runs: list = field(default_factory=list)
    algn: str = "l"                     # l c r j
    level: int = 0
    bullet: tuple = ()                  # () | ("char", "•") | ("num", "arabicPeriod", start)
    bullet_color: str = ""
    marl: float = 0.0
    indent: float = 0.0
    line: float = 1.0                   # multiple of the font's line height (or -points for an exact height)
    before: float = 0.0
    after: float = 0.0
    end_size: float = 18.0


@dataclass
class TextBody:
    paras: list = field(default_factory=list)
    inset: tuple = (7.2, 3.6, 7.2, 3.6)
    anchor: str = "t"                   # t | ctr | b
    wrap: bool = True
    scale: float = 1.0                  # fonts shrunk by the file's own "shrink text on overflow" setting
    line_reduce: float = 0.0
    vert: str = ""                      # "" | vert | vert270


@dataclass
class Cell:
    text: TextBody = None
    fill: Fill = None
    borders: tuple = (None, None, None, None)       # left, top, right, bottom: Line or None
    span: int = 1
    rowspan: int = 1
    merged: bool = False                # covered by a span from another cell


@dataclass
class Table:
    cols: list = field(default_factory=list)        # widths in points
    rows: list = field(default_factory=list)        # [(height, [Cell])]


@dataclass
class Shape:
    kind: str = "rect"                  # rect roundRect ellipse triangle diamond ... line pic table path text
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0
    rot: float = 0.0
    flip_h: bool = False
    flip_v: bool = False
    fill: Fill = None
    line: Line = None
    text: TextBody = None
    pic: bytes = b""
    crop: tuple = (0, 0, 0, 0)          # fractions cut from left, top, right, bottom
    table: Table = None
    path: list = field(default_factory=list)        # custom geometry: [(w, h, [[("M",x,y) | ("L",x,y) | ("C",x1,y1,x2,y2,x,y) | ("Z",)]])]
    adj: float = 0.0                    # rounded corner radius fraction, arrow head sizes ...
    note: str = ""                      # what could not be drawn ("chart", "SmartArt" ...)
    link: str = ""
    is_title: bool = False


@dataclass
class Slide:
    w: float = 720.0
    h: float = 405.0
    bg: Fill = None
    shapes: list = field(default_factory=list)
    title: str = ""
    notes: str = ""


@dataclass
class Deck:
    slides: list = field(default_factory=list)
    title: str = ""
