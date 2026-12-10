#!/usr/bin/env python3
"""Give index items a preview image.

For each item linked directly to its publisher without an image (newest first, campaign and design coverage first):
  read the article's og:image / twitter:image
Time-boxed, so the nightly run stays short; coverage grows every night.

  python3 enrich.py --minutes 15
"""
import json, re, sys, os, time, html, urllib.request, urllib.parse, concurrent.futures as cf
from collect import fetch, https, UA, load_all, save_all

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'index.json')
PRIORITY = {'Campaigns': 0, 'Agencies': 1, 'Design': 2, 'Publications': 3, 'Research': 4}


def og_image(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (compatible; artifact-finder/1.0)', 'Accept': 'text/html'})
    with urllib.request.urlopen(req, timeout=12) as r:
        page = r.read(300000).decode('utf-8', 'ignore')
    for pat in (r'<meta[^>]+property=["\']og:image(?::secure_url)?["\'][^>]+content=["\']([^"\']+)',
                r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
                r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)'):
        m = re.search(pat, page, re.I)
        if m:
            u = https(urllib.parse.urljoin(url, html.unescape(m.group(1))))
            if u and not re.search(r'logo|favicon|default|placeholder|sprite', u, re.I):
                return u
    return ''


def work(o):
    try:
        return o, None, og_image(o['u'])
    except Exception:
        return o, None, None


def main():
    minutes = float(sys.argv[sys.argv.index('--minutes') + 1]) if '--minutes' in sys.argv else 15
    items = load_all()
    todo = [o for o in items if not o.get('i') and not o.get('n') and 'news.google.com' not in o['u']]
    todo.sort(key=lambda o: (PRIORITY.get(o['g'], 9), -int((o.get('d') or '0000').replace('-', '')[:8] or 0)))
    stop = time.time() + minutes * 60
    done = imgs = 0
    with cf.ThreadPoolExecutor(16) as ex:
        it = iter(todo)
        futs = {ex.submit(work, o) for o in [next(it, None) for _ in range(32)] if o}
        while futs:
            fin, futs = cf.wait(futs, return_when=cf.FIRST_COMPLETED)
            for f in fin:
                o, real, img = f.result()
                done += 1
                if real:
                    o['u'] = real
                if img:
                    o['i'] = img
                    imgs += 1
                else:
                    o['n'] = 1  # tried; don't retry every night
                if time.time() < stop:
                    nxt = next(it, None)
                    if nxt:
                        futs.add(ex.submit(work, nxt))
            if done % 200 == 0:
                print(f'{done} checked, {imgs} images', flush=True)
    save_all(items)
    print(f'{done} checked, {imgs} images found')


if __name__ == '__main__':
    main()
