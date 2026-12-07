# -*- coding: utf-8 -*-
r"""认图：把一张「基础料（色素）」的截图/照片认成几行（名字 + 百分比）。

移植自成分合规工作台 src/ocr.py（2026-12-04），识别引擎、判断规则一字未改——
那是拿真实截图调出来的，换一套写法只会更差。

认字用 PP-OCR（rapidocr_onnxruntime，模型随包，离线跑，不联网也不上传）。
两条经验（工作台注释原文，别再走回头路）：
  1. 别把截图先放大：12px 的小字放大到 2×/3× 数字还认得，名字反而丢字；
  2. 名字和百分比常常被认成两块，所以「名字单独成块」也要能用——
     同一行里、在百分比左边最近的那块就是名字。

这个文件**不 import odoo**，两个用途：
  · Odoo 进程里直接 import 调 read_base()（venv 里装了 rapidocr 的话）；
  · 或者当命令行用（venv 里没有 rapidocr 时由 Odoo 用外部解释器起它）：
        python base_ocr.py <图片路径>     → stdout 打印一行 JSON
    外部解释器推荐写进系统参数 qa_docs.ocr_python（默认 sys.executable）。
本机实测：D:\python\python3.13.12\python.exe 已装 rapidocr_onnxruntime + onnxruntime，
与工作台打包内置的是同一套（工作台是 PyInstaller 打的 python313）。
"""

from __future__ import annotations

import json
import re
import sys
import time
import unicodedata

# 百分比：6.233% / 3.7 % / 0,005%（截图里小数点偶尔认成逗号）
_PCT = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
# 没有 % 号的表：Excel 里「含量」那一列常常就写 6.284。只有整块字就是一个小数才认，
# 免得把 CAS 号（71010-52-1）、序号、年份、批号抓成百分比
_BARE = re.compile(r"(\d{1,3}\s*[.,]\s*\d{1,4})")
# 纯数字 / CAS 号那种块，不能拿来当成分名
_SKIP_NAME = re.compile(r"^[\d\s.,\-%/]+$")
_CJK = re.compile(r"[\u4e00-\u9fff]")
# 图上的口径标签：单独一块写着「客户版」「海关版」
_SECTION = re.compile(r"^(客户|海关)版?$")
# 这几块是表头/按钮，不是成分名
_TOTAL_WORDS = ("合计", "总计", "小计", "总和")
_HEAD_WORDS = ("基础料", "照模板", "导入", "合计", "总计", "小计", "主要成分", "物质名称",
               "成分", "浓度", "含量", "英文名", "中文名", "cas", "序号", "批号")

_ENGINE = None


def engine():
    """PP-OCR 引擎：第一次用的时候才建（读模型要几秒），建好留着反复用。"""
    global _ENGINE
    if _ENGINE is None:
        from rapidocr_onnxruntime import RapidOCR
        _ENGINE = RapidOCR()
    return _ENGINE


def tokens_of(path) -> list:
    """跑一遍识别，把每块字的位置和内容摆出来：谁在第几行、靠左多远。"""
    res, _elapse = engine()(str(path))
    out = []
    for item in res or []:
        try:
            box, text, score = item
        except (TypeError, ValueError):
            continue
        xs = [float(p[0]) for p in box]
        ys = [float(p[1]) for p in box]
        out.append({"t": str(text), "x0": min(xs), "x1": max(xs),
                    "cy": (min(ys) + max(ys)) / 2, "h": max(ys) - min(ys),
                    "s": round(float(score), 3)})
    return out


def _norm(text) -> str:
    """全角转半角：截图里的「６．２３３％」和「6.233%」是一个东西。"""
    s = unicodedata.normalize("NFKC", str(text or ""))
    return s.replace("％", "%").replace("．", ".").replace("\u00a0", " ").strip()


