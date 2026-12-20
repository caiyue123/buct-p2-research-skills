"""Draw one chart. Custom layouts can reuse the Plate API and the same checks."""
import warnings
import matplotlib.pyplot as plt
import press
from groups import distribution,intervals,rates
from panels import relation,paired,trend,matrix,histogram
from records import need
from sensitivity import make_panel

PLOTS=dict(sensitivity=make_panel,dist=distribution,mean=intervals,forest=intervals,rate=rates,relation=relation,pair=paired,
           trend=trend,matrix=matrix,hist=histogram)
def draw(d,out):
    d.width=d.s.get("width_mm",183 if d.kind in ("relation","forest","sensitivity") or d.s.get("compare_counts") or len(d.order)>5 else 89)*press.MM
    need(65<=d.width/press.MM<=230,"Choose 65–230 mm, normally 89 or 183")
    d.extra["width_mm"]=d.width/press.MM
    import matplotlib as mpl
    with mpl.rc_context(),warnings.catch_warnings():
        warnings.filterwarnings("error",message="Glyph .* missing.*")
        press.configure(d)
        try:PLOTS[d.kind](d).export(out)
        finally:plt.close("all")
