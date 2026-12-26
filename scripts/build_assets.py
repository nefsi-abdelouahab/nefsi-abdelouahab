"""Draw the profile's pictures (assets/) and write README.md, in the portfolio's visual identity.

    pip install fonttools brotli uharfbuzz
    python scripts/sync_content.py    # optional: refresh the content from the live website (needs Pillow)
    python scripts/build_assets.py
    python scripts/validate.py

The texts, pictures and icons come from scripts/source/. Colours, fonts and shapes are those of
https://nefsi-abdelouahab.vercel.app (packages/ui/src/styles/tokens.css in its repository).

GitHub shows these files through <img>, where nothing external loads. So every picture is embedded as a
data: URI and every text is drawn as the outlines of the website's own fonts; the words themselves are in
the alt texts. Wide pictures have a phone version, chosen by a media query in the README. Animations are
CSS-only, move opacity alone and stop under prefers-reduced-motion.
"""
import base64
import html
import json
import math
import pathlib

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE = ROOT / "scripts" / "source"
OUT = ROOT / "assets"
SITE = "https://nefsi-abdelouahab.vercel.app"
USER = "nefsi-abdelouahab"

CONTENT = json.loads((SOURCE / "content.json").read_text(encoding="utf-8"))
PLATFORMS = json.loads((SOURCE / "platforms.json").read_text(encoding="utf-8"))
PROFILE = CONTENT["profile"]
PROJECTS = {p["slug"]: p for p in CONTENT["projects"]}

# Cards, in this order; every other project of the website is listed under them by name.
FEATURED = ["when-tools-lie", "smart-meter-theft-watchdog", "classical-world-model", "basmatak", "presencia",
            "lions-of-the-stage"]

CANVAS, PAPER, BODY, MUTED = "#000000", "#f5f3f0", "#b9bbc3", "#888c98"
CRIMSON, FLARE, SIGNAL, PROMPT = "#950d0d", "#d02321", "#b82032", "#e44f55"
GLASS, GLASS_BORDER, SLATE = "#1a1a1a", "#343434", "#303239"
MUTED_ON_SLATE, MUTED_ON_PAPER = "#979ba7", "#6a6e79"


# ── Text as outlines ───────────────────────────────────────────────────────────────────────────────
class Font:
    def __init__(self, name):
        font = TTFont(SOURCE / "fonts" / f"{name}.woff2")
        font.flavor = None
        plain = SOURCE / "fonts" / f".{name}.ttf"
        font.save(plain)
        self.hb = hb.Font(hb.Face(plain.read_bytes()))
        plain.unlink()
        self.key, self.glyphs, self.order = name[0], font.getGlyphSet(), font.getGlyphOrder()
        self.upem = font["head"].unitsPerEm

    def shape(self, text):
        buffer = hb.Buffer()
        buffer.add_str(text)
        buffer.guess_segment_properties()
        hb.shape(self.hb, buffer, {"liga": False, "calt": self.key == "l"})
        for info in buffer.glyph_infos:
            if info.codepoint == 0:
                raise SystemExit(f"{self.key}: no glyph for a character of {text!r}")
        return list(zip(buffer.glyph_infos, buffer.glyph_positions))

    def width(self, text, size, spacing=0.0):
        return sum(p.x_advance for _, p in self.shape(text)) * size / self.upem + spacing * len(text)

    def path(self, glyph_id):
        pen = SVGPathPen(self.glyphs, ntos=lambda v: str(round(v)))
        self.glyphs[self.order[glyph_id]].draw(pen)
        return pen.getCommands()


SERIF, SCRIPT, MONO = Font("quintessential"), Font("lovers-quarrel"), Font("jetbrains-mono")


