#!/usr/bin/env python3
"""News Brain builder: pulls public UK news feeds, scores stories with the desk picker weights
(weights.json), drops stories already on breakingbrexitnews.com and trans stories, writes public/index.html.
Standard library only. Usage: python3 build.py [--out public]"""
import re, os, sys, json, html, gzip, argparse, subprocess, email.utils, urllib.parse, urllib.request, datetime as dt
import concurrent.futures as cf
from zoneinfo import ZoneInfo
UK = ZoneInfo('Europe/London')
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('GITHUB_REPOSITORY', 'breakingbrexitnews-boop/bbn-news-brain')
SITE = 'https://breakingbrexitnews.com'
UA = 'Mozilla/5.0 (X11; Linux x86_64) BBN-NewsBrain/1.0'
W = json.load(open(os.path.join(HERE, 'weights.json')))

def gn(q): return 'https://news.google.com/rss/search?hl=en-GB&gl=GB&ceid=GB:en&q=' + urllib.parse.quote(q + ' when:2d')
FEEDS = [
 ('GB News', 'https://www.gbnews.com/feeds/politics.rss', 'rss'),
 ('Sun', 'https://www.thesun.co.uk/news/feed/', 'rss'),
 ('Sun', 'https://www.thesun.co.uk/news/politics/feed/', 'rss'),
 ('Mail', 'https://www.dailymail.co.uk/news/index.rss', 'rss'),
 ('Express', 'https://www.express.co.uk/posts/rss/139/politics', 'rss'),
 ('Express', 'https://www.express.co.uk/posts/rss/1/uk', 'rss'),
 ('BBC', 'https://feeds.bbci.co.uk/news/politics/rss.xml', 'rss'),
 ('BBC', 'https://feeds.bbci.co.uk/news/uk/rss.xml', 'rss'),
 ('Sky', 'https://feeds.skynews.com/feeds/rss/politics.xml', 'rss'),
 ('Sky', 'https://feeds.skynews.com/feeds/rss/uk.xml', 'rss'),
 ('Independent', 'https://www.independent.co.uk/news/uk/politics/rss', 'rss'),
 ('Independent', 'https://www.independent.co.uk/news/uk/rss', 'rss'),
 ('Guido', 'https://order-order.com/feed/', 'rss'),
 ('Spiked', 'https://www.spiked-online.com/feed/', 'rss'),
 ('ConHome', 'https://conservativehome.com/feed', 'rss'),
 ('Daily Sceptic', 'https://dailysceptic.org/feed/', 'rss'),
 ('Mirror', 'https://www.mirror.co.uk/news/politics/?service=rss', 'rss'),
 ('Metro', 'https://metro.co.uk/news/uk/feed/', 'rss'),
 ('Standard', 'https://www.standard.co.uk/news/uk/rss', 'rss'),
 ('Telegraph', gn('site:telegraph.co.uk/politics'), 'gn'),
 ('Telegraph', gn('site:telegraph.co.uk/news'), 'gn'),
 ('Times', gn('site:thetimes.com/uk'), 'gn'),
 ('Times', gn('site:thetimes.com/article politics'), 'gn'),
 ('Guardian', gn('site:theguardian.com/politics'), 'gn'),
 ('Guardian', gn('site:theguardian.com/uk-news'), 'gn'),
 ('Reuters', gn('site:reuters.com/world/uk'), 'gn'),
 ('GB News', gn('site:gbnews.com'), 'gn'),
]
PREF = {'GB News': 5, 'Telegraph': 5, 'Express': 4, 'Mail': 4, 'Sun': 4, 'Times': 3, 'Guido': 3, 'Spiked': 3, 'Daily Sceptic': 3, 'ConHome': 3, 'Sky': 2, 'BBC': 2, 'Independent': 2, 'Mirror': 1, 'Standard': 1, 'Metro': 1, 'Guardian': 0, 'Reuters': 2}

