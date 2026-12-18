import argparse
import hashlib
import json
import math
import textwrap
from collections import defaultdict
from calendar import month_abbr
from datetime import date, timedelta
from html import escape
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent.parent
CARD_DIR = ROOT / "profile" / "cards"
CONFIG = json.loads((ROOT / "profile" / "config.json").read_text())
ICONS = json.loads((ROOT / "profile" / "icons.json").read_text())
PORTRAIT_COLORS = {
    "dark": ("#1c2a20", "#314622", "#45611f", "#638b25", "#84cc16", "#a3e635", "#d8f3a5"),
    "light": ("#d5e7b4", "#bed687", "#a4c768", "#83a746", "#658d24", "#4a730a", "#315005"),
}
PALETTES = {
    "dark": ("#060807", "#1c2a20", "#f3f6f4", "#9fb2a6", "#132119",
             ("#294619", "#486a20", "#84cc16", "#a3e635")),
    "light": ("#f3f6f4", "#cfe7db", "#15221a", "#506358", "#e2ebdf",
              ("#cfe2a8", "#a4c768", "#658d24", "#4a730a")),
}
GLYPHS = {
    "B": (30, 17, 17, 30, 17, 17, 30),
    "E": (31, 16, 16, 30, 16, 16, 31),
    "R": (30, 17, 17, 30, 20, 18, 17),
    "N": (17, 25, 21, 19, 17, 17, 17),
    "A": (14, 17, 17, 31, 17, 17, 17),
    "D": (30, 17, 17, 17, 17, 17, 30),
    "O": (14, 17, 17, 17, 17, 17, 14),
}
STYLE = """
.reveal,.drop,.flip{animation:reveal 12s infinite both}
.drop{animation-name:drop}
.flip{animation-name:flip;transform-box:fill-box;transform-origin:center}
@keyframes reveal{0%,100%{opacity:0}14%,91%{opacity:1}}
@keyframes drop{0%,100%{opacity:0;transform:translateY(-20px)}
14%,91%{opacity:1;transform:translateY(0)}}
@keyframes flip{0%,100%{opacity:0;transform:scaleX(.08)}
14%,91%{opacity:1;transform:scaleX(1)}}
@media(prefers-reduced-motion:reduce){.reveal,.drop,.flip{animation:none!important}}
"""


def square(x, y, side, color):
    return rect(x, y, side, side, color)


def rect(x, y, width, height, color):
    return f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="3" fill="{color}"/>'


def animate(body, index, effect="reveal"):
    return f'<g class="{effect}" style="animation-delay:{min(index, 110) * 12}ms">{body}</g>'


def text(x, y, value, size, color):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}">{escape(str(value))}</text>'


