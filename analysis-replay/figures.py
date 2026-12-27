"""Plot the same identifiable units as the tests. Do not represent a source choice as sampling uncertainty."""
from __future__ import annotations
from collections import defaultdict
import math
from pathlib import Path
import textwrap
import warnings

import numpy as np
from sources import Gap, need
from inference import paired_difference

COLORS = ("#006887", "#AC4C24", "#65539D", "#506D28", "#864363", "#3C4E89")
INK = "#132F3C"
TEXT = "#29434E"
MUTED = "#97AAB3"
LINE = "#7C929E"


def theme(ax):
    from matplotlib.ticker import MaxNLocator
    for name, spine in ax.spines.items():
        spine.set_visible(name in ("left", "bottom"))
        spine.set_color(LINE)
        spine.set_linewidth(.65)
    ax.tick_params(axis="both", length=3, width=.7, pad=4.5, labelsize=8.5, colors=TEXT)
    ax.xaxis.set_major_locator(MaxNLocator(nbins="auto", steps=[1, 2, 5, 10], min_n_ticks=3))
    ax.margins(x=.07, y=.08)


def axis(name, unit):
    return name.replace("_", " ") + (f" ({unit})" if unit and unit != "1" else "")


def display(a, c, fonts):
    """Use compact codes only for unsupported, excessively long or ambiguous visual labels."""
    from matplotlib import font_manager, ft2font
    glyphs = set()
    for font in fonts:
        file = font_manager.findfont(font)
        glyphs.update(ft2font.FT2Font(file).get_charmap())
    mapping = {}

    def fit(v, code, n=27, substitute=""):
        if len(v) <= n and all(ord(t) in glyphs and t.isprintable() for t in v):
            return v
        compact=substitute.replace("_"," ")
        if (compact and compact not in mapping and len(compact)<=n and
                all(ord(t) in glyphs and t.isprintable() for t in compact)):
            mapping[compact]=v
            return compact
        mapping[code] = v
        return code
    symbols={"天":"days","日":"days","小时":"h","分钟":"min","秒":"s","毫秒":"ms","克":"g","千克":"kg","毫克":"mg",
             "米":"m","毫米":"mm","厘米":"cm","升":"L","毫升":"mL","牛顿":"N","兆帕":"MPa","千帕":"kPa",
             "千克/立方米":"kg/m³","摄氏度":"°C","无量纲":"dimensionless","无单位":"unitless",
             "原值":"as recorded","原值尺度":"as recorded","原始尺度":"original scale"}
    for t in ("未知","未注明","未提供","未标注","未说明","单位未提供","未提供单位","未注明单位","单位未知"):
        symbols[t]="unit unspecified"
    xfield=a.get("x") or a.get("group") or ""
    y = fit(a.get("ylabel") or a["y"],"Y",substitute=a["y"])
    x = fit(a.get("xlabel") or xfield,"X",substitute=xfield)
    unit = fit(a["unit"], "Unit Y", 18, symbols.get(a["unit"],""))
    xraw=a.get("xunit") or ""
    xunit = unit if xraw==a["unit"] else fit(xraw,"Unit X",18,symbols.get(xraw,""))
    names = [fit(g, "Group " + str(i), 28) for i, g in enumerate(c["order"], 1)]
    if len(set(names)) < len(names):
        names = ["Group " + str(i + 1) for i in range(len(c["order"]))]
        mapping.update(dict(zip(names, c["order"])))
    ids = [v["unit_id"] for v in c["values"]]
    short = all(len(v) <= 10 and all(ord(t) in glyphs and t.isprintable() for t in v) for v in ids)
    return dict(y=axis(y, unit), x=axis(x, xunit), unit=unit, group_labels=names, short_ids=short, mapping=mapping)


