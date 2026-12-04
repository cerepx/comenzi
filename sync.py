#!/usr/bin/env python3
"""Genereaza index.html si img/ din formularul Google.

Ruleaza dupa orice modificare facuta in Google Forms (produse, preturi, optiuni, poze):
    python3 sync.py && git add -A && git commit -m "sync formular" && git push
"""
import html
import json
import os
import re
import urllib.request

FORM_ID = "1FAIpQLSfNa6LbChYCui1VkPonwFaHJ06e6jbhZp6S1ELMzwUyDekiSw"
VIEW_URL = f"https://docs.google.com/forms/d/e/{FORM_ID}/viewform"
POST_URL = f"https://docs.google.com/forms/d/e/{FORM_ID}/formResponse"
HERE = os.path.dirname(os.path.abspath(__file__))
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"


from html.parser import HTMLParser

ALLOWED = {"p", "br", "ul", "ol", "li", "b", "strong", "i", "em", "u"}


class Clean(HTMLParser):
    """Pastreaza doar formatarea simpla din Google Forms (paragrafe, liste, bold, italic, linkuri)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.stack = [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        style = (a.get("style") or "").replace(" ", "")
        if tag in ALLOWED:
            self.out.append("<br>" if tag == "br" else f"<{tag}>")
            if tag != "br":
                self.stack.append(f"</{tag}>")
        elif tag == "a" and (a.get("href") or "").startswith("https://"):
            self.out.append(f'<a href="{html.escape(a["href"])}" target="_blank" rel="noopener">')
            self.stack.append("</a>")
        elif tag == "span" and ("font-weight:bold" in style or "font-weight:700" in style):
            self.out.append("<b>"); self.stack.append("</b>")
        elif tag == "span" and "font-style:italic" in style:
            self.out.append("<i>"); self.stack.append("</i>")
        else:
            self.stack.append("")

    def handle_endtag(self, tag):
        if tag != "br" and self.stack:
            self.out.append(self.stack.pop())

    def handle_data(self, data):
        self.out.append(html.escape(data))


def rich(field):
    if not field or len(field) < 2 or not field[1]:
        return ""
    c = Clean()
    c.feed(field[1])
    c.close()
    out = "".join(c.out + c.stack[::-1]).strip()
    return re.sub(r"(<br>\s*)+$", "", out)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def main():
    page = get(VIEW_URL).decode("utf-8")
    data = json.loads(re.search(r"FB_PUBLIC_LOAD_DATA_ = (.*?);</script>", page, re.S).group(1))
    f = data[1]
    title = (f[8] or "").strip()
    desc = f[0] or ""
    desc_html = rich(f[24]) if len(f) > 24 else ""
    collects_email = bool(f[10] and len(f[10]) > 6 and f[10][6] in (2, 3))

    # poza fiecarei intrebari, in ordinea din pagina
    imgs = {}
    for block in page.split('data-params="')[1:]:
        ent = re.search(r"\[\[(\d+),", block.replace("&quot;", '"'))
        img = re.search(r'src="(https://docs\.google\.com/forms-images-rt/[^"]+)"', block)
        if ent and img:
            imgs[ent.group(1)] = html.unescape(img.group(1))

    os.makedirs(os.path.join(HERE, "img"), exist_ok=True)
    for old in os.listdir(os.path.join(HERE, "img")):
        os.remove(os.path.join(HERE, "img", old))

    items = []
    for it in f[1]:
        typ = it[3]
        if typ == 6:  # bloc de text
            items.append({"kind": "text", "title": (it[1] or "").strip(), "desc": (it[2] or "").strip(),
                          "descHtml": rich(it[12]) if len(it) > 12 else ""})
            continue
        if not it[4]:
            continue
        q = it[4][0]
        entry = str(q[0])
        item = {
            "kind": {0: "short", 1: "long", 2: "radio"}.get(typ),
            "entry": entry,
            "title": (it[1] or "").strip(),
            "desc": (it[2] or "").strip(),
            "required": bool(q[2]),
            "descHtml": rich(it[12]) if len(it) > 12 else "",
        }
        if item["kind"] is None:
            raise SystemExit(f"Tip de intrebare neacceptat ({typ}) la: {it[1]!r}. Pagina nu a fost regenerata.")
        if typ == 2:
            if any(len(o) > 4 and o[4] for o in q[1]):
                raise SystemExit(f"Optiunea 'Altele' nu e acceptata inca, la: {it[1]!r}. Pagina nu a fost regenerata.")
            item["options"] = [o[0] for o in q[1]]
        if entry in imgs:
            raw = get(imgs[entry])
            ext = "png" if raw[:4] == b"\x89PNG" else "webp" if raw[8:12] == b"WEBP" else "jpg"
            name = f"img/{entry}.{ext}"
            with open(os.path.join(HERE, name), "wb") as fh:
                fh.write(raw)
            item["img"] = name
        items.append(item)

    cfg = {"post": POST_URL, "view": VIEW_URL, "email": collects_email, "title": title, "desc": desc, "descHtml": desc_html, "items": items}
    tpl = open(os.path.join(HERE, "template.html"), encoding="utf-8").read()
    out = tpl.replace("__TITLE__", html.escape(title)).replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False).replace("</", "<\\/"))
    with open(os.path.join(HERE, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(out)
    print(f"OK: {len(items)} intrebari, {len(imgs)} poze, email={collects_email}")


if __name__ == "__main__":
    main()
