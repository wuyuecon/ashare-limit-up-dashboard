"""本机只读行情服务；仅监听回环地址。"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
import json
import subprocess
import sys
import threading
import time

from market_data import ROOT, Store


industry_lock = threading.Lock()


def ensure_industry():
    """复用行业看板原启动器，已运行时不重复创建服务。"""
    root = ROOT.parent / '日内行业看板'
    launcher = root / 'workspace/scripts/launch_dashboard.py'
    with industry_lock:
        subprocess.run([sys.executable, str(launcher), '--no-browser'], cwd=root,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                       timeout=20, check=True)


def handler(store):
    # 浏览器打开并查看时才轮询。无页面时等待计划任务发出显式刷新请求。
    guard = threading.Lock()
    last_refresh = float("-inf")

    def start_refresh(interval):
        nonlocal last_refresh
        with guard:
            current = time.monotonic()
            if current - last_refresh < interval or store.refresh_lock.locked():
                return False
            last_refresh = current
            threading.Thread(target=store.refresh, daemon=True).start()
            return True

    class Handler(BaseHTTPRequestHandler):
        def send(self, value, kind='application/json; charset=utf-8', status=200):
            body = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == '/api/health':
                self.send({'app': 'limit-up-local-v1'})
            elif path == '/api/snapshot':
                visible = self.headers.get("X-Dashboard-Visible") == "1"
                # 老页面还没有专用标记，识别同源的网页请求。定时脚本无 Referer。
                local_page = self.headers.get("Referer", "").startswith("http://" + self.headers.get("Host", "") + "/")
                pending = (visible or local_page) and start_refresh(58)
                snapshot = store.snapshot()
                if pending:
                    snapshot["refreshing"] = True
                self.send(snapshot)
            elif path == '/industry':
                try:
                    ensure_industry()
                except (OSError, subprocess.SubprocessError):
                    message = ('行业看板暂未能启动。请双击“日内行业看板”目录内的'
                               '“启动实时看板.cmd”，或查看该目录的 workspace/cache/service.log。'
                               '启动后可返回重试。')
                    self.send(message.encode('utf-8'), 'text/plain; charset=utf-8', status=503)
                    return
                self.send_response(303)
                self.send_header('Location', 'http://127.0.0.1:8765/')
                self.send_header('Content-Length', '0')
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
            elif path in ('/', '/app.js', '/style.css', '/market-charts.js', '/opening-rules.js', '/opening-desk.js', '/theme-desk.js'):
                name = 'dashboard.html' if path == '/' else path[1:]
                kind = 'text/html' if path == '/' else ('text/css' if path.endswith('.css') else 'text/javascript')
                self.send((ROOT / 'workspace/web' / name).read_bytes(), kind + '; charset=utf-8')
            else:
                self.send({'error':'not found'}, status=404)

        def do_POST(self):
            if self.path != '/api/refresh':
                self.send({'error':'not found'}, status=404)
                return
            if self.headers.get('Origin') and self.headers['Origin'] != 'http://' + self.headers.get('Host', ''):
                self.send({'error':'origin rejected'}, status=403)
                return
            # 显式采集须在时点后启动，不能被 14:59 的页面请求挡住。
            scheduled = self.headers.get("X-Dashboard-Once") == "1"
            start_refresh(0 if scheduled else 15)
            self.send({'accepted':True}, status=202)

        def log_message(self, *args):
            pass
    return Handler


def main():
    store = Store()
    server = ThreadingHTTPServer(('127.0.0.1', 8766), handler(store))
    server.daemon_threads = True
    print('Local: http://127.0.0.1:8766/', flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
