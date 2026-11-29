"""Render a single compact 2-column community poll SVG with official brand icons."""
from collections import Counter
from html import escape
from pathlib import Path
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from poll_icons import ICONS

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / 'data' / 'community.json'
VOTE_RE = re.compile(r'^\s*\[vote\]\s*(\d{1,2})\b', re.I)


def render_poll_svg(poll, theme):
    if theme == 'dark':
        bg, card_bg, border = '#161B22', '#0D1117', '#30363D'
        fg, muted, body = '#F0F6FC', '#8B949E', '#C9D1D9'
        icon_fg = '#E6EDF3'
        pill_bg, pill_fg = '#1D3045', '#58A6FF'
        track_bg, divider = '#21262D', '#21262D'
        palette = [
            '#58A6FF', '#D97757', '#3FB950', '#A371F7', '#2ADB5C',
            '#5E8BFF', '#39C5CF', '#EC6CB9', '#7D7BFF', '#2EA99D', '#8B949E',
        ]
    else:
        bg, card_bg, border = '#F6F8FA', '#FFFFFF', '#D0D7DE'
        fg, muted, body = '#1F2328', '#59636E', '#24292F'
        icon_fg = '#1F2328'
        pill_bg, pill_fg = '#DDF4FF', '#0969DA'
        track_bg, divider = '#E6EBF0', '#E6EBF0'
        palette = [
            '#0969DA', '#C25937', '#1A7F37', '#8250DF', '#1A9E44',
            '#4D6BFE', '#0E8A94', '#BF3989', '#504AF4', '#218A7E', '#59636E',
        ]

    votes = poll.get('votes', {})
    counts = Counter(votes.values())
    total = sum(counts.values())
    question = escape(poll.get('question', 'AI 编程工具投票'))
    options = list(enumerate(poll.get('options', [])))
    ranked = sorted(options, key=lambda pair: (-counts.get(str(pair[1]['id']), 0), pair[0]))

    pair_count = len(ranked) // 2
    has_tail = len(ranked) % 2 == 1
    total_rows = pair_count + (1 if has_tail else 0)
    svg_h = 62 + total_rows * 40 + 10
    status_text = f'共 {total} 票 · 实时排序' if total else '等你投出第一票 · 点击下方按钮参与'

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="880" height="{svg_h}" viewBox="0 0 880 {svg_h}" role="img" aria-labelledby="title desc">',
        f'<title id="title">{question}</title>',
        '<desc id="desc">通过 GitHub Issues 与 Actions 驱动的实时 AI 编程工具投票榜单。</desc>',
        '<style>',
        f'  text {{font-family:system-ui,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei","Noto Sans CJK SC",sans-serif;fill:{fg}}}',
        f'  .mono {{font-family:ui-monospace,SFMono-Regular,Consolas,monospace}}',
        f'  .muted {{fill:{muted}}}',
        f'  .body {{fill:{body}}}',
        f'  .pill {{fill:{pill_fg}}}',
        '</style>',
        f'<rect x=".5" y=".5" width="879" height="{svg_h - 1}" rx="12" fill="{bg}" stroke="{border}"/>',
        f'<rect x="20" y="16" width="118" height="22" rx="11" fill="{pill_bg}"/>',
        '<text class="mono pill" x="79" y="30.5" text-anchor="middle" font-size="10.5" font-weight="600" letter-spacing=".5">INTERACTIVE POLL</text>',
        f'<text x="150" y="31.5" font-size="14.5" font-weight="700">{question}</text>',
        f'<text class="mono muted" x="860" y="31" text-anchor="end" font-size="11">{escape(status_text)}</text>',
        f'<path d="M20 49H860" stroke="{divider}"/>',
    ]

    for pos, (orig_idx, opt) in enumerate(ranked):
        if has_tail and pos == len(ranked) - 1:
            bar_x, bar_w, y = 20, 840, 62 + pair_count * 40
        else:
            col = pos // pair_count
            row = pos % pair_count
            bar_x = 20 if col == 0 else 446
            bar_w = 414
            y = 62 + row * 40

        opt_id = str(opt['id'])
        c = counts.get(opt_id, 0)
        pct = round(c * 100 / total) if total else 0
        fill_w = max(8, round(bar_w * (c / total))) if c > 0 else 0
        bar_color = palette[orig_idx % len(palette)]
        num_label = f'{int(opt_id):02d}'

        icon_key = opt.get('icon', 'other')
        icon_svg = ICONS.get(icon_key, ICONS['other'])
        if theme == 'light':
            icon_svg = (
                icon_svg.replace('#7D7BFF', '#504AF4')
                .replace('#58A6FF', '#3485FF')
                .replace('#5E8BFF', '#4D6BFE')
            )
        g_color = bar_color if icon_key in ('pi', 'other') else icon_fg

        parts.append(f'<rect x="{bar_x}" y="{y}" width="{bar_w}" height="32" rx="8" fill="{card_bg}" stroke="{border}"/>')
        if fill_w > 0:
            parts.append(f'<rect x="{bar_x + 1}" y="{y + 1}" width="{min(fill_w, bar_w - 2)}" height="30" rx="7" fill="{bar_color}" fill-opacity="{0.18 if theme == "dark" else 0.14}"/>')
            parts.append(f'<rect x="{bar_x + 1}" y="{y + 28}" width="{min(fill_w, bar_w - 2)}" height="3" rx="1.5" fill="{bar_color}"/>')
        else:
            parts.append(f'<rect x="{bar_x + 1}" y="{y + 28}" width="26" height="3" rx="1.5" fill="{track_bg}"/>')

        parts.append(f'<rect x="{bar_x + 9}" y="{y + 6}" width="24" height="20" rx="6" fill="{bar_color}" fill-opacity="{0.22 if theme == "dark" else 0.16}"/>')
        parts.append(f'<text class="mono" x="{bar_x + 21}" y="{y + 19.5}" text-anchor="middle" font-size="10.5" font-weight="700" style="fill:{bar_color}">{num_label}</text>')
        parts.append(f'<g color="{g_color}" fill="currentColor" transform="translate({bar_x + 41} {y + 8}) scale(0.6667)">{icon_svg}</g>')
        parts.append(f'<text x="{bar_x + 64}" y="{y + 20}" font-size="12.5" font-weight="650">{escape(opt["title"])}<tspan class="muted" dx="6" font-size="11.5" font-weight="400">· {escape(opt["detail"])}</tspan></text>')
        stat_label = f'{pct}% ({c})' if total else '0 票'
        parts.append(f'<text class="mono body" x="{bar_x + bar_w - 12}" y="{y + 20}" text-anchor="end" font-size="11" font-weight="600">{stat_label}</text>')

    parts.append('</svg>\n')
    svg = '\n'.join(parts)
    ET.fromstring(svg)
    return svg


