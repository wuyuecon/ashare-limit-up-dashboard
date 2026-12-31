from datetime import datetime
from unittest.mock import patch
import unittest

from market_data import TZ, parse_minutes
from opening_data import build_opening_frame, breadth_window
from test_market_data import fixture, DAY, PREV


class OpeningTests(unittest.TestCase):
    def frame_state(self):
        s=fixture()
        for name,row in s.items():
            if name!='previous':row.update(as_of=DAY+'T09:26:00+08:00',retrieved_at=DAY+'T09:26:05+08:00')
        for q in s['quotes']['items'].values():q['as_of']=DAY+'T09:26:00+08:00'
        return {'trade_date':DAY,'previous_date':PREV,'sections':s}

    def test_only_observed_opening_window_is_recorded(self):
        s=self.frame_state()
        self.assertIsNotNone(build_opening_frame(s,datetime(2026,11,4,9,26,20,tzinfo=TZ)))
        self.assertIsNone(build_opening_frame(s,datetime(2026,11,4,15,5,tzinfo=TZ)))

    def test_later_day_quotes_cannot_backfill_opening(self):
        s=self.frame_state()
        for q in s['sections']['quotes']['items'].values():q['as_of']=DAY+'T15:00:00+08:00'
        self.assertIsNone(build_opening_frame(s,datetime(2026,11,4,9,26,20,tzinfo=TZ)))

    def test_future_industry_data_is_not_eligible(self):
        s=self.frame_state()
        s['sections']['industries']={'status':'ok','date':DAY,'as_of':DAY+'T15:00:00+08:00','items':[{'name':'电池','pct':9}]}
        frame=build_opening_frame(s,datetime(2026,11,4,9,26,20,tzinfo=TZ))
        self.assertIsNone(frame['analytics']['sectors'][0]['quote'])
        self.assertEqual(frame['source_times']['industries']['status'],'stale')

    def test_partial_historical_breadth_is_missing(self):
        h={'calendar':[PREV,DAY],'items':[{'date':PREV,'up':100,'down':5000,'observed_at':PREV+'T10:00:00+08:00','provisional':True},{'date':DAY,'up':4000,'down':1000,'observed_at':DAY+'T10:00:00+08:00','provisional':True}]}
        window=breadth_window(h,DAY)
        self.assertEqual(window['missing'],1)
        self.assertIsNone(window['items'][0]['up'])
        self.assertEqual(window['items'][1]['up'],4000)

    def test_future_history_excluded(self):
        h={'calendar':[PREV,DAY,'2026-11-05'],'items':[]}
        self.assertEqual(len(breadth_window(h,DAY)['items']),2)

    def test_real_minute_points_and_lunch_boundary(self):
        record={'symbol':'sh000001','previous':100,'as_of':DAY+'T15:00:00+08:00'}
        data={'data':{'sh000001':{'data':{'date':'20261104','data':['0930 101 0','1130 102 0','1200 999 0','1301 103 0','1500 104 0']}}}}
        points=parse_minutes(data,record)
        self.assertEqual([p['t'] for p in points],[0,120,121,240])
        self.assertAlmostEqual(points[-1]['v'],4)
        data['data']['sh000001']['data']['date']='20261103'
        with self.assertRaises(ValueError):parse_minutes(data,record)


if __name__=='__main__':unittest.main()
