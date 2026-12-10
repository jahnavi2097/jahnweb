#!/usr/bin/env python3
"""artifact-finder collector.

Reads the feeds in feeds.json and merges every article into ../index.json,
which the site searches in the browser. Runs nightly on GitHub Actions at no cost.

  python3 collect.py              # normal nightly run
  python3 collect.py --backfill 30  # also walk older pages of WordPress feeds
"""
import json, re, sys, html, time, gzip, io, os, concurrent.futures as cf
import urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'index.json')
REPORT = os.path.join(HERE, 'last-run.json')
UA = 'artifact-finder-collector/1.0 (personal research index; https://github.com/jahnavi2097/jahnweb)'
MAX_PER_SOURCE = 2500
MAX_AGE_YEARS = 15
NS = {'media': 'http://search.yahoo.com/mrss/', 'content': 'http://purl.org/rss/1.0/modules/content/',
      'atom': 'http://www.w3.org/2005/Atom', 'dc': 'http://purl.org/dc/elements/1.1/'}
BLOCK = re.compile(r'\b(shooting|massacre|killed|murder|terror\w*|porn\w*|nude|rape|suicide|genocide|war crimes?)\b', re.I)


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/rss+xml, application/atom+xml, application/xml, text/xml, text/html;q=0.5', 'Accept-Encoding': 'gzip'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
        if r.headers.get('Content-Encoding') == 'gzip':
            data = gzip.GzipFile(fileobj=io.BytesIO(data)).read()
        return data, r.geturl()


def text(el):
    return (el.text or '').strip() if el is not None else ''


def strip_html(s):
    s = re.sub(r'<(script|style)[^>]*>.*?</\1>', ' ', s or '', flags=re.S | re.I)
    s = re.sub(r'<[^>]+>', ' ', s)
    return re.sub(r'\s+', ' ', html.unescape(s)).strip()


def first_img(s):
    m = re.search(r'<img[^>]+src=["\']([^"\']+)', s or '', re.I)
    return m.group(1) if m else ''


def parse_date(s):
    s = (s or '').strip()
    if not s:
        return ''
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.fromisoformat(s.replace('Z', '+00:00'))
        except Exception:
            m = re.match(r'(\d{4})-(\d{2})-(\d{2})', s)
            return f'{m.group(1)}-{m.group(2)}-{m.group(3)}' if m else ''
    return d.strftime('%Y-%m-%d')


def https(u):
    u = html.unescape((u or '').strip())
    if u.startswith('//'):
        u = 'https:' + u
    return u if u.startswith('https://') else ''


def parse_feed(data, source, group, gnews=False):
    data = re.sub(rb'^\s+', b'', data)
    root = ET.fromstring(data)
    items = root.findall('.//item') or root.findall('.//atom:entry', NS)
    out = []
    for it in items:
        title = strip_html(text(it.find('title')) or text(it.find('atom:title', NS)))
        link = text(it.find('link'))
        if not link:
            l = it.find('atom:link[@rel="alternate"]', NS)
            if l is None:
                l = it.find('atom:link', NS)
            link = l.get('href') if l is not None else ''
        link = https(link)
        if not title or not link:
            continue
        date = parse_date(text(it.find('pubDate')) or text(it.find('atom:published', NS)) or text(it.find('atom:updated', NS)) or text(it.find('dc:date', NS)))
        body = text(it.find('content:encoded', NS)) or text(it.find('.//media:description', NS)) or text(it.find('description')) or text(it.find('atom:content', NS)) or text(it.find('atom:summary', NS))
        img = ''
        for tag in ('media:content', 'media:thumbnail'):
            for m in it.findall('.//' + tag, NS):
                u = m.get('url', '')
                if u and (m.get('medium') in (None, 'image') or re.search(r'\.(jpe?g|png|webp|gif)', u, re.I)):
                    img = u
                    break
            if img:
                break
        if not img:
            enc = it.find('enclosure')
            if enc is not None and (enc.get('type') or '').startswith('image'):
                img = enc.get('url', '')
        if not img:
            img = first_img(body)
        summary = strip_html(body)[:300]
        pub = source
        src_el = it.find('source')
        if gnews and src_el is not None and text(src_el):
            pub = text(src_el)
            title = re.sub(r'\s+-\s+' + re.escape(pub) + r'$', '', title)
            summary = ''
        cats = [strip_html(text(c)) for c in it.findall('category')][:6]
        if BLOCK.search(title + ' ' + summary):
            continue
        rec = {'t': title[:220], 'u': link, 'd': date, 'p': pub, 'g': group, 'x': summary}
        if group in ('Agencies', 'Campaigns'):
            rec['a'] = source
        if https(img):
            rec['i'] = https(img)
        if cats:
            rec['c'] = cats
        out.append(rec)
    return out


def feed_url(group, url):
    if url.startswith('yt:'):
        return 'https://www.youtube.com/feeds/videos.xml?channel_id=' + url[3:]
    if url.startswith('q:'):
        q = urllib.parse.quote(url[2:])
        return f'https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en'
    return url


