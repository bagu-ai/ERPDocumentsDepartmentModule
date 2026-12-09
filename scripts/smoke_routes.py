# -*- coding: utf-8 -*-
"""控制器路由冒烟：登录后逐条 GET，输出「状态码 / 长度 / 内容指纹」。

用法
----
    python scripts/smoke_routes.py --url http://127.0.0.1:8069 --db erp_qc_test
    python scripts/smoke_routes.py --url ... --out before.txt     # 存基线
    python scripts/smoke_routes.py --url ... --out after.txt --baseline before.txt
    python scripts/smoke_routes.py --quiet --baseline scripts/smoke-baseline-20.0.1.213.0.txt

退出码：0=与基线一致，1=指纹不一致，2=登录/连接失败。

用途：控制器拆分 / 改页面模板这类改动，模型层测试覆盖不到 HTTP 层，
用它对比改动前后的响应是否一致（指纹相同 = 页面内容没变）。

只发 GET，不写数据；CSRF、会话号、时间戳等易变内容在指纹计算前已归一化。
"""
import argparse
import hashlib
import json
import re
import sys
import urllib.error
import urllib.request
from http.cookiejar import CookieJar

# 归一化规则：这些每次请求都会变，不能进指纹
NORMALIZE = [
    (re.compile(r'csrf_token"?\s*(?:value="|:\s*)["\']?[\w.-]{16,}'), 'csrf_token=<tok>'),
    (re.compile(r'[0-9a-f]{32,}'), '<hex>'),
    (re.compile(r'\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?'), '<ts>'),
    (re.compile(r'session_id[=:]\s*["\']?[\w%.-]+'), 'session_id=<sid>'),
    # web 客户端的缓存版本号，每个事务都会变，与业务内容无关
    (re.compile(r'"(xmin|xmax)":\s*"\d+"'), r'"\1": "<xid>"'),
    # web 客户端注入的会话信息（uid/tz/cache_hashes 等），随会话变化
    (re.compile(r'odoo\.__session_info__\s*=\s*\{.*?\};', re.S), 'odoo.__session_info__ = <session_info>;'),
]


class SmokeError(Exception):
    """环境问题（登录失败、连不上）——退出码 2，与「指纹不一致」(1) 区分开。"""


def normalize(payload):
    text = payload.decode('utf-8', 'replace')
    for pattern, repl in NORMALIZE:
        text = pattern.sub(repl, text)
    return text


def fingerprint(text):
    return hashlib.sha1(text.encode('utf-8')).hexdigest()[:12]


class Client:
    def __init__(self, base, db, login, password):
        self.base = base.rstrip('/')
        self.db = db
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(CookieJar()))

    def authenticate(self):
        body = json.dumps({
            'jsonrpc': '2.0', 'method': 'call',
            'params': {'db': self.db, 'login': self.login, 'password': self.password},
        }).encode('utf-8')
        req = urllib.request.Request(
            self.base + '/web/session/authenticate', data=body,
            headers={'Content-Type': 'application/json'})
        with self.opener.open(req, timeout=60) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        if data.get('error'):
            raise SmokeError('登录失败：%s' % data['error'].get('data', {}).get('message', data['error']))
        uid = (data.get('result') or {}).get('uid')
        if not uid:
            raise SmokeError('登录失败：没有拿到 uid（检查库名/账号/密码）')
        return uid

    def get(self, path):
        req = urllib.request.Request(self.base + path, method='GET')
        try:
            with self.opener.open(req, timeout=60) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()
        except Exception as exc:                     # 连接层失败也要记一行，不能中断整轮
            return 0, str(exc).encode('utf-8')


def json_of(client, path):
    status, payload = client.get(path)
    if status != 200:
        return None
    try:
        return json.loads(payload.decode('utf-8'))
    except ValueError:
        return None


