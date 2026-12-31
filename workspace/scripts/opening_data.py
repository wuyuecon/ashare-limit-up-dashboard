"""开盘时点归档：只记录实际看见的数据，盘后不补造早盘环境。"""
from datetime import datetime
import copy


def breadth_window(history, day):
    records = {r['date']:r for r in history.get('items', []) if r['date'] <= (day or '')}
    calendar = sorted(set(history.get('calendar', []) + list(records)))
    rows = []
    for date in [d for d in calendar if d <= (day or '')][-30:]:
        row = records.get(date)
        # 过去日期没有收盘统计就保留缺测，不能把当时盘中数当成收盘。
        if row and date != day and (row.get('provisional') or (row.get('observed_at') or row.get('as_of') or '')[11:16] < '15:00'):
            row = None
        rows.append(copy.deepcopy(row) if row else {'date':date, 'up':None, 'down':None, 'flat':None})
    return {'items':rows, 'missing':sum(r.get('up') is None or r.get('down') is None for r in rows), 'scope':'沪深A股'}


def in_opening_window(at):
    return '09:25' <= at.strftime('%H:%M') <= '09:35'


def build_opening_frame(state, at):
    from market_data import analytics
    day = at.date().isoformat()
    if not in_opening_window(at) or state.get('trade_date') != day:
        return None
    sections = copy.deepcopy(state.get('sections', {}))
    for name,s in sections.items():
        if name == 'previous':
            continue
        if name == 'theme_memberships':
            # 归属是当日留存的静态资料；仅保留这个时点之前已获取的条目。
            s['items'] = {c:r for c,r in s.get('items',{}).items() if r.get('retrieved_at') and
                          datetime.fromisoformat(r['retrieved_at']) <= at}
            continue
        source_at = s.get('as_of') or s.get('retrieved_at')
        valid = False
        if source_at:
            observed = datetime.fromisoformat(source_at)
            valid = observed.date() == at.date() and in_opening_window(observed) and 0 <= (at-observed).total_seconds() <= 180
        if not valid:
            s['status'] = 'stale'
    quotes = sections.get('quotes', {})
    quotes['items'] = {c:q for c,q in quotes.get('items', {}).items() if q.get('as_of') and
                       0 <= (at-datetime.fromisoformat(q['as_of'])).total_seconds() <= 180 and
                       in_opening_window(datetime.fromisoformat(q['as_of']))}
    theme_quotes = sections.get('theme_quotes', {})
    theme_quotes['items'] = [q for q in theme_quotes.get('items', []) if q.get('as_of') and
                            0 <= (at-datetime.fromisoformat(q['as_of'])).total_seconds() <= 180 and
                            in_opening_window(datetime.fromisoformat(q['as_of']))]
    data = analytics(sections, day, state.get('previous_date'))
    if not data['available'] or not quotes.get('items') or quotes.get('status') != 'ok':
        return None
    return {'captured_at':at.isoformat(timespec='seconds'), 'trade_date':day, 'previous_date':state.get('previous_date'),
            'analytics':data, 'breadth':sections.get('breadth', {}),
            'indices':{k:v for k,v in sections.get('indices', {}).items() if k != 'items'},
            'source_times':{k:{key:v.get(key) for key in ('status','as_of','retrieved_at','date')} for k,v in sections.items()}}


def save_opening_frame(state, at, cache):
    from market_data import read_json, atomic_json
    frame = build_opening_frame(state, at)
    if frame is None:
        return
    path = cache/'opening'/f'{frame["trade_date"]}.json'
    archive = read_json(path, {'date':frame['trade_date'], 'frames':{}})
    # 同一分钟保留首次实际获取结果，避免盘后覆盖。
    archive['frames'].setdefault(at.strftime('%H:%M'), frame)
    atomic_json(path, archive)


def opening_view(state, at, cache):
    from market_data import read_json
    day = state.get('trade_date')
    archive = read_json(cache/'opening'/f'{day}.json', {'frames':{}}) if day else {'frames':{}}
    frames = [v for _,v in sorted(archive['frames'].items())]
    current = build_opening_frame(state, at)
    return {'frames':frames, 'live':current, 'window':'09:25–09:35',
            'archive_available':bool(frames), 'live_available':bool(current),
            'note':'只记录服务实际运行时取得的开盘快照。盘后开盘价可核对，但不能补造当时的板块、宽度与封板状态。'}
