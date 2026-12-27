"""CSS and the small inline script for the report. Palette: a colour-blind-safe reference palette, first eight categorical slots
(validated on adjacent pairs, light and dark), the blue sequential ramp and a blue/red diverging pair."""

SERIES_LIGHT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
SERIES_DARK = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]
MAX_FIRMWARES = len(SERIES_LIGHT)


def _vars(series: list[str]) -> str:
    return "".join(f"--s{i + 1}:{c};" for i, c in enumerate(series))


CSS = f"""
:root{{color-scheme:light;--surface:#fff;--panel:#f6f6f6;--ink:#191919;--ink2:#555;--grid:#e3e3e3;--axis:#8a8a8a;--ref:#7a7a7a;
--neutral:#efefef;--pos:#1b64be;--neg:#ec4647;--seq-lo:#e8f1fc;--seq-hi:#0e3d7e;{_vars(SERIES_LIGHT)}}}
@media (prefers-color-scheme:dark){{:root:where(:not([data-theme="light"])){{color-scheme:dark;--surface:#191919;--panel:#222;--ink:#efefef;
--ink2:#b0b0b0;--grid:#333;--axis:#777;--ref:#9c9c9c;--neutral:#383838;--pos:#338ced;--neg:#eb6263;--seq-lo:#1d2a3a;--seq-hi:#84b9f3;
{_vars(SERIES_DARK)}}}}}
:root[data-theme="dark"]{{color-scheme:dark;--surface:#191919;--panel:#222;--ink:#efefef;--ink2:#b0b0b0;--grid:#333;--axis:#777;
--ref:#9c9c9c;--neutral:#383838;--pos:#338ced;--neg:#eb6263;--seq-lo:#1d2a3a;--seq-hi:#84b9f3;{_vars(SERIES_DARK)}}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--surface);color:var(--ink);font:15px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}}
main{{max-width:1180px;margin:0 auto;padding:16px 20px 64px}}
h1{{font-size:1.5rem;margin:.2em 0}} h2{{font-size:1.2rem;margin:1.8em 0 .3em;border-bottom:1px solid var(--grid);padding-bottom:.2em}}
h3{{font-size:1rem;margin:1.2em 0 .3em}} p.note{{color:var(--ink2);margin:.2em 0 .8em;max-width:75ch}}
.bar{{position:sticky;top:0;z-index:2;background:var(--surface);border-bottom:1px solid var(--grid);padding:8px 20px;display:flex;
flex-wrap:wrap;gap:6px 14px;align-items:center}}
.bar label{{display:inline-flex;gap:6px;align-items:center;cursor:pointer;font-size:.9rem}}
.sw{{display:inline-block;width:22px;height:0;border-top:3px solid var(--c);vertical-align:middle}}
button{{font:inherit;background:var(--panel);color:var(--ink);border:1px solid var(--grid);border-radius:6px;padding:2px 10px;cursor:pointer}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:12px}}
figure{{margin:0;background:var(--panel);border-radius:8px;padding:8px 10px}}
figcaption{{font-size:.85rem;color:var(--ink2);margin-top:2px}} figcaption b{{color:var(--ink)}}
svg{{width:100%;height:auto;display:block}} svg text{{fill:var(--ink2);font:11px system-ui,sans-serif}}
svg .ttl{{fill:var(--ink);font-weight:600}} svg .lbl{{fill:var(--ink)}}
.gl{{stroke:var(--grid);stroke-width:1}} .ax{{stroke:var(--axis);stroke-width:1}} .ref{{stroke:var(--ref);stroke-width:1.5;
stroke-dasharray:4 3;fill:none}} .ln{{fill:none;stroke-width:2;stroke-linejoin:round}} .same{{stroke:var(--ink)}}
table{{border-collapse:collapse;font-size:.85rem;margin:.4em 0}} th,td{{border-bottom:1px solid var(--grid);padding:2px 8px;text-align:left}}
td.n{{text-align:right;font-variant-numeric:tabular-nums}} .mono{{font-family:ui-monospace,Menlo,monospace}}
.tag{{display:inline-block;border:1px solid var(--axis);border-radius:4px;padding:0 5px;font-size:.75rem;color:var(--ink2)}}
.ok{{color:var(--ink2)}} .diff{{font-weight:600}} td.c{{text-align:center}} td.miss{{color:var(--ink2);background:repeating-linear-gradient(
45deg,transparent 0 4px,var(--grid) 4px 5px)}}
ul.sum li{{margin:.2em 0}} details{{font-size:.85rem;color:var(--ink2)}} code{{font-family:ui-monospace,Menlo,monospace;font-size:.85em}}
@media print{{.bar{{position:static}}}}
"""

def _heat_css() -> str:
    """Quantised heat-cell classes (21 steps): dp/dn diverging positive/negative, sp/sn sequential. Keeps the SVG small."""
    out = ["svg rect[class^=d],svg rect[class^=s]{width:8.4px;height:8.4px}"]
    for k in range(21):
        pc = k * 5
        for n, col in (("dp", "var(--pos)"), ("dn", "var(--neg)")):
            out.append(f".{n}{k}{{fill:color-mix(in srgb,var(--neutral) {100 - pc}%,{col} {pc}%)}}")
        out.append(f".sp{k},.sn{k}{{fill:color-mix(in srgb,var(--seq-lo) {100 - pc}%,var(--seq-hi) {pc}%)}}")
    return "".join(out)


CSS += _heat_css()

# Firmware selector (checkboxes hide lines whose firmwares are all unchecked) and a theme toggle. Everything works without it.
JS = """
(function(){
  var boxes=document.querySelectorAll('.bar input[data-fw]');
  function apply(){var on={};boxes.forEach(function(b){on[b.dataset.fw]=b.checked});
    document.querySelectorAll('[data-fws]').forEach(function(e){var any=e.dataset.fws.split(' ').some(function(f){return on[f]});
      e.style.display=any?'':'none'})}
  boxes.forEach(function(b){b.addEventListener('change',apply)});
  var t=document.getElementById('theme');
  if(t)t.addEventListener('click',function(){var r=document.documentElement,c=r.dataset.theme;
    var dark=c?c==='dark':window.matchMedia('(prefers-color-scheme: dark)').matches;r.dataset.theme=dark?'light':'dark'});
})();
"""
