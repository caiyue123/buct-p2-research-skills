"""Estimation graphics with source-data tables. Only plot computed observations and intervals."""

import textwrap

import numpy as np
from design import TWO
from estimate import grouped_arrays
from matplotlib import font_manager, ft2font, rc_context
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator

INK = "#152F42"
MUTE = "#4A6473"
GRID = "#D9E3E8"
TEAL = "#00796F"
BRICK = "#B64B27"
COLORS = [TEAL, BRICK, "#465DB3", "#914D84", "#827322", "#1767A1", "#714B33"]
SHAPES = ["o", "^", "s", "D", "v", "P", "X"]


def short(x):
    if x is None:
        return "NA"
    return f"{x:.3g}" if x != 0 else "0"


def label(c, s, fallback, width=25):
    s = str(s)
    t = str(c.get("labels", {}).get(s, s))
    if not all(ord(ch) in c["_glyphs"] for ch in t) or not t.strip():
        t = fallback
    if len(t) > width:
        t = t[: width - 3] + "..."
    t = t.replace("_", " ")
    used = c.setdefault("_shown_labels", {})
    if t in used and used[t] != s:
        t = fallback
        suffix = 2
        while t in used and used[t] != s:
            t = fallback + "-" + str(suffix)
            suffix += 1
    used[t] = s
    if t != s.replace("_", " "):
        c["_legend"][t] = s
    return t


def unit(c, u):
    if u == "百分点":
        return "percentage points"
    if u.startswith("原表刻度"):
        return "source scale"
    return label(c, u, "see report", 18)


def canvas(h, title, sub):
    fig = Figure(figsize=(12.6, h), dpi=155, facecolor="white")
    FigureCanvasAgg(fig)
    fig.text(0.05, 1 - 0.34 / h, title, fontsize=15.5, weight="bold", color=INK, va="center")
    fig.text(0.05, 1 - 0.68 / h, sub, fontsize=10.2, color=MUTE, va="center")
    fig.add_artist(Line2D([0.05, 0.95], [1 - 0.91 / h] * 2, color=GRID, lw=1.05, transform=fig.transFigure))
    return fig


