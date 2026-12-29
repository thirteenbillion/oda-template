"""ODA toy analysis: fit a calibration line to synthetic dose-response data.

    python run.py --out out --config configs/quick.yml

Follows ODA's rule for commands: reads settings only from --config, writes only into --out,
never asks for input, and fails with an error rather than carrying on.
"""
import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import yaml


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--config", required=True, type=Path)
    a = ap.parse_args()
    cfg = yaml.safe_load(a.config.read_text(encoding="utf-8"))

    rng = np.random.default_rng(cfg["seed"])
    dose = np.repeat(np.asarray(cfg["doses_nM"], dtype=float), cfg["replicates"])
    current = 2.0 + 3.5 * np.log10(dose) + rng.normal(0, cfg["noise_na"], dose.size)

    x = np.log10(dose)
    slope, intercept = np.polyfit(x, current, 1)
    boots = []
    for _ in range(cfg["bootstrap"]):
        i = rng.integers(0, dose.size, dose.size)
        boots.append(np.polyfit(x[i], current[i], 1)[0])
    lo, hi = np.percentile(boots, [2.5, 97.5])

    (a.out / "summary").mkdir(parents=True, exist_ok=True)
    (a.out / "figures").mkdir(exist_ok=True)
    (a.out / "arrays").mkdir(exist_ok=True)

    summary = {"profile": cfg["profile"], "n": int(dose.size), "slope_na_per_decade": float(slope),
               "slope_ci95": [float(lo), float(hi)], "intercept_na": float(intercept)}
    (a.out / "summary" / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    with open(a.out / "summary" / "points.csv", "w", encoding="utf-8") as f:
        f.write("dose_nM,current_nA\n")
        f.writelines(f"{d:g},{c:.6f}\n" for d, c in zip(dose, current))

    fig, ax = plt.subplots(figsize=(4.5, 3.2), dpi=150)
    ax.scatter(dose, current, s=10, alpha=0.6, label="measurements")
    grid = np.logspace(np.log10(dose.min()), np.log10(dose.max()), 50)
    ax.plot(grid, intercept + slope * np.log10(grid), label="fit")
    ax.set_xscale("log")
    ax.set_xlabel("dose (nM)")
    ax.set_ylabel("current (nA)")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(a.out / "figures" / "calibration.png")
    plt.close(fig)

    # Bulky and exactly regenerable, so oda.yml leaves it out of the archive.
    np.savez(a.out / "arrays" / "bootstrap.npz", slopes=np.asarray(boots), dose=dose, current=current)
    # Archived but not committed: what you'd open only when something looks wrong.
    (a.out / "log.txt").write_text(f"bootstrap resamples: {len(boots)}\n", encoding="utf-8")

    (a.out / "report.md").write_text(
        f"# Toy calibration ({cfg['profile']})\n\n"
        f"Slope {slope:.3f} nA per decade of dose (95% CI {lo:.3f} to {hi:.3f}), from {dose.size} points.\n\n"
        "![calibration](figures/calibration.png)\n", encoding="utf-8")
    print(f"slope {slope:.3f} nA/decade, CI [{lo:.3f}, {hi:.3f}], n={dose.size}")


if __name__ == "__main__":
    main()
