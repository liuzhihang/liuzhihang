"""Refresh public blog links, metrics dashboard, and contribution visuals."""
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen
import argparse
import json
import os
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
BLOG = 'https://liuzhihang.com/rss.xml'
CONTRIBUTIONS = 'https://github.com/users/liuzhihang/contributions'
GH_USER_API = 'https://api.github.com/users/liuzhihang'
GH_REPOS_API = 'https://api.github.com/users/liuzhihang/repos?per_page=100&sort=pushed'
JB_DOCVIEW_API = 'https://plugins.jetbrains.com/api/plugins/15305'
JB_TOOLKIT_API = 'https://plugins.jetbrains.com/api/plugins/12384'
FEATURED = 'https://liuzhihang.com/posts/sdd-framework-why-openspec/'
START, END = '<!-- BLOG-POST-LIST:START -->', '<!-- BLOG-POST-LIST:END -->'
TZ_CN = timezone(timedelta(hours=8))


def download(url):
    headers = {'User-Agent': 'liuzhihang-profile-refresh'}
    token = os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN')
    if token and urlsplit(url).netloc == 'api.github.com':
        headers['Authorization'] = f'Bearer {token}'
        headers['Accept'] = 'application/vnd.github+json'
    with urlopen(Request(url, headers=headers), timeout=30) as response:
        data = response.read(2_000_001)
        if len(data) > 2_000_000:
            raise ValueError(f'Oversized response: {url}')
        return data


def articles(data):
    posts = {}
    for item in ET.fromstring(data).findall('./channel/item'):
        url = urlsplit((item.findtext('link') or '').strip())
        if (url.scheme, url.netloc) != ('https', 'liuzhihang.com') or not url.path.startswith('/posts/'):
            continue
        link = 'https://liuzhihang.com' + quote(url.path.rstrip('/') + '/', safe='/%-._~')
        if link == FEATURED:
            continue
        published = parsedate_to_datetime(item.findtext('pubDate'))
        if published.tzinfo is None:
            raise ValueError('RSS article timestamp missing timezone')
        title = ' '.join(item.findtext('title', default='').split())
        title = re.sub(r'([\\\[\]<>*_])', r'\\\1', title)
        if title and (link not in posts or published > posts[link][0]):
            posts[link] = (published, title)
    if len(posts) < 3:
        raise ValueError('Incomplete blog feed; refusing to drop existing items')
    return '\n'.join(f'- `{pub.astimezone(timezone(timedelta(hours=8))):%Y-%m-%d}` · [{title}]({url})'
                     for url, (pub, title) in sorted(posts.items(), key=lambda x: x[1][0], reverse=True)[:5])


class Calendar(HTMLParser):
    def __init__(self):
        super().__init__()
        self.levels = {}
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'td' and 'ContributionCalendar-day' in a.get('class', '') and 'data-date' in a:
            day, level = date.fromisoformat(a['data-date']), int(a['data-level'])
            if day in self.levels or not 0 <= level <= 4:
                raise ValueError('Invalid contribution calendar')
            self.levels[day] = level


