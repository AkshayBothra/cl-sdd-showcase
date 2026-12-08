"""Build a self-contained HTML page from REPORT.md (cl-sdd-showcase).

Usage: python scripts/report_page.py REPORT.md out.html  (the private artifact page; not part of the harness)
Every figure in the header is parsed from REPORT.md's own tables, never typed in.
"""
import html
import re
import sys
from pathlib import Path


def inline(s: str) -> str:
    out, pos = [], 0
    for m in re.finditer(r"`([^`]*)`", s):
        out.append(_inline_text(s[pos:m.start()]))
        out.append(f"<code>{html.escape(m.group(1))}</code>")
        pos = m.end()
    out.append(_inline_text(s[pos:]))
    return "".join(out)


def _inline_text(s: str) -> str:
    s = html.escape(s, quote=False)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    # relative links do not resolve inside the hosted page: show the path as code
    def link(m):
        text, href = m.group(1), m.group(2)
        if href.startswith("http"):
            return f'<a href="{html.escape(href)}">{text}</a>'
        return text if text == href else f"{text} (<code>{href}</code>)"
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", link, s)
    return s


def slug(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")[:48]


NUM = re.compile(r"^[\d.,\s\[\]–\-()nax×/of]+$|^\d")


def table(rows: list[str]) -> str:
    cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    head, body = cells[0], cells[2:]
    h = "".join(f"<th>{inline(c)}</th>" for c in head)
    trs = []
    for r in body:
        tds = "".join(
            f'<td class="n">{inline(c)}</td>' if c and NUM.match(c) and len(c) < 40 else f"<td>{inline(c)}</td>"
            for c in r)
        trs.append(f"<tr>{tds}</tr>")
    return f'<div class="scroll"><table><thead><tr>{h}</tr></thead><tbody>{"".join(trs)}</tbody></table></div>'


def parse_list(lines: list[str], i: int, indent: int) -> tuple[str, int]:
    items = []
    while i < len(lines):
        ln = lines[i]
        if not ln.strip():
            # blank: continue only if the next non-blank line is indented under this list
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines) and (len(lines[j]) - len(lines[j].lstrip())) > indent:
                i = j
                if items:
                    items[-1]["parts"].append(("p", ""))
                continue
            break
        ind = len(ln) - len(ln.lstrip())
        st = ln.lstrip()
        if ind == indent and st.startswith("- "):
            items.append({"parts": [("t", st[2:])]})
            i += 1
        elif ind > indent and st.startswith("- "):
            sub, i = parse_list(lines, i, ind)
            items[-1]["parts"].append(("l", sub))
        elif ind > indent and items:
            items[-1]["parts"].append(("t", st))
            i += 1
        else:
            break
    out = []
    for it in items:
        paras, cur, subs = [], [], []
        for kind, v in it["parts"]:
            if kind == "t":
                cur.append(v)
            elif kind == "p":
                if cur:
                    paras.append(" ".join(cur)); cur = []
            else:
                if cur:
                    paras.append(" ".join(cur)); cur = []
                paras.append(None); subs.append(v)
        if cur:
            paras.append(" ".join(cur))
        body, k = [], 0
        for p in paras:
            if p is None:
                body.append(subs[k]); k += 1
            elif not body:
                body.append(inline(p))
            else:
                body.append(f"<p>{inline(p)}</p>")
        out.append(f"<li>{''.join(body)}</li>")
    return f"<ul>{''.join(out)}</ul>", i


def md_to_html(md: str) -> tuple[str, list[tuple[str, str]]]:
    lines = md.splitlines()
    out, toc, i, para = [], [], 0, []

    def flush():
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para.clear()

    while i < len(lines):
        ln = lines[i]
        st = ln.strip()
        if st.startswith("# "):
            flush(); i += 1; continue  # page has its own title
        m = re.match(r"^(#{2,3}) (.*)", st)
        if m:
            flush()
            lvl, t = len(m.group(1)), m.group(2)
            sid = slug(t)
            if lvl == 2:
                toc.append((sid, t))
            out.append(f'<h{lvl} id="{sid}">{inline(t)}</h{lvl}>')
            i += 1
        elif st.startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i]); i += 1
            out.append(table(rows))
        elif st.startswith("- ") and (len(ln) - len(ln.lstrip())) == 0:
            flush()
            h, i = parse_list(lines, i, 0)
            out.append(h)
        elif not st:
            flush(); i += 1
        elif st.startswith("Source:"):
            flush(); out.append(f'<p class="src">{inline(st)}</p>'); i += 1
        else:
            para.append(st); i += 1
    flush()
    return "\n".join(out), toc


