"""Draw the graphical abstract at its printed size, 13 cm wide.

    python paper/figures-src/graphical_abstract.py --out DIR

Saves a vector PDF and a PNG of 2656 x 1062 pixels, twice the 1328 x 531 the
journal asks for. The three panels on the method are schematic. The quoted
eICU results are checked against experiments/out/EICU_pooled.csv first, and a
mismatch stops the script.
"""

import argparse
from pathlib import Path

from render_figures import (BLUE, GREY, ORANGE, ROOT, STYLE, check, col,
                            matplotlib, plt, rows, true)

WIDTH, HEIGHT = 1328, 531                            # points of the canvas
INCHES = 13 / 2.54


def check_results():
    five, ten = rows("EICU_pooled", alpha="0.05"), rows("EICU_pooled", alpha="0.1")
    certified = true(ten, "certified")
    check("re-splits certified, 10%", (len(certified), len(ten)), (20, 20))
    check("re-splits certified, 5%", (len(true(five, "certified")), len(five)), (0, 20))
    check("mean answered, %", 100 * col(certified, "coverage").mean(), "89.0")
    check("calibration hospitals", {r["n_cal_carrying"] for r in five + ten}, {"74"})


def draw():
    fig = plt.figure(figsize=(INCHES, INCHES * HEIGHT / WIDTH))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set(xlim=(0, WIDTH), ylim=(0, HEIGHT))
    ax.axis("off")

    def text(x, y, s, **kw):
        """Write s with its top line on the baseline y and even line spacing."""
        for i, line in enumerate(s.splitlines()):
            ax.text(x, y - 34 * i, line, **kw)

    def heading(x, s):
        text(x, 480, s, weight="bold")

    def arrow(x0, x1, y):
        ax.annotate("", (x1, y), (x0, y), arrowprops=dict(
            arrowstyle="-|>", lw=1, color="black", shrinkA=0, shrinkB=0))

    # hospitals: one square each, split 40:20:40
    heading(24, "Hospitals\nare split")
    for y, name, n, colour in ((345, "training", 8, "white"),
                               (250, "auxiliary", 4, "white"),
                               (155, "calibration", 8, BLUE)):
        text(24, y + 24, name)
        for i in range(n):
            ax.add_patch(plt.Rectangle((24 + 25 * i, y - 9), 18, 18, fc=colour,
                                       ec=BLUE if colour == BLUE else GREY, lw=0.8))
    arrow(236, 292, 155)

    # one summary in [0, 1] per calibration hospital
    heading(310, "One bounded\nsummary per\ncalibration\nhospital")
    ax.plot([310, 510], [155, 155], color="black", lw=0.8)
    for x, s in ((310, "0"), (510, "1")):
        ax.plot([x, x], [145, 165], color="black", lw=0.8)
        text(x, 114, s, ha="center")
    for x, y in ((318, 173), (326, 191), (334, 173), (342, 191), (350, 173),
                 (366, 173), (382, 173), (410, 173)):
        ax.plot(x, y, "o", color=BLUE, ms=3.6)
    arrow(528, 580, 155)
    ax.plot([582, 582], [128, 362], color="black", lw=0.8)   # spans both outcomes

    # the walk: thresholds in order, stopped at the first failure
    heading(602, "Betting test walks\nconfidence\nthresholds")
    for y, passed, outcome, colour, ls in (
            (295, 3, "certificate", BLUE, "-"), (155, 0, "refused", ORANGE, "--")):
        for i in range(5):
            x = 614 + 46 * i
            if i < passed:
                ax.plot(x, y + 50, "o", color=BLUE, ms=7)
            elif i == passed:
                ax.plot(x, y + 50, "X", color=ORANGE, ms=7.5, mec="none")
            else:
                ax.plot(x, y + 50, "o", mfc="white", mec=GREY, ms=7, mew=0.7)
        text(707, y - 11, outcome, ha="center", bbox=dict(
            boxstyle="round,pad=0.35", fc="white", ec=colour, lw=1.1, ls=ls))
        arrow(836, 892, y)

    # eICU
    heading(910, "eICU mortality: 74\ncalibration hospitals")
    text(910, 355, "10% budget: certified", color=BLUE, weight="bold")
    text(910, 321, "on 20 of 20 re-splits of\n"
         "one cohort; mean 89.0% of\nheld-out stays answered")
    text(910, 145, "5% budget: refused", color=ORANGE, weight="bold")

    ax.plot([24, WIDTH - 24], [92, 92], color=GREY, lw=0.6)
    text(WIDTH / 2, 56, "If hospitals are independent draws, a certificate bounds answered-stay error\n"
         "by the budget on average over hospitals, not for any single hospital", ha="center")
    return fig


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", required=True, help="directory to write into")
    out = Path(parser.parse_args().out).resolve()
    if out.is_relative_to(ROOT / "experiments"):
        raise SystemExit("refusing to write inside experiments/")
    check_results()
    out.mkdir(parents=True, exist_ok=True)
    matplotlib.rcdefaults()                          # ignore personal settings
    matplotlib.rcParams.update(STYLE)
    figure = draw()
    figure.savefig(out / "graphical_abstract.pdf", metadata={"CreationDate": None})
    figure.savefig(out / "graphical_abstract.png", dpi=2 * WIDTH / INCHES)
    print(out / "graphical_abstract.pdf")
