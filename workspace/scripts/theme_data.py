"""题材归属、行情与首板反馈；多重归属不相加，缺测不作零。"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from statistics import mean, median
import re
from bs4 import BeautifulSoup

# 与行业看板保持相同的产业题材范围，排除交易属性、选股组合与风格标签。
EXCLUDED = ('昨日','融资融券','沪股通','深股通','MSCI','富时','标普','标准普尔','ST股','ST板块','转债','AH股','AB股','B股','沪深300','上证','深成','深证100','创业成份','创业板综','央视50','中证','大盘','小盘','中盘','微盘','价值股','成长股','权重股','市净率','股权分散','股权集中','行业龙头','题材股','周期股','风格','次新股','近期','历史新高','百日新高','最近多板','重仓','新进','减仓','增仓','预增','预减','预盈','预亏','首亏','扭亏','破发','破增发','破净','低价股','高价股','百元股','密集调研','证金持股','股权激励','大基金持股','反转股','超跌股','趋势股','高换手','高振幅','东方财富热股','金股','茅指数','宁组合','红利股','IPO受益','贬值受益','股权转让')
EXCLUDED += ('连续亏损','市盈率','养老金','外资背景')


def allowed(name):
    return not any(term in name for term in EXCLUDED)


def parse_inventory(html):
    popup = BeautifulSoup(html, 'html.parser').select_one('.bkselectorpop')
    if popup is None:
        raise ValueError('概念目录缺失')
    labels = [x.get_text(strip=True) for x in popup.select('.pop_slider li')]
    pane = popup.select('.pop-cont')[labels.index('概念')]
    items = {}
    for a in pane.select('a[href]'):
        match = re.fullmatch(r'/bkzj/(BK\d+)\.html', a['href'])
        name = a.get_text(strip=True)
        if match and allowed(name):
            items[match[1]] = name
    if len(items) < 10:
        raise ValueError('概念目录不完整')
    return items


def inventory():
    from market_data import CACHE, now, read_json, atomic_json, get, stamp
    path = CACHE/'themes/inventory.json'
    old = read_json(path, {})
    if old.get('date') == now().date().isoformat():
        return {c:n for c,n in old['items'].items() if allowed(n)}
    response = get('https://data.eastmoney.com/bkzj/gn.html')
    response.encoding = 'utf-8'
    items = parse_inventory(response.text)
    atomic_json(path, {'date':now().date().isoformat(), 'items':items, 'retrieved_at':stamp()})
    return items


def parse_memberships(rows, codes, catalog):
    """只按概念目录中已验证代码关联；缺失股票不冒充无题材。"""
    result = {}
    for r in rows:
        stock = r.get('SECURITY_CODE')
        if stock not in codes:
            continue
        result.setdefault(stock, {})
        board = r.get('NEW_BOARD_CODE') or 'BK'+str(r.get('BOARD_CODE', '')).zfill(4)
        if board in catalog:
            result[stock][board] = {'code':board, 'name':catalog[board], 'reason':r.get('SELECTED_BOARD_REASON') or ''}
    return {c:list(v.values()) for c,v in result.items()}


def fetch_memberships(codes, day):
    from market_data import CACHE, read_json, atomic_json, get, stamp
    catalog = inventory()
    path = CACHE/'themes'/f'membership_{day}.json'
    saved = read_json(path, {'items':{}})
    missing = sorted(set(codes)-set(saved['items']))
    errors = []
    def batch(chunk):
        rows, page = [], 1
        while True:
            response = get('https://datacenter-web.eastmoney.com/api/data/v1/get', {
                'reportName':'RPT_F10_CORETHEME_BOARDTYPE', 'columns':'ALL',
                'filter':'(SECURITY_CODE in ('+','.join('"'+c+'"' for c in chunk)+'))',
                'source':'WEB','client':'WEB','pageSize':500,'pageNumber':page})
            response.encoding = 'utf-8'
            payload = response.json()
            data = payload.get('result')
            if not payload.get('success') or not data or not isinstance(data.get('data'),list):
                raise ValueError('题材归属未完整返回')
            rows.extend(data['data'])
            if page >= int(data.get('pages') or 1):
                break
            page += 1
            if page > 20:
                raise ValueError('题材归属分页异常')
        at = stamp()
        return {c:{'themes':v, 'retrieved_at':at} for c,v in parse_memberships(rows,chunk,catalog).items()}
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(batch,missing[i:i+25]) for i in range(0,len(missing),25)]
        for future in as_completed(futures):
            try:
                saved['items'].update(future.result())
            except Exception as exc:
                errors.append(str(exc)[:100])
    saved.update(date=day, retrieved_at=stamp(), requested=len(codes), source='东方财富F10个股概念归属；按日首次获取留存', errors=errors)
    atomic_json(path,saved)
    return saved


def fetch_quotes():
    from market_data import get, num, stamp, TZ
    catalog = inventory()
    codes = sorted(catalog)
    def batch(chunk):
        response = get('https://push2.eastmoney.com/api/qt/ulist.np/get', {
            'secids':','.join('90.'+c for c in chunk),'fltt':2,'invt':2,
            'fields':'f12,f14,f3,f104,f105,f124','ut':'bd1d9ddb04089700cf9c27f6f7426281'})
        response.encoding='utf-8'
        rows = (response.json().get('data') or {}).get('diff') or []
        if isinstance(rows,dict):
            rows=list(rows.values())
        if {r.get('f12') for r in rows} != set(chunk):
            raise ValueError('概念行情未完整返回')
        return [{'code':r['f12'],'name':catalog[r['f12']], 'pct':num(r.get('f3')),
                 'up':num(r.get('f104')),'down':num(r.get('f105')),
                 'as_of':datetime.fromtimestamp(r['f124'],TZ).isoformat()} for r in rows if num(r.get('f124'))]
    def page(number):
        response = get('https://push2.eastmoney.com/api/qt/clist/get', {
            'pn':number,'pz':100,'po':0,'np':1,'fltt':2,'invt':2,'fid':'f12',
            'fs':'m:90+t:3+f:!50','fields':'f12,f14,f3,f104,f105,f124'})
        response.encoding='utf-8'
        d=response.json().get('data') or {}
        if not isinstance(d.get('diff'),list) or not d.get('total'):
            raise ValueError('概念列表缺失')
        return d
    try:
        first=page(1)
        with ThreadPoolExecutor(max_workers=3) as pool:
            pages=[first,*pool.map(page,range(2,(first['total']+99)//100+1))]
        raw=[r for p in pages for r in p['diff']]
        if any(p['total']!=first['total'] for p in pages) or len({r['f12'] for r in raw})!=first['total']:
            raise ValueError('概念列表分页不完整')
        rows={r['f12']:r for r in raw}
        if not set(codes)<=rows.keys():
            raise ValueError('概念列表与目录未一致')
        items=[{'code':c,'name':catalog[c],'pct':num(rows[c].get('f3')),
                'up':num(rows[c].get('f104')),'down':num(rows[c].get('f105')),
                'as_of':datetime.fromtimestamp(rows[c]['f124'],TZ).isoformat()} for c in codes if num(rows[c].get('f124'))]
    except Exception:
        with ThreadPoolExecutor(max_workers=3) as pool:
            items = [r for group in pool.map(batch,[codes[i:i+80] for i in range(0,len(codes),80)]) for r in group]
    if len(items)!=len(codes):
        raise ValueError('概念行情时间缺失')
    at=min(r['as_of'] for r in items)
    return {'items':items,'date':at[:10],'as_of':at,'retrieved_at':stamp(),'source':'东方财富概念指数；全成份口径，过滤交易属性与风格标签'}


def summarize(sections, base, day):
    from market_data import usable, ratio
    member_section = sections.get('theme_memberships',{})
    members = member_section.get('items',{}) if usable(member_section,day) else {}
    quote_section = sections.get('theme_quotes',{})
    quotes = {q['code']:q for q in quote_section.get('items',[]) if q.get('as_of','')[:10]==day and allowed(q['name'])} if usable(quote_section,day) else {}
    prior = base['candidates']
    ups = sections['up']['items'] if base['pool_ok'] else []
    broken = sections['broken']['items'] if base['broken_ok'] else []
    covered = lambda rows:all(r['code'] in members for r in rows)
    prior_ok = base['available'] and covered(prior)
    up_ok = base['pool_ok'] and covered(ups)
    broken_ok = base['broken_ok'] and covered(broken)
    ids={c:{t['code'] for t in r['themes'] if allowed(t['name'])} for c,r in members.items()}
    names={t['code']:t['name'] for r in members.values() for t in r['themes'] if allowed(t['name'])}
    names.update({c:q['name'] for c,q in quotes.items()})
    result=[]
    for code,name in names.items():
        group=lambda rows:[r for r in rows if code in ids.get(r['code'],set())]
        p,u,b=group(prior),group(ups),group(broken)
        prices=[r['quote']['pct'] for r in p if r.get('quote') and r['quote'].get('pct') is not None]
        winners=sum(r['state']=='已封二板' for r in p)
        q=quotes.get(code)
        up_codes={r['code'] for r in u}
        broken_codes={r['code'] for r in b}-up_codes
        result.append({'code':code,'name':name,'quote':q,
            'breadth':ratio(q.get('up'),q.get('up')+q.get('down')) if q and q.get('up') is not None and q.get('down') is not None else None,
            'up':len(u) if up_ok else None,'first':sum(r['height']==1 for r in u) if up_ok else None,
            'height':max((r['height'] for r in u),default=0) if up_ok else None,
            'broken':len(broken_codes) if broken_ok and up_ok else None,
            'seal_rate':ratio(len(u),len(up_codes|broken_codes)) if up_ok and broken_ok else None,
            'yesterday':len(p) if prior_ok else None,'promoted':winners if prior_ok and up_ok else None,
            'promotion_rate':ratio(winners,len(p)) if prior_ok and up_ok else None,
            'quoted':len(prices), 'median_pct':median(prices) if prices else None,
            'mean_pct':mean(prices) if prices else None,'deep_loss':sum(v<=-5 for v in prices) if prices else None,
            'candidate_codes':[r['code'] for r in p],
            'first_codes':[r['code'] for r in u if r['height']==1],
            'leaders':[{'code':r['code'],'name':r['name'],'height':r['height']} for r in sorted(u,key=lambda r:(-r['height'],r['code']))[:4]]})
    requested={r['code'] for r in prior+ups+broken}
    return {'items':result,'memberships':{c:sorted(v) for c,v in ids.items()},
            'coverage':{'mapped':len(requested&members.keys()),'requested':len(requested),'missing':sorted(requested-members.keys()),
                        'prior_complete':prior_ok,'up_complete':up_ok,'broken_complete':broken_ok},
            'quote_time':quote_section.get('as_of') if quotes else None,
            'membership_time':member_section.get('retrieved_at'), 'source':'东方财富概念归属；概念标签并非当日涨停原因'}
