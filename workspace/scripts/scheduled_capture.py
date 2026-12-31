"""涨停板看板定时入口。单次采集或复用当轮结果，离线归档随即回读核验。"""
import argparse
from copy import deepcopy
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import sys
import time

import requests

import market_data as market
from opening_data import breadth_window, opening_view


BASE = 'http://127.0.0.1:8766'
APP = 'limit-up-local-v1'
WEB = market.ROOT / 'workspace/web'
SECTIONS = {
    'indices': '指数', 'breadth': '宽度', 'up': '涨停池', 'broken': '炸板池',
    'down': '跌停池', 'previous': '昨日池', 'quotes': '昨日首板报价',
    'industries': '行业', 'theme_memberships': '题材归属', 'theme_quotes': '题材行情',
}


def capture_once(start):
    """本机服务运行时等待已在途的当轮请求，避免两套进程同时写缓存。"""
    with requests.Session() as client:
        client.trust_env = False
        try:
            health = client.get(BASE + '/api/health', timeout=3)
        except requests.ConnectionError:
            store = market.Store()
            store.refresh()
            return store.snapshot()
        health.raise_for_status()
        if health.json().get('app') != APP:
            raise ValueError('8766 端口并非涨停板服务')

        def read():
            response = client.get(BASE + '/api/snapshot', timeout=8)
            response.raise_for_status()
            data = response.json()
            if data.get('app') != APP:
                raise ValueError('服务身份异常')
            return data

        current = read()
        boundary = start.isoformat(timespec='minutes')[:16]
        requested = False
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            if not current.get('refreshing'):
                if (current.get('attempted_at') or '')[:16] >= boundary:
                    return current
                if not requested:
                    client.post(BASE + '/api/refresh', headers={'X-Dashboard-Once': '1'}, timeout=5).raise_for_status()
                    requested = True
            time.sleep(2)
            current = read()
        raise TimeoutError('等待本机涨停板采集超时')


def check_sections(snap, phase):
    day = snap['trade_date']
    earliest = (datetime.fromisoformat(snap['server_time']) - timedelta(minutes=5)).isoformat(timespec='minutes')[:16]
    issues = []
    if snap.get('error'):
        issues.append('本轮采集异常')
    if snap.get('previous_date') != market.previous_session(day):
        issues.append('昨日日期待核验')
    for key, name in SECTIONS.items():
        row = snap['sections'].get(key, {})
        expected = snap['previous_date'] if key == 'previous' else day
        ok = market.usable(row, expected)
        if key == 'previous':
            ok = ok and row.get('verified_for') == day
        elif key == 'theme_memberships':
            ok = ok and not row.get('errors') and len(row.get('items', {})) >= row.get('requested', 0)
        else:
            ts = row.get('as_of') or row.get('retrieved_at') or ''
            ok = ok and ts[:10] == day and ts[:19] <= snap['server_time'][:19]
            if phase == 'close':
                ok = ok and ts[11:16] >= '15:00'
            else:
                # 个股池不提供秒级行情时间，按真实抓取时间核验，避免将早先缓存报作当轮成功。
                ok = ok and earliest <= ts[:16] and ts[11:16] < '11:30'
        if key == 'indices':
            ok = ok and len(row.get('items', [])) == 5
            if phase == 'close' and ok:
                if any(not set(range(1, 241)).issubset({p['t'] for p in r.get('points', [])})
                       for r in row['items']):
                    issues.append('指数分时不齐')
        if key in ('up', 'broken', 'down'):
            ok = ok and isinstance(row.get('items'), list)
            query_day = row.get('provider_query_date')
            if query_day:
                ok = ok and str(query_day).replace('-', '') == day.replace('-', '')
        if key == 'quotes':
            ok = ok and len(row.get('items', {})) >= row.get('requested', 0)
        if key == 'breadth':
            ok = ok and all(row.get(k) is not None for k in ('up', 'down'))
        if not ok:
            issues.append(name + '缺测或延迟')
    return issues


