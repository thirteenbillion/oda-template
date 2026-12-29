# Figures: Nature's style by default

Every figure an analysis makes follows this unless the person asks for something else (their
words win, and say what you changed). It keeps figures ready for a paper without rework.

## Every figure is saved in the repo

A figure exists only once it is in the repo, made by a script that is in the repo too, so it can
be traced and remade. ODA commits every figure file a run writes into `{out}` (PNG, PDF, SVG,
JPEG, TIFF, EPS, GIF, WebP), whether or not `outputs.commit` names it; if the caps leave no
room, the record's warning `figures_not_committed` names the ones only in the archive.

So in a chat, never leave a figure only in the conversation. When you make one there (to look at
data quickly, or because they asked), also save the script that makes it as a saved analysis
(`bridge.md`): it reruns on GitHub and commits the figure, its script and a run record. Say so in
the same reply, with the link or the commit. If they say they do not want it saved, do as they
say, and say once that the figure will not be in the repo.

## Nature's own specifications

From Nature's research figure guide ("Preparing figures: our specifications" and "Building and
exporting figure panels", research-figure-guide.nature.com) and its final-artwork guide
(nature.com/documents/nature-final-artwork.pdf), as found on 2026-11-28. Check the current guide
before a real submission; the pages differ on small details.

| | Nature's rule |
|---|---|
| Width | 89 mm (single column), 120 to 136 mm (one and a half), 183 mm (double). Height at most 247 mm |
| Typeface | Sans-serif, Helvetica or Arial, the same in every figure of the paper |
| Text size | 5 to 7 pt at the printed size |
| Panel labels | 8 pt, bold, upright, lowercase: **a**, **b**, **c** |
| Graphs and charts | Vector (PDF or EPS), with text kept as editable text, not outlines |
| Images (photos, micrographs) | At least 300 dpi at the printed size |
| Colour | RGB. Avoid colour pairs colour-blind readers cannot tell apart (red with green above all); add shapes or line styles so colour is not the only cue |
| Axes | Units in the axis label, for example `Current (nA)`; tick marks on the axis |

## ODA's defaults (not Nature's rules; minimal by choice)

- **Closed plot border**: all four sides of each plot drawn, 0.5 pt, ticks outward.
- **No title inside the figure** and no gridlines; the caption carries the title, in `summary.md`.
- Data lines 1 pt, markers 3 pt, error-bar caps small.
- **Colours**: Okabe-Ito for categories (black, orange, sky blue, green, blue, vermillion,
  purple; its yellow only for fills). For a continuous scale, `viridis` or `cividis`; never `jet`
  or a rainbow.
- Legend without a frame, never covering data: look at the PNG, and move the legend outside if
  it does.
- Error bars and bands: say in the caption what they are (SD, SEM or 95% CI) and the n.
- **Every figure saved twice**, same name: a PNG (300 dpi) to view, a PDF (vector, fonts as
  text) for a paper. Close each figure after saving.
- Sized at the width it will be printed (89 or 183 mm), so the 5 to 7 pt text is true size.

## The code to use

Paste this into the script (it needs only matplotlib) and call `nature_style()` first:

