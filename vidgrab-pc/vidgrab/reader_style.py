"""How pages look: colour themes and, for e-books, font / line spacing / margins. Saved with the reader's settings."""
from dataclasses import asdict, dataclass, fields

THEMES = {                       # name -> (page background, text colour); None = the page exactly as the book has it
    "Paper": None,
    "Sepia": ("#F4ECD8", "#433422"),
    "Night": ("#1A1C1E", "#D2D2D2"),
    "True black": ("#000000", "#B8B8B8"),
    "Forest": ("#0F1A14", "#CDE5D6"),
}
CUSTOM = "Custom"
FONTS = {"Book's own": "", "Serif": "serif", "Sans-serif": "sans-serif", "Monospace": "monospace"}
SPACING = {"Book's own": 0.0, "Tight (1.2)": 1.2, "Normal (1.4)": 1.4, "Relaxed (1.6)": 1.6, "Loose (1.8)": 1.8,
           "Very loose (2.0)": 2.0}
MARGINS = {"Book's own": -1.0, "None": 0.0, "Narrow": 1.0, "Medium": 2.0, "Wide": 3.5}


@dataclass
class ReaderStyle:
    theme: str = "Paper"
    custom_bg: str = "#F4ECD8"
    custom_fg: str = "#222222"
    font: str = "Book's own"
    spacing: str = "Book's own"
    margin: str = "Book's own"
    justify: bool = False

    @classmethod
    def from_dict(cls, d):
        known = {f.name for f in fields(cls)}
        st = cls(**{k: v for k, v in (d or {}).items() if k in known})
        if st.theme != CUSTOM and st.theme not in THEMES:
            st.theme = "Paper"
        st.font = st.font if st.font in FONTS else "Book's own"
        st.spacing = st.spacing if st.spacing in SPACING else "Book's own"
        st.margin = st.margin if st.margin in MARGINS else "Book's own"
        return st

    def to_dict(self):
        return asdict(self)

    def colors(self):
        """(background, text) hex colours, or None for the book's own colours."""
        if self.theme == CUSTOM:
            return self.custom_bg, self.custom_fg
        return THEMES.get(self.theme)

    def css(self):
        """Extra style rules for e-books (empty when everything is left as the book has it)."""
        rules = []
        sel = "body,p,div,span,li,blockquote,td,h1,h2,h3,h4,h5,h6"
        if FONTS[self.font]:
            rules.append(f"{sel}{{font-family:{FONTS[self.font]} !important}}")
        if SPACING[self.spacing]:
            rules.append(f"body,p,div,li,blockquote{{line-height:{SPACING[self.spacing]} !important}}")
        if MARGINS[self.margin] >= 0:
            m = MARGINS[self.margin]
            rules.append(f"body{{margin-left:{m}em !important;margin-right:{m}em !important}}")
        if self.justify:
            rules.append("p{text-align:justify !important}")
        return "\n".join(rules)


def luminance(hex_color):
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b
