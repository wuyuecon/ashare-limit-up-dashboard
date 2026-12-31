"""首板观察的数据适配与统计。空值不填零；昨日全集与盘中行情分别保存。"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean, median
import copy
import json
import math
import re
import threading
import time
import uuid

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / 'workspace/cache'
TZ = timezone(timedelta(hours=8))
INDEX_CODES = ['sh000001', 'sz399001', 'sz399006', 'sh000300', 'sh000852', 'sz399106']
POOL_URL = 'https://push2ex.eastmoney.com/'


def now():
    return datetime.now(TZ)


def stamp():
    return now().isoformat(timespec='seconds')


def num(value):
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (ValueError, TypeError):
        return None


def ratio(a, b, scale=100):
    return a / b * scale if a is not None and b is not None and b > 0 else None


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False), encoding='utf-8')
    tmp.replace(path)


def read_json(path, default=None):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def expected_date(at, holidays):
    """盘前展示上次收盘；未知年度拒绝把工作日猜成交易日。"""
    if holidays.get('year') != at.year:
        return None
    def closed(day):
        return day.weekday() >= 5 or any(a <= day.isoformat() <= b for a,b in holidays['closed_ranges'])
    day = at.date()
    if at.strftime('%H:%M') < '09:25' or closed(day):
        day -= timedelta(days=1)
    while closed(day):
        day -= timedelta(days=1)
    return day.isoformat()


def saved_holidays(year):
    """优先读取本项目年历，跨年时只读同级行业看板核验过的年度文件。"""
    shared = ROOT.parent / '日内行业看板/workspace/data'
    for path in (ROOT / f'workspace/data/exchange_holidays_{year}.json',
                 ROOT / 'workspace/data/exchange_holidays.json',
                 shared / f'exchange_holidays_{year}.json', shared / 'exchange_holidays.json'):
        value = read_json(path, {})
        if value.get('year') == year and value.get('closed_ranges'):
            return value
    return {}


def previous_session(day):
    """旧日线可能缺少最近几个交易日，不能把缓存末日直接作为昨日。"""
    prior = datetime.fromisoformat(day).date() - timedelta(days=1)
    while True:
        holidays = saved_holidays(prior.year)
        if not holidays:
            raise ValueError('上一交易日所需休市日历尚未核验')
        if prior.weekday() < 5 and not any(
                start <= prior.isoformat() <= end for start, end in holidays['closed_ranges']):
            return prior.isoformat()
        prior -= timedelta(days=1)


def load_holidays():
    path = ROOT / f'workspace/data/exchange_holidays_{now().year}.json'
    value = saved_holidays(now().year)
    if value.get('year') == now().year:
        return value
    # 只在年度变化时核验官方日历。核验失败时在页面提示，不静默猜测。
    text = BeautifulSoup(get('https://www.sse.com.cn/disclosure/dealinstruc/closed/').text, 'html.parser').get_text(' ', strip=True)
    marker = re.search(rf'{now().year}\s*年休市安排', text)
    if not marker:
        raise ValueError('年度交易日历待核验')
    ranges = []
    for month,start,end_month,end in re.findall(r'(\d{1,2})月(\d{1,2})日[（(]星期.[）)]至(?:(\d{1,2})月)?(\d{1,2})日', text[marker.end():].split('相关公告')[0]):
        ranges.append([f'{now().year}-{int(month):02}-{int(start):02}', f'{now().year}-{int(end_month or month):02}-{int(end):02}'])
    if len(ranges) < 6:
        raise ValueError('年度休市安排解析不完整')
    value = {'year':now().year, 'closed_ranges':ranges, 'source':'上海证券交易所年度休市安排'}
    atomic_json(path, value)
    return value


def get(url, params=None):
    headers = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://quote.eastmoney.com/'}
    try:
        r = requests.get(url, params=params, headers=headers, timeout=(3, 7))
        r.raise_for_status()
    except requests.RequestException:
        with requests.Session() as s:
            s.trust_env = False
            r = s.get(url, params=params, headers=headers, timeout=(3, 7))
            r.raise_for_status()
    return r


def eligible(code, name):
    return bool(re.fullmatch(r'(?:600|601|603|605|000|001|002|003)\d{3}', str(code))) and not any(x in name.upper() for x in ('ST', '退', 'N', 'C'))


def hhmmss(value):
    s = str(value or '').zfill(6)
    return f'{s[:2]}:{s[2:4]}:{s[4:]}' if re.fullmatch(r'\d{6}', s) and s != '000000' else None


def normalize_pool(r):
    return {'code': r['c'], 'name': r['n'], 'industry': r.get('hybk') or '未分类',
            'price': ratio(num(r.get('p')), 1000, 1), 'pct': num(r.get('zdp')),
            'amount': num(r.get('amount')), 'float_cap': num(r.get('ltsz')), 'turnover': num(r.get('hs')),
            'height': num(r.get('lbc', r.get('ylbc'))), 'first': hhmmss(r.get('fbt', r.get('yfbt'))),
            'last': hhmmss(r.get('lbt')), 'seal_amount': num(r.get('fund')), 'breaks': num(r.get('zbc'))}


def fetch_pool(kind, day, *, historical=False):
    endpoints = {'up': 'getTopicZTPool', 'broken': 'getTopicZBPool', 'down': 'getTopicDTPool', 'previous': 'getYesterdayZTPool'}
    order = {'previous': 'zs:desc', 'down': 'fund:asc'}.get(kind, 'fbt:asc')
    # 仅昨日历史池有一次逆序重取机会。两次响应独立核验，不拼接残缺名单。
    orders = [order, 'fbt:desc'] if historical and kind == 'up' else [order]
    expected_count = None
    for sort in orders:
        data = get(POOL_URL + endpoints[kind], {
            'ut': '7eea3edcaed734bea9cbfc24409ed989', 'dpt': 'wz.ztzt',
            'Pageindex': 0, 'pagesize': 10000, 'sort': sort, 'date': day.replace('-', ''),
        }).json()
        d = data.get('data')
        if data.get('rc') != 0 or not isinstance(d, dict) or not isinstance(d.get('pool'), list):
            raise ValueError('股池尚未发布或接口异常')
        raw = d['pool']
        count = num(d.get('tc'))
        if expected_count is None:
            expected_count = count
        if count == expected_count == len(raw) and len({r['c'] for r in raw}) == len(raw):
            break
    else:
        raise ValueError('股池不完整或包含重复股票')
    rows = [normalize_pool(r) for r in raw if eligible(r['c'], r['n'])]
    if sort == 'fbt:desc':
        rows.sort(key=lambda row: row['first'] or '')
    if kind in ('up', 'previous') and any(r['height'] is None for r in rows):
        raise ValueError('股池缺少连续涨停天数')
    return {'items': rows, 'raw_count': len(raw), 'date': day, 'provider_query_date': d.get('qdate'),
            'retrieved_at': stamp(), 'as_of': None, 'source': '东方财富涨停专题（股池不提供行情秒级时间）'}


def parse_quotes(text):
    rows = {}
    for symbol, body in re.findall(r'v_(\w+)="([^"]*)"', text):
        f = body.split('~')
        if len(f) < 51 or not re.fullmatch(r'\d{14}', f[30]):
            continue
        p, previous = num(f[3]), num(f[4])
        if p is None or previous is None or previous <= 0 or p <= 0:
            continue
        at = datetime.strptime(f[30], '%Y%m%d%H%M%S').replace(tzinfo=TZ).isoformat()
        op, high, low = num(f[5]), num(f[33]), num(f[34])
        rows[symbol] = {'symbol': symbol, 'code': f[2], 'name': f[1], 'price': p, 'previous': previous,
                        'pct': num(f[32]), 'open_pct': (op / previous - 1) * 100 if op and op > 0 else None,
                        'high_pct': (high / previous - 1) * 100 if high and high > 0 else None,
                        'drawdown': (p / high - 1) * 100 if high and high > 0 else None,
                        'turnover': num(f[38]), 'amount': num(f[37]) * 10000 if num(f[37]) is not None else None,
                        'float_cap': num(f[44]) * 1e8 if num(f[44]) is not None else None,
                        'upper': num(f[47]), 'lower': num(f[48]), 'volume_ratio': num(f[49]),
                        'one_price': high == low == p and op == p, 'as_of': at}
    return rows


def fetch_quotes(symbols):
    rows = {}
    for i in range(0, len(symbols), 70):
        r = get('https://qt.gtimg.cn/q=' + ','.join(symbols[i:i + 70]))
        rows.update(parse_quotes(r.content.decode('gbk')))
    return rows


def symbol(code):
    return ('sh' if code.startswith('6') else 'sz') + code


def parse_minutes(payload, record):
    d = payload['data'][record['symbol']]['data']
    if str(d.get('date', '')).replace('-', '') != record['as_of'][:10].replace('-', ''):
        raise ValueError('指数分时日期与报价日期不一致')
    points = {}
    for line in d.get('data', []):
        parts = line.split()
        hm = parts[0].replace(':', '')
        if len(parts) < 2 or not re.fullmatch(r'\d{4}', hm):
            continue
        minute = int(hm[:2])*60 + int(hm[2:])
        if not (570 <= minute <= 690 or 780 <= minute <= 900):
            continue
        price = num(parts[1])
        if price is not None and price > 0:
            t = minute-570 if minute <= 690 else minute-780+120
            points[t] = {'t':t, 'v':(price/record['previous']-1)*100, 'time':hm[:2]+':'+hm[2:]}
    if not points:
        raise ValueError('指数真实分时未返回')
    return [points[t] for t in sorted(points)]


def index_minutes(record):
    path = CACHE/'index_minutes'/f"{record['as_of'][:10]}-{record['symbol']}.json"
    saved = read_json(path, {})
    if saved.get('previous') == record['previous'] and saved.get('points') and saved['points'][-1]['t'] == 240:
        return saved['points']
    payload = get('https://web.ifzq.gtimg.cn/appstock/app/minute/query', {'code':record['symbol']}).json()
    points = parse_minutes(payload, record)
    atomic_json(path, {'points':points, 'previous':record['previous'], 'retrieved_at':stamp()})
    return points


def fetch_indices():
    records = fetch_quotes(INDEX_CODES)
    if len(records) != len(INDEX_CODES):
        raise ValueError('指数行情未完整返回')
    items = [records[c] for c in INDEX_CODES[:-1]]
    with ThreadPoolExecutor(max_workers=3) as ex:
        jobs = {ex.submit(index_minutes,r):r for r in items}
        for task in as_completed(jobs):
            record = jobs[task]
            try:
                record['points'] = task.result()
            except Exception as exc:
                record.update(points=[], minute_error=str(exc)[:100])
    a, b = records['sh000001'], records['sz399106']
    amount = a['amount'] + b['amount'] if a['amount'] is not None and b['amount'] is not None and a['as_of'][:10] == b['as_of'][:10] else None
    return {'items': items, 'amount': amount, 'date': a['as_of'][:10], 'as_of': min(r['as_of'] for r in items), 'retrieved_at': stamp(), 'source': '腾讯公开行情；沪市+深市成交额'}


def fetch_calendar():
    d = get('https://web.ifzq.gtimg.cn/appstock/app/fqkline/get', {'param': 'sh000001,day,,,60,qfq'}).json()['data']['sh000001']
    days = sorted({r[0] for r in d.get('day', d.get('qfqday', [])) if re.fullmatch(r'\d{4}-\d{2}-\d{2}', r[0]) and r[0] <= now().date().isoformat()})
    if len(days) < 2:
        raise ValueError('交易日序列不足')
    return days


def fetch_breadth():
    # 优先复用同日、同口径的实测资料，不能把盘中宽度作为收盘宽度。
    shared = shared_breadth(now())
    if shared:
        return shared
    soup = BeautifulSoup(get('https://legulegu.com/stockdata/market-activity').text, 'html.parser')
    node = soup.select_one('.ma-meta-line, .market-activity-time, .market-activity-meta')
    found = re.search(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}', node.get_text(' ', strip=True) if node else '')
    if not found:
        raise ValueError('市场宽度缺少原始统计时间')
    pairs = {}
    for row in soup.select('table tr'):
        cells = [c.get_text(' ', strip=True).replace(',', '') for c in row.find_all(['td', 'th'])]
        pairs.update({cells[i]: cells[i+1] for i in range(0, len(cells)-1, 2)})
    for card in soup.select('.ma-metric-card'):
        label, count = card.select_one('.ma-metric-label'), card.select_one('.ma-metric-value')
        if label and count:
            pairs[label.get_text(strip=True)] = count.get_text(strip=True).replace(',', '')
    values = {k: num(pairs.get(label)) for k, label in [('up', '上涨'), ('down', '下跌'), ('flat', '平盘')]}
    chart = soup.select_one('script#marketActivityChartData')
    if chart:
        stats = json.loads(chart.get_text(strip=True))
        for key, field in [('up', 'totalUp'), ('down', 'totalDown'), ('flat', 'priceStop')]:
            observed = num(stats.get(field))
            if observed is not None:
                if values[key] is not None and values[key] != observed:
                    raise ValueError('涨跌家数与图表数据不一致')
                values[key] = observed
    if values['up'] is None or values['down'] is None or values['up'] + values['down'] < 100:
        raise ValueError('市场宽度不完整')
    at = datetime.strptime(found[0], '%Y-%m-%d %H:%M:%S').replace(tzinfo=TZ).isoformat()
    return dict(values, as_of=at, date=at[:10], retrieved_at=stamp(), source='乐咕乐股 · 沪深A股全市场（含非主板）')


def shared_breadth(at):
    path = ROOT.parent / '日内行业看板/workspace/data/breadth_history.json'
    day = at.date().isoformat()
    for row in reversed(read_json(path, {}).get('items', [])):
        observed = row.get('observed_at') or row.get('as_of') or ''
        if row.get('date') != day or not observed.startswith(day + 'T'):
            continue
        if at.hour >= 15 and (observed[11:16] < '15:00' or row.get('provisional')):
            continue
        if not 0 <= (at - datetime.fromisoformat(observed)).total_seconds() <= (86400 if at.hour >= 15 else 180):
            continue
        if all(num(row.get(key)) is not None for key in ('up', 'down', 'flat')):
            return dict(row, as_of=observed, retrieved_at=stamp(), source='行业看板同日宽度 · ' + row.get('source', ''))
    return None


def fetch_industries():
    inventory_path = CACHE / 'industry_inventory.json'
    saved = read_json(inventory_path, {})
    inventory = saved.get('items') if saved.get('date') == now().date().isoformat() else None
    if not inventory:
        soup = BeautifulSoup(get('https://data.eastmoney.com/bkzj/hy.html').text, 'html.parser')
        popup = soup.select_one('.bkselectorpop')
        labels = [li.get_text(strip=True) for li in popup.select('.pop_slider li')]
        pane = popup.select('.pop-cont')[labels.index('行业')]
        inventory = {re.search(r'(BK\d+)', a['href'])[1]: a.get_text(strip=True) for a in pane.select('a[href]') if re.fullmatch(r'/bkzj/BK\d+\.html', a['href'])}
        if len(inventory) < 20:
            raise ValueError('行业目录未完整返回')
        atomic_json(inventory_path, {'items': inventory, 'date': now().date().isoformat()})
    items = []
    codes = sorted(inventory)
    for i in range(0, len(codes), 80):
        d = get('https://push2.eastmoney.com/api/qt/ulist.np/get', {'secids': ','.join('90.' + c for c in codes[i:i+80]),
                    'fltt': 2, 'invt': 2, 'fields': 'f12,f14,f3,f104,f105,f124', 'ut': 'bd1d9ddb04089700cf9c27f6f7426281'}).json().get('data') or {}
        rows = d.get('diff') or []
        if isinstance(rows, dict):
            rows = list(rows.values())
        for r in rows:
            if num(r.get('f124')) and num(r.get('f3')) is not None:
                at = datetime.fromtimestamp(r['f124'], TZ).isoformat()
                items.append({'code': r['f12'], 'name': r['f14'], 'pct': num(r['f3']), 'up': num(r.get('f104')), 'down': num(r.get('f105')), 'as_of': at})
    if len(items) != len(codes):
        raise ValueError('行业报价未完整返回')
    at = min(r['as_of'] for r in items)
    return {'items': items, 'date': at[:10], 'as_of': at, 'retrieved_at': stamp(), 'source': '东方财富行业指数（全部成份，非仅主板）'}


def usable(section, day):
    return bool(section and section.get('date') == day and section.get('status') == 'ok')


def analytics(sections, day, previous_day):
    previous = sections.get('previous', {})
    cohort_ok = previous.get('date') == previous_day and previous.get('status') == 'ok'
    yesterday = previous['items'] if cohort_ok else []
    firsts = [r for r in yesterday if r['height'] == 1]
    up_ok, broken_ok = usable(sections.get('up'), day), usable(sections.get('broken'), day)
    ups = sections['up']['items'] if up_ok else []
    breaks = sections['broken']['items'] if broken_ok else []
    up_map, broken_map = {r['code']: r for r in ups}, {r['code']: r for r in breaks}
    quote_section = sections.get('quotes', {})
    quotes = quote_section.get('items', {}) if usable(quote_section, day) else {}
    candidates = []
    for r in firsts:
        q = quotes.get(r['code'])
        if q and q['as_of'][:10] != day:
            q = None
        current = up_map.get(r['code'])
        state = '已封二板' if current and current['height'] == 2 else ('涨停口径冲突' if current else ('触板未封' if r['code'] in broken_map else ('未封板' if up_ok and q else '待核验')))
        flags = []
        if q:
            if q['pct'] is not None and q['pct'] <= -5:
                flags.append('跌幅≥5%')
            if q['drawdown'] is not None and q['drawdown'] <= -5:
                flags.append('回撤≥5%')
            if q['one_price'] and current:
                flags.append('一字·成交受限')
            if q['open_pct'] is not None and q['open_pct'] < 0:
                flags.append('低开')
        else:
            flags.append('行情缺测/过期')
        if r['breaks'] is not None and r['breaks'] >= 3:
            flags.append('昨日多次炸板')
        candidates.append(dict(r, yesterday=copy.deepcopy(r), quote=q, current=current, state=state, flags=flags))
    valid = [r['quote'] for r in candidates if r['quote'] and r['quote']['pct'] is not None]
    opens = [q['open_pct'] for q in valid if q['open_pct'] is not None]
    pcts = [q['pct'] for q in valid]
    promoted = [r for r in candidates if r['state'] == '已封二板']
    nonsealed = [r['quote']['pct'] for r in candidates if r['quote'] and r['quote']['pct'] is not None and r['code'] not in up_map] if up_ok else []
    summary = {'total': len(firsts), 'quoted': len(valid), 'missing': len(firsts)-len(valid),
               'promoted': len(promoted) if up_ok else None, 'promotion_rate': ratio(len(promoted), len(firsts)) if up_ok else None,
               'mean_pct': mean(pcts) if pcts else None, 'median_pct': median(pcts) if pcts else None,
               'mean_open': mean(opens) if opens else None, 'open_count': len(opens),
               'red': sum(p > 0 for p in pcts) if pcts else None, 'deep_loss': sum(p <= -5 for p in pcts) if pcts else None,
               'nonsealed_mean': mean(nonsealed) if nonsealed else None, 'nonsealed_count': len(nonsealed),
               'up': len(ups) if up_ok else None, 'broken': len(breaks) if broken_ok else None,
               'break_rate': ratio(len(breaks), len({r['code'] for r in ups+breaks})) if up_ok and broken_ok else None,
               'down': len(sections['down']['items']) if usable(sections.get('down'), day) else None,
               'height': max([r['height'] for r in ups], default=0) if up_ok else None,
               'today_first': sum(r['height'] == 1 for r in ups) if up_ok else None}
    ladder = [{'height': height, 'items': [r for r in ups if r['height'] == height]} for height in sorted({r['height'] for r in ups}, reverse=True)]
    industries = {r['name']: r for r in sections.get('industries', {}).get('items', [])} if usable(sections.get('industries'), day) else {}
    sectors = []
    names = {r['industry'] for r in ups+firsts+breaks}
    for name in names:
        u, b, c = [r for r in ups if r['industry'] == name], [r for r in breaks if r['industry'] == name], [r for r in candidates if r['industry'] == name]
        values = [r['quote']['pct'] for r in c if r['quote'] and r['quote']['pct'] is not None]
        industry_quote = industries.get(name)
        # 涨停专题把部分行业名称截为4个字；仅在唯一前缀命中时关联完整目录。
        if not industry_quote and len(name) == 4:
            matches = [r for n,r in industries.items() if n.startswith(name)]
            if len(matches) == 1:
                industry_quote = matches[0]
        sectors.append({'name': name, 'up': len(u) if up_ok else None, 'first': sum(r['height'] == 1 for r in u) if up_ok else None,
                        'broken': len(b) if broken_ok else None, 'height': max([r['height'] for r in u], default=0) if up_ok else None,
                        'yesterday': len(c), 'promoted': sum(r['state'] == '已封二板' for r in c) if up_ok else None,
                        'mean_pct': mean(values) if values else None, 'quoted': len(values), 'quote': industry_quote})
    sectors.sort(key=lambda r: (-(r['up'] or 0), -(r['promoted'] or 0), -r['yesterday'], r['name']))
    if not cohort_ok:
        for key in ('total','quoted','missing','promoted','promotion_rate','mean_pct','median_pct','mean_open','open_count','red','deep_loss','nonsealed_mean','nonsealed_count'):
            summary[key] = None
        for sector in sectors:
            for key in ('yesterday','promoted','quoted'):
                sector[key] = None
    result = {'available': cohort_ok, 'reason': None if cohort_ok else '昨日首板全集尚未核验，暂不计算晋级率', 'summary': summary, 'candidates': candidates, 'sectors': sectors, 'ladder': ladder,
            'today_firsts': [r for r in ups if r['height'] == 1], 'pool_ok': up_ok, 'broken_ok': broken_ok}
    from theme_data import summarize
    result['themes'] = summarize(sections, result, day)
    return result


class Store:
    def __init__(self):
        self.lock, self.refresh_lock = threading.RLock(), threading.Lock()
        self.state = read_json(CACHE / 'snapshot.json', {'sections': {}})
        self.state.update(app='limit-up-local-v1', refreshing=False, refresh_seconds=60)
        for s in self.state['sections'].values():
            s['status'] = 'cached'
        self.last_manual = 0
        history_path = ROOT/'workspace/data/breadth_history.json'
        self.history = read_json(history_path)
        if self.history is None:
            # 可选的本地历史来源。单独安装时从空白窗口开始积累。
            self.history = read_json(ROOT.parent/'日内行业看板/workspace/data/breadth_history.json')
            if self.history is None:
                self.history = {'items': [], 'calendar': []}
            else:
                self.history['import_note'] = '首次只读引入日内行业看板真实市场宽度归档'
            atomic_json(history_path, self.history)

    def put(self, name, fn):
        try:
            value = fn()
            value['status'] = 'ok'
            with self.lock:
                self.state['sections'][name] = value
        except Exception as exc:
            with self.lock:
                old = self.state['sections'].get(name, {})
                old.update(status='stale' if old else 'unavailable', error=str(exc)[:160], failed_at=stamp())
                self.state['sections'][name] = old

    def yesterday(self, day, previous_day):
        path = CACHE / 'pools' / (previous_day + '.json')
        prior = read_json(path)
        if prior and prior.get('verified_for') == day:
            return prior
        history = fetch_pool('up', previous_day, historical=True)
        reference = fetch_pool('previous', day)
        left = {(r['code'], r['height']) for r in history['items']}
        right = {(r['code'], r['height']) for r in reference['items']}
        if left != right:
            raise ValueError('昨日涨停池与历史收盘池不一致，等待核验')
        history.update(verified_for=day, verification='历史涨停池与昨日涨停池代码、连板数一致')
        atomic_json(path, history)
        return history

    def refresh(self):
        if not self.refresh_lock.acquire(blocking=False):
            return False
        try:
            with self.lock:
                self.state.update(refreshing=True, attempted_at=stamp())
            with ThreadPoolExecutor(max_workers=3) as ex:
                jobs = [ex.submit(self.put, 'indices', fetch_indices), ex.submit(self.put, 'breadth', fetch_breadth)]
                calendar = ex.submit(fetch_calendar)
                for j in jobs:
                    j.result()
                try:
                    days = calendar.result()
                    atomic_json(CACHE / 'calendar.json', {'days': days, 'retrieved_at': stamp()})
                except Exception:
                    days = read_json(CACHE / 'calendar.json', {}).get('days', [])
            index = self.state['sections'].get('indices', {})
            index_day = index.get('date')
            target = expected_date(now(), load_holidays())
            if not target:
                raise ValueError('年度交易日历待核验')
            if index.get('status') != 'ok' or not index_day:
                raise ValueError('无法确认行情交易日，保留旧快照并暂停跨日期计算')
            # 9:25前继续展示上一交易日，不把盘前零成交当作今日反馈。
            day = index_day
            if day == now().date().isoformat() and now().strftime('%H:%M') < '09:25':
                day = previous_session(day)
            if day != target:
                raise ValueError(f'指数数据日期{day}，应为{target}；保留历史快照，等待当日行情')
            previous_day = previous_session(day)
            days = sorted(set(days) | {previous_day, day})
            with self.lock:
                self.state.update(trade_date=day, previous_date=previous_day, error=None)
            jobs = {'previous': lambda: self.yesterday(day, previous_day), 'up': lambda: fetch_pool('up', day),
                    'broken': lambda: fetch_pool('broken', day), 'down': lambda: fetch_pool('down', day), 'industries': fetch_industries}
            # 已确认的当日收盘报价不因后续一次请求失败而消失；保留原时间。
            closed = day < now().date().isoformat() or now().strftime('%H:%M') >= '15:00'
            if closed:
                for name in list(jobs):
                    old = self.state['sections'].get(name, {})
                    at = old.get('as_of') or old.get('retrieved_at')
                    if name != 'previous' and old.get('date') == day and at and at[:10] == day and at[11:16] >= '15:00' and 'items' in old:
                        old.update(status='ok', cached_close=True)
                        old.pop('error', None)
                        del jobs[name]
            with ThreadPoolExecutor(max_workers=5) as ex:
                list(ex.map(lambda kv: self.put(*kv), jobs.items()))
            prior = self.state['sections'].get('previous', {})
            if prior.get('date') == previous_day and prior.get('status') == 'ok':
                def candidates():
                    codes = [r['code'] for r in prior['items'] if r['height'] == 1]
                    raw = fetch_quotes([symbol(c) for c in codes])
                    records = {}
                    for q in raw.values():
                        age = (now()-datetime.fromisoformat(q['as_of'])).total_seconds()
                        hm = now().strftime('%H:%M')
                        stale = day == now().date().isoformat() and ('09:30' <= hm <= '11:30' or '13:00' <= hm <= '15:00') and age > 180
                        if q['as_of'][:10] == day and not stale:
                            records[q['code']] = q
                    if codes and not records:
                        raise ValueError('昨日首板行情全部缺测或交易日期不符')
                    return {'items': records, 'date': day, 'as_of': min((q['as_of'] for q in records.values()), default=None),
                            'retrieved_at': stamp(), 'source': '腾讯公开个股行情', 'requested': len(codes)}
                self.put('quotes', candidates)
            from theme_data import fetch_memberships, fetch_quotes as fetch_theme_quotes
            theme_codes = set()
            for name in ('previous','up','broken'):
                section = self.state['sections'].get(name,{})
                expected = previous_day if name == 'previous' else day
                if usable(section, expected):
                    theme_codes.update(r['code'] for r in section['items'] if name != 'previous' or r['height']==1)
            with ThreadPoolExecutor(max_workers=2) as ex:
                tasks=[ex.submit(self.put,'theme_memberships',lambda:fetch_memberships(theme_codes,day))]
                old=self.state['sections'].get('theme_quotes',{})
                if closed and old.get('date')==day and old.get('as_of','')[11:16]>='15:00' and old.get('items'):
                    old.update(status='ok',cached_close=True)
                else:
                    tasks.append(ex.submit(self.put,'theme_quotes',fetch_theme_quotes))
                for task in tasks:
                    task.result()
            with self.lock:
                self.state.update(completed_at=stamp(), refreshing=False)
                records = {r['date']:r for r in self.history.get('items', [])}
                breadth = self.state['sections'].get('breadth', {})
                if usable(breadth, day):
                    row = dict(breadth, observed_at=breadth['as_of'], provisional=breadth['as_of'][11:16]<'15:00')
                    if row['date'] not in records or row['observed_at'] >= records[row['date']].get('observed_at', ''):
                        records[row['date']] = row
                self.history.update(items=[records[k] for k in sorted(records)][-100:], calendar=days)
                atomic_json(ROOT/'workspace/data/breadth_history.json', self.history)
                atomic_json(CACHE / 'snapshot.json', self.state)
                from opening_data import save_opening_frame
                save_opening_frame(self.state, now(), CACHE)
            return True
        except Exception as exc:
            with self.lock:
                self.state['error'] = str(exc)[:200]
            return False
        finally:
            with self.lock:
                self.state['refreshing'] = False
            self.refresh_lock.release()

    def snapshot(self):
        with self.lock:
            result = copy.deepcopy(self.state)
        day, previous = result.get('trade_date'), result.get('previous_date')
        hm = now().strftime('%H:%M')
        phase = '盘中' if day == now().date().isoformat() and ('09:30' <= hm <= '11:30' or '13:00' <= hm <= '15:00') else ('午间休市' if day == now().date().isoformat() and '11:30' < hm < '13:00' else ('集合竞价' if day == now().date().isoformat() and '09:25' <= hm < '09:30' else '最近交易日快照'))
        # 请求失败或后台停滞时，旧数据仅作参照，不继续产生实时指标。
        for name, section in result['sections'].items():
            if name not in ('previous','theme_memberships') and section.get('status') == 'ok' and phase in ('盘中', '集合竞价'):
                at = section.get('as_of') or section.get('retrieved_at')
                if not at or (now()-datetime.fromisoformat(at)).total_seconds() > 180:
                    section['status'] = 'stale'
            if name != 'previous' and section.get('date') != day:
                section['status'] = 'stale'
        target = expected_date(now(), saved_holidays(now().year))
        if not target or target != day:
            result['error'] = f'应展示交易日 {target or "待核验"}；当前快照 {day or "未取得"}，暂停统计'
            for section in result['sections'].values():
                section['status'] = 'stale'
        result.update(server_time=stamp(), phase=phase, analytics=analytics(result['sections'], day, previous))
        from opening_data import opening_view, breadth_window
        result['breadth_history'] = breadth_window(self.history, day)
        result['opening'] = opening_view(result, now(), CACHE)
        return result


if __name__ == '__main__':
    store = Store()
    store.refresh()
    s = store.snapshot()
    print(json.dumps({'trade_date': s.get('trade_date'), 'previous_date': s.get('previous_date'), 'error': s.get('error'),
                      'sections': {k: {x:v.get(x) for x in ['status','date','as_of','error']} for k,v in s['sections'].items()},
                      'summary': s['analytics'].get('summary')}, ensure_ascii=True, indent=2))