def prepare(raw, phase, at, simulation=False):
    """失效的跨日和盘中记录不进入收盘统计。保留原报价时间以便追溯。"""
    day = at.date().isoformat()
    if raw.get('app') != APP or raw.get('trade_date') != day:
        raise ValueError('缺少目标交易日涨停板快照，不以旧数据归档')
    snap = deepcopy(raw)
    snap.update(server_time=at.isoformat(timespec='seconds'), refreshing=False)
    issues = check_sections(snap, phase)
    for key, name in SECTIONS.items():
        if name + '缺测或延迟' in issues and key in snap['sections']:
            row = snap['sections'][key]
            row['status'] = 'stale'
            if key == 'indices' and row.get('date') != day:
                row['items'] = []
                row['amount'] = None
    if snap.get('previous_date') != market.previous_session(day):
        snap['previous_date'] = market.previous_session(day)
        for key in ('previous', 'quotes'):
            if key in snap['sections']:
                snap['sections'][key]['status'] = 'stale'
    snap['capture'] = {'phase': phase, 'simulation': simulation, 'issues': issues}
    snap['phase'] = '盘中' if phase == 'morning' else '最近交易日快照'
    snap['analytics'] = market.analytics(snap['sections'], day, snap['previous_date'])
    if phase == 'morning':
        # 去掉重复的题材研报文字、指数分时和历史明细，仅留本轮量价与涨停状态。
        for item in snap['sections'].get('theme_memberships', {}).get('items', {}).values():
            for theme in item.get('themes', []):
                theme.pop('reason', None)
        for item in snap['sections'].get('indices', {}).get('items', []):
            item.pop('points', None)
        return {k: snap.get(k) for k in ('app', 'trade_date', 'previous_date', 'server_time',
                'completed_at', 'capture', 'sections')}
    if 'opening' not in snap:
        snap['opening'] = opening_view(snap, at, market.CACHE)
    if 'breadth_history' not in snap:
        history = market.read_json(market.ROOT / 'workspace/data/breadth_history.json', {})
        snap['breadth_history'] = breadth_window(history, day)
    if snap['breadth_history'].get('missing') or len(snap['breadth_history'].get('items', [])) < 30:
        issues.append('历史宽度不齐')
    return snap


def render(snap):
    page = (WEB / 'dashboard.html').read_text(encoding='utf8')
    title = ('模拟回放 · ' if snap['capture']['simulation'] else '') + snap['trade_date'] + ' · 涨停板收盘看板'
    page = page.replace('每日涨停板分析</title>', title + '</title>')
    page = page.replace('<link rel="stylesheet" href="/style.css">',
                        '<style>' + (WEB / 'style.css').read_text(encoding='utf8') + '</style>')
    scripts = []
    def inline(match):
        source = (WEB / match[1]).read_text(encoding='utf8')
        if match[1] == 'app.js':
            source, count = re.subn(r'// live:start.*?// live:end', '', source, flags=re.S)
            if count != 3:
                raise ValueError('无法剥离自动刷新逻辑')
        scripts.append('<script>' + source + '</script>')
        return ''
    page = re.sub(r'<script src="/([\w.-]+\.js)" defer></script>', inline, page)
    page = re.sub(r'<div class="toolbar">.*?</div></div>',
                  '<div class="toolbar"><span id="status"></span><span>离线快照 · 不自动刷新</span></div>', page)
    page = page.replace('本机运行 · 60秒采集', '收盘存档 · 保留来源时间')
    page = page.replace('<body><main>', '<body><main><p class="note">' + title + '</p>')
    payload = json.dumps(snap, ensure_ascii=False, allow_nan=False, separators=(',', ':')).replace('<', r'\u003c')
    embedded = '<script id="limit-up-snapshot" type="application/json">' + payload + '</script>'
    return page.replace('</body>', embedded + ''.join(scripts) + '</body>')