def axis(fig, panel, title, grid="y"):
    ax = fig.add_axes(panel)
    ax.set_title(title, loc="left", pad=14, fontsize=11.5, color=INK, weight="bold")
    ax.spines[["right", "top"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color("#9EB0BB")
    ax.grid(axis=grid, color=GRID, linewidth=0.65)
    ax.set_axisbelow(True)
    ax.tick_params(length=3, color="#9EB0BB", labelcolor=MUTE, pad=4)
    return ax


def finish(fig, foot, path):
    fig.text(0.05, 0.23 / fig.get_figheight(), foot, color=MUTE, fontsize=9, va="center")
    fig.savefig(
        path,
        facecolor="white",
        dpi=155,
        bbox_inches="tight",
        pad_inches=0.20,
        metadata={"Software": "evidence-stats"},
    )
    fig.clear()


def coords(h, left=0.085, width=0.40):
    return [left, 1.10 / h, width, 1 - 2.65 / h]


def forest(ax, rows, xlab, lim=None, guide=0.0):
    vals = []
    for _, b, ci, col in rows:
        if b is not None:
            vals.append(float(b))
        if ci and None not in ci:
            vals += list(map(float, ci))
    if guide is not None:
        vals.append(guide)
        ax.axvline(guide, color="#6F818A", ls=(0, (3, 3)), lw=1.1, zorder=1)
    if not lim:
        lo, hi = (min(vals), max(vals)) if vals else (-1, 1)
        span = (hi - lo) or max(abs(hi), 1)
        lim = (lo - 0.15 * span, hi + 0.15 * span)
    ax.set_xlim(*lim)
    ax.set_ylim(len(rows) - 0.3, -0.7)
    ax.set_yticks(range(len(rows)), [a for a, *_ in rows], fontsize=9)
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0, pad=7)
    ax.set_xlabel(xlab)
    for i, (name, b, ci, col) in enumerate(rows):
        if b is None and not (ci and None not in ci):
            ax.text(
                0.5,
                i,
                "Not estimable",
                bbox=dict(facecolor="white", edgecolor="none", pad=2),
                ha="center",
                va="center",
                fontsize=8.8,
                color=MUTE,
                transform=ax.get_yaxis_transform(),
            )
            continue
        if ci and None not in ci:
            ax.plot(ci, [i, i], color=col, lw=2.25, solid_capstyle="round")
            ax.scatter(ci, [i, i], color=col, marker="|", s=55, linewidths=1.3)
        if b is None:
            continue
        ax.scatter([b], [i], color=col, edgecolor="white", s=72, lw=1.1, zorder=4)
        if len(rows) <= 9:
            r = (b - lim[0]) / (lim[1] - lim[0])
            ax.annotate(
                short(b),
                (b, i),
                xytext=(0, -15),
                textcoords="offset points",
                ha="left" if r < 0.12 else "right" if r > 0.88 else "center",
                fontsize=9.2,
                weight="bold",
                color=col,
            )
    ax.xaxis.set_major_locator(MaxNLocator(5))


def distribution(ax, arms, labels, measure):
    rng = np.random.default_rng(17)
    k = len(arms)
    ax.set_ylabel(measure)
    ax.set_xticks(range(k), [lab + "\nn = " + str(len(a)) for a, lab in zip(arms, labels)], fontsize=9)
    ax.set_xlim(-0.56, k - 0.44)
    for i, a in enumerate(arms):
        if not len(a):
            continue
        col = COLORS[i % len(COLORS)]
        q1, b, q3 = np.quantile(a, [0.25, 0.5, 0.75])
        jitter = rng.uniform(-0.22, 0.22, len(a))
        if len(a) < 45:
            for x in set(a):
                t = np.where(a == x)[0]
                if len(t) > 1:
                    jitter[t] = np.linspace(-0.22, 0.22, len(t))
        ax.scatter(
            i + jitter,
            a,
            s=23 if len(a) < 85 else 11,
            alpha=0.58 if len(a) < 85 else 0.36,
            marker=SHAPES[i % len(SHAPES)],
            facecolors=col,
            edgecolors="white",
            linewidths=0.4,
        )
        ax.plot([i + 0.31] * 2, [q1, q3], lw=3, color=INK, solid_capstyle="round")
        ax.plot([i + 0.23, i + 0.39], [b] * 2, lw=2, color=INK)
        ax.scatter(i, a.mean(), s=68, marker="D", color="white", edgecolor=INK, zorder=5, linewidth=1.6)
    ax.margins(y=0.13)


def scatter(ax, x, y, col, symbol="o", fit=False):
    if not len(x):
        return
    ax.scatter(
        x,
        y,
        s=22 if len(x) < 300 else 11,
        c=col,
        alpha=0.66 if len(x) < 300 else 0.36,
        marker=symbol,
        edgecolor="white",
        linewidths=0.3,
    )
    if fit and len(x) >= 3 and np.ptp(x) > 0 and np.ptp(y) > 0:
        t = np.array([x.min(), x.max()])
        ax.plot(t, np.polyval(np.polyfit(x, y, 1), t), color=col, lw=1.75)


def pairs(ax, a, b, names, measure):
    if len(a) <= 28:
        ax.grid(False)
        ax.grid(axis="x", color=GRID, linewidth=0.65)
        for i, (x, y) in enumerate(zip(a, b)):
            ax.plot([x, y], [i] * 2, lw=1.4, c="#879FAB", zorder=1)
        for arr, col, m, lab in zip((a, b), COLORS, SHAPES, names):
            ax.scatter(arr, range(len(arr)), s=46, c=col, marker=m, label=lab, zorder=3)
        ax.set_xlabel(measure)
        ax.set_ylabel("Matched unit (ordered by ID)")
        step = max(1, len(a) // 7)
        ax.set_yticks(range(0, len(a), step), [str(i + 1) for i in range(0, len(a), step)])
        ax.set_ylim(-1, len(a) + max(1, len(a) * 0.16))
        ax.legend(loc="upper left", frameon=False, ncol=2, fontsize=8.7)
    else:
        scatter(ax, a, b, TEAL)
        lo = min(a.min(), b.min())
        hi = max(a.max(), b.max())
        ax.plot([lo, hi], [lo, hi], ls="--", lw=1, color=MUTE)
        ax.set_xlabel(names[0] + " · " + measure)
        ax.set_ylabel(names[1] + " · " + measure)


def render_one(plan, v, d, path):
    m = v["method"]
    q = f"{(1 - v['alpha']) * 100:g}%"
    name = label(plan, v["y"], "Outcome")
    u = unit(plan, v["unit"])
    measure = name + " (" + u + ")"
    lev = v["order"]
    labels = [
        label(
            plan,
            b,
            "G" + str(i + 1),
            17 if m in ("pearson", "spearman", "linear") and str(b).isascii() else 14,
        )
        for i, b in enumerate(lev)
    ]
    if len(set(labels)) != len(lev):
        labels = ["G" + str(i + 1) for i in range(len(lev))]
        plan["_legend"].update(dict(zip(labels, lev)))
    lookup = dict(zip(lev, labels))
    colors = [COLORS[i % len(COLORS)] for i in range(len(lev))]
    h = 5.65
    if m in ("pearson", "spearman", "linear", "ols"):
        xname = label(plan, v["x"], "Exposure")
        xu = unit(plan, v["x_unit"])
        exposure = xname + " (" + xu + ")"
        x, y = np.array([(r["x"], r["y"]) for r in d["rows"]], float).reshape(-1, 2).T
        show_reg = m == "ols" and "residual" in d
        h = max(h, 3.5 + 0.55 * min(12, len(lev)))
        target = (
            "Adjusted slope"
            if m == "ols" and v.get("controls")
            else "Slope"
            if m in ("linear", "ols")
            else "Pearson r"
            if m == "pearson"
            else "Spearman rho"
        )
        subtitle = (
            f"{target}   {short(v.get('estimate'))}      |      Complete records   {v['n']} of {v['n_input']}"
        )
        if v["ci"][0] is not None:
            subtitle += f"      |      {q} CI   [{short(v['ci'][0])}, {short(v['ci'][1])}]"
        if m == "ols" and v.get("r2") is not None:
            subtitle += f"      |      {v['covariance']}      |      R²   {short(v['r2'])}"
        fig = canvas(h, name + "  vs  " + xname, subtitle)
        if show_reg:
            ax = axis(
                fig,
                coords(h, 0.08, 0.39),
                "A   Partial relationship" if v.get("controls") else "A   Linear association",
            )
            scatter(ax, d["partial_x"], d["partial_y"], TEAL, fit=True)
            extra = " residuals" if v.get("controls") else ""
            ax.set_xlabel(exposure + extra)
            ax.set_ylabel(measure + extra)
            bx = axis(fig, coords(h, 0.58, 0.36), "B   Residuals vs fitted")
            bx.axhline(0, color=MUTE, ls="--", lw=1)
            scatter(bx, d["fitted"], d["residual"], "#465DB3")
            has_cook = "cook" in d and np.isfinite(d["cook"]).any()
            if has_cook:
                i = int(np.nanargmax(d["cook"]))
                bx.scatter(
                    d["fitted"][i], d["residual"][i], s=80, facecolor="none", edgecolors=BRICK, linewidths=1.4
                )
                row = d["rows"][i]["record"]
                right = d["fitted"][i] > np.median(d["fitted"])
                top = d["residual"][i] > np.median(d["residual"])
                bx.annotate(
                    "Row " + str(row),
                    xy=(d["fitted"][i], d["residual"][i]),
                    xytext=(-13 if right else 13, -12 if top else 12),
                    textcoords="offset points",
                    ha="right" if right else "left",
                    va="center",
                    color=BRICK,
                    fontsize=8.5,
                    bbox=dict(facecolor="white", edgecolor="none", alpha=0.9, pad=1.5),
                    arrowprops=dict(arrowstyle="-", color=BRICK, shrinkB=6, lw=0.8),
                )
            bx.set_xlabel("Fitted " + name + " (" + u + ")")
            bx.set_ylabel("Residual (" + u + ")")
            foot = (
                ("A   Partial plot after adjustment.    " if v["controls"] else "A   Simple regression.    ")
                + (
                    "B   Ring marks largest finite Cook distance.    "
                    if has_cook
                    else "B   Cook distance not estimable.    "
                )
                + "Intervals are for the slope."
            )
        else:
            ax = axis(fig, coords(h, 0.08, 0.39), "A   Observations")
            ax.set_xlabel(exposure)
            ax.set_ylabel(measure)
            bx = axis(fig, coords(h, 0.655, 0.29), "B   " + target, grid="x")
            if len(lev) > 10:
                scatter(ax, x, y, TEAL)
            else:
                for i, g in enumerate(lev):
                    mask = np.array([r["group"] == g for r in d["rows"]], bool)
                    scatter(
                        ax, x[mask], y[mask], colors[i], SHAPES[i % len(SHAPES)], m in ("pearson", "linear")
                    )
            if len(lev) > 1 and len(x) > 2 and np.ptp(x) and m in ("pearson", "linear"):
                t = np.array([min(x), max(x)])
                ax.plot(t, np.polyval(np.polyfit(x, y, 1), t), color=INK, ls=(0, (3, 3)), lw=1.8)
            forestrows = [("Overall", v.get("estimate"), v["ci"], INK)]
            if v.get("cluster"):
                forestrows.append(("Cluster CI", v["estimate"], v["cluster"]["ci"], BRICK))
            if len(lev) > 1 and len(lev) <= 10:
                forestrows += [
                    (labels[i] + "   n=" + str(g["n"]), g.get("association"), None, colors[i])
                    for i, g in enumerate(v["groups"])
                ]
            if v.get("decomposition"):
                forestrows.append(("Centered", v["decomposition"]["centered_r"], None, MUTE))
            if len(forestrows) == 1 and m != "ols":
                if v.get("influence"):
                    w = v["influence"]
                    forestrows.append(("Leave-one range", v["estimate"], [w["low"], w["high"]], TEAL))
                if v.get("flag_sensitivity"):
                    forestrows.append(("Unflagged", v["flag_sensitivity"]["estimate"], None, BRICK))
            forest(
                bx,
                forestrows,
                target if m not in ("linear", "ols") else "Slope (" + u + " per " + xu + ")",
                [-1.07, 1.07] if m in ("pearson", "spearman") else None,
            )
            foot = (
                "Dashed line = pooled fit.    "
                if len(lev) > 1 and np.ptp(x if len(x) else np.array([0])) and m in ("pearson", "linear")
                else ""
            ) + f"Overall bar = {q} CI when estimable.    Extra points and leave-one ranges are descriptive."
    elif m == "categorical":
        counts = np.asarray(v["table"])
        h = max(5, 3.1 + min(15, len(lev)) * 0.4)
        fig = canvas(
            h,
            name + "  by  " + label(plan, cget(v, "group_field"), "Group"),
            f"Observed frequencies      |      n = {v['n']}      |      Cramer V = {short(v.get('estimate'))}",
        )
        ax = axis(fig, coords(h, 0.16, 0.72), "A   Category counts", grid="x")
        if counts.size:
            nq = min(len(v["categories"]), 14)
            ng = min(len(lev), 14)
            ax.imshow(counts[:ng, :nq], cmap="Blues", aspect="auto", alpha=0.75)
            ax.set_xticks(
                range(nq),
                [label(plan, s, "L" + str(i), 10) for i, s in enumerate(v["categories"][:nq])],
                rotation=24,
                ha="right",
            )
            ax.set_yticks(range(ng), labels[:ng])
            ax.grid(False)
            for i in range(ng):
                for j in range(nq):
                    ax.text(
                        j,
                        i,
                        str(counts[i, j]),
                        ha="center",
                        va="center",
                        color="white" if counts[i, j] > 0.75 * counts.max() else INK,
                    )
        foot = "Cell values are observed counts. Up to 14 rows and 14 columns shown. See report for all levels and proportions."
    else:
        arms = grouped_arrays(d)
        if "origin" in v:
            measure = name + " minus (" + v["origin"] + ")  [" + u + "]"
        pairs_list = v.get("comparisons", [])
        visible = min(len(arms), 7)
        h = max(h, 3.3 + 0.55 * min(9, len(pairs_list)))
        subtitle = f"Analysis units   {v['n']}      |      Source rows   {v['n_input']}      |      Contributing readings   {v['contributing']}"
        if m in ("welch_anova", "anova") and v.get("F") is not None:
            var = "Welch F" if m == "welch_anova" else "ANOVA F"
            subtitle += f"      |      {var}   {short(v['F'])}      |      Eta²   {short(v['eta2'])}"
        fig = canvas(h, measure, subtitle)
        ax = axis(
            fig,
            coords(h, 0.078, 0.40),
            "A   " + ("Paired observations" if m == "paired" else "Distribution by group"),
        )
        if m == "paired":
            pairs(ax, *arms, labels, measure)
        else:
            distribution(
                ax,
                arms[:visible],
                [s if len(s) <= 10 else "\n".join(textwrap.wrap(s, 10)) for s in labels[:visible]],
                measure,
            )
        du = unit(plan, v["difference_unit"])
        dots = []
        base = 0
        title = "Mean difference"
        xlab = "Difference (" + du + ")"
        lim = None
        if m in TWO:
            dots = [("Primary", v["estimate"], v["ci"], TEAL)]
            if v.get("reading_delta") is not None and not v.get("equal_weights"):
                dots.append(("By reading", v["reading_delta"], None, BRICK))
            if v.get("roster"):
                b = v["roster"]["bounds"]
                dots.append(("Roster bounds", None, b, "#465DB3"))
            if v.get("intersection", {}).get("changed"):
                dots.append(("Shared sample", v["intersection"]["estimate"], None, "#465DB3"))
            if v.get("leave_one"):
                dots.append(("Leave-one range", v["estimate"], v["leave_one"], MUTE))
            xlab = labels[0] + " minus " + labels[1] + " (" + du + ")"
            note = f"Primary bar = ordinary {q} CI where available.    Other rows are sensitivity checks."
        elif pairs_list:
            for z in pairs_list[:9]:
                dots.append(
                    (" - ".join(lookup[t] for t in z["order"]), z["estimate"], z["simultaneous_ci"], TEAL)
                )
            label0 = {"holm": "Bonferroni", "tukey": "Tukey", "games-howell": "Games-Howell"}[v["posthoc"]]
            note = f"Bars = {label0} {q} simultaneous intervals."
        elif m == "mannwhitney":
            dots = [("First vs second", v.get("estimate"), v["ci"], TEAL)]
            lim = [-1.05, 1.05]
            xlab = "Rank-biserial correlation"
            title = "Rank effect"
            note = f"Bar = {q} bootstrap CI where available."
        else:
            title = "Group summaries"
            base = None
            xlab = measure
            for g, lab, col in zip(v["groups"][:7], labels, colors):
                val = g.get("centered", g)
                dots.append((lab, val["median"], [val["q1"], val["q3"]], col))
            note = "Bars = interquartile ranges.    Points = medians."
        bx = axis(fig, coords(h, 0.66, 0.283), "B   " + title, grid="x")
        forest(bx, dots, xlab, lim, base)
        if v.get("target") and v["target"]["direction"] != "absolute":
            t = v["target"]
            cut = t["absolute"] * (1 if t["direction"] == "increase" else -1)
            if bx.get_xlim()[0] < cut < bx.get_xlim()[1]:
                bx.axvline(cut, ls=":", lw=1.5, c=BRICK)
                note += "    Dotted line = target."
        foot = (
            (
                "A   Paired units.    "
                if m == "paired"
                else "A   Diamond = mean. Dark mark = median and IQR.    "
            )
            + "B   "
            + note
        )
        if len(arms) > 7 or len(pairs_list) > 9:
            foot = "Showing first 7 groups / 9 comparisons at most. See report for all results.    " + note
    finish(fig, foot, path)


def cget(v, k):
    return v.get(k) or "Group"


def draw(c, f, data, folder):
    families = {font.name for font in font_manager.fontManager.ttflist}
    chosen = next(
        (k for k in ["Noto Sans CJK SC", "Microsoft YaHei", "SimHei", "WenQuanYi Zen Hei"] if k in families),
        "DejaVu Sans",
    )
    glyphs = ft2font.FT2Font(font_manager.findfont(chosen)).get_charmap()
    opt = {**c, "_glyphs": glyphs, "_legend": {}}
    items = f["items"]
    with rc_context(
        {
            "font.family": chosen,
            "font.size": 10,
            "axes.labelcolor": INK,
            "axes.labelpad": 8,
            "axes.unicode_minus": False,
            "text.parse_math": False,
            "figure.autolayout": False,
        }
    ):
        if len(items) == 1:
            render_one(opt, items[0], data[0], folder / "figure.png")
        else:
            for i, (item, d) in enumerate(zip(items[:15], data)):
                name = f"panel-{i + 1:02}.png"
                render_one(opt, item, d, folder / name)
                item["panel"] = name
            count = min(15, len(items))
            h = 1.35 + count * 1.26
            fig = canvas(
                h,
                "Estimates by question",
                "Separate scales    |    Each estimate uses its own eligible observations    |    See panels for group distributions",
            )
            for i, item in enumerate(items[:count]):
                left = label(opt, item["y"], "Q" + str(i + 1))
                z = 1 - (1.62 + 1.26 * i) / h
                typ = {
                    "pearson": "Pearson r",
                    "spearman": "Spearman rho",
                    "welch_anova": "Eta squared",
                    "anova": "Eta squared",
                    "ols": "OLS slope",
                    "linear": "Slope",
                    "mannwhitney": "Rank effect",
                    "kruskal": "Rank effect",
                    "categorical": "Cramer V",
                    "describe": "Description",
                }.get(item["method"], "Mean difference")
                detail = typ
                if item["method"] in TWO:
                    glab = [label(opt, k, "G" + str(j + 1), 10) for j, k in enumerate(item["order"])]
                    if len(set(glab)) < 2:
                        glab = ["G1", "G2"]
                        opt["_legend"].update(dict(zip(glab, item["order"])))
                    detail = " minus ".join(glab) + " (" + unit(opt, item["difference_unit"]) + ")"
                if item["method"] in ("ols", "linear"):
                    detail += " (" + unit(opt, item["unit"]) + " / " + unit(opt, item["x_unit"]) + ")"
                fig.text(0.05, z + 0.21 / h, left, fontsize=11.5, color=INK, weight="bold")
                fig.text(0.05, z - 0.04 / h, detail, fontsize=8.9, color=MUTE)
                p = item.get("holm_p")
                info = "n = " + str(item["n"])
                if p is not None:
                    text = short(p)
                    if p == 0:
                        info += "    Holm p below resolution"
                    elif float(text) == item["alpha"] and p != item["alpha"]:
                        info += "    Holm p " + ("< " if p < item["alpha"] else "> ") + text
                    else:
                        info += "    Holm p = " + text
                fig.text(0.05, z - 0.25 / h, info, fontsize=8.7, color=MUTE)
                ax = fig.add_axes([0.36, z - 0.26 / h, 0.54, 0.57 / h])
                if item["method"] == "describe":
                    seq = [(g["group"], g["mean"], None, TEAL) for g in item["groups"]]
                    ax.text(0, 0.5, "Group means   " + "   /   ".join(short(q[1]) for q in seq[:8]))
                    ax.set_axis_off()
                else:
                    forest(ax, [("", item.get("estimate"), item.get("ci"), COLORS[i % len(COLORS)])], "")
                    ax.spines[["top", "left", "right"]].set_visible(False)
                    ax.spines["bottom"].set_color(GRID)
                    ax.tick_params(axis="x", labelsize=8.5, length=2)
            finish(
                fig,
                "Bars show ordinary intervals when available. Adjusted p-values refer to the planned family. Up to 15 analyses shown.",
                folder / "figure.png",
            )
    f["figure"] = "figure.png"
    f["figure_labels"] = opt["_legend"]
    caption = (
        "图中每个观测点对应一项实际分析值，重叠点可能相互遮挡。"
        if len(items) == 1 and items[0]["method"] != "categorical"
        else ""
    )
    if opt["_legend"]:
        caption += "图中简称为 " + "，".join(a + " = " + b for a, b in opt["_legend"].items()) + "。"
    f["caption"] = caption