def first_id(payload, *keys):
    """从 {"ok":true,"data":[...]} 里取第一条记录的 id。"""
    if not payload or not payload.get('ok'):
        return None
    data = payload.get('data')
    if isinstance(data, dict):
        for key in keys or ('items', 'records', 'rows'):
            if isinstance(data.get(key), list) and data[key]:
                return data[key][0].get('id')
        return None
    if isinstance(data, list) and data:
        return data[0].get('id')
    return None


def build_targets(client):
    targets = ['/qa/docs', '/qa/docs/help', '/qa/docs/about', '/qa/docs/batches',
               '/api/v1/docs/bootstrap', '/api/v1/docs/me', '/api/v1/docs/meta',
               '/api/v1/docs/dashboard', '/api/v1/docs/documents', '/api/v1/docs/facts',
               '/api/v1/docs/banlists', '/api/v1/docs/formulas', '/api/v1/docs/artifacts',
               '/api/v1/docs/batches', '/api/v1/docs/pending-batches',
               '/api/v1/docs/check-summary', '/api/v1/docs/work-todos', '/api/v1/docs/fields']

    work_id = first_id(json_of(client, '/api/v1/docs/batches'))
    if work_id:
        targets += ['/api/v1/docs/batches/%d' % work_id,
                    '/api/v1/docs/batches/%d/base' % work_id,
                    '/qa/docs/base/page/%d' % work_id,
                    '/qa/docs/upload/batch/%d' % work_id,
                    '/qa/docs/msds/section9/%d' % work_id,
                    '/qa/docs/choose/%d/base' % work_id,
                    '/qa/docs/choose/%d/docs' % work_id]
    doc_id = first_id(json_of(client, '/api/v1/docs/documents'))
    if doc_id:
        targets.append('/api/v1/docs/documents/%d' % doc_id)
    art_id = first_id(json_of(client, '/api/v1/docs/artifacts'))
    if art_id:
        targets += ['/api/v1/docs/artifacts/%d/preview' % art_id,
                    '/qa/docs/view/artifact/%d' % art_id]
    return targets


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', default='http://127.0.0.1:8069')
    ap.add_argument('--db', default='erp_qc_test')
    ap.add_argument('--login', default='admin')
    ap.add_argument('--password', default='admin')
    ap.add_argument('--out')
    ap.add_argument('--baseline', help='与基线文件对比，不同则退出码 1')
    ap.add_argument('--quiet', action='store_true', help='不逐条打印，只在比对失败时输出差异')
    args = ap.parse_args()

    client = Client(args.url, args.db, args.login, args.password)
    client.login, client.password = args.login, args.password
    try:
        uid = client.authenticate()
    except SmokeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except Exception as exc:                      # 连不上/超时
        print('连不上 %s：%s' % (args.url, exc), file=sys.stderr)
        return 2
    if not args.quiet:
        print('# uid=%s  base=%s  db=%s' % (uid, args.url, args.db), file=sys.stderr)

    rows = []
    for path in build_targets(client):
        status, payload = client.get(path)
        text = normalize(payload)
        rows.append('%3d  %7d  %s  %s' % (status, len(text), fingerprint(text), path))
        if not args.quiet:
            print(rows[-1], file=sys.stderr)

    lines = sorted(rows)
    if args.out:
        with open(args.out, 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(lines) + '\n')
        print('已写入 %s（%d 条）' % (args.out, len(lines)), file=sys.stderr)

    if args.baseline:
        old = {ln.split('  ', 3)[-1]: ln for ln in
               open(args.baseline, encoding='utf-8-sig').read().splitlines() if ln.strip()}
        new = {ln.split('  ', 3)[-1]: ln for ln in lines}
        diff = [p for p in sorted(set(old) | set(new)) if old.get(p) != new.get(p)]
        if diff:
            print('指纹不一致（%d 条）：' % len(diff))
            for p in diff:
                print('  - ' + (old.get(p) or '<缺失>'))
                print('  + ' + (new.get(p) or '<缺失>'))
            return 1
        print('与基线一致：%d 条全部相同' % len(new))
    return 0


if __name__ == '__main__':
    sys.exit(main())