def verify(path, day, phase, simulation):
    text = path.read_text(encoding='utf8')
    if phase == 'close':
        match = re.search(r'<script id="limit-up-snapshot" type="application/json">(.*?)</script>', text, re.S)
        if not match or any(mark in text for mark in ('<script src=', '/api/', 'setInterval(')):
            raise ValueError('离线 HTML 数据或依赖异常')
        if 'window.MarketCharts' not in text or 'window.ThemeDesk' not in text or 'window.OpeningDesk' not in text:
            raise ValueError('看板脚本缺失')
        text = match[1]
    snap = json.loads(text)
    flags = snap['capture']
    if (snap['app'] != APP or snap['trade_date'] != day or snap['server_time'][:10] != day
            or flags['phase'] != phase or flags['simulation'] != simulation):
        raise ValueError('归档身份、日期或采集阶段不一致')
    if phase == 'close':
        if snap['server_time'][11:16] < '15:00':
            raise ValueError('收盘归档时间过早')
        if snap['analytics']['summary']['up'] != market.analytics(
                snap['sections'], day, snap['previous_date'])['summary']['up']:
            raise ValueError('涨停池和看板统计不一致')
    issues = list(dict.fromkeys(flags['issues'] + check_sections(snap, phase)))
    return {'status': 'partial' if issues else 'complete', 'date': day, 'path': str(path.resolve()),
            'details': issues, 'captured_at': snap['server_time'], 'simulation': simulation}


def run(phase, root, start, simulated=None):
    day = start.date().isoformat()
    simulation = simulated is not None
    clock = start.strftime('%H:%M')
    eligible = '10:30' <= clock < '11:30' if phase == 'morning' else clock >= '15:00'
    holidays = market.saved_holidays(start.year) if simulation else market.load_holidays()
    if not holidays:
        raise ValueError('年历待核验')
    if not eligible or market.expected_date(start, holidays) != day:
        return {'status': 'skipped', 'date': day, 'path': None, 'details': ['非交易日或不在指定采集时段']}
    if phase == 'morning':
        path = root / '盘中数据' / day / '10点30快照.json'
    else:
        path = root / '收盘数据' / day / '收盘看板.html'
    if not path.exists():
        raw = simulated if simulation else capture_once(start)
        at = start if simulation else market.now()
        if at.date() != start.date() or (phase == 'morning' and at.hour >= 12):
            raise ValueError('采集已跨时段，停止写入')
        snap = prepare(raw, phase, at, simulation)
        text = render(snap) if phase == 'close' else json.dumps(snap, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open('x', encoding='utf8') as stream:
                stream.write(text)
        except FileExistsError:
            pass
    return verify(path, day, phase, simulation)


def replay(phase, directory):
    """仅在隔离目录回放。早盘保留截至 10:30 的指数点，不带任何收盘价格或股池。"""
    root = directory.resolve()
    if root == market.ROOT or market.ROOT in root.parents:
        raise ValueError('模拟输出必须位于本项目以外')
    cached = market.read_json(market.CACHE / 'snapshot.json')
    day = cached['trade_date']
    if phase == 'morning':
        points = {}
        for row in cached['sections']['indices']['items']:
            if row['as_of'][:10] == day:
                points[row['symbol']] = [p for p in row['points'] if p['t'] <= 60 and p['time'] <= '10:30']
        at = datetime.fromisoformat(day + 'T10:30:00+08:00')
        cached = {'app': APP, 'trade_date': day, 'previous_date': market.previous_session(day),
                  'sections': {'indices': {'status': 'stale', 'date': day, 'replayed_points': points}}}
    else:
        at = datetime.fromisoformat(cached['completed_at'])
    return run(phase, root, at, simulated=cached)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--phase', choices=['morning', 'close'], required=True)
    parser.add_argument('--simulate', type=Path)
    args = parser.parse_args()
    try:
        result = replay(args.phase, args.simulate) if args.simulate else run(args.phase, market.ROOT, market.now())
    except Exception as exc:
        result = {'status': 'error', 'date': market.now().date().isoformat(), 'path': None,
                  'details': [type(exc).__name__ + ' ' + str(exc)[:170]]}
    print(json.dumps(result, ensure_ascii=False))
    return int(result['status'] == 'error')


if __name__ == '__main__':
    sys.exit(main())