def sync_outputs(data, root=ROOT):
    for theme in ('light', 'dark'):
        (root / 'assets' / f'profile-poll-{theme}.svg').write_text(
            render_poll_svg(data['poll'], theme)
        )


def handle_issue(data, user, title):
    """Process one GitHub Issue vote event. Returns (changed, reply_message)."""
    user = re.sub(r'[^A-Za-z0-9-]', '', user or '')
    if not user:
        return False, ''

    vm = VOTE_RE.match(title or '')
    if not vm:
        return False, ''

    choice = str(int(vm.group(1)))
    valid_ids = {str(o['id']) for o in data['poll']['options']}
    if choice not in valid_ids:
        return False, '未识别的投票选项，请使用主页上的投票链接。'

    prev = data['poll']['votes'].get(user)
    data['poll']['votes'][user] = choice
    opt_title = next(o['title'] for o in data['poll']['options'] if str(o['id']) == choice)
    code = f'{int(choice):02d}'
    if prev == choice:
        return False, f'感谢 @{user}！你之前已经投给 **{code} · {opt_title}**，主页数据保持最新。'
    action = '更新投票为' if prev else '已记录你的投票：'
    return True, f'感谢 @{user}！{action} **{code} · {opt_title}**，主页投票榜单已自动刷新 ✅'


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('--data', type=Path, default=DATA_PATH)
    cli.add_argument('--root', type=Path, default=ROOT)
    cli.add_argument('--render-only', action='store_true')
    cli.add_argument('--user', default='')
    cli.add_argument('--title', default='')
    cli.add_argument('--reply-out', type=Path)
    args = cli.parse_args()

    data = json.loads(args.data.read_text())
    changed = False
    reply = ''
    if not args.render_only:
        changed, reply = handle_issue(data, args.user, args.title)
        if changed:
            args.data.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    sync_outputs(data, args.root)
    if args.reply_out and reply:
        args.reply_out.write_text(reply)


if __name__ == '__main__':
    main()
