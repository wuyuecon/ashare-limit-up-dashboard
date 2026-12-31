"""复用服务；以隐藏窗口启动后台，然后打开看板。"""
from pathlib import Path
from urllib.request import build_opener, ProxyHandler
import argparse
import json
import subprocess
import sys
import time
import webbrowser

ROOT = Path(__file__).resolve().parents[2]
URL = 'http://127.0.0.1:8766/'


def healthy():
    try:
        with build_opener(ProxyHandler({})).open(URL+'api/health', timeout=1) as r:
            return json.loads(r.read()).get('app') == 'limit-up-local-v1'
    except Exception:
        return False


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--no-browser', action='store_true')
    args = p.parse_args()
    if not healthy():
        cache = ROOT / 'workspace/cache'
        cache.mkdir(parents=True, exist_ok=True)
        with (cache/'service.log').open('ab') as log:
            subprocess.Popen([sys.executable, str(Path(__file__).with_name('server.py'))], cwd=ROOT,
                             stdout=log, stderr=log, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        for _ in range(40):
            if healthy():
                break
            time.sleep(.25)
        else:
            raise RuntimeError('服务启动失败，请查看 workspace/cache/service.log，确认8766端口可用。')
    if not args.no_browser:
        webbrowser.open(URL)
    print(URL)


if __name__ == '__main__':
    main()