```python
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

MM = 1 / 25.4
SINGLE, ONE_HALF, DOUBLE, MAX_HEIGHT = 89 * MM, 136 * MM, 183 * MM, 247 * MM
OKABE_ITO = ["#000000", "#E69F00", "#56B4E9", "#009E73", "#0072B2", "#D55E00", "#CC79A7", "#F0E442"]


def nature_style(font_dir=None):
    """Nature's figure style with a closed border. Returns the font actually used.

    ODA's own copy of TeX Gyre Heros (Helvetica's letter shapes, free to share) is used whenever it
    is found, so every run uses the same font: on GitHub's computers ODA sets ODA_FONTS to it; in
    a chat, pass the skill's fonts/ folder as font_dir."""
    import os
    d = font_dir or os.environ.get("ODA_FONTS")
    ours = sorted(Path(d).glob("texgyreheros-*.otf")) if d else []
    for f in ours:
        font_manager.fontManager.addfont(str(f))
    wanted = ["TeX Gyre Heros"] if ours else ["Helvetica", "TeX Gyre Heros", "Nimbus Sans", "Arial",
                                               "Liberation Sans", "DejaVu Sans"]
    have = {f.name for f in font_manager.fontManager.ttflist}
    font = next((f for f in wanted if f in have), "DejaVu Sans")
    plt.rcParams.update({
        "font.family": "sans-serif", "font.sans-serif": [font],
        "mathtext.fontset": "custom", "mathtext.rm": font, "mathtext.it": f"{font}:italic",
        "mathtext.bf": f"{font}:bold", "mathtext.sf": font, "mathtext.cal": font,   # $...$ too
        "font.size": 7, "axes.labelsize": 7, "axes.titlesize": 7, "legend.fontsize": 6,
        "xtick.labelsize": 6, "ytick.labelsize": 6, "legend.frameon": False,
        "axes.linewidth": 0.5, "axes.spines.top": True, "axes.spines.right": True, "axes.grid": False,
        "xtick.major.width": 0.5, "ytick.major.width": 0.5, "xtick.major.size": 2.5, "ytick.major.size": 2.5,
        "xtick.direction": "out", "ytick.direction": "out",
        "lines.linewidth": 1.0, "lines.markersize": 3, "errorbar.capsize": 1.5,
        "axes.prop_cycle": plt.cycler(color=OKABE_ITO),
        "pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none",
        "savefig.dpi": 300, "figure.dpi": 150,
    })
    return font


def panel_label(ax, letter):
    ax.text(-0.18, 1.04, letter, transform=ax.transAxes, fontsize=8, fontweight="bold", va="bottom", ha="left")


def save(fig, out, name, data=None):
    """PNG and PDF of the figure; with data (the rows it plots: a list of dicts, or a table with
    to_csv), also name.data.csv, so a chat can redraw it and attach it."""
    for ext in ("png", "pdf"):
        fig.savefig(Path(out) / f"{name}.{ext}")
    plt.close(fig)
    if data is None:
        return
    path = Path(out) / f"{name}.data.csv"
    if hasattr(data, "to_csv"):
        data.to_csv(path, index=False)
        return
    import csv
    rows = list(data)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else [])
        w.writeheader()
        w.writerows(rows)
```

Make each figure at its printed width, `fig, ax = plt.subplots(figsize=(SINGLE, 60 * MM),
layout="constrained")`, and save with `save(fig, out, "name", data=rows)`, passing the rows the figure
plots (a list of dicts, or a pandas table), so a chat can redraw and attach it (`bridge.md`). Do not use `bbox_inches="tight"`:
it changes the width.

Numbers on axes, in legends and in labels have no thousands separators: 1000 and 5000, not 1,000
or 5,000. For ticks at chosen values on a log axis, `ax.set_xticks(values)` with
`ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))` and
`ax.xaxis.set_minor_locator(NullLocator())` gives 50, 100, 1000, 5000.
Write units as plain text ("Current (µA)"), not math (`$\mu$A` sets the µ in italic); keep `$...$`
for symbols that are italic anyway, such as $n$ or $I$.

**The font.** Helvetica and Arial cannot be shipped (their licences forbid it), and are usually
not on a Linux runner. ODA therefore ships TeX Gyre Heros (Regular, Bold, Italic and Bold Italic,
GUST Font License), a free font with Helvetica's letter shapes, and `nature_style()` uses it whenever
it finds it: on GitHub's computers ODA sets `ODA_FONTS` to its copy, so every run uses the same font
whatever the runner image has. In a chat, call `nature_style(font_dir="<this skill's folder>/fonts")`;
in a project repo (Claude Code), the fonts are at `.oda/src/oda/fonts`. If the font it returns is
not TeX Gyre Heros, the font folder was not found: fix the path rather than accept another font
(DejaVu Sans, matplotlib's fallback, looks clearly different). Write the font it returned into
`summary.md`. For a submission that requires Helvetica or Arial, the PDF's text is editable and can
be reset in that font.

Checked on 2026-12-22: this code makes an 89 mm figure at 300 dpi, with a PDF whose text
is an embedded font (not outlines), and with ODA's fonts the PDF embeds TeX Gyre Heros in all four
faces.