STOP = set('''the a an and or of to in on for at by with from as is are was were be been being it its this that these those
says say said after over into out up down about than then them they their there here has have had not no but will would could should may might
who whom whose what when where why how all any more most new news latest live uk britain british today tonight yesterday week day
claims claim report reports reported amid despite while just also one two year years his her him she he you your our we us
can get gets got make makes made via per vs set sets warns warn told tell tells million millions billion people back already need needs first last under ahead calls call urge urges many much want wants take takes given give gives still home government minister ministers plan plans move moves bid row hits hit time times'''.split())
REPEAT_STOP = set('''burnham labour tory tories conservative starmer reeves britain british minister government deal bill vote votes mps party plan plans year years today after under would could should says said tell told warn warns urge urges face faces hits hit over into from with their than then also just even still made make makes going come comes took take takes new first last own next monday tuesday wednesday thursday friday saturday sunday week weeks month months people home homes country public general secretary official officials report reports paper papers'''.split())

def clean(s):
    s = re.sub(r'<!\[CDATA\[(.*?)\]\]>', r'\1', s or '', flags=re.S)
    s = html.unescape(re.sub(r'<[^>]+>', ' ', html.unescape(s)))
    return re.sub(r'\s+', ' ', s).strip()
def toks(s):
    s = clean(s).lower().replace('’', "'"); s = re.sub(r"'s\b", '', s); out = set()
    for w in re.findall(r"[a-z0-9£$%][a-z0-9£$%.,']*", s):
        w = w.strip(".,'")
        if not w or w in STOP: continue
        if len(w) < 4 and not re.search(r'\d', w) and w not in ('nhs', 'eu', 'bbc', 'mp', 'mps', 'ons', 'gp'): continue
        if w.endswith('s') and len(w) > 4 and not w.endswith('ss'): w = w[:-1]
        out.add(w)
    return out
def sim(a, b):
    if not a or not b: return 0, 0.0
    sh = len(a & b); return sh, sh / min(len(a), len(b))

# ---- scoring patterns (same as the desk picker) ----
HIT = re.compile(r'\btax|bills?\b|energy|mortgage|pension|benefit|wages?\b|\bcost|licence fee|council tax|inflation|fuel|rent\b|£\d|knife|\bnhs|asylum|migrant|small boat|veteran|prison|taxpayer', re.I)
OUT = re.compile(r'cover-?up|\blie[sd]?\b|lying|u-?turn|hypocri|betray|broken promise|two-tier|waste|\bslam|fury|outrage|backlash|revolt|row\b|scandal|undisclosed|refus|despite|accused|probe|criticis|blasts?\b|rages?\b|defies|sleaze|surrender|bailout|overspend|taxpayer|quango|written off|scrapped|admits|booed|empty|unused|spree|no vote|virtually impossible|put off|open mind', re.I)
REJECT = re.compile(r'\bpoll\b|poll shows|opinion poll|more in common|yougov|royal|princess|prince |\bking\b|\bkate\b|meghan|strictly|x factor|love island|i.m a celeb|bachelor|premier league|football|rugby|cricket|\bf1\b|tennis|horoscope|recipe|weather forecast', re.I)
TRANS = re.compile(r'\btrans\b|\btrans[- ]?(?:wom[ae]n|m[ae]n|people|person|gender|athlete|rights|activist|girl|boy|kids?|youth|child)|transgender|transphob|puberty blocker|gender identity|gender[- ]critical|non-?binary|biological sex|sex definition|definition of (?:a )?woman|gender reassignment|gender clinic|\bcass review', re.I)
HOOK = re.compile(r'government|minister|labour|\btory|tories|conservative|reform uk|farage|badenoch|starmer|reeves|burnham|jenrick|streeting|rayner|miliband|\bmps?\b|parliament|commons|downing st|no 10|chancellor|budget|\btax|\bnhs|home office|council|border|migrant|asylum|small boat|brexit|\beu\b|brussels|net zero|energy|bills|benefit|pension|licence fee|bbc (bias|funding)|two-tier|prison|sentenc|veteran|armed forces|taxpayer|quango|immigra|deport|\bvisa|channel crossing|union|inflation|mortgage|cost of living|free speech|grooming gang', re.I)
FOREIGN = re.compile(r'\btrump\b|biden|\bmaga\b|white house|democrat|republican|netanyahu|ukraine war|\bgaza\b', re.I)
LEFT_FRAME = re.compile(r'labour accuse(?:s|d)? (?:the )?tor(y|ies)|tories (?:want to |would )?hand|scrap(?:ping)? the windfall|tor(y|ies) chaos|badenoch (?:gaffe|defends)|reform (?:mayor )?(?:quits|splits)|tory selections', re.I)
GOOD_LABOUR = re.compile(r'labour (?:hands|delivers|announces cut)|miners.? £|labour.?s good', re.I)
LEGAL = re.compile(r'named (?:individual|suspect|accuser)|contempt|live murder|legal risk|unverified|unnamed source|anonymous source', re.I)
LABELS = ['Borders', 'Brexit & EU', 'Scandal / hypocrisy', 'Taxpayer waste', 'Net zero', 'Free speech & BBC', 'Tax & cost of living',
          'NHS', 'Labour', 'Reform / Tories', 'Armed forces', 'Housing & schools', 'Justice']

