"""Genera una figura limpia y vectorial para el informe en LaTeX."""
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter, MultipleLocator


ROOT = Path(__file__).resolve().parent
INPUT = ROOT / "data/results/sensibilidad/resumen.csv"
OUTPUT = ROOT / "docs/figuras"


SCENARIOS = {
    "base": ("Sin restricciones", "Sin permanencia mínima"),
    "operadores_max20": ("Máx. 20 cambios", "Sin permanencia mínima"),
    "operadores_max10": ("Máx. 10 cambios", "Sin permanencia mínima"),
    "operadores_base40": ("Mín. 40% oficial", "Permanencia mínima aislada"),
    "operadores_base50": ("Mín. 50% oficial", "Permanencia mínima aislada"),
    "operadores_base80": ("Mín. 80% oficial", "Permanencia mínima aislada"),
    "operadores_base100": ("100% oficial", "Permanencia mínima aislada"),
    "operadores_max20_base40": ("20 cambios + 40%", "Política combinada"),
    "operadores_max20_base80": ("20 cambios + 80%", "Política combinada"),
}

# Paleta sobria y distinguible también en impresión. La forma refuerza cada grupo.
STYLES = {
    "Sin permanencia mínima": {"color": "#526777", "marker": "o"},
    "Permanencia mínima aislada": {"color": "#9A7B58", "marker": "s"},
    "Política combinada": {"color": "#176B68", "marker": "D"},
}

# Posiciones manuales verificadas para evitar cruces entre texto y puntos.
OFFSETS = {
    "base": (-8, 10, "right", "bottom"),
    "operadores_max20": (10, 8, "left", "bottom"),
    "operadores_max10": (-10, -15, "right", "top"),
    "operadores_base40": (-10, 10, "right", "bottom"),
    "operadores_base50": (-10, -15, "right", "top"),
    "operadores_base80": (10, 10, "left", "bottom"),
    "operadores_base100": (10, -12, "left", "top"),
    "operadores_max20_base40": (12, 15, "left", "bottom"),
    "operadores_max20_base80": (12, -15, "left", "top"),
}


def usd_millions(value, _position=None):
    """Formatea el eje vertical en millones de dólares."""
    return f"USD {value / 1e6:.1f} M".replace(".", ",")


def load_rows():
    """Carga únicamente los escenarios incluidos en la figura."""
    df = pd.read_csv(INPUT).set_index("etiqueta")
    rows = []
    for key, (label, family) in SCENARIOS.items():
        result = df.loc[key]
        rows.append(
            {
                "key": key,
                "label": label,
                "family": family,
                "changes": int(result.interchanges),
                "margin": float(result.margen_usd),
            }
        )
    return rows


def axis_for(row, left_axis, right_axis):
    """Asigna cada observación al tramo correspondiente del eje cortado."""
    return left_axis if row["changes"] <= 60 else right_axis


