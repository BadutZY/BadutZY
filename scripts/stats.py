"""Generate dist/stats.svg from GitHub data (standard library only)."""
import datetime as dt
import html
import json
import os
import urllib.request

QUERY = """query($login:String!){user(login:$login){
 repositories(ownerAffiliations:OWNER,isFork:false,privacy:PUBLIC,first:100,orderBy:{field:PUSHED_AT,direction:DESC}){
  totalCount nodes{stargazerCount languages(first:10,orderBy:{field:SIZE,direction:DESC}){edges{size node{name}}}}}
 contributionsCollection{contributionCalendar{weeks{contributionDays{date contributionCount}}}}}}"""


def fetch(login, token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "profile-stats"},
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        body = json.load(res)
    if body.get("errors") or not body.get("data", {}).get("user"):
        raise SystemExit(f"GitHub API error: {body.get('errors')}")
    user = body["data"]["user"]
    repos = user["repositories"]
    langs = {}
    for repo in repos["nodes"]:
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            langs[name] = langs.get(name, 0) + edge["size"]
    weeks = user["contributionsCollection"]["contributionCalendar"]["weeks"]
    days = [(d["date"], d["contributionCount"]) for w in weeks for d in w["contributionDays"]]
    return {
        "login": login,
        "repos": repos["totalCount"],
        "stars": sum(r["stargazerCount"] for r in repos["nodes"]),
        "langs": langs,
        "days": days,
    }


def text(x, y, s, fill="#ffffff", size=14, bold=False, anchor=None, extra=""):
    """Monospace text with a fixed width, so every system font lines up the same."""
    width = len(s) * size * 0.6
    if anchor == "end":
        x -= width
    elif anchor == "middle":
        x -= width / 2
    weight = ' font-weight="700"' if bold else ""
    return (f'<text x="{x:.1f}" y="{y}" fill="{fill}" font-size="{size}"{weight} xml:space="preserve" '
            f'textLength="{width:.1f}" lengthAdjust="spacingAndGlyphs"{extra}>{html.escape(s)}</text>')


def plural(n, word):
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def render(data):
    days = sorted(data["days"])
    counts = [c for _, c in days]
    total, active = sum(counts), sum(1 for c in counts if c)

    longest = run = 0
    for c in counts:
        run = run + 1 if c else 0
        longest = max(longest, run)
    current = 0
    tail = counts[:-1] if counts and counts[-1] == 0 else counts  # today may not be over yet
    for c in reversed(tail):
        if not c:
            break
        current += 1
    best_date, best = max(days, key=lambda d: d[1])
    best_text = "none yet"
    if best:
        best_text = f"{best} on {dt.date.fromisoformat(best_date):%d %b}"

    out = [
        text(34, 40, f"{data['login']}@github:~$ gh stats", "#8c8c8c", 13),
        text(866, 40, f"updated {dt.date.today():%d %b %Y}", "#f2a25e", 12, True, "end"),
    ]

    # Four headline numbers
    cards = [
        ("Contributions", f"{total:,}", "last 12 months"),
        ("Current streak", f"{current:,}", "day" if current == 1 else "days"),
        ("Longest streak", f"{longest:,}", "day" if longest == 1 else "days"),
        ("Public repos", f"{data['repos']:,}", plural(data["stars"], "star")),
    ]
    for i, (label, value, note) in enumerate(cards):
        x = 34 + i * 211
        out.append(f'<rect x="{x}" y="60" width="199" height="108" rx="10" fill="#101010" stroke="#333"/>')
        out.append(f'<rect x="{x}" y="76" width="3" height="20" fill="#e0700f"/>')
        out.append(text(x + 16, 91, label, "#f2a25e", 13, True))
        out.append(text(x + 16, 133, value, "#ffffff", 34, True))
        out.append(text(x + 16, 155, note, "#8c8c8c", 12))

    out.append(text(34, 195, f"Active days: {active:,}", "#8c8c8c", 13))
    out.append(text(866, 195, f"Best day: {best_text}", "#8c8c8c", 13, anchor="end"))

    # Languages as one stacked bar plus a legend
    ranked = sorted(data["langs"].items(), key=lambda kv: -kv[1])
    size_sum = sum(v for _, v in ranked) or 1
    shown = ranked[:5]
    if len(ranked) > 5:
        shown.append(("Other", sum(v for _, v in ranked[5:])))
    colors = ["#e0700f", "#f2a25e", "#ffd2a8", "#a4540b", "#7a3d08", "#555555"]
    out.append('<path d="M34 214H866" stroke="#262626"/>')
    out.append(text(34, 244, "- Languages", "#f2a25e", 14, True))
    out.append('<clipPath id="bar"><rect x="34" y="260" width="832" height="14" rx="7"/></clipPath>'
               '<g clip-path="url(#bar)"><rect x="34" y="260" width="832" height="14" fill="#161616"/>')
    x = 34.0
    for i, (name, size) in enumerate(shown):
        w = size / size_sum * 832
        out.append(f'<rect x="{x:.1f}" y="260" width="{w:.1f}" height="14" fill="{colors[i]}"/>')
        x += w
    out.append('</g>')
    for i, (name, size) in enumerate(shown):
        x, y = 34 + (i % 3) * 290, 302 + (i // 3) * 26
        out.append(f'<rect x="{x}" y="{y - 10}" width="10" height="10" rx="2" fill="{colors[i]}"/>')
        out.append(text(x + 20, y, name[:16]))
        out.append(text(x + 232, y, f"{size / size_sum * 100:.1f}%", "#8c8c8c", 13, anchor="end"))
    if not shown:
        out.append(text(34, 302, "no public code yet", "#8c8c8c"))

    w, h = 900, 350
    label = (f"GitHub stats for {data['login']}: {total} contributions in the last 12 months, {active} active days, "
             f"longest streak {longest} days, {data['repos']} public repos. Top languages: "
             + ", ".join(f"{n} {v / size_sum:.0%}" for n, v in shown))
    corners = "".join(
        f'<path d="{d}" fill="none" stroke="#e0700f" stroke-width="2"/>'
        for d in ("M12 26V12H26", "M888 26V12H874", f"M12 {h-26}V{h-12}H26", f"M888 {h-26}V{h-12}H874"))
    style = ("text{font-family:ui-monospace,SFMono-Regular,Consolas,'DejaVu Sans Mono',Menlo,monospace}")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" '
            f'aria-label="{html.escape(label)}"><title>{html.escape(label)}</title><style>{style}</style>'
            f'<rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="18" fill="#000000" stroke="#262626"/>'
            f'{corners}{"".join(out)}</svg>')


if __name__ == "__main__":
    login = os.environ.get("GH_LOGIN", "BadutZY")
    svg = render(fetch(login, os.environ["GITHUB_TOKEN"]))
    os.makedirs("dist", exist_ok=True)
    with open("dist/stats.svg", "w", encoding="utf-8") as f:
        f.write(svg)