def md_table_after(md: str, heading: str) -> list[list[str]]:
    sec = md.split(heading, 1)[1]
    rows = [r for r in sec.splitlines() if r.strip().startswith("|")]
    first = sec.find("|")
    block = []
    for r in sec[first:].splitlines():
        if not r.strip().startswith("|"):
            break
        block.append([c.strip() for c in r.strip().strip("|").split("|")])
    return block


def lead_num(s: str) -> float:
    return float(re.match(r"[\d.]+", s).group(0))


def main(src: str, dst: str) -> None:
    md = Path(src).read_text(encoding="utf-8")
    body, toc = md_to_html(md)

    cost = md_table_after(md, "## What adopting costs")
    hdr, rows = cost[0], cost[2:]
    ci = {h: k for k, h in enumerate(hdr)}
    specs = []
    for r in rows:
        spec, arm = r[ci["Spec"]], r[ci["Arm"]]
        c = r[ci["Known cost per run (USD)"]]
        w = r[ci["Agent wall-clock per run (min)"]]
        specs.append((spec, arm, lead_num(c), "lower bound" in c, lead_num(w)))
    totals = md_table_after(md, "### Totals per arm")
    th = {h: k for k, h in enumerate(totals[0])}
    tot = {r[th["Arm"]]: r for r in totals[2:]}
    sens = md_table_after(md, "| Arm | Runs with a rate | Referee kill rate")
    # md_table_after splits on the header itself; rebuild from the row lines that follow
    sens_rows = [l for l in md.split("| Arm | Runs with a rate | Referee kill rate, mean [min–max] |", 1)[1]
                 .splitlines()[2:4]]
    kill = {c[0]: c[2] for c in ([x.strip() for x in l.strip().strip("|").split("|")] for l in sens_rows)}
    bottom = re.search(r"\*\*Bottom line\.\*\*(.*?)\n\n", md, re.S).group(1).replace("\n", " ").strip()

    maxc = max(s[2] for s in specs)
    maxw = max(s[4] for s in specs)

    def bars(idx, mx, unit, lb_idx=None):
        out = []
        for sp in dict.fromkeys(s[0] for s in specs):
            out.append(f'<div class="grp"><div class="gl">{sp}</div>')
            for s in specs:
                if s[0] != sp:
                    continue
                cls = "cl" if s[1] == "CL-SDD" else "bl"
                lb = " or more" if (lb_idx is not None and s[lb_idx]) else ""
                val = f"{s[idx]:.2f}" if unit == "$" else f"{s[idx]:.1f}"
                lab = f"${val}{lb}" if unit == "$" else f"{val} min"
                out.append(f'<div class="bar {cls}"><span class="an">{s[1]}</span>'
                           f'<span class="tr"><i style="width:{100 * s[idx] / mx:.1f}%"></i></span>'
                           f'<span class="v">{lab}</span></div>')
            out.append("</div>")
        return "".join(out)

    et = md_table_after(md, "### Escaped defects by severity")
    eh = {h: k for k, h in enumerate(et[0])}
    esc = {}
    for r in et[2:]:
        esc[r[eh["Arm"]]] = esc.get(r[eh["Arm"]], 0) + lead_num(r[eh["Total"]])
    esc = {k: f"{v:g}" for k, v in esc.items()}

    def tcell(arm, col):
        return html.escape(tot[arm][th[col]])

    stats = [
        ("Sessions, all specs and runs", tcell("Baseline", "Sessions"), tcell("CL-SDD", "Sessions")),
        ("Agent wall-clock, total (min)", tcell("Baseline", "Agent wall-clock, total (min)"),
         tcell("CL-SDD", "Agent wall-clock, total (min)")),
        ("Known API-equivalent cost (USD)",
         tcell("Baseline", "API-equivalent `total_cost_usd` (USD)").split(" known")[0],
         tcell("CL-SDD", "API-equivalent `total_cost_usd` (USD)").split(" known")[0]),
        ("Escaped defects, every stage (mean per run, summed)", esc["Baseline"], esc["CL-SDD"]),
        ("Referee kill rate on seeded defects, mean", html.escape(kill["Baseline"].split(" ")[0]),
         html.escape(kill["CL-SDD"].split(" ")[0])),
    ]
    stat_html = "".join(
        f'<div class="st"><div class="sl">{l}</div><div class="sv"><span class="bl">{b}</span>'
        f'<span class="vs">vs</span><span class="cl">{c}</span></div></div>' for l, b, c in stats)
    nav = "".join(f'<a href="#{sid}">{html.escape(t)}</a>' for sid, t in toc)

    page = TEMPLATE.format(bottom=inline(bottom), stats=stat_html,
                           cost=bars(2, maxc, "$", 3), wall=bars(4, maxw, "min"),
                           nav=nav, body=body)
    Path(dst).write_text(page, encoding="utf-8")
    print(f"wrote {dst} ({len(page)} bytes)")


TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>CL-SDD evidence report</title>
<meta name="claude:search" content="An evidence report comparing a spec-driven AI development framework (CL-SDD) with a plain AI agent session, building the same small expense-approval API. Readers see cost per spec, escaped defects, a referee negative control, mutation testing and acceptance results as tables and bar charts. A controlled study write-up, like an engineering evaluation or A/B experiment report.">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter+Tight:wght@600;700&family=Inter:wght@400;600&display=swap" rel="stylesheet">
<style>
/* VOICE work: an evaluation report for engineering leaders, conclusion first
   IDEA a control-room readout: one finding, the gauges beside it, then the log
   PICTURE paired bars per spec, cost and agent time, baseline in ink, CL-SDD in alarm red
   COLOUR steel panel #d5dbe0, black ink, white page, alarm red #e8251a; night #16191c
   TYPE Inter Tight 600 titles + Inter text
   LAYOUT laptop: finding and figures across the top, two bar panels below; phone: stacked */
:root{{color-scheme:light dark;--bg:light-dark(#ffffff,#16191c);--ink:light-dark(#0b0c0d,#eceef0);--panel:light-dark(#d5dbe0,#22272b);--mute:light-dark(#4a5258,#a7b0b7);--rule:light-dark(#c3cad0,#343b41);--red:light-dark(#d81f14,#ff5a4e);--bar:light-dark(#0b0c0d,#cfd5da)}}
:root[data-theme=light]{{color-scheme:light}}:root[data-theme=dark]{{color-scheme:dark}}
*{{box-sizing:border-box;min-width:0}}
html{{scroll-padding-top:72px}}
body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 Inter,system-ui,sans-serif;overflow-x:clip}}
.band{{padding-block:clamp(24px,4vw,56px);padding-left:max(5vw,16px,env(safe-area-inset-left,0px));padding-right:max(5vw,16px,env(safe-area-inset-right,0px))}}
.wrap{{max-width:1240px;margin:0 auto}}
.top{{background:var(--panel)}}
h1,h2,h3{{font-family:"Inter Tight",Inter,sans-serif;font-weight:600;letter-spacing:-.02em;line-height:1.1;text-wrap:balance}}
h1{{font-size:clamp(30px,4.4vw,48px);margin:0 0 14px;max-width:22ch}}
.lede{{font-size:17px;max-width:68ch;margin:0}}
.note{{color:var(--mute);font-size:14px;margin:10px 0 0;max-width:72ch}}
.stats{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr));gap:8px;margin-top:24px}}
.st{{background:var(--bg);padding:12px 14px}}
.sl{{font-size:13px;color:var(--mute)}}
.sv{{font:600 clamp(20px,2.4vw,26px)/1.2 "Inter Tight",sans-serif;display:flex;gap:8px;align-items:baseline;flex-wrap:wrap;font-variant-numeric:tabular-nums}}
.sv .vs{{font:400 13px Inter,sans-serif;color:var(--mute)}}
.sv .cl{{color:var(--red)}}
.key{{display:flex;gap:18px;flex-wrap:wrap;font-size:14px;margin:18px 0 0}}
.key span::before{{content:"";display:inline-block;width:12px;height:12px;margin-right:6px;vertical-align:-1px;background:var(--bar)}}
.key span.k2::before{{background:var(--red)}}
.charts{{display:grid;gap:28px;margin-top:18px}}
@media(min-width:760px){{.charts{{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}}}}
.charts h3{{font-size:18px;margin:0 0 10px}}
.grp{{padding:8px 0;border-top:1px solid var(--rule)}}
.gl{{font-size:13px;font-weight:600;margin-bottom:4px}}
.bar{{display:grid;grid-template-columns:4.6em minmax(0,1fr) auto;gap:8px;align-items:center;font-size:13px;margin:3px 0}}
.bar .tr{{height:14px}}
.bar i{{display:block;height:100%;background:var(--bar)}}
.bar.cl i{{background:var(--red)}}
.bar .v{{white-space:nowrap;font-variant-numeric:tabular-nums;min-width:6.5em;text-align:right}}
.cap{{font-size:13px;color:var(--mute);margin:8px 0 0}}
nav.scroll{{display:flex;gap:4px;overflow-x:auto;border-bottom:1px solid var(--rule);background:var(--bg)}}
nav.scroll a{{flex:none;color:var(--ink);text-decoration:none;font-size:14px;padding:12px 10px;min-height:44px;white-space:nowrap}}
nav.scroll a:hover,nav.scroll a:focus-visible{{color:var(--red)}}
@media(min-width:900px){{nav.scroll{{position:sticky;top:0;z-index:2}}}}
main h2{{font-size:clamp(24px,3vw,32px);margin:48px 0 12px;padding-top:16px;border-top:2px solid var(--ink)}}
main h3{{font-size:20px;margin:32px 0 8px}}
main p,main li{{max-width:78ch}}
main ul{{padding-left:1.2em}}
main li{{margin:4px 0}}
main li p{{margin:6px 0}}
code{{font:14px/1.4 ui-monospace,Consolas,monospace;background:color-mix(in srgb,var(--panel) 55%,transparent);padding:1px 4px;overflow-wrap:anywhere}}
.scroll{{overflow-x:auto}}
table{{border-collapse:collapse;font-size:14px;margin:8px 0;min-width:100%}}
th,td{{text-align:left;padding:7px 10px;border-bottom:1px solid var(--rule);vertical-align:top}}
th{{font-weight:600;border-bottom:2px solid var(--ink);font-size:13px}}
td:first-child{{white-space:nowrap}}
td.n{{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}}
td code{{font-size:12.5px}}
.src{{font-size:13px;color:var(--mute);margin:4px 0 16px}}
a{{color:inherit}}
footer{{color:var(--mute);font-size:14px}}
@media(max-width:600px){{table{{font-size:13px}}th,td{{padding:6px 6px}}}}
</style></head><body>
<header class="band top"><div class="wrap">
<h1>CL-SDD cost several times more and did not ship better software on these specs</h1>
<p class="lede">{bottom}</p>
<p class="note">A controlled study: the same four specs for a small expense-approval API, built three times by a plain agent session (baseline) and three times through the CL-SDD loop, scored by a held-out referee. Every figure on this page is taken from the report's own tables below. Source files named under each table are in the study's private repository.</p>
<div class="stats">{stats}</div>
<div class="key"><span>Baseline</span><span class="k2">CL-SDD</span></div>
</div></header>
<section class="band"><div class="wrap">
<div class="charts">
<div><h3>Known cost per run, by spec (USD, API-equivalent)</h3>{cost}<p class="cap">Mean over three runs. "or more": a session hit the time cap and has no recorded cost, so the figure is a lower bound.</p></div>
<div><h3>Agent wall-clock per run, by spec</h3>{wall}<p class="cap">Mean over three runs, every session the arm ran for that spec, retries included.</p></div>
</div></div></section>
<nav class="scroll band" style="padding-block:0" aria-label="Sections">{nav}</nav>
<main class="band"><div class="wrap">
{body}
</div></main>
<footer class="band"><div class="wrap">Rendered from REPORT.md, generated by <code>python -m harness report</code>.</div></footer>
</body></html>
"""

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
