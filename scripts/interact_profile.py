"""Render community poll SVGs and handle GitHub Issue-driven votes & guestbook entries."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
import argparse
import json
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / 'data' / 'community.json'
GB_START, GB_END = '<!-- GUESTBOOK:START -->', '<!-- GUESTBOOK:END -->'
MAX_GUESTBOOK = 5
MAX_MESSAGE_LEN = 80
TZ_CN = timezone(timedelta(hours=8))

VOTE_RE = re.compile(r'^\s*\[vote\]\s*([1-3])\b', re.I)
GUESTBOOK_RE = re.compile(r'^\s*\[guestbook\]\s*(.*)$', re.I)
URL_RE = re.compile(r'https?://|www\.|\[[^\]]+\]\([^)]+\)', re.I)


def sanitize_message(raw):
    """Strip unsafe markup/links and clamp length for safe README rendering."""
    text = ' '.join((raw or '').replace('\r', ' ').replace('\n', ' ').split())
    if not text or URL_RE.search(text):
        return ''
    text = re.sub(r'[<>`|\\]', '', text)
    text = re.sub(r'([\[\]*_~])', r'\\\1', text)
    text = text.strip()
    if len(text) > MAX_MESSAGE_LEN:
        text = text[:MAX_MESSAGE_LEN - 1].rstrip() + '…'
    return text


def render_poll_svg(poll, theme):
    if theme == 'dark':
        bg, card_bg, border = '#161B22', '#0D1117', '#30363D'
        fg, muted, body = '#F0F6FC', '#8B949E', '#C9D1D9'
        pill_bg, pill_fg = '#1D3045', '#58A6FF'
        track_bg, divider = '#21262D', '#21262D'
        bar_colors = ['#58A6FF', '#3FB950', '#D29922']
    else:
        bg, card_bg, border = '#F6F8FA', '#FFFFFF', '#D0D7DE'
        fg, muted, body = '#1F2328', '#59636E', '#24292F'
        pill_bg, pill_fg = '#DDF4FF', '#0969DA'
        track_bg, divider = '#E6EBF0', '#E6EBF0'
        bar_colors = ['#0969DA', '#1A7F37', '#BF8700']

    votes = poll.get('votes', {})
    counts = Counter(votes.values())
    total = sum(counts.values())
    question = escape(poll.get('question', '话题投票'))
    options = poll.get('options', [])[:3]

    status_text = f'共 {total} 票 · 点击下方选项即可投票' if total else '等你投出第一票 · 点击下方选项参与'

    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="880" height="196" viewBox="0 0 880 196" role="img" aria-labelledby="title desc">',
        f'<title id="title">{question}</title>',
        '<desc id="desc">通过 GitHub Issues 与 Actions 驱动的实时社区话题投票进度条。</desc>',
        '<style>',
        f'  text {{font-family:system-ui,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei","Noto Sans CJK SC",sans-serif;fill:{fg}}}',
        f'  .mono {{font-family:ui-monospace,SFMono-Regular,Consolas,monospace}}',
        f'  .muted {{fill:{muted}}}',
        f'  .body {{fill:{body}}}',
        f'  .pill {{fill:{pill_fg}}}',
        '</style>',
        f'<rect x=".5" y=".5" width="879" height="195" rx="12" fill="{bg}" stroke="{border}"/>',
        f'<rect x="20" y="16" width="118" height="22" rx="11" fill="{pill_bg}"/>',
        '<text class="mono pill" x="79" y="30.5" text-anchor="middle" font-size="10.5" font-weight="600" letter-spacing=".5">INTERACTIVE POLL</text>',
        f'<text x="150" y="31.5" font-size="14.5" font-weight="700">{question}</text>',
        f'<text class="mono muted" x="860" y="31" text-anchor="end" font-size="11">{escape(status_text)}</text>',
        f'<path d="M20 49H860" stroke="{divider}"/>',
    ]

    bar_x, bar_w = 20, 840
    for idx, opt in enumerate(options):
        y = 62 + idx * 42
        opt_id = str(opt['id'])
        c = counts.get(opt_id, 0)
        pct = round(c * 100 / total) if total else 0
        fill_w = max(8, round(bar_w * (c / total))) if c > 0 else 0
        bar_color = bar_colors[idx % len(bar_colors)]

        parts.append(f'<rect x="{bar_x}" y="{y}" width="{bar_w}" height="32" rx="8" fill="{card_bg}" stroke="{border}"/>')
        if fill_w > 0:
            parts.append(f'<rect x="{bar_x + 1}" y="{y + 1}" width="{min(fill_w, bar_w - 2)}" height="30" rx="7" fill="{bar_color}" fill-opacity="{0.18 if theme == "dark" else 0.14}"/>')
            parts.append(f'<rect x="{bar_x + 1}" y="{y + 28}" width="{min(fill_w, bar_w - 2)}" height="3" rx="1.5" fill="{bar_color}"/>')
        else:
            parts.append(f'<rect x="{bar_x + 1}" y="{y + 28}" width="32" height="3" rx="1.5" fill="{track_bg}"/>')

        parts.append(f'<rect x="{bar_x + 10}" y="{y + 6}" width="24" height="20" rx="6" fill="{bar_color}" fill-opacity="{0.22 if theme == "dark" else 0.16}"/>')
        parts.append(f'<text class="mono" x="{bar_x + 22}" y="{y + 19.5}" text-anchor="middle" font-size="10.5" font-weight="700" style="fill:{bar_color}">0{idx + 1}</text>')
        parts.append(f'<text x="{bar_x + 44}" y="{y + 20}" font-size="12.5" font-weight="650">{escape(opt["title"])}<tspan class="muted" dx="8" font-size="12" font-weight="400">·  {escape(opt["detail"])}</tspan></text>')
        stat_label = f'{pct}% ({c})' if total else '0 票'
        parts.append(f'<text class="mono body" x="{bar_x + bar_w - 14}" y="{y + 20}" text-anchor="end" font-size="11.5" font-weight="600">{stat_label}</text>')

    parts.append('</svg>\n')
    svg = '\n'.join(parts)
    ET.fromstring(svg)
    return svg


def render_guestbook_table(entries):
    lines = ['| 访客 | 留言 | 日期 |', '| :--- | :--- | :---: |']
    for item in entries[:MAX_GUESTBOOK]:
        user = re.sub(r'[^A-Za-z0-9-]', '', item.get('user', ''))
        if not user:
            continue
        avatar = f'<img src="https://github.com/{user}.png?size=36" width="20" height="20" alt="@{user}">'
        msg = item.get('message', '')
        dt = item.get('date', '')
        lines.append(f'| {avatar} [@{user}](https://github.com/{user}) | {msg} | `{dt}` |')
    return '\n'.join(lines)


def sync_outputs(data, root=ROOT):
    for theme in ('light', 'dark'):
        svg = render_poll_svg(data['poll'], theme)
        (root / 'assets' / f'profile-poll-{theme}.svg').write_text(svg)

    readme_path = root / 'README.md'
    if readme_path.exists():
        readme = readme_path.read_text()
        if readme.count(GB_START) == 1 and readme.count(GB_END) == 1 and readme.index(GB_START) < readme.index(GB_END):
            a = readme.index(GB_START) + len(GB_START)
            b = readme.index(GB_END)
            table = render_guestbook_table(data.get('guestbook', []))
            readme_path.write_text(readme[:a] + '\n' + table + '\n' + readme[b:])


def handle_issue(data, user, title, body):
    """Process one GitHub Issue event. Returns (changed, reply_message)."""
    user = re.sub(r'[^A-Za-z0-9-]', '', user or '')
    if not user:
        return False, ''

    vm = VOTE_RE.match(title or '')
    if vm:
        choice = vm.group(1)
        valid_ids = {str(o['id']) for o in data['poll']['options']}
        if choice not in valid_ids:
            return False, '未识别的投票选项，请使用主页上的投票链接。'
        prev = data['poll']['votes'].get(user)
        data['poll']['votes'][user] = choice
        opt_title = next(o['title'] for o in data['poll']['options'] if str(o['id']) == choice)
        if prev == choice:
            return False, f'感谢 @{user}！你之前已经投给 **0{choice} · {opt_title}**，主页数据保持最新。'
        action = '更新投票为' if prev else '已记录你的投票：'
        return True, f'感谢 @{user}！{action} **0{choice} · {opt_title}**，主页投票进度条已自动刷新 ✅'

    gm = GUESTBOOK_RE.match(title or '')
    if gm:
        candidate = (body or '').strip()
        # Ignore untouched template hint lines starting with <!-- or >
        lines = [ln for ln in candidate.splitlines() if ln.strip() and not ln.strip().startswith(('<!--', '>'))]
        raw_msg = ' '.join(lines).strip() or gm.group(1).strip()
        msg = sanitize_message(raw_msg)
        if not msg:
            return False, f'@{user} 留言为空或包含外链，请直接写一句纯文字（80 字以内）后再试试。'
        today = datetime.now(TZ_CN).strftime('%Y-%m-%d')
        entries = [e for e in data.get('guestbook', []) if e.get('user') != user]
        entries.insert(0, {'user': user, 'message': msg, 'date': today})
        data['guestbook'] = entries[:MAX_GUESTBOOK]
        return True, f'感谢 @{user} 留下脚印！你的留言已自动更新到主页留言墙 ✅'

    return False, ''


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('--data', type=Path, default=DATA_PATH)
    cli.add_argument('--root', type=Path, default=ROOT)
    cli.add_argument('--render-only', action='store_true')
    cli.add_argument('--user', default='')
    cli.add_argument('--title', default='')
    cli.add_argument('--body', default='')
    cli.add_argument('--reply-out', type=Path)
    args = cli.parse_args()

    data = json.loads(args.data.read_text())
    changed = False
    reply = ''
    if not args.render_only:
        changed, reply = handle_issue(data, args.user, args.title, args.body)
        if changed:
            args.data.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    sync_outputs(data, args.root)
    if args.reply_out and reply:
        args.reply_out.write_text(reply)


if __name__ == '__main__':
    main()