def skyline(d, theme):
    days = sorted(d)
    bg, fg, muted, grid, border, c = (
        ('#F6F8FA', '#1F2328', '#59636E', '#E6EBF0', '#D0D7DE', ['#E6EBF0','#C8E2F5','#9CCCEB','#61AFEF','#257AA9'])
        if theme == 'light' else
        ('#161B22', '#E6EDF3', '#8B949E', '#21262D', '#30363D', ['#21262D','#26415C','#315A7F','#427CAC','#58A6FF'])
    )
    def shade(color, fraction):
        values = (int(color[i:i+2], 16) for i in (1,3,5))
        return '#' + ''.join(f'{round(value*fraction):02x}' for value in values)
    def xy(i, dx=0, dy=0, h=0):
        x,y = i//7+dx, i%7+dy
        return f'{80+x*14-y*7.8:.1f},{107+x*1.25+y*5.5-h:.1f}'
    el = [f'<svg xmlns="http://www.w3.org/2000/svg" width="880" height="229" viewBox="0 0 880 229" role="img" aria-label="Public GitHub contributions">',
          f'<rect x=".5" y=".5" width="879" height="228" rx="12" fill="{bg}" stroke="{border}"/>',
          f'<text x="30" y="41" font-family="monospace" font-size="18" font-weight="700" fill="{fg}">CONTRIBUTION SKYLINE</text>',
          f'<text x="30" y="63" font-family="monospace" font-size="12" fill="{muted}">PUBLIC GITHUB ACTIVITY / {days[0]} TO {days[-1]}</text>']
    indices = [(day-days[0]).days for day in days]
    for i in sorted(indices,key=lambda i:(i//7)*1.25+(i%7)*5.5):
        lev = d[days[0]+timedelta(days=i)]
        h = (0,10,19,29,40)[lev]
        a,b,e,f = [(x,y) for x,y in ((0,0),(.76,0),(.76,.76),(0,.76))]
        def poly(points, fill):
            el.append(f'<polygon points="{" ".join(points)}" fill="{fill}"/>')
        if h:
            poly([xy(i,*f,h),xy(i,*e,h),xy(i,*e),xy(i,*f)],shade(c[lev], .92 if theme == "light" else .84))
            poly([xy(i,*e,h),xy(i,*b,h),xy(i,*b),xy(i,*e)],shade(c[lev], .84 if theme == "light" else .71))
        poly([xy(i,*a,h),xy(i,*b,h),xy(i,*e,h),xy(i,*f,h)],c[lev] if h else grid)
    el.append('</svg>')
    return ''.join(el) + '\n'


def format_k(n):
    if n >= 1000:
        return f'{n / 1000:.1f}k'
    return f'{n:,}'


def compute_metrics(calendar_html, levels, user_data, repos_data, jb_docview, jb_toolkit):
    m = re.search(r'([\d,]+)\s+contributions\s+in\s+the\s+last\s+year', calendar_html)
    yearly_contribs = int(m.group(1).replace(',', '')) if m else sum(1 for v in levels.values() if v > 0)
    dates = sorted(levels)

    # Longest streak within the 1-year window
    longest = cur = 0
    for d in dates:
        if levels[d] > 0:
            cur += 1
            longest = max(longest, cur)
        else:
            cur = 0

    # Current streak (allow today to be 0 if yesterday was active)
    current_streak = 0
    idx = len(dates) - 1
    if idx > 0 and levels[dates[idx]] == 0:
        idx -= 1
    while idx >= 0 and levels[dates[idx]] > 0:
        current_streak += 1
        idx -= 1

    # Last 12 weeks intensity sparkline (sum of daily levels per 7-day bucket)
    recent_84 = [levels[d] for d in dates[-84:]]
    weekly = [sum(recent_84[i:i + 7]) for i in range(0, len(recent_84), 7)][-12:]

    doc_dl = int(jb_docview.get('downloads', 0))
    tk_dl = int(jb_toolkit.get('downloads', 0))
    total_stars = sum(int(r.get('stargazers_count', 0)) for r in repos_data)
    public_repos = int(user_data.get('public_repos', len(repos_data)))
    followers = int(user_data.get('followers', 0))

    skip = {'liuzhihang', 'liuzhihang.github.io'}
    recent_repos = [r['name'] for r in repos_data if r.get('name') not in skip][:3]
    if not recent_repos:
        recent_repos = [r['name'] for r in repos_data[:3]]

    return {
        'yearly_contribs': yearly_contribs,
        'current_streak': current_streak,
        'longest_streak': longest,
        'weekly': weekly,
        'doc_dl': doc_dl,
        'tk_dl': tk_dl,
        'total_dl': doc_dl + tk_dl,
        'total_stars': total_stars,
        'public_repos': public_repos,
        'followers': followers,
        'recent_repos': recent_repos,
        'synced_date': dates[-1].isoformat(),
    }


def metrics_svg(stats, theme):
    if theme == 'dark':
        bg, card_bg, border = '#161B22', '#0D1117', '#30363D'
        fg, muted, body = '#F0F6FC', '#8B949E', '#C9D1D9'
        accent, green, gold = '#58A6FF', '#3FB950', '#E3B341'
        pill_bg, pill_fg = '#122B20', '#3FB950'
        bar_empty = '#21262D'
        spark_palette = ['#21262D', '#26415C', '#315A7F', '#427CAC', '#58A6FF']
    else:
        bg, card_bg, border = '#F6F8FA', '#FFFFFF', '#D0D7DE'
        fg, muted, body = '#1F2328', '#59636E', '#24292F'
        accent, green, gold = '#0969DA', '#1A7F37', '#BF8700'
        pill_bg, pill_fg = '#DAFBE1', '#1A7F37'
        bar_empty = '#E6EBF0'
        spark_palette = ['#E6EBF0', '#C8E2F5', '#9CCCEB', '#61AFEF', '#0969DA']

    # Tile 1: 12-week activity sparkline
    weekly = stats['weekly'] or [0] * 12
    wmax = max(max(weekly), 1)
    spark = []
    for i, val in enumerate(weekly):
        bx = 30 + i * 14.5
        bh = max(4, round(24 * (val / wmax))) if val > 0 else 3
        by = 114 - bh
        tier = 0 if val == 0 else min(4, 1 + int(3.99 * val / wmax))
        spark.append(f'<rect x="{bx:.1f}" y="{by}" width="10.5" height="{bh}" rx="2.5" fill="{spark_palette[tier]}"/>')

    # Tile 3: Plugin install split bar
    total_dl = max(stats['total_dl'], 1)
    doc_w = max(8, round(175 * (stats['doc_dl'] / total_dl)))
    tk_w = max(8, 175 - doc_w - 3)

    # Tile 4: Stars / Repos balance bar
    star_w = 122
    repo_w = 175 - star_w - 3

    recent_text = ' · '.join(stats['recent_repos'])
    streak_status = '公开提交持续更新' if stats['current_streak'] > 0 else '蓄力打磨下一版'

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="880" height="188" viewBox="0 0 880 188" role="img" aria-labelledby="title desc">
<title id="title">开发者数据室 · 开源与贡献总览</title>
<desc id="desc">近一年公开贡献 {stats['yearly_contribs']} 次，连续活跃 {stats['current_streak']} 天，JetBrains 插件累计装机 {format_k(stats['total_dl'])}，开源仓库累计 {stats['total_stars']} Stars。</desc>
<style>
  text {{font-family:system-ui,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei","Noto Sans CJK SC",sans-serif;fill:{fg}}}
  .mono {{font-family:ui-monospace,SFMono-Regular,Consolas,monospace}}
  .muted {{fill:{muted}}}
  .body {{fill:{body}}}
  .accent {{fill:{accent}}}
  .green {{fill:{green}}}
  .gold {{fill:{gold}}}
  .now-pill {{fill:{pill_fg}}}
</style>
<rect x=".5" y=".5" width="879" height="187" rx="12" fill="{bg}" stroke="{border}"/>

<rect x="16" y="14" width="203" height="114" rx="10" fill="{card_bg}" stroke="{border}"/>
<text class="mono muted" x="30" y="34" font-size="10" font-weight="600" letter-spacing=".6">CONTRIBUTIONS · 1Y</text>
<text x="30" y="72" font-size="28" font-weight="750" letter-spacing="-.6">{stats['yearly_contribs']:,}<tspan class="muted" dx="5" font-size="12" font-weight="500">次提交</tspan></text>
{''.join(spark)}

<rect x="231" y="14" width="203" height="114" rx="10" fill="{card_bg}" stroke="{border}"/>
<text class="mono muted" x="245" y="34" font-size="10" font-weight="600" letter-spacing=".6">ACTIVE STREAK</text>
<text class="accent" x="245" y="72" font-size="28" font-weight="750" letter-spacing="-.6">{stats['current_streak']}<tspan class="muted" dx="5" font-size="12" font-weight="500">天连续</tspan></text>
<text class="muted" x="245" y="95" font-size="11.5">近一年最长连续 {stats['longest_streak']} 天</text>
<circle cx="250" cy="111" r="3.2" fill="{green}"/>
<text class="body" x="260" y="114.5" font-size="11.5">{streak_status}</text>

<rect x="446" y="14" width="203" height="114" rx="10" fill="{card_bg}" stroke="{border}"/>
<text class="mono muted" x="460" y="34" font-size="10" font-weight="600" letter-spacing=".6">JETBRAINS PLUGINS</text>
<text x="460" y="72" font-size="28" font-weight="750" letter-spacing="-.6">{format_k(stats['total_dl'])}<tspan class="muted" dx="5" font-size="12" font-weight="500">装机</tspan></text>
<text class="muted" x="460" y="95" font-size="11.5">Doc View {format_k(stats['doc_dl'])} · Toolkit {format_k(stats['tk_dl'])}</text>
<rect x="460" y="108" width="175" height="6" rx="3" fill="{bar_empty}"/>
<rect x="460" y="108" width="{doc_w}" height="6" rx="3" fill="{accent}"/>
<rect x="{460 + doc_w + 3}" y="108" width="{tk_w}" height="6" rx="3" fill="{green}"/>

<rect x="661" y="14" width="203" height="114" rx="10" fill="{card_bg}" stroke="{border}"/>
<text class="mono muted" x="675" y="34" font-size="10" font-weight="600" letter-spacing=".6">OPEN SOURCE</text>
<text x="675" y="72" font-size="28" font-weight="750" letter-spacing="-.6">{stats['total_stars']:,}<tspan class="gold" dx="4" font-size="18">★</tspan></text>
<text class="muted" x="675" y="95" font-size="11.5">{stats['public_repos']} 公开仓库 · {stats['followers']} Followers</text>
<rect x="675" y="108" width="175" height="6" rx="3" fill="{bar_empty}"/>
<rect x="675" y="108" width="{star_w}" height="6" rx="3" fill="{gold}"/>
<rect x="{675 + star_w + 3}" y="108" width="{repo_w}" height="6" rx="3" fill="{accent}"/>

<rect x="16" y="140" width="848" height="34" rx="8" fill="{card_bg}" stroke="{border}"/>
<circle cx="31" cy="157" r="3.4" fill="{green}"/>
<rect x="42" y="147" width="40" height="20" rx="6" fill="{pill_bg}"/>
<text class="mono now-pill" x="62" y="160.5" text-anchor="middle" font-size="10" font-weight="700" letter-spacing=".5">NOW</text>
<text class="body" x="92" y="161" font-size="12">近期活跃仓库：<tspan class="mono" font-weight="600">{escape(recent_text)}</tspan></text>
<text class="mono muted" x="850" y="160.5" text-anchor="end" font-size="10.5">SYNCED · {escape(stats['synced_date'])}</text>
</svg>
"""
    ET.fromstring(svg)
    return svg


def refresh(feed, calendar, output, user_bytes=None, repos_bytes=None, jb_docview_bytes=None, jb_toolkit_bytes=None):
    links = articles(feed)
    calendar_html = calendar.decode()
    parser = Calendar()
    parser.feed(calendar_html)
    dates = sorted(parser.levels)
    if not 350 <= len(dates) <= 380 or (dates[-1]-dates[0]).days != len(dates)-1:
        raise ValueError('Unexpected contribution range; refusing to overwrite')
    path = output/'README.md'
    readme = path.read_text()
    if readme.count(START) != 1 or readme.count(END) != 1 or readme.index(START) >= readme.index(END):
        raise ValueError('Expected one ordered blog marker pair')
    a,b = readme.index(START)+len(START),readme.index(END)
    images = {theme: skyline(parser.levels, theme) for theme in ('light','dark')}
    for svg in images.values():
        ET.fromstring(svg)
    path.write_text(readme[:a]+'\n'+links+'\n'+readme[b:])
    for theme,svg in images.items():
        (output/'assets'/f'profile-skyline-{theme}.svg').write_text(svg)

    # Refresh self-hosted metrics dashboard (best-effort if live optional APIs fail)
    try:
        user_data = json.loads((user_bytes or download(GH_USER_API)).decode())
        repos_data = json.loads((repos_bytes or download(GH_REPOS_API)).decode())
        jb_docview = json.loads((jb_docview_bytes or download(JB_DOCVIEW_API)).decode())
        jb_toolkit = json.loads((jb_toolkit_bytes or download(JB_TOOLKIT_API)).decode())
        stats = compute_metrics(calendar_html, parser.levels, user_data, repos_data, jb_docview, jb_toolkit)
        for theme in ('light', 'dark'):
            (output/'assets'/f'profile-metrics-{theme}.svg').write_text(metrics_svg(stats, theme))
    except Exception as exc:
        if user_bytes or repos_bytes or jb_docview_bytes or jb_toolkit_bytes:
            raise
        print(f'Warning: skipped metrics refresh ({exc})')


# A 20-unit board tile is small: prioritize contrasting silhouettes over detail.
PETS = {
    # A hand-drawn terminal-style silhouette: blocky body, short arms and four feet.
    'blinky': ('claude-crab',
        '<path fill="#D97757" stroke="#943F2D" stroke-width=".55" d="M3 3h14v6h2v3h-2v3H3v-3H1V9h2z"/>'
        '<path fill="#AC5039" d="M4 15h2v3H4zm3 0h2v3H7zm4 0h2v3h-2zm3 0h2v3h-2z"/>'
        '<path fill="#55281F" d="M5.5 6h1.5v3.5H5.5zm7.5 0h1.5v3.5H13z"/>'),
    'inky': ('deepseek-whale',
        '<path fill="#143570" d="M9 2h2v3H9zM7 3h2v2H7zm4 0h2v2h-2zM6 6h7v1h3v3h3v4h-2v2h-3v2H5v-2H2v-3H0V9h3v2h3z"/>'
        '<path fill="#4A9CFF" d="M7 7h5v1h3v3h3v3h-2v2H5v-2H3v-2H1v-2h1v2h5zm2-4h2v2H9z"/>'
        '<path fill="#BAE5FF" d="M6 14h10v2h-2v1H6z"/><path fill="#102A56" d="M13 10h2v2h-2z"/>'),
    'pinky': ('mino-dot',
        '<path fill="#263A56" d="M5 2h10v2h2v2h2v8h-2v2h-2v2H5v-2H3v-2H1V6h2V4h2z"/>'
        '<path fill="#F1F5FF" d="M5 3h10v2h2v2h1v6h-2v2h-2v2H6v-2H4v-2H2V7h1V5h2z"/>'
        '<path fill="#9BB7E3" d="M4 13h12v2h-2v2H6v-2H4z"/>'
        '<rect x="6" y="7" width="2.5" height="5" rx="1.25" fill="#172539"/><rect x="11.5" y="7" width="2.5" height="5" rx="1.25" fill="#172539"/>'),
    'clyde': ('agy-ship',
        '<path fill="#28304E" d="M8 1h4v2h2v5h2v3h2v5h-5v3H7v-3H2v-5h2V8h2V3h2z"/>'
        '<path fill="#8DB6FF" d="M8 2h4v2h1v10H7V4h1z"/>'
        '<path fill="#FF7773" d="M6 8H5v3H3v4h4V8z"/><path fill="#55D5A0" d="M14 8h1v3h2v4h-4V8z"/>'
        '<path fill="#2B47AA" d="M9 5h2v4H9z"/><path fill="#FFCF60" d="M8 15h4v3H8z"/>'),
}


def dress_arcade_pets(source):
    """Replace only upstream sprite art; keep the maze, states and animation keyframes."""
    for ghost, (pet, art) in PETS.items():
        pattern = rf'(<symbol id="ghost-{ghost}-(up|down|left|right)"[^>]*>).*?</symbol>'

        def redraw(match):
            # Reuse the same readable upright profile except for the whale's left turn.
            sprite = art
            if pet == 'deepseek-whale' and match[2] == 'left':
                sprite = f'<g transform="translate(20 0) scale(-1 1)">{art}</g>'
            return f'{match[1]}<g data-pet="{pet}">{sprite}</g></symbol>'

        source, count = re.subn(pattern, redraw, source, flags=re.S)
        if count != 4:
            raise ValueError(f'Expected four arcade directions for {ghost}; got {count}')
    return source


def freeze_arcade_opening(source):
    """Freeze actors at their first animation position instead of stacking at the origin."""
    root = ET.fromstring(source)
    ns = '{http://www.w3.org/2000/svg}'
    for actor_id in ('pacman', 'ghost0', 'ghost1', 'ghost2', 'ghost3'):
        actor = root.find(f".//*[@id='{actor_id}']")
        move = actor.find(f"{ns}animateTransform[@type='translate']") if actor is not None else None
        position = move.attrib['values'].split(';', 1)[0] if move is not None else ''
        if not re.fullmatch(r'-?\d+,\s*-?\d+', position):
            raise ValueError(f'Missing arcade starting position for {actor_id}')
        source, count = re.subn(
            rf'(<(?:g|path) id="{actor_id}")(?: transform="[^"]*")?',
            rf'\1 transform="translate({position})"', source, count=1)
        if count != 1:
            raise ValueError(f'Missing arcade actor {actor_id}')
    static = re.sub(r'<(?:animate(?:Transform|Motion)?|set)\b[^>]*(?:/>|>.*?</(?:animate(?:Transform|Motion)?|set)>)',
                    '', source, flags=re.S)
    ET.fromstring(static)
    return static


def frame_arcade_canvas(source, theme):
    """Match the profile card frame (padded rounded corners + subtle 1px border) idempotently."""
    bg, border = ('#F6F8FA', '#D0D7DE') if theme == 'light' else ('#161B22', '#30363D')
    m = re.search(r'<svg\b[^>]*\bwidth="(\d+(?:\.\d+)?)"[^>]*\bheight="(\d+(?:\.\d+)?)"', source)
    if not m:
        return source
    w, h = float(m.group(1)), float(m.group(2))
    # Restore natural content bounds if already padded in a previous pass.
    vm = re.search(r'\bviewBox="(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)"', source)
    if vm and float(vm.group(1)) < 0:
        px, py = -float(vm.group(1)), -float(vm.group(2))
        cw, ch = float(vm.group(3)) - 2 * px, float(vm.group(4)) - 2 * py
    else:
        px, py, cw, ch = 12.0, 10.0, w, h
    tw, th = cw + 2 * px, ch + 2 * py
    source = re.sub(
        r'<svg\b[^>]*>',
        f'<svg width="{tw:.0f}" height="{th:.0f}" viewBox="{-px:.0f} {-py:.0f} {tw:.0f} {th:.0f}" xmlns="http://www.w3.org/2000/svg">',
        source,
        count=1,
    )
    source = re.sub(r'<rect\b[^>]*data-frame="bg"[^>]*/?>', '', source)
    source = re.sub(r'<rect\b[^>]*data-frame="border"[^>]*/?>', '', source)
    bg_rect = f'<rect data-frame="bg" x="{-px + 0.7:.1f}" y="{-py + 0.7:.1f}" width="{tw - 1.4:.1f}" height="{th - 1.4:.1f}" rx="16" fill="{bg}"/>'
    source, count = re.subn(r'<rect width="100%" height="100%" fill="[^"]+"/>', bg_rect, source, count=1)
    if count == 0:
        source = re.sub(r'(</metadata>)', rf'\1{bg_rect}', source, count=1)
    border_rect = f'<rect data-frame="border" x="{-px + 0.7:.1f}" y="{-py + 0.7:.1f}" width="{tw - 1.4:.1f}" height="{th - 1.4:.1f}" rx="16" fill="none" stroke="{border}" stroke-width="1.4"/>'
    source = source.replace('</svg>', f'{border_rect}</svg>', 1)
    return source


def arcade_fallbacks(output):
    for theme in ('light','dark'):
        source = (output/'assets'/f'profile-arcade-{theme}.svg').read_text()
        # Reapply the profile palette after each upstream refresh, including the
        # color strings inside animated contribution tiles.
        palettes = {
            'light': {'#ffffff':'#F6F8FA', '#ebedf0':'#E6EBF0', '#57606a':'#59636E', '#4d5869':'#59636E',
                      '#9be9a8':'#C8E2F5', '#40c463':'#9CCCEB', '#30a14e':'#61AFEF', '#216e39':'#257AA9'},
            'dark': {'#0d1117':'#161B22', '#282c34':'#161B22', '#161b22':'#21262D', '#343a46':'#21262D', '#abb2bf':'#8B949E',
                     '#0e4429':'#26415C', '#355c78':'#26415C', '#006d32':'#315A7F', '#4784ad':'#315A7F', '#26a641':'#427CAC', '#61afef':'#427CAC', '#39d353':'#58A6FF', '#98c379':'#58A6FF'},
        }
        palette = palettes[theme]
        source = re.sub(r'#[0-9a-fA-F]{6}\b', lambda color: color[0] if color[0] == "#161B22" else palette.get(color[0].lower(), color[0]), source)
        # Strip wall-clock metadata; retain the dated map, animation, and credit.
        source = re.sub(r'<desc>Generated with pacman-contribution-graph on [^<]+</desc>',
                        '<desc>Generated with pacman-contribution-graph</desc>', source)
        source = re.sub(r'<generatedOn>[^<]+</generatedOn>', '', source)
        source = dress_arcade_pets(source)
        source = frame_arcade_canvas(source, theme)
        static = freeze_arcade_opening(source)
        (output/'assets'/f'profile-arcade-{theme}.svg').write_text(source)
        (output/'assets'/f'profile-arcade-still-{theme}.svg').write_text(static)


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('--feed',type=Path)
    cli.add_argument('--calendar',type=Path)
    cli.add_argument('--user',type=Path)
    cli.add_argument('--repos',type=Path)
    cli.add_argument('--jb-docview',type=Path)
    cli.add_argument('--jb-toolkit',type=Path)
    cli.add_argument('--metrics-only',action='store_true')
    cli.add_argument('--output',type=Path,default=ROOT)
    cli.add_argument('--arcade-fallbacks',action='store_true')
    args = cli.parse_args()
    if args.arcade_fallbacks:
        arcade_fallbacks(args.output)
    elif args.metrics_only:
        cal_html = (args.calendar.read_bytes() if args.calendar else download(CONTRIBUTIONS)).decode()
        parser = Calendar()
        parser.feed(cal_html)
        user_data = json.loads((args.user.read_bytes() if args.user else download(GH_USER_API)).decode())
        repos_data = json.loads((args.repos.read_bytes() if args.repos else download(GH_REPOS_API)).decode())
        jb_docview = json.loads((args.jb_docview.read_bytes() if args.jb_docview else download(JB_DOCVIEW_API)).decode())
        jb_toolkit = json.loads((args.jb_toolkit.read_bytes() if args.jb_toolkit else download(JB_TOOLKIT_API)).decode())
        stats = compute_metrics(cal_html, parser.levels, user_data, repos_data, jb_docview, jb_toolkit)
        for theme in ('light', 'dark'):
            (args.output/'assets'/f'profile-metrics-{theme}.svg').write_text(metrics_svg(stats, theme))
    else:
        refresh(
            args.feed.read_bytes() if args.feed else download(BLOG),
            args.calendar.read_bytes() if args.calendar else download(CONTRIBUTIONS),
            args.output,
            user_bytes=args.user.read_bytes() if args.user else None,
            repos_bytes=args.repos.read_bytes() if args.repos else None,
            jb_docview_bytes=args.jb_docview.read_bytes() if args.jb_docview else None,
            jb_toolkit_bytes=args.jb_toolkit.read_bytes() if args.jb_toolkit else None,
        )