def packed(vs, span, cap=.27):
    """Assign a new vertical lane only where the distance to the previous point is small."""
    rows = []
    number = []
    import heapq
    active = []
    idle = []
    for x in vs:
        while active and x - active[0][0] > span * .013:
            heapq.heappush(idle, heapq.heappop(active)[1])
        if idle:
            place = heapq.heappop(idle)
        else:
            place = len(rows)
            rows.append(x)
        heapq.heappush(active, (x, place))
        number.append(place)
    width = len(rows)
    step = min(.145, 2 * cap / max(1, width - 1))
    return np.asarray([((v + 1) // 2) * (-1 if v % 2 else 1) * step + (step / 2 if width % 2 == 0 else 0) for v in number])


def group_plot(ax, c, s, a, l, letter):
    labels = []
    proof = []
    theme(ax)
    n = len(c["order"])
    all_y = [r["y"] for r in c["values"]]
    span = max(all_y) - min(all_y)
    lanes = max(len(set(packed(sorted(r["y"] for r in c["values"] if r["group"] == g), span))) for g in c["order"])
    area = min(17., max(4., (38 / max(1, lanes - 1))**2))
    alpha = max(.28, min(.90, 7 / math.sqrt(max(g["n"] for g in s["groups"]))))
    for i, g in enumerate(c["order"]):
        vals = sorted((r for r in c["values"] if r["group"] == g), key=lambda r: (r['y'], r["id"]))
        color = COLORS[i % len(COLORS)]
        labels.append(textwrap.fill(l["group_labels"][i], 19) + "\n" + f"n = {len(vals)}")
        if not vals:
            continue
        y = [r['y'] for r in vals]
        shift = packed(y, span)
        m = ax.scatter(y, i + shift, color=color, alpha=alpha,
                       s=area, linewidths=0, zorder=3)
        xs = m.get_offsets()[:, 0]
        need(np.array_equal(xs, y), "distribution coordinates differ")
        proof.extend(dict(id=r["id"], series=g, value=float(x), lane=float(h)) for r, x, h in zip(vals, xs, shift))
        info = s["groups"][i]
        segment, = ax.plot([info["q1"], info["q3"]], [i + .39] * 2, lw=3.3, solid_capstyle="butt", color=color)
        ax.plot(info["median"], i + .39, marker="|", ms=9, mew=1.8, color=INK)
        need(list(segment.get_xdata()) == [info["q1"], info["q3"]], "quartiles differ")
    ax.set_yticks(range(n), labels)
    if a.get("group"):
        ax.set_ylabel(textwrap.fill(l["x"], 24), labelpad=9)
    ax.set_ylim(n - .42, -.46)
    ax.set_xlabel(l["y"], labelpad=6)
    title = "Observed values"
    if a.get("subject"):
        title = "Unit means" if a["aggregate"] == "mean" else "Unit medians"
    ax.set_title(letter + title, loc="left", pad=9)
    ax.set_title("Bar = middle 50%     |     Tick = median", loc="right", fontsize=8, fontweight="normal", pad=9)
    return proof


def alternative_points(s):
    return [dict(rule=k,n=z["n"],value=z["value"]) for k,z in s.get("alternatives",{}).items()
            if k in ("observed","unique") and z.get("metric")=="difference" and z["removed_ids"]] if not s["provisional"] else []


def comparison(ax, c, s, a, l, letter, disputed=False):
    theme(ax)
    ax.axvline(0, color=LINE, lw=.85, ls=(0, (3, 3)))
    names = l["group_labels"]
    ax.set_yticks([0], [textwrap.fill(" − ".join(names), 23)])
    ax.set_ylim(-.75, .75)
    ax.set_xlabel("Difference" + (f" ({l['unit']})" if l["unit"] != "1" else ""), labelpad=5)
    if disputed:
        v = s["versions"]
        lo, hi = v["min_difference"], v["max_difference"]
        pts = ax.scatter([lo, hi], [0, 0], s=32, color=COLORS[1], marker="D", zorder=3)
        need(list(pts.get_offsets()[:, 0]) == [lo, hi], "disputed bounds differ")
        title = "Source-choice extremes"
        txt = f"Min {lo:.4g}     Max {hi:.4g}"
    else:
        t = s["test"]
        lo, hi, est = (t[k] for k in ("low", "high", "difference"))
        ci = 100 * (1 - a["alpha"])
        interval, = ax.plot([lo, hi], [0, 0], lw=1.6, color=COLORS[0], solid_capstyle="butt", marker="|", ms=8, mew=1.3)
        point, = ax.plot(est, 0, "o", ms=5.8, color=INK)
        need(list(interval.get_xdata()) == [lo, hi] and point.get_xdata()[0] == est, "contrast coordinates differ")
        title = f"Mean difference  ·  {ci:g}% CI"
        txt = f"{est:.4g}  [{lo:.4g}, {hi:.4g}]"
        other=alternative_points(s)
        if other:
            ticks=[textwrap.fill(" − ".join(names),23)]
            for i,z in enumerate(other,1):
                label="Complete subset" if z["rule"]=="observed" else "Distinct subset"
                ticks.append(f"{label} (n={z['n']})")
                obj,=ax.plot(z["value"],-i,"D",ms=5.3,mfc="white",mew=1.1,mec=COLORS[1])
                need(obj.get_xdata()[0]==z["value"],"sensitivity coordinate differs")
            ax.set_yticks(list(range(0,-len(ticks),-1)),ticks)
            ax.set_ylim(-len(other)-.55,.6)
            title=f"Difference  ·  {ci:g}% CI for primary"
    ax.set_title(letter + title, loc="left", pad=9)
    ax.set_title(txt, loc="right", fontsize=8, fontweight="normal", pad=9)


def forest(ax, c, s, a, l):
    """Display individual confidence intervals. Multiplicity-adjusted p-values are given in the table."""
    theme(ax)
    ax.axvline(0, color=LINE, lw=.85, ls="--", zorder=1)
    names = dict(zip(c["order"], l["group_labels"]))
    labels = []
    proof = []
    for i, v in enumerate(s["pairwise"]):
        first, second = v["first"], v["second"]
        labels.append(textwrap.fill(names[first] + " − " + names[second], 26, break_on_hyphens=False))
        bounds = [v["low"], v["high"]]
        segment, = ax.plot(bounds, [i, i], marker="|", lw=1.65, ms=8, mew=1.3, color=COLORS[0])
        point, = ax.plot(v["difference"], i, "D", ms=4.8, color=INK)
        x = segment.get_xdata()
        proof.append(dict(first=first, second=second, low=float(x[0]), high=float(x[1]),
                          difference=float(point.get_xdata()[0]), alpha=a["alpha"]))
    ax.set_yticks(range(len(labels)), labels)
    ax.set_ylim(len(labels) - .40, -.60)
    ax.set_title("b   Pairwise differences", loc="left", pad=9)
    ci = 100 * (1 - a["alpha"])
    ax.set_title(f"Individual {ci:g}% CI", loc="right", fontsize=8, fontweight="normal", pad=9)
    ax.set_xlabel(axis("Mean difference", l["unit"]), labelpad=6)
    return proof


def pairs(axes, c, s, a, l):
    ax, b = axes
    from matplotlib.ticker import MaxNLocator
    pairs = defaultdict(dict)
    for r in c["values"]:
        pairs[r["unit_id"]][r["group"]] = r
    order = c["order"][::-1]
    first, second = l["group_labels"]
    n = len(pairs)
    proof = []
    changes = []
    names = []
    for ax0 in axes:
        theme(ax0)
        ax0.xaxis.set_major_locator(MaxNLocator(nbins=5, steps=[1, 2, 5, 10]))
    b.axvline(0, color=LINE, lw=.85, ls="--")
    detail = l["short_ids"] and n <= 36
    span = float(np.ptp([r["y"] for r in c["values"]]))
    for i, (uid, obs) in enumerate(sorted(pairs.items())):
        u, v = (obs[g]["y"] for g in order)
        delta = paired_difference(v, u)
        if detail:
            h = .23 if abs(u - v) <= span * .035 else 0.
            ax.plot([u, v], [i - h, i + h], color=LINE, lw=.95)
            ax.plot(u, i - h, marker="o", mfc="white", mec=COLORS[0], mew=1., ms=4.4)
            ax.plot(v, i + h, marker="D", mfc=COLORS[1], mec="white", mew=.35, ms=3.7)
            b.plot([0, delta], [i, i], color=MUTED, lw=.95)
            d, = b.plot(delta, i, marker="o", color=COLORS[0], ms=4.5, mew=0)
            need(d.get_xdata()[0] == delta, "paired difference differs")
        else:
            line, = ax.plot([0, 1], [u, v], color=COLORS[0] if v >= u else COLORS[1],
                            lw=.82, alpha=max(.08, min(.7, 11 / n)), marker="o", ms=2.8, mew=0)
            need(list(line.get_ydata()) == [u, v], "paired trajectory differs")
        proof.extend(dict(id=obs[g]["id"], pair=uid, series=g, value=obs[g]["y"]) for g in order)
        changes.append(dict(id=uid, difference=delta))
        names.append(uid)
    if detail:
        ax.set_yticks(range(n), names, fontsize=7.5)
        b.set_yticks([])
        for ax0 in axes:
            ax0.set_ylim(n - .35, -.65)
        ax.set_xlabel(l["y"])
        ax.set_ylabel("Pair ID")
        ax.plot([], [], marker="o", mfc="white", mec=COLORS[0], ls="none", ms=4.5, label=second)
        ax.plot([], [], marker="D", color=COLORS[1], ls="none", ms=4, label=first)
        ax.legend(loc="lower left", bbox_to_anchor=(0, 1.01), ncol=2, fontsize=8, frameon=False,
                  borderaxespad=0, handletextpad=.3, columnspacing=1.4)
        ax.set_title(f"a   Paired readings  ·  n = {n}", loc="left", pad=24)
        b.set_title("b   Within-pair change", loc="left", pad=24)
        b.set_xlabel(textwrap.fill(axis(first + " − " + second, l["unit"]), 32))
    else:
        ax.set_xticks([0, 1], [textwrap.fill(x, 15) for x in (second, first)])
        ax.set_xlim(-.15, 1.15)
        ax.set_ylabel(l["y"])
        vals = sorted(z["difference"] for z in changes)
        b.scatter(vals, packed(vals, max(vals) - min(vals)), s=12, color=COLORS[0], alpha=.73, linewidths=0)
        b.set_yticks([])
        b.set_xlabel(textwrap.fill(axis(first + " − " + second, l["unit"]), 32))
        ax.set_title(f"a   Paired readings  ·  n = {n}", loc="left", pad=10)
        b.set_title("b   Within-pair change", loc="left", pad=10)
    return proof, changes


def disputed(axes, c, s, a, l):
    from matplotlib.ticker import MaxNLocator
    alt = {x["id"]: x["other"] for x in s["versions"]["changes"]}
    data = c["values"]
    ys = [v["y"] for v in data] + list(alt.values())
    pad = (max(ys) - min(ys)) * .08 or 1
    proof = []
    for i, (g, ax) in enumerate(zip(c["order"], axes)):
        theme(ax)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=5, steps=[1, 2, 5, 10]))
        group = sorted([v for v in data if v["group"] == g], key=lambda r: r["id"])
        ax.set_title(("a   " if not i else "b   ") + l["group_labels"][i] + f"   ·   n = {len(group)}", loc="left", pad=9)
        ax.set_yticks(range(len(group)), [v["id"] for v in group], fontsize=7.4)
        ax.set_xlim(min(ys) - pad, max(ys) + pad)
        ax.set_ylim(len(group) - .35, -.65)
        ax.set_xlabel(l["y"], labelpad=6)
        for j, r in enumerate(group):
            x = r["y"]
            point = dict(id=r["id"], series=g, value=x)
            if r["id"] in alt:
                y = point["alternative"] = alt[r["id"]]
                seg, = ax.plot([x, y], [j, j], color=LINE, lw=1.05, zorder=1)
                need(list(seg.get_xdata()) == [x, y], "alternative readings differ")
                ax.plot(x, j, marker="o", color=COLORS[0], mew=0, ms=5)
                ax.plot(y, j, marker="D", color=COLORS[1], mew=0, ms=4.8)
            else:
                ax.plot(x, j, marker="o", color=INK, ms=3.7, mew=0)
            proof.append(point)
    return proof


def scatter(ax, c, s, a, l):
    theme(ax)
    groups = defaultdict(list)
    for r in c["values"]:
        groups[(r["x"], r["y"])].append(r["id"])
    coords = sorted(groups)
    xx, yy = zip(*coords)
    counts = [len(groups[p]) for p in coords]
    area = min(15 if len(coords) > 200 else 25, 3600 / max(counts))
    m = ax.scatter(xx, yy, s=np.array(counts) * area, color=COLORS[0], alpha=.58, linewidths=0, zorder=2)
    need(np.array_equal(m.get_offsets(), coords), "scatter coordinates differ")
    need(np.allclose(m.get_sizes(), np.array(counts) * area), "marker area mismatch")
    t = s["test"]
    line = None
    if a["method"] == "linear" and "slope" in t:
        ends = np.array([min(xx), max(xx)])
        fit, = ax.plot(ends, t["slope"] * ends + t["intercept"], lw=1.5, color=COLORS[1], zorder=3)
        line = [[float(x), float(y)] for x, y in zip(*fit.get_data())]
    ax.set_xlabel(l["x"], labelpad=7)
    ax.set_ylabel(l["y"], labelpad=8)
    ax.set_title(f"Observations  ·  n = {len(c['values']):,}", loc="left", pad=11)
    msg = f"{len(coords):,} locations   ·   Area ∝ count" if max(counts) > 1 else "One point per observation"
    coef={"pearson":"r","spearman":"rho"}.get(a["method"])
    if coef in t and not s.get("provisional"):
        symbol="ρ" if coef=="rho" else "r"
        msg=f"{symbol} = {t[coef]:+.3f}      "+msg
    ax.set_title(msg, loc="right", pad=11, fontsize=8, fontweight="normal")
    return [dict(x=x, y=y, count=len(groups[x, y]), ids=sorted(groups[x, y])) for x, y in coords], line


def layered(left,right,c,s,l):
    """Show how the marginal regression compares with independent per-stratum fits on the same axes."""
    from matplotlib.lines import Line2D
    from collections import Counter
    data=s["stratified"]
    points=c["strata"]
    scale=17 if len(points)<360 else 9
    def layer(ax,rows,color,marker):
        xy=Counter((v["x"],v["y"]) for v in rows)
        coords=sorted(xy)
        sizes=[scale*xy[p] for p in coords]
        art=ax.scatter(*zip(*coords),s=sizes,c=color,marker=marker,linewidth=.25,edgecolor="white",alpha=.67,zorder=3)
        need(np.array_equal(art.get_offsets(),coords) and np.array_equal(art.get_sizes(),sizes),"stratum plot differs from source")
    for ax in [left,right]:
        theme(ax);ax.grid(axis="y",lw=.45,alpha=.23,zorder=0)
        ax.set_xlabel(l["x"]);ax.set_ylabel(l["y"] if ax==left else "")
        ax.tick_params(labelsize=8)
    layer(left,points,"#657E91","o")
    xx=np.array([min(v["x"] for v in points),max(v["x"] for v in points)])
    mx=math.fsum(v["x"] for v in points)/len(points)
    my=math.fsum(v["y"] for v in points)/len(points)
    left.plot(xx,my+data["pooled_slope"]*(xx-mx),lw=1.65,c=INK,zorder=4)
    handles=[]
    symbols=["o","^","s","D","P","v"]
    for j,g in enumerate(data["summary"]):
        rows=[v for v in points if v["group"]==g["group"]]
        col=COLORS[j];mark=symbols[j]
        layer(right,rows,col,mark)
        if g["slope"] is not None:
            x=np.array([g["x_min"],g["x_max"]])
            right.plot(x,g["y_mean"]+g["slope"]*(x-g["x_mean"]),lw=1.55,c=col,zorder=4)
        label=g["group"]
        if not label.isascii() or len(label)>22 or any(ord(ch)<32 for ch in label):
            label="Stratum "+str(j+1)
            l["mapping"][label]=g["group"]
        r="n/a" if g["r"] is None else f"{g['r']:+.3f}"
        handles.append(Line2D([],[],color=col,marker=mark,lw=1.4,markersize=4.2,label=f"{label}   n={g['n']}   r={r}"))
    for getter,setter in [("get_xlim","set_xlim"),("get_ylim","set_ylim")]:
        a,b=map(lambda k:getattr(k,getter)(),[left,right])
        for ax in (left,right):getattr(ax,setter)(min(a[0],b[0]),max(a[1],b[1]))
    left.set_title("a   Pooled",loc="left",pad=10)
    left.set_title(f"n={len(points)}    r={data['pooled_r']:+.3f}",loc="right",fontsize=8,fontweight="normal",pad=10)
    right.set_title("b   By stratum",loc="left",pad=10)
    right.set_title(f"Centered r={data['centered_r']:+.3f}",loc="right",fontsize=8,fontweight="normal",pad=10)
    right.legend(handles=handles,loc="upper left",bbox_to_anchor=(0,-.19),borderaxespad=0,frameon=False,fontsize=8,handletextpad=.7)
    left.text(0,-.20,"Area indicates coincident measurements.\nLines show trends over observed ranges.",transform=left.transAxes,ha="left",va="top",fontsize=8,color=TEXT,linespacing=1.5)
    g=defaultdict(list)
    for r in points:g[(r['x'],r['y'])].append(r['id'])
    return [dict(x=x,y=y,count=len(ids),ids=sorted(ids)) for (x,y),ids in sorted(g.items())]


def diagnostic_panels(left, right, records, l):
    for ax in (left, right):
        theme(ax)
        ax.tick_params(labelsize=8)
    left.axhline(0, color=LINE, lw=.85, ls="--")
    x, e, z, q = ([r[k] for r in records] for k in ("x", "residual", "scaled", "normal_quantile"))
    opts = dict(s=9 if len(e) > 180 else 15, color=COLORS[0], alpha=.55, linewidths=0, zorder=2)
    points = left.scatter(x, e, **opts)
    left.set_xlabel(l["x"], labelpad=5, fontsize=8)
    left.set_ylabel(axis("Residual", l["unit"]), fontsize=8)
    left.set_title("b   Residuals", loc="left", pad=9)
    limits = [min(min(q), min(z)), max(max(q), max(z))]
    right.plot(limits, limits, color=LINE, lw=.85, ls="--")
    qq = right.scatter(q, z, **opts)
    right.set_xlabel("Normal quantile", labelpad=5, fontsize=8)
    right.set_ylabel("Residual / s", fontsize=8)
    right.set_title("c   Normal Q–Q", loc="left", pad=9)
    need(np.array_equal(points.get_offsets(), np.column_stack((x, e))), "residual coordinates differ")
    need(np.array_equal(qq.get_offsets(), np.column_stack((q, z))), "normal coordinates differ")
    return [dict(id=r["id"], x=float(x0), residual=float(e0), normal_quantile=float(q0), scaled=float(z0))
            for r, (x0, e0), (q0, z0) in zip(records, points.get_offsets(), qq.get_offsets())]


def png_size(path):
    from PIL import Image
    with Image.open(path) as im:
        im.load()
        need(im.format == "PNG" and im.mode in ("RGB", "RGBA") and min(im.size) > 350
             and any(x != y for x, y in im.getextrema()[:3]), "empty or invalid figure")
        return list(im.size)


def draw(target, c, s, a, *, require_matplotlib_panel_alignment=None):
    import gc
    try:
        evidence = _render(target, c, s, a, require_matplotlib_panel_alignment)
    finally:
        # Free cyclic Matplotlib artists and large Agg buffers before decoding the PNG.
        gc.collect()
    evidence["size"] = png_size(Path(target).with_suffix(".png"))
    return evidence


def _render(target, c, s, a, require_matplotlib_panel_alignment):
    import matplotlib as mpl
    mpl.use("Agg")
    from matplotlib import pyplot as plt, font_manager
    path = Path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    need(path.suffix.lower() in (".png", ".svg", ".pdf"), "choose .png, .svg or .pdf")
    if not c["values"]:
        raise Gap("no eligible units to plot")
    fontnames = {f.name for f in font_manager.fontManager.ttflist}
    fonts = ["DejaVu Sans"]
    if any(not x.isascii() for x in [*c["order"], a["unit"], a["y"], a.get("x", ""), a.get("group", ""),
                                     a.get("xlabel", ""), a.get("ylabel", ""), a.get("xunit", "")]):
        fonts += [n for n in ("Noto Sans CJK SC", "Microsoft YaHei", "WenQuanYi Zen Hei", "SimHei", "SimSun") if n in fontnames]
    l = display(a, c, fonts)
    paired = a["method"] == "paired"
    assoc = bool(a.get("x"))
    v = s.get("versions") or {}
    uncertain = bool(s.get("provisional") and v.get("applicable"))
    n = max((g["n"] for g in s["groups"]), default=0)
    detailed = not paired and uncertain and l["short_ids"] and n <= 33 and max(map(len, l["group_labels"])) <= 16
    contrasts = s.get("pairwise") or []
    many = bool(contrasts and len(contrasts) <= 10 and not s.get("provisional"))
    extra = not assoc and (many or uncertain or ("difference" in s["test"] and not s["issues"]))
    lower = .59
    if many:
        long_labels = max(map(len, l["group_labels"])) > 11
        lower = max(1.0, len(contrasts) * (.58 if long_labels else .36))
    regression = bool(s.get("model_rows"))
    if extra and not many and alternative_points(s):
        lower=max(lower,.74+.37*len(alternative_points(s)))
    stratified=bool(s.get("stratified") and s["stratified"].get("centered_r") is not None and len(s["stratified"]["summary"])<=len(COLORS))
    if regression:
        lower = 1.72
    if paired or detailed:
        h = max(3.1, n * .158 + 1.0) if l["short_ids"] and n <= 36 else 3.65
    elif stratified:
        h=4.0+.19*len(s["stratified"]["summary"])
    elif assoc:
        h = 3.98 if regression else 4.45
    else:
        h = max(2.68, min(24, (1.22 if n >= 35 else 1.0) * len(c["order"]) + 1.0))
    style = {"font.family": "sans-serif", "font.sans-serif": fonts, "axes.labelcolor": INK, "axes.labelsize": 9, "axes.titlecolor": INK,
             "axes.titlesize": 10, "axes.titleweight": "bold", "pdf.fonttype": 42, "svg.fonttype": "none",
             "svg.hashsalt": "analysis-replay", "text.parse_math": False, "axes.formatter.useoffset": True,
             "figure.constrained_layout.h_pad": .115, "figure.constrained_layout.w_pad": .135,
             "figure.constrained_layout.hspace": .045, "figure.constrained_layout.wspace": .065}
    with mpl.rc_context(style), warnings.catch_warnings(record=True) as log:
        if len(fonts) > 1:
            mpl.rcParams["font.family"] = fonts
        warnings.simplefilter("always")
        fig = plt.figure(figsize=(183 / 25.4, h + (lower + .91 if extra or regression else 0) + (.36 if s.get("provisional") else 0)), layout="constrained")
        pairs_data = []
        group_intervals = []
        fit = None
        diagnostics = []
        try:
            twocol = paired or detailed or stratified
            kw = {"height_ratios": [max(1.38, h - 1), lower]} if extra or regression else {}
            gs = fig.add_gridspec(2 if extra or regression else 1, 2 if twocol or regression else 1, **kw)
            if paired:
                layout = "paired_rows" if l["short_ids"] and n <= 36 else "paired_lines"
                proof, pairs_data = pairs([fig.add_subplot(gs[0, j]) for j in range(2)], c, s, a, l)
            elif detailed:
                layout = "alternatives"
                proof = disputed([fig.add_subplot(gs[0, j]) for j in range(2)], c, s, a, l)
            elif stratified:
                layout="scatter"
                proof=layered(fig.add_subplot(gs[0,0]),fig.add_subplot(gs[0,1]),c,s,l)
            elif assoc:
                layout = "scatter"
                upper = fig.add_subplot(gs[0, :])
                proof, fit = scatter(upper, c, s, a, l)
                if regression:
                    upper.set_title("a   " + upper.get_title(loc="left"), loc="left", pad=10)
                    diagnostics = diagnostic_panels(fig.add_subplot(gs[1, 0]), fig.add_subplot(gs[1, 1]), s["model_rows"], l)
            else:
                layout = "distribution"
                proof = group_plot(fig.add_subplot(gs[0, 0]), c, s, a, l, "a   " if extra else "")
            if many:
                group_intervals = forest(fig.add_subplot(gs[1, :]), c, s, a, l)
            elif extra:
                comparison(fig.add_subplot(gs[1, :]), c, s, a, l, "c   " if twocol else "b   ", uncertain)
            if s.get("provisional"):
                txt = ("Provisional   /   circle = first record, diamond = alternative" if detailed
                       else "Provisional   /   check the supporting evidence")
                fig.suptitle(txt, color=INK, fontsize=10)
            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()
            for b in fig.axes:
                left = b._left_title.get_window_extent(renderer)
                right = b._right_title.get_window_extent(renderer)
                if b._right_title.get_text() and left.x1 + 9 > right.x0:
                    b._right_title.set_text("")
            fig.canvas.draw()
            rects = [list(map(float, b.get_position().bounds)) for b in fig.axes]
            if twocol:
                need(max(abs(rects[0][i] - rects[1][i]) for i in (1, 2, 3)) < .002, "top panel alignment differs")
            if regression:
                top, left, right = rects
                need(max(abs(left[i] - right[i]) for i in (1, 2, 3)) < .002 and abs(top[0] - left[0]) < .002 and
                     abs(top[0] + top[2] - right[0] - right[2]) < .002, "regression panels misaligned")
            if extra:
                need(abs(rects[0][0] - rects[-1][0]) < .002 and abs(rects[-2][0] + rects[-2][2] - rects[-1][0] - rects[-1][2]) < .002,
                     "contrast panel edges differ")
            fig.set_layout_engine("none")
            # External development review is optional. Portable edge checks above always run.
            if require_matplotlib_panel_alignment is not None:
                require_matplotlib_panel_alignment(fig)
            opt = {}
            if path.suffix == ".pdf":
                opt = {"metadata": {"CreationDate": None, "ModDate": None}}
            if path.suffix == ".svg":
                opt = {"metadata": {"Date": None}}
            fig.savefig(path, dpi=300, **opt)
            if path.suffix.lower() != ".png":
                fig.savefig(path.with_suffix(".png"), dpi=300)
            bad = [str(w.message) for w in log if "Glyph" in str(w.message) or "constrained_layout not applied" in str(w.message)]
            if bad:
                raise Gap("font or layout needs review: " + bad[0] + "; supply supported short labels")
        finally:
            plt.close(fig)
    return dict(provisional=s.get("provisional", False), variable=a["y"], unit=a["unit"], x=a.get("x"), xunit=a.get("xunit"),
                groups=c["order"], drawn_n=len(c["values"]), marks=proof, panels=rects, layout=layout,
                displayed=l, paired_changes=pairs_data, group_intervals=group_intervals, fit=fit, diagnostics=diagnostics,
                stratified=c.get("strata") if stratified else None,
                alternative_points=alternative_points(s) if extra and not uncertain and not many else [],
                interval=s["test"] if extra and not uncertain and not many else None,
                source_extremes=[v["min_difference"], v["max_difference"]] if uncertain else None)
