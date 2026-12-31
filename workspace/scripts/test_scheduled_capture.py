"""按两个真实运行时段模拟，所有输出均写至隔离目录，禁止网络。"""
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import market_data as market
import scheduled_capture as capture


DAY = '2026-12-30'
MORNING = datetime.fromisoformat(DAY + 'T10:30:00+08:00')
CLOSE = MORNING.replace(hour=15, minute=0)


def fixture(at):
    stamp = at.isoformat()
    row = {'date': DAY, 'status': 'ok', 'retrieved_at': stamp, 'items': []}
    return {'trade_date': DAY, 'previous_date': '2026-12-29', 'app': capture.APP,
            'completed_at': stamp, 'sections': {'up': row, 'broken': row.copy(), 'down': row.copy()}}


class CaptureTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.root = Path(folder.name)
        self.addCleanup(folder.cleanup)
        network = patch('requests.sessions.Session.request', side_effect=AssertionError('禁止网络'))
        network.start()
        self.addCleanup(network.stop)

    def test_reject_outside_session(self):
        for when, phase in [(MORNING.replace(hour=10, minute=29), 'morning'),
                            (MORNING.replace(hour=11), 'morning'), (MORNING, 'close'),
                            (MORNING.replace(day=27), 'morning'), (CLOSE.replace(month=10, day=1), 'close')]:
            result = capture.run(phase, self.root, when, fixture(when))
            self.assertEqual(result['status'], 'skipped')
        self.assertFalse(list(self.root.iterdir()))

    def test_single_pass_frozen_and_immediate_verification(self):
        for phase, at in [('morning', MORNING), ('close', CLOSE)]:
            with patch.object(capture, 'capture_once', return_value=fixture(at)) as collect, \
                 patch.object(market, 'now', return_value=at):
                result = capture.run(phase, self.root, at)
                self.assertEqual(result['status'], 'partial')
                path = Path(result['path'])
                old = path.read_bytes()
                self.assertTrue(old)
                capture.run(phase, self.root, at)
                self.assertEqual(old, path.read_bytes())
                collect.assert_called_once_with(at)
                if phase == 'close':
                    self.assertNotIn('/api/', old.decode())
                    self.assertIn('limit-up-snapshot', old.decode())
                else:
                    self.assertEqual(json.loads(old)['server_time'], at.isoformat())

    def test_old_day_and_non_dashboard_fail(self):
        for field in ('trade_date', 'app'):
            wrong = fixture(CLOSE)
            wrong[field] = 'invalid'
            with self.assertRaises(ValueError):
                capture.run('close', self.root, CLOSE, wrong)
        self.assertFalse(list(self.root.iterdir()))

    def test_does_not_use_morning_pools_at_close(self):
        result = capture.prepare(fixture(MORNING), 'close', CLOSE)
        self.assertIsNone(result['analytics']['summary']['up'])
        self.assertIn('涨停池缺测或延迟', result['capture']['issues'])

    def test_morning_guard_dates_and_age(self):
        data = fixture(MORNING)
        data['server_time'] = MORNING.isoformat()
        data['sections']['up']['retrieved_at'] = DAY + 'T09:41:00+08:00'
        data['sections']['down']['provider_query_date'] = 20261229
        issues = capture.check_sections(data, 'morning')
        self.assertIn('涨停池缺测或延迟', issues)
        self.assertIn('跌停池缺测或延迟', issues)
        self.assertNotIn('炸板池缺测或延迟', issues)

    def test_morning_replay_has_no_future_data(self):
        cached = fixture(CLOSE)
        cached['sections']['indices'] = {'items': [
            {'symbol': 'sh000001', 'as_of': CLOSE.isoformat(), 'points': [
                {'t': 60, 'time': '10:30'}, {'t': 61, 'time': '10:31'}, {'t': 240, 'time': '15:00'}]}]}
        (self.root / 'snapshot.json').write_text(json.dumps(cached), encoding='utf-8')
        with patch.object(market, 'CACHE', self.root):
            run = capture.replay('morning', self.root)
        data = Path(run['path']).read_text(encoding='utf-8')
        self.assertIn('10:30', data)
        for tag in ('10:31', '15:00', '"up"'):
            self.assertNotIn(tag, data)

    def test_calendar_and_breadth(self):
        self.assertEqual(market.previous_session(DAY), '2026-12-29')
        self.assertEqual(market.previous_session('2027-01-04'), '2026-12-31')
        raw = ('<span class="ma-meta-line">2026-12-30 10:30:00</span>'
               '<script id="marketActivityChartData">{"totalUp":3500,"totalDown":1500,"priceStop":80}</script>')
        with patch.object(market, 'shared_breadth', return_value=None), patch.object(market, 'get') as fetch:
            fetch.return_value.text = raw
            self.assertEqual(market.fetch_breadth()['up'], 3500)


if __name__ == '__main__':
    unittest.main()