def topics(text):
    return [(w, LABELS[i] if i < len(LABELS) else 'Other') for i, (w, rx) in enumerate(W['fit_topics']) if re.search(rx, text, re.I)]

def score(title, summary, outlets, age_h, recent):
    txt = title + ' || ' + summary
    n_out = len(set(outlets))
    hit = min(10, 2 + 2 * len(set(m.group(0).lower() for m in HIT.finditer(title))) + (1 if '£' in title else 0))
    nums = re.findall(r'£\s?\d[\d,.]*(?:\.\d+)?\s?(?:m|bn|k|million|billion)?|(?:\d+\.\d+|\d{1,3}(?:,\d{3})+|\d{3,})\s?(?:m|bn|million|billion|%)?', title, flags=re.I)
    num = min(10, (3 if nums else 0) + (3 if '£' in title else 0) + min(3, len(nums)) + (1 if re.search(r'record|highest|biggest|worst|first time', title, re.I) else 0))
    out = min(10, 1 + 2 * len(set(m.group(0).lower() for m in OUT.finditer(txt))))
    fresh = 8 if age_h < 6 else 7 if age_h < 12 else 5 if age_h < 20 else 3
    if n_out >= 3: fresh = min(10, fresh + 1)
    if n_out >= 5: fresh = min(10, fresh + 1)
    fp = sum(w for w, _ in topics(txt)); ft = sum(w for w, _ in topics(title))
    fit = min(10, 2 + fp) if ft >= 2 else min(5, 2 + fp)
    ct = toks(title) - REPEAT_STOP; rep = []
    nums_t = set(re.findall(r'\d[\d,.]{2,}', title))
    for p in recent:
        sh, fr = sim(ct, p['dt'])
        same_num = bool(nums_t & set(re.findall(r'\d[\d,.]{2,}', p['title'])))
        if (sh >= 3 and fr >= 0.45) or (sh >= 4 and fr >= 0.35) or (same_num and sh >= 2): rep.append(p['title'][:60])
    pen = 0 if not rep else (W['repeat_one'] if len(rep) == 1 else W['repeat_many'])
    total = hit + num + out + fresh + fit - pen
    notes = []
    if n_out >= 2: total += W['second_source_bonus']
    elif n_out == 1: total -= W['single_source_pen']; notes.append('Only one outlet so far, so needs a second source before it is built.')
    if LEFT_FRAME.search(title): total -= W['left_frame_pen']; notes.append('Told from a left-leaning angle.')
    if GOOD_LABOUR.search(title): total -= W['good_news_labour_pen']; notes.append('Reads as good news for Labour.')
    if LEGAL.search(txt): total -= W['legal_pen']; notes.append('Legal care needed (unverified or named individual).')
    if rep: notes.append('Close to a story already on the site: ' + rep[0] + '.')
    return int(total), nums, notes

def http(url, timeout=25):
    try:
        req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Encoding': 'gzip'})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            b = r.read()
            if r.headers.get('Content-Encoding') == 'gzip': b = gzip.decompress(b)
            return b.decode('utf-8', 'replace'), 200
    except urllib.error.HTTPError as e:
        code = e.code
    except Exception:
        code = 0
    try:
        p = subprocess.run(['curl', '-sL', '--compressed', '-m', str(timeout), '-A', UA, '-w', '\n%{http_code}', url], capture_output=True, timeout=timeout + 15)
        body, _, c = p.stdout.decode('utf-8', 'replace').rpartition('\n')
        return body, int(c or 0)
    except Exception:
        return '', code