def collect_one(group, name, url, backfill):
    got, err = [], ''
    u = feed_url(group, url)
    try:
        data, final = fetch(u)
        got = parse_feed(data, name, group, url.startswith('q:'))
    except Exception as e:
        return name, group, [], f'{type(e).__name__}: {str(e)[:80]}'
    if backfill and url.startswith('q:'):
        seen = {g['u'] for g in got}
        now = datetime.now(timezone.utc).year
        for yr in range(now, now - min(backfill, 10), -1):
            for a, b in ((f'{yr}-01-01', f'{yr}-07-01'), (f'{yr}-07-01', f'{yr + 1}-01-01')):
                try:
                    data, _ = fetch(feed_url(group, f'{url} after:{a} before:{b}'), timeout=15)
                    more = [m for m in parse_feed(data, name, group, True) if m['u'] not in seen]
                except Exception:
                    continue
                seen.update(m['u'] for m in more)
                got += more
                time.sleep(0.6)
        return name, group, got, err
    if backfill and not url.startswith('q:'):
        sep = '&' if '?' in u else '?'
        for page in range(2, backfill + 1):
            try:
                data, _ = fetch(f'{u}{sep}paged={page}', timeout=15)
                more = parse_feed(data, name, group)
            except Exception:
                break
            fresh = [m for m in more if m['u'] not in {g['u'] for g in got}]
            if not fresh:
                break
            got += fresh
            time.sleep(0.4)
    return name, group, got, err


def main():
    backfill = 0
    if '--backfill' in sys.argv:
        backfill = int(sys.argv[sys.argv.index('--backfill') + 1])
    feeds = json.load(open(os.path.join(HERE, 'feeds.json')))
    old = load_all()
    by_url = {o['u']: o for o in old}
    report = {}
    jobs = [(g, n, u) for g, lst in feeds.items() for n, u in lst]
    if '--only' in sys.argv:
        keep = set(sys.argv[sys.argv.index('--only') + 1].split(','))
        jobs = [j for j in jobs if j[1] in keep and ('--q' in sys.argv or not j[2].startswith('q:'))]
    with cf.ThreadPoolExecutor(8) as ex:
        for name, group, got, err in ex.map(lambda j: collect_one(*j, backfill), jobs):
            new = 0
            for g in got:
                if g['u'] not in by_url:
                    new += 1
                by_url[g['u']] = {**by_url.get(g['u'], {}), **g}
            report[f'{group}: {name}'] = {'items': len(got), 'new': new, **({'error': err} if err else {})}
            print(f'{group:12} {name:28} {len(got):5} items  {new:5} new  {err}', flush=True)
    cutoff = datetime.now(timezone.utc).year - MAX_AGE_YEARS
    items = [o for o in by_url.values() if not o.get('d') or int(o['d'][:4]) >= cutoff]
    m = save_all(items)
    json.dump(report, open(REPORT, 'w'), indent=1, ensure_ascii=False)
    print(f"\n{m['total']} items saved ({m['images']} with images)")



# ---------- storage: one file per year, images and text kept apart ----------
DATA = os.path.join(HERE, '..', 'data')
TEXT_PER_KEY_PER_YEAR = 40


def load_all():
    items = []
    if os.path.isdir(DATA):
        for f in sorted(os.listdir(DATA)):
            if re.match(r'(img|txt)-\d{4}(-\d{2})?\.json$', f):
                items += json.load(open(os.path.join(DATA, f)))
    elif os.path.exists(OUT):
        items = json.load(open(OUT))['items']
    return items


def save_all(items):
    os.makedirs(DATA, exist_ok=True)
    seen, uniq = set(), []
    for o in sorted(items, key=lambda o: (not o.get('i'), o.get('d', '')), reverse=False):
        k = o['u'] if 'news.google.com' not in o['u'] else o['t'].lower()[:90]
        if k in seen:
            continue
        seen.add(k)
        if o.get('x'):
            o['x'] = o['x'][:220]
        o.pop('c', None)
        uniq.append(o)
    shards, per = {}, {}
    for o in sorted(uniq, key=lambda o: o.get('d', ''), reverse=True):
        yr = (o.get('d') or '0000')[:4]
        if yr == str(datetime.now(timezone.utc).year):
            yr = o['d'][:7]
        kind = 'img' if o.get('i') else 'txt'
        if kind == 'txt' and 'news.google.com' in o['u']:
            key = (o.get('a') or o['p'], yr)
            per[key] = per.get(key, 0) + 1
            if per[key] > TEXT_PER_KEY_PER_YEAR:
                continue
        shards.setdefault(f'{kind}-{yr}', []).append(o)
    for f in os.listdir(DATA):
        if re.match(r'(img|txt)-\d{4}(-\d{2})?\.json$', f) and f[:-5] not in shards:
            os.remove(os.path.join(DATA, f))
    years = {}
    for name, lst in shards.items():
        json.dump(lst, open(os.path.join(DATA, name + '.json'), 'w'), ensure_ascii=False, separators=(',', ':'))
        kind, yr = name.split('-', 1)
        years.setdefault(yr, {})[kind] = len(lst)
    srcs = {}
    for lst in shards.values():
        for o in lst:
            srcs[o['g']] = srcs.get(o['g'], set()) | {o['p']}
    manifest = {'updated': datetime.now(timezone.utc).strftime('%Y-%m-%d'), 'total': sum(len(v) for v in shards.values()),
                'images': sum(len(v) for k, v in shards.items() if k.startswith('img')),
                'shards': dict(sorted(years.items(), reverse=True)), 'sources': {g: sorted(s) for g, s in srcs.items()}}
    json.dump(manifest, open(os.path.join(DATA, 'manifest.json'), 'w'), ensure_ascii=False, indent=0)
    return manifest


if __name__ == '__main__':
    main()
