# -*- coding: utf-8 -*-
"""重打桌面三个交付包（升级包 / 完整部署包 / 离线安装包）。

做三件事：
1. 包内 addons/ 换成当前仓库 HEAD 的内容（沿用旧包的文件清单，只换内容，
   新增文件自动补进去；不把 __pycache__、.pyc 带进包）；
2. 版本信息.txt 与 升级说明.md 按当前版本号重写；
3. 顶层脚本（一键升级/启动/停止/验证）与安装程序沿用旧包原文。

用法：
    python scripts/make_packs.py            # 三个包都重打
    python scripts/make_packs.py --check    # 只核对，不重打

约定：旧包放在桌面，文件名见下面 PACKS；重打后旧包被替换（升级包改名会留 .old）。
"""
import argparse
import glob
import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DESK = os.path.join(os.environ.get('USERPROFILE') or os.path.expanduser('~'), 'Desktop')
MODULES = ['qa_docs', 'qa_base', 'platform_core', 'qa_capsule', 'qa_flavor']
TODAY = None   # None = 用当前日期

# 每个版本改这里：升级说明.md 的“本版变化”段落（脚本自动拼进模板）
UPGRADE_NOTES = [
    '这一版是**纯内部重构，页面与导出物一个字都不变**：',
    '',
    '1. 控制器 `api_v1.py`（3319 行）拆成 10 个文件——HTML 模板、基础设施、通用序列化，',
    '   以及按功能域拆的 5 个 mixin；以后改接口只在几百行的文件里找，不再翻 3000 行；',
    '2. 82 条路由、27 个页面/接口响应逐字节核对与拆分前一致（含 CoA / MSDS / PCT 导出页）；',
    '3. 新增 `scripts/smoke_routes.py`：以后动控制器可由它做回归比对；',
    '4. 118 项自动化测试全通过。',
]

UPGRADE_STEPS = [
    '1. 停 Odoo 服务；',
    '2. 用本包 `addons/` 里的 5 个模块覆盖服务器上的同名目录（**整目录覆盖**，`controllers/` 里是 10 个文件）；',
    '3. 管理员 PowerShell：`python odoo-bin -c odoo.conf -d qa_workbench -u qa_docs --stop-after-init`；',
    '4. 启动 Odoo，浏览器 Ctrl+Shift+R 强刷；',
    '5. 验证：资料模块 → 系统信息（版本），确认 qa_docs 显示 {v}。',
]

PACKS = [
    ('成分合规工作台-升级包-v{old}.zip', '成分合规工作台-升级包-v{v}.zip',
     ['一键升级.ps1'], '成分合规工作台-升级包-v*.zip'),
    ('成分合规工作台-完整部署包-{date}.zip', '成分合规工作台-完整部署包-{date}.zip',
     ['一键部署.ps1', '启动.ps1', '停止.ps1', '验证.ps1', '安装说明.md', 'AGENTS.md'],
     '成分合规工作台-完整部署包-*.zip'),
    ('成分合规工作台-离线安装包-{date}.zip', '成分合规工作台-离线安装包-{date}.zip',
     ['一键部署.ps1', '启动.ps1', '停止.ps1', '验证.ps1', '安装说明.md', 'AGENTS.md'],
     '成分合规工作台-离线安装包-*.zip'),
]
PACK_DATE = '20261207'   # 完整包/离线包里带的日期后缀，沿用旧名，不随打包日变


def mod_version(name):
    src = open(os.path.join(REPO, 'addons', name, '__manifest__.py'), encoding='utf-8').read()
    return re.search(r'"version"\s*:\s*"([^"]+)"', src).group(1)


def versions():
    return {m: mod_version(m) for m in MODULES}


def head_commit():
    return subprocess.run(['git', '-C', REPO, 'rev-parse', '--short', 'HEAD'],
                          capture_output=True, text=True, check=True).stdout.strip()


def version_txt(vers, head):
    import datetime
    day = TODAY or datetime.date.today().isoformat().replace('-', '-')
    return ('成分合规工作台（Odoo 模块）\r\n\r\n'
            + ''.join('%-14s %s\r\n' % (m, vers[m]) for m in MODULES)
            + '\r\n打包时间：%s\r\n来源提交：%s\r\n' % (day, head))


def upgrade_md(vers):
    steps = [s.replace('{v}', vers['qa_docs']) for s in UPGRADE_STEPS]
    lines = ['# 已部署的机器怎么升级到 %s' % vers['qa_docs'], '']
    lines += UPGRADE_NOTES + ['', '## 升级步骤（3 分钟）', ''] + steps
    lines += ['', '## 全新机器', '', '直接用完整部署包（或离线安装包）部署，已包含全部内容。', '']
    return '\n'.join(lines)


def repo_bytes(rel):
    return open(os.path.join(REPO, rel.replace('/', os.sep)), 'rb').read()


def tracked_addons():
    """git HEAD 里属于本包 5 个模块的文件（addons/ 下还有别的部门的模块，不能带进包）。"""
    res = subprocess.run(['git', '-C', REPO, 'ls-tree', '-r', '-z', '--name-only', 'HEAD', '--', 'addons'],
                         capture_output=True, check=True)
    names = []
    for n in res.stdout.decode('utf-8', 'replace').split('\0'):
        if not n.startswith('addons/'):
            continue
        parts = n.split('/')
        if len(parts) > 2 and parts[1] in MODULES:
            names.append(n)
    return names