class Svg:
    """One picture. Each glyph is defined once and placed with <use>."""

    def __init__(self, name, width, height, title):
        self.name, self.w, self.h, self.title = name, width, height, title
        self.defs, self.body, self.css, self.used = [], [], "", {}

    def add(self, markup):
        self.body.append(markup)

    def text(self, x, y, text, font, size, fill, anchor="start", spacing=0.0):
        width = font.width(text, size, spacing)
        x -= {"start": 0, "middle": width / 2, "end": width}[anchor]
        scale, pen, out = size / font.upem, 0.0, []
        for info, position in font.shape(text):
            outline = font.path(info.codepoint)
            if outline:
                key = f"{font.key}{info.codepoint}"
                self.used.setdefault(key, outline)
                out.append(f'<use href="#{key}" x="{round(pen + position.x_offset)}"/>')
            pen += position.x_advance + spacing / scale
        self.add(f'<g fill="{fill}" transform="translate({x:.1f} {y:.1f}) scale({scale:.5f} {-scale:.5f})">'
                 f'{"".join(out)}</g>')
        return width

    def lines(self, x, y, text, font, size, fill, width, leading, anchor="start"):
        """Wrapped text; returns the y of the line after it."""
        for line in wrap(text, font, size, width):
            self.text(x, y, line, font, size, fill, anchor)
            y += leading
        return y

    def command(self, x, y, command, size=13):
        self.text(x, y, "$", MONO, size, PROMPT)
        self.text(x + size * 1.35, y, command, MONO, size, PAPER)

    def image(self, path, x, y, w, h, extra=""):
        self.add(f'<image href="{data_uri(path)}" x="{x}" y="{y}" width="{w}" height="{h}" {extra}/>')

    def save(self):
        glyphs = "".join(f'<path id="{k}" d="{d}"/>' for k, d in self.used.items())
        text = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                f'viewBox="0 0 {self.w} {self.h}" role="img" aria-labelledby="title">\n'
                f'<title id="title">{html.escape(self.title)}</title>\n'
                f"<style>{self.css}@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}</style>\n"
                f'<defs>{glyphs}{"".join(self.defs)}</defs>\n' + "\n".join(self.body) + "\n</svg>\n")
        (OUT / self.name).write_text(text, encoding="utf-8", newline="\n")
        return len(text)


def wrap(text, font, size, width):
    lines, line = [], ""
    for word in text.split():
        longer = f"{line} {word}".strip()
        if line and font.width(longer, size) > width:
            lines.append(line)
            line = word
        else:
            line = longer
    return [*lines, line]


def data_uri(path):
    kind = {".svg": "image/svg+xml", ".webp": "image/webp"}[path.suffix]
    return f"data:{kind};base64,{base64.b64encode(path.read_bytes()).decode()}"


def panel(svg, radius=20, fill=CANVAS, height=None):
    """A black rounded page: everything drawn after it, in one clipped group."""
    height = height or svg.h
    svg.defs.append(f'<clipPath id="page"><rect width="{svg.w}" height="{height}" rx="{radius}"/></clipPath>')
    svg.add(f'<g clip-path="url(#page)"><rect width="{svg.w}" height="{height}" fill="{fill}"/>')


def glow(svg, name, cx, cy, rx, ry, colour="#a00a12", opacity=0.6):
    svg.defs.append(f'<radialGradient id="{name}"><stop stop-color="{colour}" stop-opacity="{opacity}"/>'
                    f'<stop offset=".5" stop-color="{colour}" stop-opacity="{opacity * 0.32:.2f}"/>'
                    f'<stop offset="1" stop-color="{colour}" stop-opacity="0"/></radialGradient>')
    svg.add(f'<ellipse class="{name}" cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="url(#{name})"/>')