def render_cards(mode, data, portrait):
    bg, border, ink, muted, empty, levels = PALETTES[mode]
    accent = levels[-1]
    cards = {}

    def card(name, width, height, body):
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img"><style>{STYLE}</style>'
            f'<rect x="1" y="1" width="{width-2}" height="{height-2}" rx="22" '
            f'fill="{bg}" stroke="{border}" stroke-width="2"/>'
            f'<g font-family="JetBrains Mono, ui-monospace, monospace">{body}</g></svg>\n'
        )
        ElementTree.fromstring(svg)
        cards[name] = svg

    def heading(value):
        return text(32, 54, value, 31, accent)

    face = []
    if portrait:
        groups = defaultdict(list)
        for i, shade in enumerate(portrait):
            if not shade:
                continue
            column, row = i % 40, i // 40
            # Taper the cropped shoulders and base while keeping the face solid.
            side_distance = min(column, 39 - column)
            side_fade = (0.23, 0.49, 0.73, 0.9, 1)[min(side_distance, 4)]
            base_fade = (0.13, 0.27, 0.44, 0.62, 0.78, 0.92, 1)[min(39 - row, 6)]
            opacity = round(side_fade * base_fade, 2)
            if opacity < 0.08:
                continue

            side = round(5.2 + 3.4 * opacity, 1)
            inset = (8.6 - side) / 2
            x = 30 + column * 9.5 + inset
            y = 20 + row * 9.5 + inset
            color = PORTRAIT_COLORS[mode][min(6, (shade - 1) * 7 // 255)]
            groups[(color, opacity, (column + row) // 3)].append(
                f"M{x:.1f} {y:.1f}h{side:g}v{side:g}h-{side:g}z"
            )
        for (color, opacity, phase), squares in groups.items():
            path = f'<path fill="{color}" fill-opacity="{opacity:g}" d="{"".join(squares)}"/>'
            face.append(animate(path, phase * 6))
    else:
        for y in range(7):
            for x in range(11):
                on = (GLYPHS["B"][y] & (16 >> x)) if x < 5 else x == 8 or y in (0, 6) and x > 5
                face.append(animate(square(82 + x * 23, 117 + y * 23, 19, accent if on else empty), x * 5 + y))
    name = []
    for index, letter in enumerate(CONFIG["name"]):
        for y, mask in enumerate(GLYPHS.get(letter, (0,) * 7)):
            for column in range(6):
                x = index * 6 + column
                px, py = 440 + x * 16, 78 + y * 16
                name.append(square(px, py, 13, levels[0] if (x * 13 + y * 7) % 17 < 3 else empty))
                if mask & (16 >> column):
                    name.append(animate(square(px, py, 13, accent), x * 2 + y))

    card("header", 1280, 420, "".join(face + name)
         + text(440, 250, CONFIG["role"], 29, ink)
         + text(440, 295, CONFIG["location"], 25, muted)
         + text(440, 344, "@" + CONFIG["username"], 24, accent))

    about = []
    for i, message in enumerate(CONFIG["about"]):
        y = 113 + i * 53
        digest = hashlib.sha256(message.encode()).hexdigest()[:7]
        branch = rect(40, y, 3, 52, border) if i < len(CONFIG["about"]) - 1 else ""
        head = text(1040, y, "(HEAD → main)", 22, muted) if i == 0 else ""
        about.append(animate(branch + square(34, y - 14, 15, accent)
                             + text(70, y, digest, 24, accent)
                             + text(194, y, message, 24, ink) + head, i * 20))
    card("about", 1280, 314, heading("$ git log --graph") + "".join(about))

    stack = []
    for i, (name, icon) in enumerate(CONFIG["stack"]):
        x, y = 32 + i % 8 * 153, 78 + i // 8 * 131
        logo = f'<path d="{escape(ICONS[icon])}" transform="translate({x+16} {y+17}) scale(1.65)" fill="{accent}"/>'
        stack.append(animate(rect(x, y, 144, 118, empty)
                             + logo
                             + text(x + 12, y + 91, name, 18, ink), i * 7, "flip"))
    card("stack", 1280, 350, heading("Tech stack") + "".join(stack))

    stats = data.get("stats", {})
    towers = []
    scale = math.log1p(max(stats.values(), default=1)) or 1
    for i, (name, count) in enumerate(stats.items()):
        x = 42 + i * 117
        height = max(1, round(9 * math.log1p(count) / scale)) if count else 0
        towers.append(text(x, 274 - height * 17, f"{count:,}", 23, ink) + text(x, 320, name, 19, muted))
        for j in range(height):
            towers.append(animate(rect(x, 281 - j * 17, 54, 13, levels[min(j // 2, 3)]), i * 7 + j * 5, "drop"))
    pending = text(32, 112, "Awaiting GitHub data", 24, muted)
    card("stats", 630, 350, heading("GitHub stats") + ("".join(towers) if stats else pending))

    languages = data.get("languages", [])
    language_tiles = []
    position = 0
    colors = (accent, levels[2], levels[1], muted, ink, levels[0])
    for i, (name, share) in enumerate(languages):
        color = colors[i]
        for index in range(position, position + share):
            x, y = 32 + index % 10 * 24, 85 + index // 10 * 24
            language_tiles.append(animate(square(x, y, 19, color), index))
        position += share
        language_tiles.extend((square(296, 93 + i * 38, 15, color),
                               text(323, 107 + i * 38, name, 20, ink),
                               text(535, 107 + i * 38, f"{share}%", 20, muted)))
    card("languages", 630, 350, heading("Languages") + ("".join(language_tiles) if languages else pending))

    calendar = data.get("calendar")
    graph = pending
    if calendar:
        days = calendar["days"]
        first_day = date.fromisoformat(days[0][0])
        sunday = first_day - timedelta(days=(first_day.weekday() + 1) % 7)
        graph = text(32, 101, f'{calendar["total"]:,} contributions in the last year', 24, ink)
        graph += "".join(text(32, 175 + row * 40, day, 18, muted)
                         for row, day in enumerate(("Mon", "Wed", "Fri")))
        last_month_column = -5
        for index, (day, count, level) in enumerate(days):
            current_day = date.fromisoformat(day)
            week, weekday = divmod((current_day - sunday).days, 7)
            x, y = 90 + week * 21, 142 + weekday * 20
            if (current_day.day == 1 or (index == 0 and current_day.day <= 7)) and week - last_month_column >= 3:
                graph += text(x, 130, month_abbr[current_day.month], 18, muted)
                last_month_column = week
            color = levels[level - 1] if level else empty
            tile = square(x, y, 16, color).replace("/>", f"><title>{day}: {count:,} contributions</title></rect>")
            graph += tile
        graph += text(946, 312, "Less", 18, muted)
        for index, color in enumerate((empty, *levels)):
            graph += square(1002 + index * 21, 298, 16, color)
        graph += text(1113, 312, "More", 18, muted)
    card("streak", 1280, 336, heading("Contribution activity · last 12 months") + graph)

    card("projects", 1280, 84, heading("Selected projects"))
    for i, (name, description, language, tags, _) in enumerate(CONFIG["projects"]):
        lines = textwrap.wrap(description, 40)
        summary = "".join(text(32, 104 + j * 31, line, 23, ink) for j, line in enumerate(lines))
        metadata = square(32, 167, 16, accent) + text(61, 182, f"{language} · {tags}", 21, muted)
        card(f"project-{i}", 630, 215, heading(name) + text(560, 55, "↗", 28, accent) + summary + metadata)
    for i, (name, icon, _) in enumerate(CONFIG["links"]):
        mark = square(22, 23, 36, empty) + text(27, 48, icon, 22, accent)
        card(f"link-{i}", 300, 82, animate(mark, 7) + text(73, 51, name, 25, ink))
    bar = "".join(animate(square(32 + i * 27, 84, 20, levels[min(i // 8, 3)]), i * 3) for i in range(31))
    card("footer", 1280, 145, heading("$ git push origin main") + bar
         + animate(text(915, 101, "Everything up-to-date", 24, accent), 96))

    return cards


def readme(data):
    def image(name, alt, width=100, url=None):
        path = f"profile/cards/{name}"
        picture = (
            f'<picture><source media="(prefers-color-scheme: dark)" srcset="{path}-dark.svg">'
            f'<img src="{path}-light.svg" width="{width}%" alt="{escape(alt)}"></picture>'
        )
        return f'<a href="{escape(url)}">{picture}</a>' if url else picture

    stats = ", ".join(f"{key}: {value:,}" for key, value in data.get("stats", {}).items())
    languages = ", ".join(f"{name} {share}%" for name, share in data.get("languages", []))
    projects = [
        image(f"project-{i}", f"{name} — {summary}", 49, url)
        for i, (name, summary, _, _, url) in enumerate(CONFIG["projects"])
    ]
    calendar = data.get("calendar")
    calendar_alt = (f'{calendar["total"]:,} GitHub contributions in the last year'
                    if calendar else "GitHub contribution calendar")
    rows = [
        [image("header", f'{CONFIG["name"]} | {CONFIG["role"]} | {CONFIG["location"]}')],
        [image("about", ". ".join(CONFIG["about"]))],
        [image("stack", "Tech stack: " + ", ".join(name for name, _ in CONFIG["stack"]))],
        [image("stats", stats or "Awaiting GitHub stats", 49),
         image("languages", languages or "Awaiting GitHub languages", 49)],
        [image("streak", calendar_alt, url=f'https://github.com/{CONFIG["username"]}#js-contribution-activity-description')],
        [image("projects", "Selected projects")],
        projects[:2],
        projects[2:],
        [image(f"link-{i}", name, 34, url) for i, (name, _, url) in enumerate(CONFIG["links"])],
        [image("footer", "git push origin main — Everything up-to-date")],
    ]
    return "\n\n".join('<p align="center">' + " ".join(row) + "</p>" for row in rows) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path)
    args = parser.parse_args()
    data = json.loads(args.data.read_text()) if args.data else {}
    portrait_path = ROOT / "profile" / "portrait.json"
    portrait = json.loads(portrait_path.read_text()) if portrait_path.exists() else []
    if portrait and len(portrait) != 1600:
        raise ValueError("Expected a 40×40 portrait")
    CARD_DIR.mkdir(parents=True, exist_ok=True)
    for mode in PALETTES:
        for name, svg in render_cards(mode, data, portrait).items():
            (CARD_DIR / f"{name}-{mode}.svg").write_text(svg)
    (ROOT / "README.md").write_text(readme(data))


if __name__ == "__main__":
    main()
