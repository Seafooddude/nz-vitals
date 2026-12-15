"""Point the whole site at a new domain in one command.

The site's address appears in canonical tags, Open Graph tags, the schema.org blocks, robots.txt, the sitemap,
the nightly job and the front-end JavaScript - around fifty places. Registering a domain should not mean fifty
hand edits, so this rewrites all of them together.

    python scripts/set_site_url.py https://nzvitals.co.nz/
    python scripts/set_site_url.py --show            # just print the address in use now

Then run the data job once (python scripts/update_data.py) so the sitemap and the pre-rendered pages are rebuilt
with the new address, and set up a redirect from the old address to the new one so existing links keep working.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Every file that mentions the site's address. Pre-rendered pages are left out on purpose: the data job writes
# them from scratch each run, so they pick the new address up by themselves.
TARGETS = ["index.html", "about.html", "briefing.html", "updates.html", "404.html",
           "indicator.html", "region.html",
           "robots.txt", "sitemap.xml", "js/app.js", "scripts/update_data.py", "scripts/statsnz.py"]


def current():
    """The address in use, read from the canonical tag on the home page."""
    m = re.search(r'<link rel="canonical" href="(https?://[^"]+)"', (ROOT / "index.html").read_text())
    if not m:
        sys.exit("Could not find the canonical tag in index.html, so I cannot tell what the current address is.")
    return m.group(1)


def normalise(url):
    url = url.strip()
    if not re.match(r"^https?://", url):
        url = "https://" + url
    if not url.endswith("/"):
        url += "/"
    if not re.match(r"^https?://[A-Za-z0-9.-]+\.[A-Za-z]{2,}/$", url):
        sys.exit(f"That does not look like a bare site address: {url!r}. Expected something like https://nzvitals.co.nz/")
    return url


def main(argv):
    if not argv or argv[0] in ("--show", "-s"):
        print(current())
        return
    old = normalise(current())
    new = normalise(argv[0])
    if old == new:
        print(f"Already set to {new}")
        return

    old_host, new_host = old.split("//", 1)[1].rstrip("/"), new.split("//", 1)[1].rstrip("/")
    changed = []
    for rel in TARGETS:
        path = ROOT / rel
        if not path.exists():
            continue
        text = path.read_text()
        updated = text.replace(old, new).replace(old_host, new_host)
        if updated != text:
            path.write_text(updated)
            changed.append(rel)

    print(f"{old}  ->  {new}")
    print("Updated: " + (", ".join(changed) if changed else "nothing"))
    left = [r for r in TARGETS if (ROOT / r).exists() and old_host in (ROOT / r).read_text()]
    if left:
        print("Still mentions the old address (check by hand): " + ", ".join(left))
    print("\nNext: run  python scripts/update_data.py  to rebuild the sitemap and the pre-rendered pages,")
    print("then redirect the old address to the new one so links already shared keep working.")


if __name__ == "__main__":
    main(sys.argv[1:])
