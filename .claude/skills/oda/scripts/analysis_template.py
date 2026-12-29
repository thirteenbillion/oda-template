"""Template for an analysis saved from a chat (the oda skill's bridge.md).

ODA runs it as   python run.py --data <folder> --out <folder>
A chat redraws its figures with   python run.py --replot <a results folder> --out <folder>

Keep the two halves apart, so a figure can be redrawn from its table alone:
  analyse(data_dir)     does the work and returns one table (a list of row dicts) per figure;
  plot_<name>(rows, out) draws one figure from its table only, and saves it with save(..., data=rows),
                        which writes <name>.png, <name>.pdf and <name>.data.csv.
Replace the example below (a calibration line through points.csv) with the real analysis.
"""
import argparse
import csv
import os

# ---- the skill's figure code (figures.md), verbatim; nature_style() uses ODA's font ----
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


# ---- the analysis: replace with the real one ----

def analyse(data_dir):
    """One table (list of row dicts) per figure name."""
    rows = []
    with open(Path(data_dir) / "points.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append({"dose_nM": float(r["dose_nM"]), "current_nA": float(r["current_nA"])})
    n = len(rows)
    mx = sum(r["dose_nM"] for r in rows) / n
    my = sum(r["current_nA"] for r in rows) / n
    slope = sum((r["dose_nM"] - mx) * (r["current_nA"] - my) for r in rows) / sum((r["dose_nM"] - mx) ** 2 for r in rows)
    for r in rows:
        r["fit_nA"] = my + slope * (r["dose_nM"] - mx)
    return {"calibration": rows}


def plot_calibration(rows, out):
    xs = [float(r["dose_nM"]) for r in rows]
    fig, ax = plt.subplots(figsize=(SINGLE, SINGLE * 0.7), layout="constrained")
    ax.plot(xs, [float(r["current_nA"]) for r in rows], "o", label="measured")
    ax.plot(xs, [float(r["fit_nA"]) for r in rows], "-", label="fit")
    ax.set_xlabel("Dose (nM)")
    ax.set_ylabel("Current (nA)")
    ax.legend()
    save(fig, out, "calibration", data=rows)


PLOTS = {"calibration": plot_calibration}


def read_table(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", help="the data folder ODA fetched")
    ap.add_argument("--out", required=True)
    ap.add_argument("--replot", help="redraw every figure from the <name>.data.csv tables in this folder")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    font = nature_style(font_dir=os.environ.get("ODA_FONTS"))
    if a.replot:
        for name, plot in PLOTS.items():
            found = sorted(Path(a.replot).rglob(f"{name}.data.csv"))
            if found:
                plot(read_table(found[0]), out)
        print(f"redrawn in {out} (font: {font})")
        return
    for name, rows in analyse(a.data).items():
        PLOTS[name](rows, out)
    (out / "summary.md").write_text(f"# Summary\n\nFigures drawn in {font}.\n", encoding="utf-8")


if __name__ == "__main__":
    main()