def _clean_name(text) -> str:
    s = _norm(text)
    s = re.sub(r"^[\s，,、:：·.。;；()（）\[\]【】|/\\-]+", "", s)
    s = re.sub(r"[\s，,、:：·.。;；()（）\[\]【】|/\\-]+$", "", s)
    return re.sub(r"\s+", " ", s)


def _is_head(name: str) -> bool:
    """表头、按钮、窗口标题这类，不是成分名。"""
    if not name or len(name) > 40:
        return True
    if re.fullmatch(r"[\d.\-%]+", name):
        return True
    low = name.replace(" ", "").lower()
    return any(w in low for w in _HEAD_WORDS)


def parse_tokens(tokens) -> dict:
    """一堆文字块 → {"rows": [...], "totals": [...], "bare": bool}。

    只看带百分比的块：名字就在同一块的前半截（「琼脂 6.233%」）；
    名字单独成块时，取同一行左边最近那块（紧挨着的是英文名时再往左找中文名）。
    图上单独写着「客户版」「海关版」的，按它把行分到各口径。
    """
    toks = []
    for t in tokens or []:
        one = dict(t)
        one["t"] = _norm(one.get("t"))
        if one["t"]:
            toks.append(one)
    if not toks:
        return {"rows": [], "totals": [], "bare": False}

    hs = sorted(t["h"] for t in toks if t.get("h", 0) > 2) or [12.0]
    med = hs[len(hs) // 2]
    tol = max(5.0, 0.6 * med)          # 同一行的上下容差

    labels = []
    pcts = []
    plain = []
    for t in toks:
        m = _SECTION.match(t["t"].replace(" ", ""))
        if m:
            labels.append((t["cy"], m.group(1)))
            continue
        hits = list(_PCT.finditer(t["t"]))
        if hits:
            pcts.append((t, hits))
        else:
            plain.append(t)
    bare = False
    if not pcts:
        for t in plain:
            m = _BARE.fullmatch(t["t"].strip())
            if not m:
                continue
            v = float(m.group(1).replace(",", ".").replace(" ", ""))
            if 0 < v <= 100:
                pcts.append((t, [m]))
                bare = True
        # 只有一个零散小数时，若旁边有像名字的字块，也当成一行（截图常常只有两三行）
        if not pcts:
            pcts = []
            bare = False
        elif len(pcts) == 1:
            one = pcts[0][0]
            near_name = any(
                not _SKIP_NAME.match(o["t"]) and abs(o["cy"] - one["cy"]) <= tol
                and o["x1"] <= one["x0"] + 8
                for o in plain
            )
            if not near_name and len(plain) > 2:
                pcts = []
                bare = False
    labels.sort()

    def sec_of(cy):
        cur = ""
        for ly, s in labels:
            if ly <= cy + tol * 0.5:
                cur = s
        return cur

    def _band(t):
        return int(round(t["cy"] / tol))

    rows = []
    totals = []
    taken = set()
    for t, hits in sorted(pcts, key=lambda p: (_band(p[0]), p[0]["x0"])):
        last = hits[-1]
        pct = float(last.group(1).replace(",", ".").replace(" ", ""))
        name = "" if len(hits) > 1 else _clean_name(t["t"][:last.start()])
        if not name:
            near = [o for o in plain if id(o) not in taken
                    and not _SKIP_NAME.match(o["t"])
                    and abs(o["cy"] - t["cy"]) <= tol and o["x1"] <= t["x0"] + 8]
            near.sort(key=lambda o: (t["x0"] - o["x1"], abs(o["cy"] - t["cy"])))
            cjk = [o for o in near if _CJK.search(o["t"])]
            if cjk:
                near = cjk
            if not near:
                near = [o for o in plain if id(o) not in taken
                        and not _SKIP_NAME.match(o["t"])
                        and 0 < t["cy"] - o["cy"] <= 2.2 * med
                        and o["x0"] < t["x1"] and o["x1"] > t["x0"]]
                near.sort(key=lambda o: (t["cy"] - o["cy"], abs(o["x0"] - t["x0"])))
            if near:
                name = _clean_name(near[0]["t"])
                taken.add(id(near[0]))
        sec = sec_of(t["cy"])
        show = name or t["t"]
        if any(w in show for w in _TOTAL_WORDS):
            totals.append({"sec": sec, "pct": round(pct, 3), "score": t["s"]})
            continue
        if _is_head(name):
            continue
        rows.append({"cn": name, "en": "", "pct": "%g" % pct, "cas": "",
                     "sec": sec, "score": t["s"]})

    best = {}
    order = []
    for r in rows:
        k = (r["sec"], r["cn"])
        if k in best:
            if r["score"] > best[k]["score"]:
                best[k].update(r)
            continue
        best[k] = r
        order.append(k)
    return {"rows": [best[k] for k in order], "totals": totals, "bare": bare}


def read_base(path) -> dict:
    """一张图 → 几行基础料。认不出就说清楚为什么，别让页面干等着。"""
    t0 = time.time()
    got = parse_tokens(tokens_of(path))
    rows = got["rows"]
    if not rows:
        note = ("这张图上没认出百分比。把「琼脂 6.233」这样的一整块截进来——"
                "只要名字和含量，表头、按钮不用带；带不带 % 号都行")
    else:
        by = {}
        for r in rows:
            by[r["sec"] or ""] = by.get(r["sec"] or "", 0) + 1
        parts = ["%s版 %d 行" % (k, v) if k else "没标口径的 %d 行" % v for k, v in by.items()]
        note = "认出 %d 行：" % len(rows) + "、".join(parts)
        if got.get("bare"):
            note += "（图上没写 % 号，按小数认的）"
    return {"rows": rows, "totals": got["totals"], "blocks": len(rows),
            "ms": int((time.time() - t0) * 1000), "note": note}


# ------------------------------------------------------------------ 谁来跑识别

def engine_available() -> bool:
    """当前解释器里有没有 PP-OCR（不建引擎，只试 import）。"""
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return True
    except Exception:                                            # noqa: BLE001
        return False


def read_tokens_external(path, interpreter):
    """用外部解释器只拿「一块块字」（坐标+文本），给 CoA 记录表识别用。"""
    import subprocess

    import os

    cmd = [str(interpreter), str(__file__), "--tokens", str(path)]
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(cmd, capture_output=True, timeout=180, env=env)
    raw = (proc.stdout or b"").decode("utf-8", "replace").strip()
    if not raw:
        err = (proc.stderr or b"").decode("utf-8", "replace").strip()
        raise ValueError("识别进程没输出（退出码 %s）：%s" % (proc.returncode, err[-400:] or "无"))
    try:
        got = json.loads(raw.splitlines()[-1])
    except ValueError as exc:
        raise ValueError("识别进程输出不是 JSON：%s" % raw[:300]) from exc
    if not got.get("ok"):
        raise ValueError(got.get("error") or "识别失败")
    return got["data"]


def _cached(path, kind, producer):
    """按文件内容 sha256 缓存识别结果（同一张图重试时不用再跑一遍 OCR）。"""
    import hashlib
    import os

    try:
        with open(path, "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return producer()
    cache_dir = os.path.join(os.path.dirname(os.path.abspath(path)), "_ocr_cache")
    cache_file = os.path.join(cache_dir, "%s.%s.json" % (digest, kind))
    if os.path.exists(cache_file):
        try:
            with open(cache_file, encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            pass
    result = producer()
    try:
        os.makedirs(cache_dir, exist_ok=True)
        with open(cache_file, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False)
    except OSError:
        pass
    return result

def read_tokens_any(path, interpreter=None):
    """拿一张图的所有字块：能就地跑就就地跑，不行换装了 rapidocr 的解释器（结果按 sha 缓存）。"""

    def _run():
        if engine_available():
            return tokens_of(path)
        if not interpreter:
            raise ValueError(
                "这台 Odoo 的 Python 里没装 rapidocr_onnxruntime，也没配置外部识别解释器。"
                "在「系统参数」里把 qa_docs.ocr_python 指到一个装了 rapidocr 的 python.exe。"
            )
        return read_tokens_external(path, interpreter)

    return _cached(path, "tokens", _run)


def read_base_external(path, interpreter):
    """用外部解释器跑本文件（CLI）拿结果——Odoo 的 venv 里没装 rapidocr 时走这条。"""
    import subprocess

    import os

    cmd = [str(interpreter), str(__file__), str(path)]
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(cmd, capture_output=True, timeout=180, env=env)
    raw = (proc.stdout or b"").decode("utf-8", "replace").strip()
    if not raw:
        err = (proc.stderr or b"").decode("utf-8", "replace").strip()
        raise ValueError("识别进程没输出（退出码 %s）：%s" % (proc.returncode, err[-400:] or "无"))
    try:
        got = json.loads(raw.splitlines()[-1])
    except ValueError as exc:
        raise ValueError("识别进程输出不是 JSON：%s" % raw[:300]) from exc
    if not got.get("ok"):
        raise ValueError(got.get("error") or "识别失败")
    return got["data"]


def probe_interpreter(python_exe, timeout=90) -> bool:
    """这个解释器能不能 import rapidocr_onnxruntime（用来挑一个能跑的）。"""
    import subprocess

    try:
        proc = subprocess.run(
            [str(python_exe), "-c", "import rapidocr_onnxruntime"],
            capture_output=True, timeout=timeout,
        )
    except Exception:                                            # noqa: BLE001
        return False
    return proc.returncode == 0


def pick_interpreter(candidates):
    """从候选里挑第一个装了 PP-OCR 的解释器；一个都没有返回 ""。"""
    seen = set()
    for cand in candidates:
        cand = str(cand or "").strip()
        if not cand or cand in seen:
            continue
        seen.add(cand)
        if probe_interpreter(cand):
            return cand
    return ""


def read_base_any(path, interpreter=None):
    """认图：能就地跑就就地跑，不行就换解释器跑同一个文件（结果按 sha 缓存）。"""

    def _run():
        return _read_base_any_uncached(path, interpreter)

    return _cached(path, "base", _run)


def _read_base_any_uncached(path, interpreter=None):
    if engine_available():
        return read_base(path)
    if not interpreter:
        raise ValueError(
            "这台 Odoo 的 Python 里没装 rapidocr_onnxruntime，也没配置外部识别解释器。"
            "在「系统参数」里把 qa_docs.ocr_python 指到一个装了 rapidocr 的 python.exe。"
        )
    return read_base_external(path, interpreter)


# ------------------------------------------------------------------ 从 Excel 导入

_HEAD_CN = ("主要成分", "成分", "原料", "名称", "物质")
_HEAD_EN = ("英文", "english", "en name")
_HEAD_PCT = ("浓度", "比例", "%", "含量", "占比")
_HEAD_CAS = ("cas",)
_STOP = ("合计", "总计", "小计", "总量")


def _cell_text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return "%g" % v
    return str(v).replace("\n", " ").strip()


def _hit(text: str, keys) -> bool:
    t = text.strip().lower()
    return bool(t) and any(k in t for k in keys)


def _num(text):
    try:
        return float(re.sub(r"[^\d.\-]", "", str(text)))
    except (ValueError, TypeError):
        return None


def parse_base_sheet(path):
    """读一份 Excel（色素/基础料的组成表）→ (行, 说明)。

    表格谁做的都行，按表头认列：「主要成分/成分/原料」当中文名，「英文」当英文名，
    「浓度/比例/%」当百分比，「CAS」当 CAS 号。表头认不出来就按前四列读。
    读到「合计/总计」或连续两行空就停。
    """
    from openpyxl import load_workbook

    try:
        wb = load_workbook(str(path), data_only=True, read_only=True)
    except Exception as exc:                                     # noqa: BLE001
        raise ValueError("打不开这个 Excel（%s）" % type(exc).__name__) from exc
    try:
        ws = None
        for name in getattr(wb, "sheetnames", []):
            if any(k in name for k in ("色素", "组成", "基础", "配料", "配方", "成分")):
                ws = wb[name]
                break
        ws = ws or wb[wb.sheetnames[0]]
        title = ws.title
        grid = [list(r) for r in ws.iter_rows(
            min_row=1, max_row=min(ws.max_row or 200, 400),
            max_col=min(ws.max_column or 8, 12), values_only=True)]
    finally:
        wb.close()

    cols = None
    head_i = -1
    for i, raw in enumerate(grid[:15]):
        cells = [_cell_text(c) for c in raw]
        if not any(cells):
            continue
        cn = next((j for j, c in enumerate(cells)
                   if _hit(c, _HEAD_CN) and not _hit(c, _HEAD_EN)
                   and not _hit(c, _HEAD_PCT) and not _hit(c, _HEAD_CAS)), None)
        pct = next((j for j, c in enumerate(cells) if _hit(c, _HEAD_PCT)), None)
        if cn is None or pct is None:
            continue
        en = next((j for j, c in enumerate(cells)
                   if j not in (cn, pct) and _hit(c, _HEAD_EN)), None)
        cas = next((j for j, c in enumerate(cells)
                    if j not in (cn, pct, en) and _hit(c, _HEAD_CAS)), None)
        cols, head_i = (cn, en, pct, cas), i
        break

    if cols is None:
        for i, raw in enumerate(grid):
            cells = [_cell_text(c) for c in raw] + ["", "", "", ""]
            if cells[0] and _num(cells[2]) is not None:
                cols, head_i = (0, 1, 2, 3), i - 1
                break
    if cols is None:
        raise ValueError("「%s」里没找到「主要成分 / 浓度%%」这样的表头，也没认出数据行" % title)

    out = []
    blank = 0
    for raw in grid[head_i + 1:]:
        cells = [_cell_text(c) for c in raw] + [""] * 6
        cn = cells[cols[0]]
        if not cn:
            blank += 1
            if blank >= 2:
                break
            continue
        if any(cn.startswith(w) for w in _STOP):
            break
        blank = 0
        en = cells[cols[1]] if cols[1] is not None else ""
        pct = cells[cols[2]].replace("%", "").strip()
        cas = cells[cols[3]] if cols[3] is not None else ""
        out.append({"cn": cn, "en": en, "pct": "%g" % (_num(pct) or 0.0), "cas": cas})
    if not out:
        raise ValueError("「%s」里没读到成分行" % title)
    return out, "从「%s」读到 %d 行" % (title, len(out))


def main(argv=None):
    """命令行：python base_ocr.py <图片>  → stdout 一行 JSON。"""
    argv = list(sys.argv[1:] if argv is None else argv)

    def emit(payload, code):
        # 控制台代码页在 Windows 上常是 cp936：写字节、写死 UTF-8，
        # 否则父进程按 UTF-8 解出来就是乱码（「琼脂」变「��֬」）。
        sys.stdout.buffer.write(
            (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        )
        sys.stdout.buffer.flush()
        return code

    if not argv:
        return emit({"ok": False, "error": "缺少图片路径"}, 2)
    tokens_only = False
    if argv[0] == "--tokens":
        tokens_only = True
        argv = argv[1:]
        if not argv:
            return emit({"ok": False, "error": "缺少图片路径"}, 2)
    try:
        got = tokens_of(argv[0]) if tokens_only else read_base(argv[0])
    except Exception as exc:                                     # noqa: BLE001
        return emit({"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}, 1)
    return emit({"ok": True, "data": got}, 0)


if __name__ == "__main__":
    sys.exit(main())