def pdate(s):
    try:
        d = email.utils.parsedate_to_datetime(s.strip())
        return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
    except Exception:
        try: return dt.datetime.fromisoformat(s.strip().replace('Z', '+00:00'))
        except Exception: return None

def parse(text):
    out = []
    blocks = re.findall(r'<item[\s>].*?</item>', text, flags=re.S) or re.findall(r'<entry[\s>].*?</entry>', text, flags=re.S)
    for b in blocks:
        g = lambda t: (re.search(r'<%s[^>]*>(.*?)</%s>' % (t, t), b, flags=re.S) or [None, ''])[1]
        title = clean(g('title'))
        link = clean(g('link')) or (re.search(r'<link[^>]*href="([^"]+)"', b) or [0, ''])[1]
        d = pdate(clean(g('pubDate')) or clean(g('published')) or clean(g('updated')) or clean(g('dc:date')))
        if title and link and d: out.append(dict(title=title, url=link, time=d, summary=clean(g('description') or g('summary'))[:300], gsrc=clean(g('source'))))
    return out

def fetch(feed):
    name, url, kind = feed
    text, code = http(url)
    items = parse(text) if code == 200 else []
    return feed, items, ('ok' if items else 'HTTP %d' % code if code != 200 else 'no items')

def site_posts():
    posts = []
    for pg in range(1, 7):
        text, code = http(SITE + '/feed/' + ('?paged=%d' % pg if pg > 1 else ''))
        its = parse(text) if code == 200 else []
        if not its: break
        posts += its
    return [dict(title=p['title'], toks=toks(p['title'] + ' ' + p['summary']), dt=toks(p['title']) - REPEAT_STOP) for p in posts]

