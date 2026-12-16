"""Serialize timeline drawings as standalone HTML or light SVG and PNG."""

from argparse import ArgumentTypeError
from html import escape
from pathlib import Path
from string import Template
from xml.etree import ElementTree as ET

HERE = Path(__file__).parent
# SVG and PNG use the light palette. HTML follows the browser or embedding page.
PALETTE = {
    "paper": ("white", "#101d29"),
    "ink": ("#102e42", "#ecf5fa"),
    "muted": ("#435f6d", "#aec5d1"),
    "teal": ("#10737a", "#65d5cc"),
    "grid": ("#e3ebef", "#314454"),
    "tick": ("#a0b8bc", "#829baa"),
    "rule": ("#d9e5e8", "#385063"),
    # Discrete steps from strongest to weakest contrast against the page.
    "inference": ("#151854", "#deffca"),
    "queue": ("#3065d9", "#45d1ba"),
    "other": ("#18a5a1", "#198bc0"),
    "setup": ("#8fd4be", "#415c9b"),
    "verifier": ("#c8e8da", "#37436b"),
    "idle": ("#edf2f5", "#233141"),
    "unknown": ("#cbbba7", "#917f6b"),
    "retry": ("#b75210", "#ff9853"),
}


class Canvas:
    """Draw once and resolve colors for either standalone SVG or inline HTML."""

    def __init__(self, width, height, title):
        self.title = title
        self.root = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", width=str(width),
                               height=str(height), viewBox=f"0 0 {width} {height}",
                               attrib={"font-family": "DejaVu Sans, sans-serif"})
        ET.SubElement(self.root, "title").text = title
        self.fills = []
        self.rect(0, 0, width, height, "paper")

    def text(self, x, y, value, size=14, color="ink", weight=400, anchor="start"):
        attrs = {"font-size": str(size), "font-weight": str(weight), "text-anchor": anchor}
        node = ET.SubElement(self.root, "text", attrs, x=str(x), y=str(y))
        node.text = value
        self.fills.append((node, color))

    def rect(self, x, y, width, height, fill, tip=None):
        bar = ET.SubElement(self.root, "rect", x=f"{x:.4f}", y=str(y), width=f"{width:.4f}",
                            height=str(height))
        self.fills.append((bar, fill))
        if tip:
            ET.SubElement(bar, "title").text = tip

    def svg(self, *, inline=False):
        for node, fill in self.fills:
            if isinstance(fill, tuple):  # Continuous heatmap
                light, dark = fill
                color = f"light-dark({light}, {dark})" if inline else light
            else:
                color = f"var(--{fill})" if inline else PALETTE[fill][0]
            node.set("fill", color)
        ET.indent(self.root)
        return ET.tostring(self.root, encoding="unicode") + "\n"

    def html(self):
        palette = "\n      ".join(f"--{key}: light-dark({light}, {dark});"
                                  for key, (light, dark) in PALETTE.items())
        template = Template((HERE / "timeline.html").read_text(encoding="utf-8"))
        return template.substitute(title=escape(self.title), palette=palette, svg=self.svg(inline=True),
                                   frame=(HERE / "frame.js").read_text(encoding="utf-8"))

    def write(self, path, *, png=False):
        path.parent.mkdir(parents=True, exist_ok=True)
        html = path.suffix.lower() == ".html"
        drawing = self.html() if html else self.svg()
        path.write_text(drawing, encoding="utf-8")
        if png:
            save_png(path.with_suffix(".png"), self.svg() if html else drawing)


def output_path(value):
    path = Path(value)
    if path.suffix.lower() not in (".html", ".svg"):
        raise ArgumentTypeError("expected a .html or .svg path")
    return path


def save_png(path, drawing):
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf, GLib
    except (ImportError, ValueError) as error:
        raise ValueError("PNG export requires PyGObject and GdkPixbuf") from error
    try:
        loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
        loader.write(drawing.encode("utf-8"))
        loader.close()
        loader.get_pixbuf().savev(str(path), "png", [], [])
    except GLib.Error as error:
        raise ValueError(f"PNG export failed for {path}: {error}") from error