def main():
    rows = load_rows()

    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "axes.titlesize": 15,
            "axes.labelsize": 10.5,
            "axes.titleweight": "semibold",
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
        }
    )

    # El corte horizontal amplía la zona de 0--60 cambios, donde están las
    # políticas operativamente relevantes, sin alterar la escala en cada tramo.
    fig, (ax_left, ax_right) = plt.subplots(
        1,
        2,
        sharey=True,
        figsize=(10.2, 5.8),
        gridspec_kw={"width_ratios": (1.35, 1.0), "wspace": 0.06},
    )
    fig.patch.set_facecolor("white")

    for axis in (ax_left, ax_right):
        axis.set_facecolor("white")
        axis.set_ylim(6.25e6, 7.66e6)
        axis.yaxis.set_major_locator(MultipleLocator(0.2e6))
        axis.grid(axis="y", color="#E1E5E8", linewidth=0.75, zorder=0)
        axis.grid(axis="x", visible=False)
        axis.spines["top"].set_visible(False)
        axis.spines["right"].set_visible(False)
        axis.spines["left"].set_color("#8A949B")
        axis.spines["bottom"].set_color("#8A949B")
        axis.tick_params(colors="#3E474D")

    ax_left.set_xlim(-5, 62)
    ax_right.set_xlim(95, 225)
    ax_left.xaxis.set_major_locator(MultipleLocator(10))
    ax_right.xaxis.set_major_locator(MultipleLocator(25))
    ax_left.yaxis.set_major_formatter(FuncFormatter(usd_millions))
    ax_right.tick_params(axis="y", left=False, labelleft=False)
    ax_right.spines["left"].set_visible(False)

    # Marcas de quiebre en el eje x.
    break_style = dict(color="#8A949B", clip_on=False, linewidth=1.1)
    ax_left.plot((0.985, 1.015), (-0.012, 0.012), transform=ax_left.transAxes, **break_style)
    ax_right.plot((-0.015, 0.015), (-0.012, 0.012), transform=ax_right.transAxes, **break_style)

    for family, style in STYLES.items():
        group = [row for row in rows if row["family"] == family]
        for axis in (ax_left, ax_right):
            visible = [row for row in group if axis_for(row, ax_left, ax_right) is axis]
            if not visible:
                continue
            axis.scatter(
                [row["changes"] for row in visible],
                [row["margin"] for row in visible],
                s=75,
                color=style["color"],
                marker=style["marker"],
                edgecolor="white",
                linewidth=1.0,
                zorder=4,
            )

    # Referencia operacional del análisis de sensibilidad.
    ax_left.axvline(20, color="#AAB2B7", linewidth=1.0, linestyle=(0, (4, 4)), zorder=1)
    ax_left.text(
        20.8,
        6.29e6,
        "límite: 20",
        color="#727C83",
        fontsize=8.6,
        ha="left",
        va="bottom",
    )

    for row in rows:
        axis = axis_for(row, ax_left, ax_right)
        dx, dy, horizontal, vertical = OFFSETS[row["key"]]
        is_recommended = row["key"] == "operadores_max20_base40"
        axis.annotate(
            row["label"],
            xy=(row["changes"], row["margin"]),
            xytext=(dx, dy),
            textcoords="offset points",
            ha=horizontal,
            va=vertical,
            fontsize=8.9,
            fontweight="semibold" if is_recommended else "normal",
            color="#145C59" if is_recommended else "#2F363B",
            arrowprops={
                "arrowstyle": "-",
                "color": "#AAB2B7",
                "linewidth": 0.65,
                "shrinkA": 3,
                "shrinkB": 5,
            },
            zorder=5,
        )

    recommended = next(row for row in rows if row["key"] == "operadores_max20_base40")
    ax_left.scatter(
        [recommended["changes"]],
        [recommended["margin"]],
        s=155,
        facecolors="none",
        edgecolors="#176B68",
        linewidths=1.4,
        zorder=3,
    )

    fig.suptitle(
        "Margen semanal frente a cambios de operador",
        x=0.09,
        y=0.965,
        ha="left",
        color="#1F2A30",
    )
    fig.text(
        0.09,
        0.905,
        "Las alternativas preferibles se ubican hacia arriba y a la izquierda.",
        ha="left",
        color="#657078",
        fontsize=9.8,
    )
    fig.supxlabel("Cambios de operador durante la semana", x=0.53, y=0.105, fontsize=10.5)
    ax_left.set_ylabel("Margen semanal validado")

    legend = [
        Line2D(
            [0],
            [0],
            marker=style["marker"],
            color="none",
            label=family,
            markerfacecolor=style["color"],
            markeredgecolor="white",
            markersize=7.5,
        )
        for family, style in STYLES.items()
    ]
    fig.legend(
        handles=legend,
        loc="lower center",
        bbox_to_anchor=(0.53, 0.005),
        ncol=3,
        frameon=False,
        fontsize=8.8,
        handletextpad=0.5,
        columnspacing=1.4,
    )

    OUTPUT.mkdir(parents=True, exist_ok=True)
    fig.subplots_adjust(left=0.09, right=0.985, top=0.82, bottom=0.2)
    for suffix in ("pdf", "png"):
        fig.savefig(
            OUTPUT / f"sensibilidad_operadores_tradeoff.{suffix}",
            dpi=300,
            bbox_inches="tight",
            facecolor="white",
        )
    plt.close(fig)
    print(OUTPUT / "sensibilidad_operadores_tradeoff.pdf")


if __name__ == "__main__":
    main()
