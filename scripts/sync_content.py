"""Refresh scripts/source/ from the live portfolio, so the profile says what the website says.

    python scripts/sync_content.py      # then: python scripts/build_assets.py

Needs Pillow. Downloads the public content (scripts/source/content.json), the hero photograph, the
project covers and the skill icons. Two pictures are captures of the website and are not refreshed here:
card.webp (the About identity card) and atlas.webp (the Skills panel).
"""
import concurrent.futures
import io
import json
import pathlib
import urllib.request

from PIL import Image

SITE = "https://nefsi-abdelouahab.vercel.app"
API = "https://portfolio-backend-jcqr.onrender.com/api/v1/public/home?locale=en"
SOURCE = pathlib.Path(__file__).resolve().parent / "source"


def get(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (profile asset builder)"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def media(src, transform):
    return get(SITE + src.split("?")[0] + "?tr=" + transform)


def picture(src, path, width, quality):
    image = Image.open(io.BytesIO(media(src, f"w-{width},f-webp"))).convert("RGB")
    image.save(path, quality=quality)


def main():
    home = json.loads(get(API))
    home = home.get("data", home)
    profile = home["profile"]
    content = {
        "profile": {k: profile[k] for k in ("name", "jobTitle", "headline", "bio", "location", "email", "closing",
                                            "availability", "ctaPrompt")},
        "experiences": [{k: e[k] for k in ("role", "organization", "start", "end", "summary", "confidential")}
                        for e in home["experiences"]],
        "projects": [{k: p[k] for k in ("slug", "title", "summary")} for p in home["projects"]],
        "skills": [{"slug": c["slug"], "name": c["name"],
                    "technologies": [{"slug": t["slug"], "name": t["name"]} for t in c["technologies"]]}
                   for c in home["skills"]["categories"]],
        "beyondCode": home["sectionCopy"]["services"],
        "services": [{"slug": s["slug"], "title": s["title"], "description": s["description"],
                      "href": s["link"]["href"]} for s in home["services"] if s["link"]],
        # WhatsApp is left out on purpose: its link is a phone number.
        "links": {link["platform"]: link["href"] for link in home["socialLinks"]["contact"]
                  if link["platform"] != "whatsapp"},
    }
    for folder in ("covers", "icons"):
        (SOURCE / folder).mkdir(parents=True, exist_ok=True)
    jobs = [(picture, profile["media"]["heroBackground"]["src"], SOURCE / "hero.webp", 1672, 82)]
    jobs += [(picture, p["cover"]["src"], SOURCE / "covers" / f"{p['slug']}.webp", 820, 78) for p in home["projects"]]

    def icon(src, slug):
        vector = src.split("?")[0].endswith(".svg")
        data = media(src, "orig-true" if vector else "w-128,f-webp")
        (SOURCE / "icons" / f"{slug}.{'svg' if vector else 'webp'}").write_bytes(data)

    jobs += [(icon, t["icon"]["src"], t["slug"]) for c in home["skills"]["categories"] for t in c["technologies"]]
    jobs += [(icon, s["icon"]["src"], f"service-{s['slug']}") for s in home["services"] if s["link"] and s["icon"]]
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        for done in [pool.submit(job[0], *job[1:]) for job in jobs]:
            done.result()
    # Last, so a failed download leaves the previous content in place.
    (SOURCE / "content.json").write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
                                         newline="\n")
    print(f"synced {len(jobs)} files and content.json")


if __name__ == "__main__":
    main()
