"""Draw one chart. Custom layouts can reuse the Plate API and the same checks."""
import warnings
import matplotlib.pyplot as plt
import press
from groups import distribution,intervals,rates
from panels import relation,paired,trend,matrix,histogram
from records import need
from sensitivity import make_panel
import profiles

PLOTS=dict(profile=profiles.draw,sensitivity=make_panel,dist=distribution,mean=intervals,forest=intervals,rate=rates,relation=relation,pair=paired,
           trend=trend,matrix=matrix,hist=histogram)
def width(d):
    from comparisons import mode
    w=d.s.get("width_mm",183 if mode(d) or d.kind in ("relation","forest","sensitivity","profile") or d.s.get("compare_counts") or len(d.order)>5 else 89)
    need(type(w) in (int,float) and 65<=w<=230,"Choose 65–230 mm, normally 89 or 183")
    return w

def draw(d,out):
    from comparisons import mode
    study=mode(d)
    d.width=width(d)*press.MM
    d.extra["width_mm"]=d.width/press.MM
    import matplotlib as mpl
    with mpl.rc_context(),warnings.catch_warnings():
        warnings.filterwarnings("error",message="Glyph .* missing.*")
        press.configure(d)
        try:
            if d.kind=="relation" and not study:
                from occupancy import propose,draw as layered
                proposal=propose(d)
                if proposal:
                    from copy import deepcopy
                    state=deepcopy(d.extra)
                    try:plate=layered(d,out,proposal)
                    except ValueError as error:
                        if d.s.get("density") is True:raise
                        plt.close("all")
                        d.extra=state
                        d.extra["density_note"]="Optional count grid omitted. "+str(error)
                    else:
                        plate.export(out)
                        return
            if study:
                from studies import compose
                compose(d,study).export(out)
            else:PLOTS[d.kind](d).export(out)
        finally:plt.close("all")