def addon_names(old_names):
    """包内清单 = 旧包清单（只换内容）∪ HEAD 里的新文件；磁盘上没提交的东西不进包。"""
    tracked = tracked_addons()
    tracked_set = set(tracked)
    names, dropped = [], []
    for n in old_names:
        if n.endswith('/') or n in names:
            continue
        if n in tracked_set:
            names.append(n)
        else:
            dropped.append(n)
    if dropped:
        print('  ! 旧包里有、HEAD 里已不存在（已剔除）: %s' % dropped)
    have = set(names)
    for n in tracked:
        if n not in have:
            names.append(n)
            print('  + 新文件: %s' % n)
    return sorted(names)


def rebuild(src_zip, out_zip, tops):
    with zipfile.ZipFile(src_zip) as zin:
        infos = zin.infolist()
        addons = addon_names([i.filename for i in infos if i.filename.startswith('addons/')])
        print('  addons %d 个文件' % len(addons))
        tmp = out_zip + '.tmp'
        with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as zout:
            for n in addons:
                zout.writestr(n, repo_bytes(n), zipfile.ZIP_DEFLATED, compresslevel=6)
            for name, data in tops.items():
                zout.writestr(name, data, zipfile.ZIP_DEFLATED, compresslevel=6)
            for info in infos:
                if info.filename.startswith('addons/') or info.filename in tops or info.is_dir():
                    continue
                zout.writestr(info, zin.read(info), info.compress_type,
                              compresslevel=6 if info.compress_type == zipfile.ZIP_DEFLATED else None)
                if info.file_size > 50_000_000:
                    print('    ... 安装程序已带上: %s' % info.filename)
    shutil.move(tmp, out_zip)
    print('  写好 %s（%.2f MB）' % (os.path.basename(out_zip), os.path.getsize(out_zip) / 1e6))


def _patch_versions(data, vers):
    """包内脚本里写死的旧版本号（如一键升级.ps1 的“确认版本为 20.0.1.202.0”）换成当前版本。"""
    has_bom = data.startswith(b'\xef\xbb\xbf')
    text = data.decode('utf-8-sig', 'replace')
    text = re.sub(r'(qa_docs 版本为\s*)20\.0\.\d+\.\d+(?:\.\d+)?', r'\g<1>' + vers['qa_docs'], text)
    return (b'\xef\xbb\xbf' if has_bom else b'') + text.encode('utf-8')


def top_payload(src_zip, keep, vers, head):
    out = {'版本信息.txt': version_txt(vers, head), '升级说明.md': upgrade_md(vers)}
    with zipfile.ZipFile(src_zip) as z:
        for n in z.namelist():
            if '/' in n or n in out:
                continue
            if n in keep:
                data = z.read(n)
                if n.endswith(('.ps1', '.md', '.txt')):
                    data = _patch_versions(data, vers)
                out[n] = data
    return out


def pick_source(src_name, out_name, pattern):
    # 优先用旧包（-v203.0）当模板；找不到就用同名 / 同系列现有包
    for name in (src_name, out_name):
        if os.path.exists(os.path.join(DESK, name)):
            return os.path.join(DESK, name), name
    for path in sorted(glob.glob(os.path.join(DESK, pattern)), key=os.path.getmtime, reverse=True):
        return path, os.path.basename(path)
    return None, None


def check(pack):
    path = os.path.join(DESK, pack)
    if not os.path.exists(path):
        print('  缺包: %s' % pack)
        return 1
    bad = 0
    with zipfile.ZipFile(path) as z:
        addons = [n for n in z.namelist() if n.startswith('addons/') and not n.endswith('/')]
        for n in addons:
            rp = os.path.join(REPO, n.replace('/', os.sep))
            if not os.path.exists(rp):
                print('  仓库里没有: %s' % n); bad += 1
            elif hashlib.sha256(z.read(n)).hexdigest() != hashlib.sha256(open(rp, 'rb').read()).hexdigest():
                print('  内容不一致: %s' % n); bad += 1
    print('  %s：addons %d 个文件，%s' % (pack, len(addons), '全部与仓库一致' if not bad else '%d 处异常' % bad))
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true', help='只核对桌面上的包，不重打')
    ap.add_argument('--only', choices=['small', 'big'], help='small=前两个包，big=只要离线包')
    args = ap.parse_args()

    vers = versions()
    head = head_commit()
    print('版本 qa_docs %s / 提交 %s' % (vers['qa_docs'], head))

    targets = []
    for src_tpl, out_tpl, keep, pattern in PACKS:
        ctx = {'old': '20.0.1.203.0', 'v': vers['qa_docs'], 'date': PACK_DATE}
        targets.append((src_tpl.format(**ctx), out_tpl.format(**ctx), keep, pattern))

    if args.check:
        return 1 if sum(check(out) for _src, out, _k, _p in targets) else 0

    for src_name, out_name, keep, pattern in targets:
        is_big = '离线' in out_name
        if args.only == 'small' and is_big:
            continue
        if args.only == 'big' and not is_big:
            continue
        src, real_src = pick_source(src_name, out_name, pattern)
        out = os.path.join(DESK, out_name)
        if not src:
            print('== 跳过（桌面找不到同系列的包当模板）: %s' % src_name)
            continue
        print('== %s → %s' % (real_src, out_name))
        rebuild(src, out, top_payload(src, keep, vers, head))
        if real_src != out_name:
            os.replace(src, src + '.old')
    print('完成。核对：python scripts/make_packs.py --check')
    return 0


if __name__ == '__main__':
    sys.exit(main())