def issues(label):
    text, code = http('https://api.github.com/repos/%s/issues?state=all&labels=%s&per_page=100' % (REPO, label), 20)
    try: return [i for i in json.loads(text) if 'pull_request' not in i] if code == 200 else []
    except Exception: return []

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--out', default='public'); a = ap.parse_args()
    now = dt.datetime.now(dt.timezone.utc); cutoff = now - dt.timedelta(hours=24)
    items, status = [], []
    with cf.ThreadPoolExecutor(8) as ex:
        for feed, its, st in ex.map(fetch, FEEDS):
            n = 0
            for it in its:
                if it['time'] < cutoff: continue
                title = it['title']
                if feed[2] == 'gn':
                    if ' + ' in title: continue
                    title = re.sub(r'\s+-\s+[^-]{2,40}$', '', title)
                    if it['gsrc'] and feed[0].lower() not in it['gsrc'].lower(): continue
                items.append(dict(source=feed[0], title=title, url=it['url'], time=it['time'], summary=it['summary'])); n += 1
            status.append((feed[0], st, n))
    seen, uniq = set(), []
    for it in sorted(items, key=lambda x: x['time'], reverse=True):
        k = (it['source'], re.sub(r'\W+', ' ', it['title'].lower()).strip())
        if k in seen: continue
        seen.add(k); it['t'] = toks(it['title'] + ' ' + it['summary'][:120]); uniq.append(it)
    # drop trans + rejected topics
    dropped_trans = dropped_other = 0; keep = []
    for it in uniq:
        blob = it['title'] + ' ' + it['summary']
        if TRANS.search(blob): dropped_trans += 1; continue
        if REJECT.search(it['title']) or (FOREIGN.search(it['title']) and not re.search(r'burnham|starmer|labour|uk\b|britain|bbc|nhs|home office', it['title'], re.I)): dropped_other += 1; continue
        if not HOOK.search(blob): dropped_other += 1; continue
        keep.append(it)
    # drop stories already on the site
    posts = site_posts(); covered = 0; fresh = []
    for it in keep:
        hit = False
        for p in posts:
            sh, fr = sim(toks(it['title']), p['toks'])
            if (sh >= 4 and fr >= 0.5) or (sh >= 3 and fr >= 0.75): hit = True; break
        if hit: covered += 1
        else: fresh.append(it)
    # cluster the same story across outlets
    clusters = []
    for it in fresh:
        for c in clusters:
            sh, fr = sim(it['t'], c['t'])
            if (sh >= 4 and fr >= 0.5) or (sh >= 3 and fr >= 0.7): c['items'].append(it); c['t'] |= it['t']; break
        else: clusters.append(dict(items=[it], t=set(it['t'])))
    vetoes = issues('veto'); picks = issues('pick')
    veto_urls = ' '.join((i.get('body') or '') for i in vetoes)
    veto_titles = [toks(re.sub(r'^VETO:\s*', '', i['title'])) for i in vetoes]
    pick_urls = ' '.join((i.get('body') or '') for i in picks); pick_titles = [toks(re.sub(r'^PICK:\s*', '', i['title'])) for i in picks]
    cards = []
    for c in clusters:
        its = sorted(c['items'], key=lambda x: (-PREF.get(x['source'], 0), -x['time'].timestamp()))
        rep = its[0]; outlets = sorted(set(i['source'] for i in its), key=lambda s: -PREF.get(s, 0))
        if any(i['url'] in veto_urls for i in its) or any(sim(toks(rep['title']), vt)[0] >= 4 and sim(toks(rep['title']), vt)[1] >= 0.6 for vt in veto_titles): continue
        ticked = any(i['url'] in pick_urls for i in its) or any(sim(toks(rep['title']), pt)[0] >= 4 and sim(toks(rep['title']), pt)[1] >= 0.6 for pt in pick_titles)
        age_h = (now - max(i['time'] for i in its)).total_seconds() / 3600
        total, nums, notes = score(rep['title'], rep['summary'], outlets, age_h, posts)
        tp = topics(rep['title'] + ' ' + rep['summary'])
        tags = []
        for _, l in sorted(tp, key=lambda x: -x[0]):
            if l not in tags: tags.append(l)
        why = []
        why.append(('Reported by ' + ', '.join(outlets[:4]) + '.') if len(outlets) > 1 else 'Reported by ' + outlets[0] + ' only.')
        if tags: why.append('Fits your audience: ' + ', '.join(t.lower() for t in tags[:3]) + '.')
        if nums: why.append('Has a hard number in the headline.')
        why += notes
        links = []; seen_s = set()
        for i in its:
            if i['source'] in seen_s: continue
            seen_s.add(i['source']); links.append((i['source'], i['url']))
        cards.append(dict(score=max(0, min(50, total)), title=rep['title'], why=' '.join(why), tags=tags[:4], links=links[:4], time=max(i['time'] for i in its), ticked=ticked))
    cards.sort(key=lambda x: (-x['score'], -x['time'].timestamp())); cards = cards[:60]; cards.sort(key=lambda x: -x['time'].timestamp())
    write(a.out, cards, status, covered, dropped_trans, now)
    print('cards', len(cards), 'covered', covered, 'trans', dropped_trans, 'feeds ok', sum(1 for s in status if s[1] == 'ok'), '/', len(status))