def arrow(x, y, colour=PAPER, length=18, width=1.4):
    return (f'<path d="M{x} {y}h{length}m-5.5 -5.5l5.5 5.5l-5.5 5.5" fill="none" stroke="{colour}" '
            f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/>')


def disc(svg, cx, cy, r=15):
    if not any('id="soft"' in d for d in svg.defs):
        svg.defs.append('<filter id="soft" x="-30%" y="-30%" width="160%" height="160%">'
                        '<feGaussianBlur stdDeviation="1.4"/></filter>')
    svg.add(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{CRIMSON}" filter="url(#soft)"/>')
    svg.add(arrow(cx - 7.5, cy, "#ffffff", 15))


# ── Sections ───────────────────────────────────────────────────────────────────────────────────────
def hero():
    title = f"{PROFILE['name']}, {PROFILE['jobTitle']}"
    pulse = (".spark{animation:pulse 6s ease-in-out infinite}"
             "@keyframes pulse{0%,100%{opacity:.35}50%{opacity:1}}")
    fade = ('<linearGradient id="fade" x2="0" y2="1"><stop offset="{0}" stop-opacity="0"/>'
            '<stop offset="{1}" stop-opacity="{2}"/><stop offset="1" stop-opacity="1"/></linearGradient>')

    svg = Svg("hero.svg", 846, 476, title)
    svg.css = pulse
    panel(svg)
    svg.image(SOURCE / "hero.webp", 0, 0, 846, 476.2)
    glow(svg, "spark", 426.5, 124, 150, 46, "#ff3a2a", 0.55)
    svg.defs.append(fade.format(".72", ".93", ".75"))
    svg.add('<rect y="0" width="846" height="476" fill="url(#fade)"/>')
    svg.text(423, 172, PROFILE["name"], SCRIPT, 84, "#ffffff", "middle")
    svg.command(34, 282, "whoami")
    svg.lines(34, 310, PROFILE["headline"], SERIF, 17, "#ffffff", 232, 24)
    for y, label, value in ((282, "# BASED IN", PROFILE["location"]), (342, "# OPEN TO", PROFILE["availability"]["note"])):
        svg.text(626, y, label, MONO, 12, "#a5a8b2")
        svg.lines(626, y + 25, value, SERIF, 17, "#ffffff", 196, 23)
    svg.add("</g>")
    svg.save()

    svg = Svg("hero-mobile.svg", 390, 600, title)
    svg.css = pulse
    panel(svg)
    svg.image(SOURCE / "hero.webp", -286, 20, 960, 540.3)
    glow(svg, "spark", 198, 161, 150, 46, "#ff3a2a", 0.55)
    svg.defs.append(fade.format(".5", ".78", ".82"))
    svg.add('<rect width="390" height="600" fill="url(#fade)"/>')
    svg.text(195, 96, PROFILE["name"], SCRIPT, 72, "#ffffff", "middle")
    y = svg.lines(195, 462, PROFILE["headline"], SERIF, 18, "#ffffff", 320, 26, "middle")
    svg.text(195, y + 14, f"# {PROFILE['location']}", MONO, 13, "#a5a8b2", "middle")
    svg.add("</g>")
    svg.save()


def about():
    title = f"About {PROFILE['name']}: an ivory identity card beside a short biography"

    def words(svg, x, y, width, size, leading):
        svg.command(x, y, "cat ./about.md")
        svg.text(x, y + 62, "Beyond the code.", SERIF, 40, PAPER)
        y += 106
        for paragraph in PROFILE["bio"]:
            y = svg.lines(x, y, paragraph, SERIF, size, PAPER, width, leading) + 13
        svg.text(x, y + 14, "View my work", SERIF, size + 2, PAPER)
        end = x + SERIF.width("View my work", size + 2)
        svg.add(arrow(end + 12, y + 8))
        svg.defs.append(f'<linearGradient id="rule"><stop stop-color="{FLARE}"/>'
                        f'<stop offset="1" stop-color="{FLARE}" stop-opacity="0"/></linearGradient>')
        svg.add(f'<rect x="{x}" y="{y + 26}" width="{end + 34 - x:.0f}" height="1.5" fill="url(#rule)"/>')
        return y + 26

    svg = Svg("about.svg", 846, 408, title)
    panel(svg)
    svg.image(SOURCE / "card.webp", 306, 22, 540, 369.2)
    words(svg, 38, 62, 262, 17, 24)
    svg.add("</g>")
    svg.save()

    svg = Svg("about-mobile.svg", 390, 606, title)
    panel(svg)
    svg.image(SOURCE / "card.webp", -8, 326, 412, 281.7)
    words(svg, 24, 46, 342, 18, 25)
    svg.add("</g>")
    svg.save()


def skills():
    names = "; ".join(f"{c['name']}: {', '.join(t['name'] for t in c['technologies'])}" for c in CONTENT["skills"])

    def atlas(svg, w, h):
        svg.defs.append(f'<clipPath id="atlas"><rect width="{w}" height="{h}" rx="20"/></clipPath>')
        svg.image(SOURCE / "atlas.webp", 0, 0, w, h, 'clip-path="url(#atlas)" preserveAspectRatio="xMidYMid slice"')

    def card(svg, category, x, y, w, h, icon, step):
        svg.add(f'<rect x="{x + .5}" y="{y + .5}" width="{w - 1}" height="{h - 1}" rx="17" fill="{GLASS}" '
                f'stroke="{GLASS_BORDER}"/>')
        svg.text(x + 18, y + 24, f"# {category['name']}", MONO, 12.5, "#a5a8b2")
        for i, technology in enumerate(category["technologies"]):
            path = next((SOURCE / "icons").glob(f"{technology['slug']}.*"))
            svg.image(path, x + 18 + i * step, y + h - icon - 13, icon, icon)
        if w > 400:
            disc(svg, x + w - 34, y + h / 2)

    svg = Svg("skills.svg", 846, 384, f"Skills. {names}")
    atlas(svg, 338, 384)
    for i, category in enumerate(CONTENT["skills"]):
        card(svg, category, 358, i * 99, 488, 87, 32, 49)
    svg.save()

    svg = Svg("skills-mobile.svg", 390, 459 + 3 * 104 + 90, f"Skills. {names}")
    atlas(svg, 390, 443)
    for i, category in enumerate(CONTENT["skills"]):
        card(svg, category, 0, 459 + i * 104, 390, 90, 32, 46)
    svg.save()


def experience():
    title = "Experience. " + "; ".join(f"{e['role']}, {e['organization']}, since {e['start']['year']}"
                                       for e in CONTENT["experiences"])

    def paper(svg, entry, cx, cy, w, h, tilt):
        svg.add(f'<g transform="translate({cx} {cy}) rotate({tilt})">')
        x, y = -w / 2, -h / 2
        svg.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="17" fill="#ffffff" opacity=".5" filter="url(#halo)"/>'
                f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="17" fill="{CANVAS}"/>'
                f'<circle cy="{y + 21}" r="9.5" fill="none" stroke="#ffffff" stroke-width="1.4"/>'
                f'<circle cx="-2.5" cy="{y + 19}" r="7.5" fill="{CRIMSON}"/>'
                f'<rect x="{x + 16}" y="{y + 42}" width="{w - 32}" height="{h - 58}" rx="11" fill="{PAPER}" '
                f'stroke="{SIGNAL}"/>')
        left, line = x + 30, y + 66
        # Uppercase mono labels, as on the website's papers.
        for text in wrap(f"# {entry['role']} — {entry['organization']}".upper(), MONO, 9.5, w - 60):
            svg.text(left, line, text, MONO, 9.5, MUTED_ON_PAPER)
            line += 14
        end = entry["end"]["year"] if entry["end"] else "Present"
        svg.text(left, line + 11, f"{entry['start']['year']} - {end}", SERIF, 14, CANVAS)
        line = svg.lines(left, line + 36, entry["summary"], SERIF, 14.5, CANVAS, w - 60, 19)
        if line > h / 2 - 16:
            raise SystemExit(f"experience: {entry['role']} does not fit its paper")
        svg.add("</g>")

    halo = '<filter id="halo" x="-15%" y="-15%" width="130%" height="130%"><feGaussianBlur stdDeviation="5"/></filter>'
    thread = 'fill="none" stroke="#ffffff" stroke-opacity=".7" stroke-dasharray="6 6"'

    svg = Svg("experience.svg", 846, 420, title)
    svg.defs.append(halo)
    panel(svg)
    glow(svg, "ember", 423, 240, 400, 200, "#a00a12", 0.7)
    svg.command(38, 46, "cat ./experience.md")
    places = ((146, 242, -6), (424, 250, 4), (700, 240, -4))
    for entry, (cx, cy, tilt) in zip(CONTENT["experiences"], places, strict=True):
        paper(svg, entry, cx, cy, 250, 292, tilt)
    pins = [(cx + 125 * math.sin(math.radians(tilt)), cy - 125 * math.cos(math.radians(tilt))) for cx, cy, tilt in places]
    for (x1, y1), (x2, y2) in zip(pins, pins[1:]):
        svg.add(f'<path d="M{x1 + 12:.0f} {y1 - 6:.0f}C{x1 + 80:.0f} {y1 - 75:.0f} {x2 - 80:.0f} {y2 - 75:.0f} '
                f'{x2 - 12:.0f} {y2 - 6:.0f}" {thread}/>')
    svg.add("</g>")
    svg.save()

    svg = Svg("experience-mobile.svg", 390, 900, title)
    svg.defs.append(halo)
    panel(svg)
    glow(svg, "ember", 195, 460, 300, 440, "#a00a12", 0.7)
    svg.command(24, 40, "cat ./experience.md")
    for entry, (cx, cy, tilt) in zip(CONTENT["experiences"], ((188, 192, -4), (202, 464, 4), (188, 736, -3)), strict=True):
        paper(svg, entry, cx, cy, 318, 250, tilt)
    svg.add("</g>")
    svg.save()


def project(slug):
    entry = PROJECTS[slug]
    # The last 10 px stay empty: the space between two rows of cards.
    svg = Svg(f"project-{slug}.svg", 410, 462, entry["title"])
    panel(svg, 21, SLATE, 452)
    svg.image(SOURCE / "covers" / f"{slug}.webp", 0, 0, 410, 262, 'preserveAspectRatio="xMinYMin slice"')
    # The website's slanted panel and its red rule.
    svg.add(f'<path d="M0 262L410 182V452H0Z" fill="{SLATE}"/><path d="M0 262L410 182" stroke="{FLARE}" stroke-width="1.6"/>')
    disc(svg, 372, 262)
    svg.text(24, 298, f"# {entry['title']}", MONO, 13.5, MUTED_ON_SLATE)
    end = svg.lines(24, 326, entry["summary"], SERIF, 16, "#d3d5da", 362, 22)
    if end > 452:
        raise SystemExit(f"project {slug}: the summary does not fit its card")
    svg.add("</g>")
    # An outline, or a white cover would have no edge on a white page.
    svg.add(f'<rect x=".5" y=".5" width="409" height="451" rx="20.5" fill="none" stroke="#4a4c55"/>')
    svg.save()


def button(name, label, primary=False):
    # Narrow enough for the three buttons to share a phone's line.
    width = round(SERIF.width(label, 17) + 30)
    svg = Svg(f"link-{name}.svg", width, 44, label)
    svg.defs.append('<radialGradient id="cta" cx=".5" cy=".5" r=".75"><stop stop-color="#950d0d"/>'
                    '<stop offset=".5" stop-color="#620909"/><stop offset="1" stop-color="#2f0404"/></radialGradient>')
    svg.add(f'<rect x=".5" y=".5" width="{width - 1}" height="43" rx="4" fill="{"url(#cta)" if primary else CANVAS}" '
            f'stroke="#ffffff"/>')
    svg.text(width / 2, 28, label, SERIF, 17, "#ffffff", "middle")
    svg.save()


def platform(name):
    glyph = PLATFORMS[name]
    x, y, w, h = map(float, glyph["viewBox"].split())
    scale = 26 / max(w, h)
    svg = Svg(f"icon-{name}.svg", 60, 60, name)
    svg.add(f'<rect x=".5" y=".5" width="59" height="59" rx="15" fill="{GLASS}" stroke="{GLASS_BORDER}"/>')
    mask = ""
    if glyph["cutouts"]:
        svg.defs.append(f'<mask id="cut" maskUnits="userSpaceOnUse" x="{x}" y="{y}" width="{w}" height="{h}">'
                        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#fff"/>'
                        f'<path d="{"".join(glyph["cutouts"])}"/></mask>')
        mask = ' mask="url(#cut)"'
    svg.add(f'<g transform="translate({30 - (x + w / 2) * scale:.3f} {30 - (y + h / 2) * scale:.3f}) scale({scale:.5f})">'
            f'<path d="{glyph["d"]}" fill="#ffffff"{mask}/></g>')
    svg.save()


def footer():
    svg = Svg("footer.svg", 600, 150, PROFILE["closing"]["text"])
    panel(svg)
    glow(svg, "ember", 300, 160, 330, 110, "#a00a12", 0.8)
    svg.image(SOURCE / "logo.webp", 274, 14, 52, 52)
    svg.text(300, 94, PROFILE["closing"]["text"], SERIF, 24, PAPER, "middle")
    svg.text(300, 124, PROFILE["name"], SCRIPT, 26, "#ffffff", "middle")
    svg.add("</g>")
    svg.save()


# ── README ─────────────────────────────────────────────────────────────────────────────────────────
def readme():
    def attribute(text):
        return html.escape(text, quote=True)

    def wide(name, alt, href=None):
        picture = (f'<picture>\n    <source media="(max-width: 600px)" srcset="./assets/{name}-mobile.svg">\n'
                   f'    <img src="./assets/{name}.svg" width="100%" alt="{attribute(alt)}">\n  </picture>')
        return f'<p align="center">\n  {f"<a href={chr(34)}{href}{chr(34)}>{picture}</a>" if href else picture}\n</p>\n'

    def heading(command):
        return f"<h3><code>$ {command}</code></h3>\n"

    links = CONTENT["links"]
    labels = {"linkedin": "LinkedIn", "email": "Email", "x": "X", "telegram": "Telegram", "instagram": "Instagram",
              "facebook": "Facebook", "behance": "Behance"}
    skills_alt = " ".join(f"{c['name']}: {', '.join(t['name'] for t in c['technologies'])}." for c in CONTENT["skills"])
    experience_alt = " ".join(f"{e['role']}, {e['organization']}, {e['start']['year']} to "
                              f"{e['end']['year'] if e['end'] else 'present'}: {e['summary']}"
                              for e in CONTENT["experiences"])
    cards = "\n".join(f'  <a href="{SITE}/projects/{slug}"><img src="./assets/project-{slug}.svg" width="410" '
                      f'alt="{attribute(PROJECTS[slug]["title"] + ": " + PROJECTS[slug]["summary"])}"></a>'
                      for slug in FEATURED)
    others = " · ".join(f'<a href="{SITE}/projects/{p["slug"]}">{attribute(p["title"])}</a>'
                        for p in CONTENT["projects"] if p["slug"] not in FEATURED)
    icons = "\n".join(f'  <a href="{links[name]}"><img src="./assets/icon-{name}.svg" width="46" alt="{label}"></a>'
                      for name, label in labels.items())
    output = f"https://raw.githubusercontent.com/{USER}/{USER}/output"

    parts = [
        "<!-- Written by scripts/build_assets.py from scripts/source/content.json: edit those, not this file. -->\n",
        wide("hero", f"{PROFILE['name']}, {PROFILE['jobTitle']}. {PROFILE['headline']} Based in {PROFILE['location']}.",
             SITE),
        f'<p align="center">\n  <a href="{SITE}"><img src="./assets/link-portfolio.svg" alt="View my portfolio"></a>\n'
        f'  <a href="{links["linkedin"]}"><img src="./assets/link-linkedin.svg" alt="LinkedIn"></a>\n'
        f'  <a href="{links["email"]}"><img src="./assets/link-email.svg" alt="Email me"></a>\n</p>\n',
        wide("about", "About: Beyond the code. " + " ".join(PROFILE["bio"]), f"{SITE}/#about"),
        wide("skills", "Skills. " + skills_alt, f"{SITE}/skills"),
        wide("experience", "Experience. " + experience_alt, f"{SITE}/#experience"),
        heading("cat ./projects.md"),
        f'<p align="center">\n{cards}\n</p>\n',
        f'<p align="center">\n  <b>More projects:</b> {others}\n</p>\n',
        heading("git log --graph"),
        f"<!-- Drawn every day by .github/workflows/snake.yml. -->\n"
        f'<p align="center">\n  <img height="170" alt="GitHub statistics of {USER}" src="{output}/github-stats.svg">\n'
        f'  <img height="170" alt="Languages most used in the public repositories of {USER}" '
        f'src="{output}/github-top-langs.svg">\n</p>\n',
        f'<p align="center">\n  <img alt="Contribution streak of {USER}" src="{output}/github-streak.svg">\n</p>\n',
        f'<p align="center">\n  <picture>\n    <source media="(prefers-color-scheme: dark)" '
        f'srcset="{output}/github-snake-dark.svg">\n    <img width="100%" alt="A snake eating the contribution graph of '
        f'{USER}" src="{output}/github-snake.svg">\n  </picture>\n</p>\n',
        heading("cat ./contact-me.md"),
        f'<p align="center">\n{icons}\n</p>\n',
        '<p align="center">\n  Beyond code: voice over and video editing on '
        f'<a href="{links["instagram"]}">Instagram</a>, design on <a href="{links["behance"]}">Behance</a>.\n</p>\n',
        f'<p align="center">\n  <img src="./assets/footer.svg" width="600" alt="{attribute(PROFILE["closing"]["text"])}">\n</p>\n',
    ]
    (ROOT / "README.md").write_text("\n".join(parts), encoding="utf-8", newline="\n")


def main():
    OUT.mkdir(exist_ok=True)
    hero()
    about()
    skills()
    experience()
    for slug in FEATURED:
        project(slug)
    button("portfolio", "View my portfolio", primary=True)
    button("linkedin", "LinkedIn")
    button("email", "Email me")
    for name in PLATFORMS:
        platform(name)
    footer()
    readme()
    for path in sorted(OUT.glob("*.svg")):
        print(f"  {path.stat().st_size / 1024:6.0f} KB  {path.name}")


if __name__ == "__main__":
    main()