def write(out, cards, status, covered, dropped_trans, now):
    e = html.escape; uk = now.astimezone(UK)
    base = 'https://github.com/%s/issues/new' % REPO
    def issue(kind, c):
        q = urllib.parse.urlencode(dict(title='%s: %s' % (kind.upper(), c['title'][:180]), body='%s\n%s\nScore %d/50' % (c['links'][0][1], c['title'], c['score']), labels=kind), quote_via=urllib.parse.quote)
        return base + '?' + q
    rows = []
    for n, c in enumerate(cards, 1):
        ago = int((now - c['time']).total_seconds() // 60); ago = '%dm ago' % ago if ago < 90 else '%dh ago' % (ago // 60)
        rows.append('<article class="card" data-src="%s">' % e('|'.join(x for x,_ in c['links'])) + '<div class="top"><span class="sc">%d<small>/50</small></span><span class="rk">#%d · %s</span>%s</div>'
                    '<h2><a href="%s" target="_blank" rel="noopener">%s</a></h2><p class="why">%s</p><p class="tags">%s</p><p class="src">Read: %s</p>'
                    '<div class="btns"><a class="b tick" href="%s" target="_blank" rel="noopener">✅ TICK</a><a class="b veto" href="%s" target="_blank" rel="noopener">🚫 VETO</a></div></article>' % (
            c['score'], n, ago, '<span class="tk">Ticked</span>' if c['ticked'] else '', e(c['links'][0][1]), e(c['title']), e(c['why']),
            ''.join('<span>%s</span>' % e(t) for t in c['tags']), ' · '.join('<a href="%s" target="_blank" rel="noopener">%s</a>' % (e(u), e(s)) for s, u in c['links']),
            e(issue('pick', c)), e(issue('veto', c))))
    ok = sum(1 for s in status if s[1] == 'ok')
    page = '''<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>BBN News Brain</title>
<style>body{margin:0;background:#f4f5f7;color:#111;font:16px/1.4 -apple-system,Segoe UI,Roboto,sans-serif}main{max-width:720px;margin:0 auto;padding:12px}
h1{font-size:22px;margin:8px 0 2px}.meta{color:#555;font-size:13px;margin:0 0 8px}.how{background:#fff3cd;border-radius:10px;padding:10px 12px;font-size:14px;margin:8px 0 14px}
.card{background:#fff;border-radius:12px;padding:12px;margin:0 0 12px;box-shadow:0 1px 3px #0002}.top{display:flex;gap:10px;align-items:center;font-size:13px;color:#555}
.sc{background:#111;color:#fff;border-radius:8px;padding:2px 9px;font-weight:700;font-size:18px}.sc small{font-weight:400;font-size:11px}.tk{background:#d1f5d8;color:#0a5;border-radius:6px;padding:1px 7px;font-weight:700}
h2{font-size:17px;margin:8px 0 6px;line-height:1.3}h2 a{color:#111;text-decoration:none}.why{margin:4px 0;font-size:14px;color:#333}.tags{margin:6px 0;display:flex;flex-wrap:wrap;gap:6px}
.tags span{background:#e8eefc;color:#234;border-radius:99px;padding:2px 9px;font-size:12px}.src{font-size:13px;color:#555;margin:4px 0 8px}.src a{color:#0645ad}
.btns{display:flex;gap:10px}.b{flex:1;text-align:center;padding:11px 0;border-radius:10px;font-weight:700;text-decoration:none;font-size:16px}.tick{background:#16a34a;color:#fff}.veto{background:#fff;color:#b91c1c;border:2px solid #b91c1c}
footer{color:#666;font-size:12px;margin:16px 0 30px}</style></head><body><main>
<h1>BBN News Brain</h1><p class="meta">Built %s UK · top %d contenders, newest first · %d feeds worked of %d</p>
<div class="how"><b>How to use:</b> tap TICK to push a story forward or VETO to block it. It opens a ready-made GitHub note: tap <b>Submit new issue</b> (you must be signed in to GitHub).</div>
<select id="f" onchange="F()" style="width:100%%;font-size:16px;padding:9px;border-radius:10px;margin:0 0 12px"><option value="">All news outlets</option></select>
%s<footer>Already-published stories (%d) and trans stories (%d) are left out. Stories queued but not yet live on the site are not known here. Scores come from the desk picker (out of 50, a story can lose points for repeats or a single source). Updates hourly 06:00 to 22:00 UK.</footer></main><script>var cs=[].slice.call(document.querySelectorAll('.card')),o={};cs.forEach(function(c){c.dataset.src.split('|').forEach(function(s){o[s]=(o[s]||0)+1})});Object.keys(o).sort().forEach(function(s){var x=document.createElement('option');x.value=s;x.textContent=s+' ('+o[s]+')';f.appendChild(x)});function F(){var v=f.value;cs.forEach(function(c){c.style.display=!v||c.dataset.src.split('|').indexOf(v)>-1?'':'none'})}</script></body></html>''' % (
        uk.strftime('%a %d %b %H:%M'), len(cards), ok, len(status), '\n'.join(rows), covered, dropped_trans)
    os.makedirs(out, exist_ok=True); open(os.path.join(out, 'index.html'), 'w').write(page)

if __name__ == '__main__': main()
