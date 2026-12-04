"""按 ECHA CHEM 的公开数据填 MSDS 里「组分」那张表（第③步）。

这张表要三样东西：EC 号、CLP 分类、特定浓度限值（SCL）/M 因子。名称、CAS、含量
是第 ①、② 步手里已经有的（配方 + 基础料），只有 EC、分类、SCL 得现查。

四个接口（都不用登录、不用开浏览器，但要 Chrome 的 User-Agent，否则网关 403）：
  物质        /api-substance/v1/substance?searchText=<CAS>           → rmlId / EC
  统一分类    /api-cnl-inventory/harmonized/<rmlId>/classifications   → CLP 附件六那套
  业界申报    /api-cnl-inventory/industry/<rmlId>/classifications     → 各家自我分类 + 申报占比
  分类明细    /api-cnl-inventory/{harmonized|industry}/classification/<cid>
  浓度限值    …/{harmonized|industry}/specific-concentration-limits/<cid>
  M 因子      …/{harmonized|industry}/m-factors/<cid>

取哪一套分类（和公司现有那几份 MSDS 的取法一致，也是 CLP 讲得通的做法）：
  1. 有欧盟统一分类（CLP 附件六）就用它，一条不落；
  2. 没有就用业界申报占比最高的那条自我分类（苋菜红、乙基麦芽酚就是这种）；
  3. 两条都没有（或占比最高那条写着「未分类」）→ 未分类。

SCL / M 因子只认「和上面这套分类沾得上」的：同一物质下别的申报记录里，只要那条
限值针对的危类出现在这套分类里，就记下来。L-薄荷醇的 C > 25 % 在占比第二的
那条记录里（占比最高的那条只报了皮肤刺激性），不这么找就会漏。

查过的结果按 CAS 存在输出目录的「ECHA查询缓存.json」里：同一批产品再跑一遍不再
走网络；断网时只有没查过的那些会空着，日志里会点名。
"""

from __future__ import annotations

import copy
import json
import re
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.table import _Row

from .. import hazard as hz

BASE = "https://chem.echa.europa.eu"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
CACHE_NAME = "ECHA查询缓存.json"
WORKERS = 4

# 版式与象形图改放模块 static/docx/msds/（四份 docx + GHS05..09.png）
_MSDS_DIR = Path(__file__).resolve().parent.parent.parent / "static" / "docx" / "msds"


class EchaError(RuntimeError):
    """网络不通 / 被网关拦了 / 接口改版——总之这次没查到，不是「未分类」。"""


# ------------------------------------------------------------------ HTTP

def _get(path: str, tries: int = 5) -> dict:
    last = ""
    for i in range(tries):
        try:
            req = urllib.request.Request(BASE + path, headers={
                "User-Agent": UA,
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "en-US,en;q=0.9",
                "Referer": BASE + "/",
                "Origin": BASE,
            })
            with urllib.request.urlopen(req, timeout=25) as r:
                body = r.read().decode("utf-8", "replace")
            try:
                return json.loads(body)
            except ValueError:
                return {"items": []}      # 204 / 空体：这项没有
        except urllib.error.HTTPError as e:
            # 404 / 400 = 这条物质没有这项数据，不算错；
            # 500 是 ECHA 自己出错，不能当「没数据」——当没数据就会被判成「未分类」
            if e.code in (400, 404, 405, 204):
                return {"items": []}
            if e.code in (401, 403):
                raise EchaError("ECHA 不让连（HTTP %d）：多半是接口换了或网络被拦" % e.code)
            last = "HTTP %d" % e.code
        except Exception as e:                                   # noqa: BLE001
            last = "%s: %s" % (type(e).__name__, e)
        if i < tries - 1:
            # 2026-12 起 ECHA 的接口动不动就回一个 500（隔一两秒再发就正常），
            # 间隔给足 2、4、6、8 秒；被真拦是 403，走上面的分支，不会在这儿空转。
            time.sleep(2 * (i + 1))
    raise EchaError("连不上 ECHA（%s）" % (last or "超时"))


def _items(d) -> list:
    return (d or {}).get("items") or []


# ------------------------------------------------------------------ 分类文字

# CLP 危类 → 中文。没收录的类目就照英文原样写进去（宁可中英混排，也不瞎翻）
_CN_CLASS = {
    "Expl.": "爆炸物",
    "Flam. Gas": "易燃气体",
    "Aerosol": "气雾剂",
    "Ox. Gas": "氧化性气体",
    "Press. Gas": "加压气体",
    "Flam. Liq.": "易燃液体",
    "Flam. Sol.": "易燃固体",
    "Self-react.": "自反应物质",
    "Pyr. Liq.": "发火液体",
    "Pyr. Sol.": "发火固体",
    "Self-heat.": "自热物质",
    "Water-react.": "遇水放出易燃气体",
    "Ox. Liq.": "氧化性液体",
    "Ox. Sol.": "氧化性固体",
    "Org. Perox.": "有机过氧化物",
    "Met. Corr.": "金属腐蚀性",
    "Acute Tox.": "急性毒性",
    "Skin Corr.": "皮肤腐蚀性",
    "Skin Irrit.": "皮肤刺激性",
    "Skin Sens.": "皮肤致敏性",
    "Eye Dam.": "眼损伤",
    "Eye Irrit.": "眼刺激性",
    "Resp. Sens.": "呼吸道致敏性",
    "Muta.": "致突变性",
    "Carc.": "致癌性",
    "Repr.": "生殖毒性",
    "Lact.": "对哺乳期婴儿的影响",
    "STOT SE": "特异性靶器官毒性(一次接触)",
    "STOT RE": "特异性靶器官毒性(反复接触)",
    "Asp. Tox.": "吸入危害",
    "Aquatic Acute": "水生急性",
    "Aquatic Chronic": "水生慢性",
    "Ozone": "臭氧层",
}

_CN_ROUTE = {"Oral": "经口", "Dermal": "皮肤", "Inhalation": "吸入",
             "Dermal/Inhalation": "皮肤/吸入"}

# CLP 附件一 / 附件六 的类目顺序。§3 那格一个物质判出好几类时照这个排，
# 不是照 ECHA 接口给的顺序——接口今天先给致敏、明天先给皮肤刺激，一换就串。
# 照工人那两版：皮肤刺激性2 H315 眼刺激性2 H319 皮肤致敏性1B H317。
_CLP_ORDER = [
    "Expl.", "Flam. Gas", "Aerosol", "Ox. Gas", "Press. Gas",
    "Flam. Liq.", "Flam. Sol.", "Self-react.", "Pyr. Liq.", "Pyr. Sol.",
    "Self-heat.", "Water-react.", "Ox. Liq.", "Ox. Sol.", "Org. Perox.",
    "Met. Corr.", "Acute Tox.", "Skin Corr.", "Skin Irrit.", "Eye Dam.",
    "Eye Irrit.", "Skin Sens.", "Resp. Sens.", "Muta.", "Carc.", "Repr.",
    "Lact.", "STOT SE", "STOT RE", "Asp. Tox.", "Aquatic Acute",
    "Aquatic Chronic", "Ozone",
]


def _cls_rank(code: str) -> int:
    """这条分类排第几。同一个类目（急性毒性经口/经皮/吸入）算同一位，
    彼此保持原来那条的顺序（工人那版就是吸入、皮肤、经口这么写的）。"""
    raw = (code or "").replace("*", "").strip()
    for i, key in enumerate(_CLP_ORDER):
        if raw.startswith(key):
            return i
    return len(_CLP_ORDER)            # 不认识的排最后，彼此也保持原顺序

_HAZ_RE = re.compile(r"^(?P<cls>.+?)\s+(?P<cat>\d[A-Za-z]?)\s*(?:\((?P<route>[^)]+)\))?$")


def cn_hazard(code: str) -> str:
    """'Acute Tox. 4 (Oral)' → '急性毒性4(经口)'；认不出的原样返回。"""
    raw = (code or "").replace("*", "").strip()
    m = _HAZ_RE.match(raw)
    if not m:
        return _CN_CLASS.get(raw, raw)
    cls, cat, route = m.group("cls").strip(), m.group("cat"), (m.group("route") or "").strip()
    cn = _CN_CLASS.get(cls)
    if not cn:
        return raw
    out = cn + cat
    if route:
        # 接口那串大小写不一定（oral / Oral 都见过），查不到再按首字母大写试一次
        out += "(%s)" % (_CN_ROUTE.get(route)
                         or _CN_ROUTE.get(route[:1].upper() + route[1:].lower(), route))
    return out


def _hazards(cid: str, kind: str) -> list[tuple[str, list[str]]]:
    """一条分类记录里的全部危类：[(英文危类, [H 码…]), …]，按接口给的顺序。"""
    out: list[tuple[str, list[str]]] = []
    seen: set[str] = set()
    for it in _items(_get("/api-cnl-inventory/%s/classification/%s" % (kind, cid))):
        code = (it.get("hazardClassAndCategoryCode") or "").replace("*", "").strip()
        if not code or code in seen:
            continue
        seen.add(code)
        hs = [h.get("hazardStatementCode") for h in (it.get("hazardStatements") or [])
              if h.get("hazardStatementCode")]
        out.append((code, hs))
    return out


def _en_text(haz: list[tuple[str, list[str]]]) -> str:
    rows = sorted(haz, key=lambda x: _cls_rank(x[0]))
    return " / ".join("%s%s" % (c, (" " + " ".join(h)) if h else "") for c, h in rows)


def _sort_clp_en(en: str) -> str:
    """缓存里那串英文分类按 CLP 类序理一遍（只动顺序，一个字不改）。"""
    parts = [x.strip() for x in (en or "").split(" / ") if x.strip()]
    return " / ".join(sorted(parts, key=_cls_rank))


def _join_cls(cn: str, hs: list[str]) -> str:
    """类名 + H 码：类名以「)」结尾就贴着写（照工人那版：急性毒性4(经口)H302），
    其余空一格（皮肤刺激性2 H315）。"""
    if not hs:
        return cn
    return cn + ("" if cn.endswith(")") else " ") + " ".join(hs)


def _cn_text(haz: list[tuple[str, list[str]]]) -> str:
    # 多条分类之间断行（照工人那版 MSDS 第 3.2 部分那个格子：一行一类，
    # 「急性毒性4(经口)H302\n皮肤刺激性2 H315\n……」），不空格连写、也不用「 / 」；
    # 单条内部类名与 H 码的间隔见 _join_cls。
    rows = sorted(haz, key=lambda x: _cls_rank(x[0]))
    return "\n".join(_join_cls(cn_hazard(c), h) for c, h in rows)


_H_TAIL_RE = re.compile(r"^(?P<head>.+?)\s+(?P<hs>(?:H\d{3}\s*)+)$")


def _cn_from_en(en: str) -> str:
    """把缓存里那串英文分类（'Skin Sens. 1B H317 / Skin Irrit. 2 H315'）重新译一遍。

    缓存是几天前查的，里面连中文都是当时算好的；改叫法 / 改分隔符以后只有重译才能跟上，
    不然查一次 ECHA 就得等缓存过期。英文那串一直在，按它重算中文最省事。
    """
    out: list[tuple[str, str]] = []
    for part in (en or "").split("/"):
        part = part.strip()
        if not part:
            continue
        m = _H_TAIL_RE.match(part)
        if m:
            out.append((m.group("head"),
                        _join_cls(cn_hazard(m.group("head")), m.group("hs").split())))
        else:
            out.append((part, cn_hazard(part)))
    out.sort(key=lambda x: _cls_rank(x[0]))
    return "\n".join(t for _, t in out)


def _pick_industry(ind: list[dict]) -> dict | None:
    """业界那堆自我申报里挑一条。

    ECHA 会给其中一条打 prominent（业界与监管都认的那条），它常常**不是**占比最高的：
    乙酸己酯占比最高那条写「易燃液体 + 水生慢性2」，而标定的那条只有「易燃液体」，
    公司现有 MSDS 上印的也是后者。所以先看标定，没有标定再按占比取最高。
    """
    if not ind:
        return None
    prom = [r for r in ind if r.get("isProminentFlag")]
    pool = prom or ind
    return sorted(pool, key=lambda x: -(x.get("substanceNotificationPercentage") or 0))[0]


_AQUATIC_RE = re.compile(r"H4(?:00|1[0-3])")      # H400 / H410 / H411 / H412 / H413


def _has_aquatic(hz) -> bool:
    """这套分类里有没有水生危类（M 因子只管 H400/H410 这几条）。

    传危类集合（{'Aquatic Chronic 2', …}）或那串分类文本（clp_en）都行。
    """
    items = ([str(c or "").strip() for c in hz]
             if isinstance(hz, (set, frozenset, list, tuple))
             else [str(hz or "")])
    return any(s.startswith("Aquatic") or _AQUATIC_RE.search(s) for s in items)


def _scl_mf(chosen: list[tuple[str, dict]],
            hz_codes: set[str]) -> tuple[str, str, dict[str, str], dict[str, str]]:
    """只在这几条记录里找 SCL 与 M 因子：统一分类那条 + 挑中的业界那条。

    不去扫别的申报记录——别条上的限值/因子跟这套分类不是一件事，抄过来就是错
    （薄荷油会在别条上抄到一个 M=1，而它自己那条根本没有）。

    返回值第 3、4 项是「按危类」的限值表：{危类: 限值原文} 与 {危类: harmonized|industry}。
    第 2 部分判定要按危类卡（芳樟醇那条只管 Eye Irrit. 2），所以来源也得跟着记下来，
    好让 hazard 那边按口径决定套不套。
    """
    scl: list[str] = []
    mf: list[int] = []
    smap: dict[str, str] = {}
    ssrc: dict[str, str] = {}
    for kind, rec in chosen:
        cid = rec.get("classificationId")
        if not cid:
            continue
        for it in _items(_get("/api-cnl-inventory/%s/specific-concentration-limits/%s"
                              % (kind, cid))):
            for v in (it.get("values") or []):
                rng = (v.get("concentrationRange") or "").strip()
                if not rng:
                    continue
                hits = {((h.get("hazardClassAndCategoryCode") or "").replace("*", "").strip())
                        for h in (v.get("hazards") or [])}
                if not hits or (hits & hz_codes):
                    if rng not in scl:
                        scl.append(rng)
                    for h in sorted(x for x in hits if x):
                        if h not in smap:
                            smap[h] = rng
                            ssrc[h] = kind
        for it in _items(_get("/api-cnl-inventory/%s/m-factors/%s" % (kind, cid))):
            for k in ("mfactorAcute", "mfactorChronic"):
                v = it.get(k)
                if isinstance(v, (int, float)) and int(v) not in mf:
                    mf.append(int(v))
    m = ""
    if mf:
        m = "M=%s" % "/".join(str(x) for x in mf)
    return " ; ".join(scl), m, smap, ssrc


# ------------------------------------------------------------------ 一条物质

def _lookup_one(cas: str) -> dict:
    """查一条 CAS。返回 {ec,index,clp_en,clp_cn,scl,mf,source,note,ok}。

    分类取「统一分类（CLP 附件六）」与「业界申报里那条标定的」的并集：
    附件六只列它管到的那几条（芳樟醇只列了皮肤致敏），其余危类仍由企业自我分类，
    两边合起来才是这个物质完整的分类——公司现有的 MSDS 就是这么写的，逐条对过。
    没有统一分类的，就只有业界那条；两条都没有 = 未分类。
    """
    got = _get("/api-substance/v1/substance?searchText=%s&pageIndex=1&pageSize=100" % cas)
    items = _items(got)
    if not items:
        return {"ok": False, "note": "ECHA 里没有这个 CAS", "source": ""}
    idx = items[0].get("substanceIndex") or {}
    # 搜「7631-86-9」这类也可能带出相近条目：优先取 CAS 完全一致的那条
    for it in items:
        si = it.get("substanceIndex") or {}
        if (si.get("rmlCas") or "").strip() == cas:
            idx = si
            break
    rml = idx.get("rmlId")
    rec: dict = {"ok": True, "ec": (idx.get("rmlEc") or "").strip(),
                 "name": idx.get("rmlName") or "", "index": "-",
                 "clp_en": "", "clp_cn": "", "scl": "", "mf": "",
                 "source": "", "note": ""}
    if not rml:
        return dict(rec, ok=False, note="ECHA 只给了名字，没有物质编号")

    harm = _items(_get("/api-cnl-inventory/harmonized/%s/classifications" % rml))
    ind = _items(_get("/api-cnl-inventory/industry/%s/classifications" % rml))
    harm_rec = harm[0] if harm else None
    ind_rec = _pick_industry(ind)

    hz: list[tuple[str, list[str]]] = []
    seen: set[str] = set()

    def add(pairs) -> None:
        for code, hs in pairs:
            if code and code not in seen:
                seen.add(code)
                hz.append((code, hs))

    if harm_rec:
        rec["index"] = (harm_rec.get("indexNumber") or "-").strip() or "-"
        add(_hazards(harm_rec.get("classificationId") or "", "harmonized"))
    ind_hz: list = []
    if ind_rec and not ind_rec.get("notClassifiedOrNoGhs"):
        ind_hz = _hazards(ind_rec.get("classificationId") or "", "industry")
        add(ind_hz)

    rec["clp_en"] = _en_text(hz)
    rec["clp_cn"] = _cn_text(hz)

    src: list[str] = []
    if harm_rec:
        src.append("统一分类(附件六)")
    if ind_hz:
        pct = ind_rec.get("substanceNotificationPercentage")
        src.append("业界%s %s%%" % ("标定" if ind_rec.get("isProminentFlag") else "最高",
                                   ("%g" % pct) if pct is not None else "?"))
    if not src:
        pct = (ind_rec or {}).get("substanceNotificationPercentage")
        src.append("未分类" + ("（业界 %g%% 报未分类）" % pct if pct is not None else ""))
    rec["source"] = " + ".join(src)

    chosen: list[tuple[str, dict]] = []
    if harm_rec:
        chosen.append(("harmonized", harm_rec))
    if ind_rec:
        chosen.append(("industry", ind_rec))
    codes = {c for c, _h in hz}
    scl, mf, smap, ssrc = _scl_mf(chosen, codes) if codes else ("", "", {}, {})
    if mf and not _has_aquatic(codes):
        # M 因子只属于水生毒性（急性 M 对 H400、慢性 M 对 H410）。这条物质的分类里
        # 一条水生危类都没有，那 M 就不是给它算的——ECHA 上它挂在别的申报记录下，
        # 抄过来会在 MSDS 第 3.2 部分印出一个别的危类的 M 因子
        # （2-甲基丁酸乙酯 7452-79-1 就是这么被标成 M=1 的，工人那版是「-」）。
        mf = ""
    rec["scl"], rec["mf"] = scl, mf
    rec["scl_map"], rec["scl_map_src"] = smap, ssrc
    rec["fetched"] = time.strftime("%Y-%m-%d %H:%M:%S")
    return rec


# ------------------------------------------------------------------ 缓存

def _cache_path(outdir: Path) -> Path:
    return Path(outdir) / CACHE_NAME


def load_cache(outdir: Path) -> dict:
    p = _cache_path(outdir)
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        items = data.get("items") or {}
        # 缓存里连中文分类都是当时算好的。改叫法（眼睛刺激性→眼刺激性）、改分隔符
        # （「A / B」→「A B」）以后，只有按英文那串重译一遍才跟得上；英文一直在缓存里。
        stale: list[str] = []
        for kas, rec in items.items():
            if not isinstance(rec, dict):
                continue
            mf = rec.get("mf") or ""
            if mf.startswith("M:"):          # 缓存里万一是 M:1，统一成 M=1
                rec["mf"] = mf = "M=" + mf[2:]
            en = rec.get("clp_en") or ""
            if en.strip():
                en = _sort_clp_en(en)
                rec["clp_en"] = en
                rec["clp_cn"] = _cn_from_en(en)
            elif " / " in (rec.get("clp_cn") or ""):
                rec["clp_cn"] = rec["clp_cn"].replace(" / ", "\n")
            # 缓存是上一版算的：那时候不论什么危类都把 M 因子抄进第 3.2 部分，
            # 分类里没有水生危类的物质（2-甲基丁酸乙酯 7452-79-1）被标成 M=1。
            # 这里就地清掉，不用重查 ECHA。
            if mf and not _has_aquatic(en or rec.get("clp_cn") or ""):
                rec["mf"] = ""
            # 老缓存只存了一串限值原文，分不出挂在哪条危类上。第 2 部分要按危类卡，
            # 这种记录丢掉重查（有 SCL 的物质极少，重查就查这一两条）。
            if rec.get("scl") and "scl_map" not in rec:
                stale.append(kas)
        for kas in stale:
            items.pop(kas, None)
        return items
    except Exception:                                            # noqa: BLE001
        return {}                    # 缓存坏了就当没有，重查一遍


def save_cache(outdir: Path, cache: dict) -> None:
    p = _cache_path(outdir)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"version": 1, "items": cache}, ensure_ascii=False, indent=1),
                     encoding="utf-8")
    except OSError:
        pass                          # 存不下也不影响这次出表


def lookup_many(cases, outdir: Path, force: bool = False,
                log=None) -> tuple[dict, dict]:
    """一批 CAS → {cas: 结果}。查过的走缓存；返回 (结果, {cas: 错误话})。"""
    cache = {} if force else load_cache(outdir)
    todo = [c for c in dict.fromkeys(cases) if c and (force or c not in cache)]
    errors: dict[str, str] = {}
    done = 0
    lock = threading.Lock()

    def one(cas: str) -> None:
        nonlocal done
        try:
            cache[cas] = _lookup_one(cas)
        except EchaError as e:
            errors[cas] = str(e)
            cache[cas] = {"ok": False, "note": str(e), "source": ""}
        except Exception as e:                                   # noqa: BLE001
            errors[cas] = "%s: %s" % (type(e).__name__, e)
            cache[cas] = {"ok": False, "note": errors[cas], "source": ""}
        with lock:
            done += 1
            if log and done % 5 == 0:
                log("   查 ECHA %d/%d…" % (done, len(todo)))

    if todo:
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            list(pool.map(one, todo))
        save_cache(outdir, cache)
    return {c: cache.get(c) or {} for c in cases}, errors


def lookup_one(cas: str, outdir: Path, force: bool = False) -> dict:
    """查一个 CAS —— 页面第③步「查一个 CAS」那一格用的。

    跟自动填表走同一条路（同一个接口、同一个缓存文件），区别只是不写进那四份表：
    查完不改任何状态，想核哪一条就核哪一条。
    返回 _lookup_one 的字典，另加 cached=True/False 说明这条是这次上网查的还是缓存里取的。
    """
    key = (cas or "").strip()
    cache = {} if force else load_cache(outdir)
    rec = cache.get(key)
    hit = rec is not None
    if rec is None:
        rec = _lookup_one(key)          # 接口/网络错误直接抛给页面（EchaError 里是中文话）
        cache[key] = rec
        save_cache(outdir, cache)
    out = dict(rec)
    out["cached"] = hit
    return out


# ------------------------------------------------------------------ 含量：范围

# 客户版 MSDS 写的是范围，不是具体百分比。这套档位是从公司现有那几份 MSDS 里
# 归纳出来的（6.284→5.000-10.000、0.050→0.010-0.100、0.004→0.001-0.010、
# 15.552→15.000-20.000、71.352→65.000-75.000…，逐个对得上）：
# 取「下界不超过它的最靠上那一档」，所以档位的下界必须一个比一个大、不许重复，
# 否则重叠的那两档谁生效就看书写顺序了。
_RANGES = [(0.001, 0.010), (0.010, 0.100), (0.100, 1.000),
           (1.000, 5.000), (5.000, 10.000), (10.000, 15.000), (15.000, 20.000),
           (20.000, 25.000), (25.000, 50.000), (50.000, 65.000), (65.000, 75.000),
           (75.000, 100.000)]


def range_of(value: float) -> str:
    lo, hi = _RANGES[0]
    for a, b in _RANGES:
        if a <= value:
            lo, hi = a, b
    return "%.3f-%.3f" % (lo, hi)


# ------------------------------------------------------------------ 模板

# 四份固定版式（客户版/海关版 × 中/英），文件名与 static/docx/msds 下的一致
_TEMPLATES = (
    {"key": "customer_ch", "name": "MSDS-客户版-CH", "scope": "客户", "lang": "ch",
     "file": "msds_customer_ch.docx"},
    {"key": "customer_en", "name": "MSDS-客户版-EN", "scope": "客户", "lang": "en",
     "file": "msds_customer_en.docx"},
    {"key": "customs_ch", "name": "MSDS-海关版-CH", "scope": "海关", "lang": "ch",
     "file": "msds_customs_ch.docx"},
    {"key": "customs_en", "name": "MSDS-海关版-EN", "scope": "海关", "lang": "en",
     "file": "msds_customs_en.docx"},
)


def templates() -> list:
    """四份固定版式（客户版/海关版 × 中/英），文件在 static/docx/msds/ 下。"""
    out = []
    for spec in _TEMPLATES:
        path = _MSDS_DIR / spec["file"]
        item = dict(spec)
        item["path"] = path
        item["exists"] = path.exists()
        out.append(item)
    return out


def template_path(key: str) -> Path:
    """按 key 取一份版式（customer_ch / customer_en / customs_ch / customs_en）。"""
    for spec in templates():
        if spec["key"] == key:
            return spec["path"]
    raise ValueError("没有这份 MSDS 版式：%s" % key)
@dataclass
class MsdsRow:
    name: str
    cas: str
    pct: str
    ec: str = ""
    index: str = "-"
    clp: str = "-"
    scl: str = "-"
    # 这一行「本来」是多少（第 2 部分加和用它加权）。pct 是印在表上的写法：客户版
    # 是档位（15.000-20.000），海关版是具体值（15.552）。加权不能拿档位上限来算，
    # 否则 L-薄荷醇这类会被顶到 SCL 门槛外面，第 2 部分就判丢了。None = 没单独记。
    wt: float | None = None


@dataclass
class MsdsResult:
    out_path: Path
    rows: int
    missing: int                       # 没查到 EC/分类的行数
    warnings: list[str] = field(default_factory=list)
    hazard: str = ""                   # 第 2 部分判成哪几类（一句话）


def find_table(doc):
    """MSDS 里「组分」那张表：4 列、表头写着「组分」或 Component。"""
    for t in doc.tables:
        try:
            if len(t.columns) != 4 or not len(t.rows):
                continue
        except Exception:                                        # noqa: BLE001
            continue
        head = " ".join(c.text for c in t.rows[0].cells).lower()
        if "组分" in head or "component" in head:
            return t
    return None


def _set_para(p, text: str) -> None:
    """换一段的字，保住这一段的字体字号：复用第一个 run，其余清空。"""
    if p.runs:
        p.runs[0].text = text
        for r in p.runs[1:]:
            r.text = ""
    else:
        p.add_run(text)


def _drop_empty_runs(p, keep: int = 1) -> None:
    """把换完变成空串的 run 拆掉（至少留一个）。

    只把字清空、run 本身留着，WPS 打开时那几个空 run 偶尔会在格子里叠出一道
    看不清的糊影——第 16 部分制表日期左边那道影子就是这么来的（见 _write_section16）。
    """
    for r in list(p.runs)[keep:]:
        if not r.text:
            r._r.getparent().remove(r._r)


def _set_para_chem(p, text: str) -> None:
    """写理化数：H2O 的那个 2 排成真下角标，和样张一致。

    样张（报关版那两份）里 solubility 是三截 run：'4.10g / 100gH' + 下角标 '2' + 'O'。
    整串塞进第一个 run 会把上下标抹平，屏幕上就成 H2O —— 客户版模板本来也是平排，
    所以以前四份一起平着出。这里统一按分子式重排：不含 H2O 的照 _set_para 走。
    """
    if "H2O" not in (text or ""):
        _set_para(p, text)
        return
    runs = list(p.runs)
    proto = None
    if runs:
        rpr = runs[0]._r.find(qn("w:rPr"))
        proto = copy.deepcopy(rpr) if rpr is not None else None
        for r in runs:
            r._r.getparent().remove(r._r)
    pieces: list[tuple[str, bool]] = []
    first = True
    for seg in text.split("H2O"):
        if not first:
            pieces += [("H", False), ("2", True), ("O", False)]
        if seg:
            pieces.append((seg, False))
        first = False
    for seg, sub in pieces:
        r = p.add_run(seg)
        if proto is not None:
            r._r.insert(0, copy.deepcopy(proto))
        if sub:
            r.font.subscript = True


_DOT_ONLY = {"·", "•", "・", ".", "。"}


def _strip_tail_dots(doc) -> int:
    """收掉正文末尾只剩一个「·」的段落（模板里带进来的，实物上没有）。

    MSDS-客户版-CH.docx 那张签收表后面吊着一段「·」：Word 里像个句点，打印或转
    PDF 就是制表日期下面一个点。模板是工位自己那份，程序出手收掉，不去改模板文件；
    只收拾最后一张表之后的段落，正文里的标点一个不碰。
    """
    body = doc.element.body
    kids = list(body)
    last_tbl = max((i for i, el in enumerate(kids) if el.tag == qn("w:tbl")), default=-1)
    gone = 0
    for el in kids[last_tbl + 1:]:
        if el.tag != qn("w:p"):
            continue
        text = "".join(t.text or "" for t in el.iter(qn("w:t"))).strip()
        if text in _DOT_ONLY:
            body.remove(el)
            gone += 1
    return gone


def _set_lines(cell, lines: list[str]) -> None:
    """一格写多行（名字 / CAS / EC / Index）：模板里有几段就写几段，不够就照最后一段补。"""
    paras = cell.paragraphs
    while len(paras) < len(lines):
        import copy as _copy
        last = paras[-1]
        last._p.addnext(_copy.deepcopy(last._p))
        paras = cell.paragraphs
    for p, text in zip(paras, lines):
        _set_para(p, text)
    for p in paras[len(lines):]:
        _set_para(p, "")


def _clp_lines(text: str) -> list[str]:
    """第 3 部分「危害分类」那一格拆成一行一类。

    中文那份本来就是用换行连的（见 _cn_text，另见下面的单段落分支）；
    英文那份存的是「A / B / C」，印的时候照工人那版 MSDS 一行一类，
    不许挤成一行用「 / 」隔开——一行一类，客户一眼能数出判了几类。
    """
    parts = [x.strip() for x in (text or "").split(" / ")]
    parts = [x for x in parts if x]
    return parts or ["-"]


def _write_row(row, it: MsdsRow) -> None:
    cells = row.cells
    _set_lines(cells[0], [it.name,
                          "CAS:%s" % it.cas if it.cas else "CAS:-",
                          "EC:%s" % it.ec if it.ec else "EC:-",
                          "Index NO.:%s" % (it.index or "-")])
    if len(cells) > 1:
        _set_para(cells[1].paragraphs[0], it.pct)
    if len(cells) > 2:
        parts = _clp_lines(it.clp)
        if len(parts) > 1:                     # 英文那串「A / B / C」：一类一段
            _set_lines(cells[2], parts)
        else:                                 # 中文那串是「A\nB」：照旧一段内换行
            _set_para(cells[2].paragraphs[0], it.clp or "-")
    if len(cells) > 3:
        _set_para(cells[3].paragraphs[0], it.scl or "-")


# ------------------------------------------- 第 11 部分 毒性资料 / 第 12 部分 生态资料

# 这两张表的数不在分类接口里，在 ECHA 的「注册卷宗」里（见 src/tox.py）：
#   11 部分 LD50(经口/经皮)、LC50(吸入)   ← 卷宗 7.2.1 / 7.2.3 / 7.2.2
#   12 部分 鱼 / 甲壳纲 / 藻类            ← 卷宗 6.1.1 / 6.1.3 / 6.1.5
# 卷宗里没有的写「无数据」；查不到卷宗整行也写「无数据」，绝不拿别的物质顶。
# 致癌性那张表（IARC / NTP）跟着按实际组分重排，值仍是「未列入」
# （IARC / NTP 名单不在 ECHA，翻不了，照模板写法）。
_T11_COLS = (("name", ("组分名称", "component", "substance")),
             ("oral", ("经口", "oral")),
             ("dermal", ("经皮", "dermal")),
             ("inhal", ("吸入", "inhal")))
_T11_CARC = (("name", ("组分名称", "component", "substance")),
             ("iarc", ("iarc",)),
             ("ntp", ("ntp",)))
_T12_COLS = (("name", ("组分", "component", "substance")),
             ("fish", ("鱼", "fish")),
             ("daph", ("甲壳", "crustacean", "invertebrat", "daphnia")),
             ("algae", ("藻", "algae", "plant")))

_NO_DATA_CH = "无数据"
_NO_DATA_EN = "No Data"

# 第 11 部分「其他信息」那十行：模板里原本写死了上一个产品的结论，这里按危类对回去，
# 由第 2 部分的同一份判定重写（键＝标签去掉空格与连字符后的小写形式）。
_OTHERS_FAM = {
    "皮肤腐蚀/刺激": "skin",
    "严重眼损伤/刺激": "eye",
    "严重眼损伤/眼刺激": "eye",
    "皮肤致敏": "sens",
    "呼吸致敏": "resp",
    "呼吸道致敏": "resp",
    "生殖毒性": "repr",
    "特异性靶器官系统毒性单次接触": "stot_se",
    "特异性靶器官系统毒性反复接触": "stot_re",
    "异性靶器官系统毒性反复接触": "stot_re",     # 模板里就是这个错字，照认
    "吸入危害": "asp",
    "生殖细胞致突变性": "muta",
    "skincorrosion/irritation": "skin",
    "seriouseyedamage/irritation": "eye",
    "skinsensitization": "sens",
    "respiratorysensitization": "resp",
    "reproductivetoxicity": "repr",
    "stotsingleexposure": "stot_se",
    "stotrepeatedexposure": "stot_re",
    "aspirationhazard": "asp",
    "germcellmutagenicity": "muta",
}
# 「生殖毒性附加危害」（对哺乳婴儿的损害）引擎不判这一档，照模板留「不符合」
_NOT_MET_CH = "根据现有资料，不符合分类标准"
_NOT_MET_EN = "Based on available data, the classification criteria are not met"


def _norm_lbl(s: str) -> str:
    return re.sub(r"[\s\-－–—_·]+", "", s).strip().lower()


def _find_hdr(tbl, needles: tuple[str, ...], limit: int = 8) -> int:
    """表里第几行是表头（几个关键词都在这行里）。找不到返回 -1。"""
    for i, r in enumerate(list(tbl.rows)[:limit]):
        try:
            txt = " ".join(c.text.lower() for c in r.cells)
        except Exception:                                        # noqa: BLE001
            continue
        if all(n in txt for n in needles):
            return i
    return -1


def _kinds(cells, spec) -> list[str]:
    """这一行每格是哪一列（按表头文字认，中英模板列数不一样也能对上）。"""
    out: list[str] = []
    for c in cells:
        t = c.text.strip().lower()
        k = ""
        for key, pats in spec:
            if any(p in t for p in pats):
                k = key
                break
        out.append(k)
    return out


def _fill_cells(row, kinds: list[str], vals: dict) -> None:
    for k, c in zip(kinds, row.cells):
        if not k:
            continue
        _set_para(c.paragraphs[0], vals.get(k, ""))


def _rebuild(tbl, start: int, stop: int, n: int, write) -> None:
    """把 [start, stop) 这几行数据删掉，照第一行做样板插 n 行，逐行交给 write 填。"""
    import copy as _copy
    from docx.table import _Row
    trs = list(tbl._tbl.tr_lst)
    proto = _copy.deepcopy(trs[start])
    stop_tr = trs[stop] if stop < len(trs) else None
    for tr in trs[start:stop]:
        tr.getparent().remove(tr)
    for i in range(n):
        new = _copy.deepcopy(proto)
        if stop_tr is not None:
            stop_tr.addprevious(new)
        else:
            tbl._tbl.append(new)
        write(_Row(new, tbl), i)


def _write_section11(doc, rows: list, tox: dict, none_txt: str,
                     warns: list[str], hazard_res=None) -> int:
    """第 11 部分：急性毒性表与致癌性表都按实际组分重排，急性毒性那几列按卷宗填，
    最后那十行「其他信息」按第 2 部分的同一份判定重写（模板里原本是死字）。

    返回「有几项 ECHA 卷宗里没有」。
    """
    tbl = None
    for t in doc.tables:
        if _find_hdr(t, ("ld50",)) >= 0:
            tbl = t
            break
    if tbl is None:
        warns.append("第 11 部分那张「急性毒性」表没找到，这部分照模板没动")
        return 0
    hdr = _find_hdr(tbl, ("ld50",))
    kinds = _kinds(tbl.rows[hdr].cells, _T11_COLS)
    ch = "组分名称" in " ".join(c.text for c in tbl.rows[hdr].cells)
    no = _NO_DATA_CH if ch else _NO_DATA_EN

    # 行块划分：表头 →（致癌性）→（其他信息）
    carc, others = -1, -1
    for j in range(hdr + 1, len(tbl.rows)):
        t0 = tbl.rows[j].cells[0].text.strip().lower()
        if carc < 0 and t0 in ("致癌性", "carcinogenicity"):
            carc = j
        if carc >= 0 and t0 in ("其他信息", "others"):
            others = j
            break
    if carc < 0:
        warns.append("第 11 部分里找不到「致癌性」那一行，急性毒性那几张表没敢动")
        return 0

    # 「其他信息」那十行原样留着，先把行对象抓住（下面重排会把行号冲掉）
    others_trs = list(tbl._tbl.tr_lst)[others + 1:] if others >= 0 else []
    if others < 0 and hazard_res is not None:
        warns.append("第 11 部分里找不到「其他信息」那一行，那十行照模板没动")

    # 先重排后面的致癌性块（在前面删行不影响前面的行号）
    if others > carc + 1:
        kinds2 = _kinds(tbl.rows[carc + 1].cells, _T11_CARC)
        not_listed = "未列入" if ch else "Not Listed"

        def w2(row, i):
            vals = {"name": rows[i].name, "iarc": not_listed, "ntp": not_listed}
            _fill_cells(row, kinds2, vals)

        _rebuild(tbl, carc + 2, others, len(rows), w2)

    miss = 0

    def w1(row, i):
        nonlocal miss
        it = rows[i]
        rec = tox.get(it.cas) or {}
        vals = {"name": it.name}
        for key in ("oral", "dermal", "inhal"):
            v = (rec.get(key + "_ch") if ch else rec.get(key + "_en")) or no
            if v == no:
                miss += 1
            vals[key] = v
        _fill_cells(row, kinds, vals)

    _rebuild(tbl, hdr + 1, carc, len(rows), w1)

    # 「其他信息」块：判到哪类就写 H 码原话 + 类别，没判到就写「不符合分类标准」。
    # 急性毒性、致癌性、水生环境不在这十行里（各自有专门的表）。
    if hazard_res is not None and others_trs:
        from docx.table import _Row as _Row11
        judged = {}
        for v in getattr(hazard_res, "verdicts", []):
            s = hz.h_sentence(v, "ch" if ch else "en")
            if s and v.fam not in judged:
                judged[v.fam] = s
        not_met = _NOT_MET_CH if ch else _NOT_MET_EN
        for tr in others_trs:
            cells = _Row11(tr, tbl).cells
            fam = _OTHERS_FAM.get(_norm_lbl(cells[0].text))
            if not fam:
                continue
            _set_para(cells[-1].paragraphs[0], judged.get(fam, not_met))
    return miss


def _write_section12(doc, rows: list, tox: dict, none_txt: str,
                     hazard_res, warns: list[str]) -> int:
    """第 12 部分：鱼 / 甲壳纲 / 藻类按卷宗填，慢性那一行按第 2 部分的判定写。

    返回「有几项 ECHA 卷宗里没有」。
    """
    tbl = None
    for t in doc.tables:
        if _find_hdr(t, ("fish",)) >= 0 and _find_hdr(t, ("crustacean",)) >= 0:
            tbl = t
            break
        if _find_hdr(t, ("鱼",)) >= 0 and _find_hdr(t, ("甲壳",)) >= 0:
            tbl = t
            break
    if tbl is None:
        warns.append("第 12 部分那张「急性水生毒性」表没找到，这部分照模板没动")
        return 0
    hdr = _find_hdr(tbl, ("fish",))
    if hdr < 0:
        hdr = _find_hdr(tbl, ("鱼",))
    kinds = _kinds(tbl.rows[hdr].cells, _T12_COLS)
    ch = "组分" in " ".join(c.text for c in tbl.rows[hdr].cells)
    no = _NO_DATA_CH if ch else _NO_DATA_EN

    stop = -1
    for j in range(hdr + 1, len(tbl.rows)):
        t0 = tbl.rows[j].cells[0].text.strip().lower()
        if t0.startswith("慢性水生毒性") or t0.startswith("chronic aquatic"):
            stop = j
            break
    if stop < 0:
        warns.append("第 12 部分里找不到「慢性水生毒性」那一行，这部分没敢动")
        return 0

    miss = 0

    def w(row, i):
        nonlocal miss
        it = rows[i]
        rec = tox.get(it.cas) or {}
        vals = {"name": it.name}
        for key in ("fish", "daph", "algae"):
            v = (rec.get(key + "_ch") if ch else rec.get(key + "_en")) or no
            if v == no:
                miss += 1
            vals[key] = v
        _fill_cells(row, kinds, vals)

    chronic_tr = list(tbl._tbl.tr_lst)[stop]      # 删行会挪位置，先把这一行抓住
    _rebuild(tbl, hdr + 1, stop, len(rows), w)

    # 慢性那一行：整个混合物判成水生慢性几类（第 2 部分已经判过，同一套数）
    cat, v_chronic = "", None
    if hazard_res is not None:
        for v in getattr(hazard_res, "verdicts", []):
            if v.fam == "aq_chronic":
                cat, v_chronic = v.cat, v
                break
    if cat:
        # 写 H 码原话，别再只给一句「水生慢性」：对水生生物有毒并具有长期持续影响。(类别 2)
        txt = hz.h_sentence(v_chronic, "ch" if ch else "en") or (
            ("水生慢性。(类别 %s)" % cat) if ch else ("Aquatic Chronic.(Category %s)" % cat))
    else:
        txt = "无资料" if ch else "No information available"
    from docx.table import _Row
    cell = _Row(chronic_tr, tbl).cells[0]
    old = cell.text.strip()
    m = re.match(r"^([^：:]+[：:])\s*", old)
    _set_para(cell.paragraphs[0], (m.group(1) if m else "") + txt)
    return miss


# 制表人：中文那两份印中文名，英文那两份印英文名。模板里这一对是「李国澳 / Guoao,Li」，
# 换人时在这里加一行，四份 MSDS 一起对上（表里没有的，英文那份照中文印，不瞎拼拼音）。
_NAME_EN = {"李国澳": "Guoao,Li"}


def _name_en(name: str) -> str:
    """中文名 → 英文名；没登记的、本来就是英文的，原样返回。"""
    n = (name or "").strip()
    if not n or n.isascii():
        return n
    from ..text_en import name_en as _registered

    hit = _registered(n)
    if hit:
        return hit
    if n in _NAME_EN:
        return _NAME_EN[n]
    for cn, en in _NAME_EN.items():
        if cn in n:
            return n.replace(cn, en)
    return n


def _write_section16(doc, sign: dict | None, warns: list[str]) -> None:
    """第 16 部分末尾那张签收表：制表人（签名）与制表日期换成这次填的。

    表格本身不动，只换这两格的值。模板里留着的是上一批的「签名:李国澳 / 2026.10.21.」——
    换个人制表、换个月份制表，不改就印错。
      · 制表人：中文模板写「签名:」，英文模板写「Signature: 」；留空照模板（公司默认那位）
      · 制表日期：认 2026-11-26 / 2026.11.26 / 2026/11/26 / 20261126，统一写成 2026.11.26.；
                 留空印生成当天（模板里的 2026.10.21. 是上一批的日期，不该照抄）
    """
    if sign is None:
        return
    tbl = None
    for t in doc.tables:
        for r in t.rows:
            if _norm_lbl(r.cells[0].text) in ("制表日期", "dateofissue"):
                tbl = t
                break
        if tbl is not None:
            break
    if tbl is None:
        warns.append("第 16 部分里找不到「制表日期」那一行，制表人／日期照模板没动")
        return

    by = str((sign or {}).get("by") or "").strip().replace("\n", " ")
    when = str((sign or {}).get("date") or "").strip()
    from datetime import date as _date
    day = _date.today()
    if when:
        nums = re.findall(r"\d+", when)
        if len(nums) == 1 and len(nums[0]) == 8:
            nums = [nums[0][:4], nums[0][4:6], nums[0][6:]]
        try:
            y, m, d = (int(nums[0]), int(nums[1]), int(nums[2]))
            day = _date(y, m, d)
        except (IndexError, ValueError):
            warns.append("制表日期「%s」认不出（写 2026.11.26 这种），照今天印" % when)
    stamp = "%04d.%02d.%02d." % (day.year, day.month, day.day)

    # 两行（制表人 / 制表日期）用同一段前导空白，否则一个贴着竖线、一个缩进去，
    # 打印出来就是「Signature: …」比「2026.12.04.」靠右一截（用户截图里就是没对齐）。
    lead = ""
    date_par = None
    for r in tbl.rows:
        if _norm_lbl(r.cells[0].text).rstrip(":：") in ("制表日期", "dateofissue"):
            lead = re.match(r"^[\s\u3000]*", r.cells[-1].text or "").group(0)
            date_par = r.cells[-1].paragraphs[0]
            break

    for r in tbl.rows:
        lab = _norm_lbl(r.cells[0].text).rstrip(":：")
        cell = r.cells[-1]
        if lab in ("制表日期", "dateofissue"):
            # 模板那格前面带个全角空格（「　2026.10.21.」），照它留着：抹掉以后日期会贴到
            # 格子左边的竖线上，看着像糊掉了一个字（用户截图里那道影子就是这个）。
            _set_para(cell.paragraphs[0], lead + stamp)
            _drop_empty_runs(cell.paragraphs[0])
        elif lab in ("制表人", "preparedby") and by:
            old = cell.text.strip()
            m = re.match(r"^(签名[:：]|Signature\s*[:：])\s*", old)
            # 前缀照模板的样子：中文那份是「签名:」（不带空格），英文那份是「Signature: 」
            # 带一个空格——照着原样写，不然英文那格会挤成「Signature:Guoao,Li」
            if m:
                prefix = "Signature: " if m.group(1)[:1].isascii() else "签名:"
            else:
                prefix = "签名:" if "制表" in r.cells[0].text else "Signature: "
            # 英文那两份印英文名（模板里是 Guoao,Li），中文那两份印中文名
            name = _name_en(by) if prefix.startswith("Signature") else by
            if prefix.startswith("Signature") and not name.isascii():
                warns.append("英文 MSDS 的制表人「%s」没有登记英文名，先照中文印；"
                             "要英文化就在 src/msds.py 的 _NAME_EN 里加一行" % by)
            par = cell.paragraphs[0]
            if date_par is not None:
                # 两格的段落缩进照齐：模板里日期那格带首行缩进，签名那格不带，
                # 光补空格还是会差一截（用户截图里 Signature 比日期靠右）
                pf, dpf = par.paragraph_format, date_par.paragraph_format
                pf.left_indent = dpf.left_indent
                pf.first_line_indent = dpf.first_line_indent
                pf.right_indent = dpf.right_indent
                if dpf.alignment is not None:
                    pf.alignment = dpf.alignment
            _set_para(par, lead + prefix + name)
            _drop_empty_runs(par)


def fill(template: Path, rows: list[MsdsRow], out_path: Path,
         not_classified: str = "未分类", hazard_res=None,
         physical: dict | None = None,
         tox: dict | None = None,
         ident: dict | None = None,
         sign: dict | None = None) -> MsdsResult:
    """把 rows 写成模板里「组分」那张表的数据行，再按判定结果重写第 2 部分。

    第 3 部分是「一个组分一行」，第 2 部分是「整个混合物判成哪几类」，数据来源不同：
    前者一行对一个 CAS，后者要拿全部组分的含量加权求和（见 src/hazard.py）。

    ident = {code: 商品名编号, flavor: 香型}：第 1 部分的「其他名称」按「编号 + 剂型名」
    现拼（模板里留着的是上一个产品：HU-72165-2芳香胶囊），第 9 部分的「气味」按香型写
    （模板里是 Apricot香）。这两处以前是模板常量，换产品就跟着印错。
    """
    doc = Document(str(template))
    table = find_table(doc)
    if table is None:
        raise ValueError("%s：找不到「组分」那张四列的表，模板可能被改过" % template.name)
    if len(table.rows) < 2:
        raise ValueError("%s：「组分」表里没有数据行，认不出照哪一行排" % template.name)

    style = table.rows[1]._tr
    import copy as _copy
    style_copy = _copy.deepcopy(style)
    for r in list(table.rows)[1:]:
        r._tr.getparent().remove(r._tr)

    prev = table.rows[0]._tr
    missing = 0
    for it in rows:
        if not it.ec or it.clp in ("", "-"):
            missing += 1
        tr = _copy.deepcopy(style_copy)
        prev.addnext(tr)
        prev = tr
        _write_row(_Row(tr, table), it)

    warns: list[str] = []
    sec2 = ""
    tbl2 = find_section2_table(doc)
    if hazard_res is not None and tbl2 is not None:
        lang = _lang_of_tbl(tbl2)
        sec2 = hazard_res.summary(lang)
        _write_section2(doc, section2_plan(hazard_res, lang), lang, warns)

    doc_lang = _doc_lang(doc)
    changed1 = _write_section1(doc, str((ident or {}).get("code") or ""))
    if changed1:
        warns.append("第 1 部分按商品名改了：" + "、".join(changed1))

    changed9 = _write_section9(
        doc, physical, lang=doc_lang,
        odor=_odor_text(str((ident or {}).get("flavor") or ""), doc_lang))
    if changed9:
        warns.append("第 9 部分「理化特性」按手填的改了："
                     + "、".join(changed9) + "（没填的行照模板）")

    # 第 11 部分毒性资料 / 第 12 部分生态资料：数来自 ECHA 注册卷宗（src/tox.py），
    # 传了才动；没传（比如手工测试）就照模板保持原样，不瞎填。
    if tox is not None:
        miss11 = _write_section11(doc, rows, tox, "", warns, hazard_res)
        miss12 = _write_section12(doc, rows, tox, "", hazard_res, warns)
        if miss11 or miss12:
            warns.append("第 11/12 部分有 %d 项 ECHA 卷宗里没有，写了「无数据」"
                         % (miss11 + miss12))

    # 第 16 部分末尾那张签收表：制表人 / 制表日期（第③步那格手填的）
    _write_section16(doc, sign, warns)

    _strip_tail_dots(doc)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return MsdsResult(out_path=out_path, rows=len(rows), missing=missing,
                      warnings=warns, hazard=sec2)


# ------------------------------------------------------------- 第 9 部分 理化特性

# 每批产品自己会变的那三个数（模板里留着上一批的值）：密度、溶解度、单粒胶囊重。
# 不填就不动——照模板；填了才改，四份模板（中英 × 客户／海关）写同一套值。
# 单位不用人写：照模板的样子补，中英文模板各是各的写法。
_L9 = {
    "density": ("密度", "Density", "g/cm3", "g/cm3"),
    "solubility": ("溶解度", "Solubility", "g/100gH2O", "g / 100gH2O"),
    "cap_mg": ("单粒胶囊重", "Weights of each capsule", "", ""),
}

# 同一部分里那几行「文字值」：外观、pH、气味。气味不是人填的，是①查到的香型
# （模板里留着上一个产品的 Apricot香 / Apricot Flavor）。
_L9_TEXT = {
    "appearance": ("外观", "appearance"),
    "ph": ("pH值", "ph value"),
    "odor": ("气味", "odor"),
}

# 第 1 部分「其他名称 / Synonyms」：商品名编号 + 固定的剂型名。
# 剂型名以前是死的（模板里印着 HU-72165-2芳香胶囊），编号得跟着①查到的商品名走。
_DOSE_TAIL = {"ch": "芳香胶囊", "en": "Aroma Capsule"}
_NAME_HEADS = ("其他名称", "其他名稱", "Synonyms")

_UNIT_RE = re.compile(r"(?i)\s*(g/cm3|g/cm\u00b3|g/100g\s*h2o|mg)\s*$")


def _qty(raw: str, unit: str) -> str:
    """「1.02」和「1.02g/cm3」都写成模板那样：1.02g/cm3。填的不是数就原样写。"""
    v = (raw or "").strip()
    if not v:
        return ""
    core = _UNIT_RE.sub("", v).strip()
    try:
        float(core)
    except ValueError:
        return v
    return core + unit


def _doc_lang(doc) -> str:
    """这份模板是中文还是英文：看第 1 部分那几行的小标题。"""
    for p in doc.paragraphs[:40]:
        t = (p.text or "").strip()
        if t.startswith(("其他名称", "其他名稱", "化学品与厂商资料")):
            return "ch"
        low = t.lower()
        if low.startswith(("synonyms", "chemical product and company")):
            return "en"
    return "ch"


def _other_name(code: str, lang: str) -> str:
    """「其他名称」= 商品名编号 + 剂型名：HU-72164-2 → HU-72164-2芳香胶囊。"""
    c = (code or "").strip().replace("\n", " ")
    if not c:
        return ""
    return c + _DOSE_TAIL.get(lang, "")


def _odor_text(flavor: str, lang: str) -> str:
    """「气味」照香型写：中文版 Apple香、英文版 Apple Flavor（模板里是 Apricot香）。"""
    f = (flavor or "").strip().replace("\n", " ")
    if not f:
        return ""
    if lang != "en":
        return f
    core = f[:-1].strip() if f.endswith("香") else f
    return (core + " Flavor").strip()


# 「外观」中文进、英文自动补：颜色 + 形状这两类词照词表换，换不出来的原样留着。
# 词典按「长的先换」排（青绿色 要在 绿色 之前换掉，不然会剩下「青」）。
# 中文版也走一条同类规则：只填颜色、没写形状时补「圆球」（见 _appearance_cn）。
_APPEARANCE_EN = [
    ("半透明", "semi-transparent"), ("不透明", "opaque"), ("透明", "transparent"),
    ("墨绿色", "dark green"), ("深绿色", "dark green"), ("青绿色", "green"),
    ("翠绿色", "emerald green"), ("黄绿色", "yellow green"), ("浅绿色", "light green"),
    ("绿色", "green"), ("米白色", "off-white"), ("乳白色", "milky white"),
    ("白色", "white"), ("淡黄色", "light yellow"), ("黄色", "yellow"),
    ("橙色", "orange"), ("红色", "red"), ("蓝色", "blue"), ("紫色", "purple"),
    ("褐色", "brown"), ("棕色", "brown"), ("灰色", "grey"), ("黑色", "black"),
    ("无色", "colorless"), ("多彩", "multi-colored"),
    ("圆球形", "round pellet"), ("圆球", "round pellet"), ("球形", "spherical pellet"),
    ("胶囊形", "capsule-shaped"), ("软胶囊", "soft capsule"), ("胶囊", "capsule"),
    ("滴丸", "dropping pill"), ("颗粒状", "granular"), ("颗粒", "granule"),
    ("粉末状", "powder"), ("粉末", "powder"), ("片状", "flake"), ("液体", "liquid"),
    ("膏状", "paste"), ("规则", "regular"), ("不规则", "irregular"),
    ("光滑", "smooth"), ("有光泽", "glossy"), ("均匀", "uniform"), ("表面", "surface"),
    ("干燥", "dry"), ("略有", "slightly"), ("略带", "slightly"), ("微", "slightly"),
]
_APPEARANCE_EN.sort(key=lambda kv: len(kv[0]), reverse=True)

# 只写了颜色、没写形状时补的那个形状：这条产品线是圆球（爆珠），所以「青绿色」要印成
# 英文「Green Color round pellet」、中文「青绿色圆球」——一句话里没形状客户读不出发的是什么。
# 中英两边同一条规则：填了形状词的（青绿色圆球 / 白色粉末 / 透明液体…）不再补，照人填的来。
_APPEARANCE_COLOR_EN = {
    "dark green", "green", "emerald green", "yellow green", "light green",
    "off-white", "milky white", "white", "light yellow", "yellow", "orange",
    "red", "blue", "purple", "brown", "grey", "black", "colorless", "multi-colored",
}
_APPEARANCE_SHAPE_CN = ("圆球形", "圆球", "球形", "胶囊形", "胶囊", "软胶囊", "滴丸",
                        "颗粒状", "颗粒", "粉末状", "粉末", "片状", "液体", "膏状")
_APPEARANCE_COLOR_CN = tuple(cn for cn, en in _APPEARANCE_EN if en in _APPEARANCE_COLOR_EN)
_APPEARANCE_SHAPE_EN = "round pellet"
_APPEARANCE_SHAPE_CN_ADD = "圆球"
# 英文模板那一格的原话是「Dark green Color round pellet」，颜色后面这个 Color 是模板
# 自带的固定写法，照着留（不是多打的字）。
_APPEARANCE_COLOR_WORD = "Color"


def _appearance_words(text: str) -> str | None:
    """按词表把外观那句里的中文词组换掉；还剩中文就返回 None（叫调用方退回原样）。"""
    out = text
    for cn, en in _APPEARANCE_EN:
        out = out.replace(cn, en + " ")
    for cn_p, en_p in (("，", ", "), ("、", ", "), ("；", "; "), ("。", ". ")):
        out = out.replace(cn_p, en_p)
    out = re.sub(r"\s*,\s*", ", ", out)
    out = " ".join(out.split()).strip(" ,;.")
    if any("\u4e00" <= ch <= "\u9fff" for ch in out):
        return None
    return out


def _appearance_cn(text: str) -> str:
    """中文版外观：只填了颜色（青绿色）时补「圆球」，跟英文版一条规则。

    填了形状词的（青绿色圆球 / 白色粉末 / 透明液体…）原样印，不重复补；
    没填颜色的（有光泽、不规则颗粒…）也不补——补了就把「有光泽」写成「有光泽圆球」，
    人说没说形状看不出来了。
    """
    t = (text or "").strip().replace("\n", " ")
    if not t:
        return ""
    if any(cn in t for cn in _APPEARANCE_SHAPE_CN):
        return t
    if not any(cn in t for cn in _APPEARANCE_COLOR_CN):
        return t
    return t + _APPEARANCE_SHAPE_CN_ADD


def _appearance_en(text: str) -> str:
    """外观那句中文翻成英文：颜色、形状、光泽这些按词表换，英文里本来夹着的保留。

    英文模板里这一格是「Dark green Color round pellet」（对应中文「深绿色圆球」）——
    颜色后面那个 Color 是模板的固定写法，不是我们加的，所以这句一律按
    「颜色 + Color + 形状」拼；只填了颜色（青绿色）时形状补本产品线的圆球，
    拼出来是「Green Color round pellet」。

    换完还剩中文（词表没收录的说法）就退回原样——宁可让人看见中文，
    也不要印一句半中半英、读不出是什么的英文。
    """
    t = (text or "").strip().replace("\n", " ")
    if not t:
        return ""
    color_cn = next((cn for cn in _APPEARANCE_COLOR_CN if cn in t), "")
    rest = t.replace(color_cn, "", 1) if color_cn else t
    rest_en = _appearance_words(rest)
    if rest_en is None:
        return t
    if not color_cn:
        return rest_en[:1].upper() + rest_en[1:] if rest_en else ""
    color_en = next(en for cn, en in _APPEARANCE_EN if cn == color_cn)
    if not any(cn in rest for cn in _APPEARANCE_SHAPE_CN):
        rest_en = (rest_en + " " + _APPEARANCE_SHAPE_EN).strip()
    out = " ".join([color_en, _APPEARANCE_COLOR_WORD, rest_en]).strip()
    return out[:1].upper() + out[1:] if out else ""


def _paras_of(doc):
    """文档里所有段落：正文的 + 每张表格每一格的。

    第 1 部分那张「化学品与厂商资料」是张表，那几行（化学品名称 / 其他名称 / 紧急联络电话…）
    都在格子里，只翻 doc.paragraphs 是找不到的。
    """
    def walk(container):
        for p in container.paragraphs:
            yield p
        for tbl in container.tables:
            for row in tbl.rows:
                for cell in row.cells:
                    yield from walk(cell)
    yield from walk(doc)


def _write_section1(doc, code: str) -> list[str]:
    """第 1 部分「其他名称 / Synonyms」：编号跟着①查到的商品名走，剂型名固定。

    模板里写的是上一个产品（HU-72165-2芳香胶囊 / HU-72165-2Aroma Capsule），
    换个编号不改就印错——商品名一换，这一行就得跟着换。
    """
    for p in _paras_of(doc):
        t = (p.text or "").strip()
        head = next((h for h in _NAME_HEADS if t.lower().startswith(h.lower())), "")
        if not head:
            continue
        m = re.match(r"^(?P<head>[^:：]+)\s*(?P<sep>[:：])", t)
        sep = m.group("sep") if m else ":"
        label = m.group("head") if m else head
        name = _other_name(code, "en" if head.lower().startswith("synonym") else "ch")
        if not name:
            return []
        # 不按 run 去猜哪一段是值（中英文模板切法不一样：英文那份把编号和标签
        # 切在同一个 run 里），整段重写，字体沿用第一个 run 的
        _set_para(p, label + sep + name)
        return [name]
    return []


def _write_section9(doc, physical: dict | None, odor: str = "",
                    lang: str = "ch") -> list[str]:
    """第 9 部分：密度、溶解度、单粒胶囊重、外观、pH、气味按给的改；没给的照模板原值。

    唯一例外是单粒胶囊重：空着就把那一行删掉，不印上一批的数（见函数末尾）。

    模板里那几行是上一个产品的实测值（Hu 那批：青绿/深绿圆球、Apricot香、pH 7.2、
    0.94 / 3.53 / 21.61），换产品就错。前三个数（密度、溶解度、单粒胶囊重）是数，
    单位照模板的样子补；外观、pH、气味是文字，原样写进去。
    外观那一格手填一次中文，两版都由程序补形状：只填颜色（青绿色）时中文补「青绿色圆球」、
    英文按词表转「Green Color round pellet」；填了形状的（白色粉末）两边照填的来。
    其余十几行（熔点、沸点、闪点……）是胶囊通用的，不动。
    """
    vals = {k: str((physical or {}).get(k) or "").strip() for k in _L9}
    texts = {k: str((physical or {}).get(k) or "").strip().replace("\n", " ")
             for k in _L9_TEXT}
    texts["odor"] = str(odor or "").strip().replace("\n", " ")
    # 单粒胶囊重空着：那一行整行不印。模板里留着上一批的 21.61，空白反倒好认；
    # 印一个别的批次的数，客户会当成这一批的实测值。放在提前返回之前，五格全空也要删。
    if not vals["cap_mg"]:
        ch, en = _L9["cap_mg"][:2]
        for tbl in doc.tables:
            for row in list(tbl.rows):
                cells = row.cells
                if not cells:
                    continue
                label = (cells[0].text or "").strip()
                if label.startswith(ch) or label.lower().startswith(en.lower()):
                    row._tr.getparent().remove(row._tr)

    if not any(vals.values()) and not any(texts.values()):
        return []
    changed: list[str] = []
    for tbl in doc.tables:
        for row in tbl.rows:
            cells = row.cells
            if len(cells) < 2:
                continue
            label = (cells[0].text or "").strip()
            if not label:
                continue
            low = label.lower()
            hit_num = False
            for key, (ch, en, ch_unit, en_unit) in _L9.items():
                if not vals[key]:
                    continue
                if label.startswith(ch):
                    unit = ch_unit
                elif low.startswith(en.lower()):
                    unit = en_unit
                else:
                    continue
                hit_num = True
                text = _qty(vals[key], unit)
                if text:
                    _set_para_chem(cells[1].paragraphs[0], text)
                    item = f"{ch} {text}".strip()
                    if item not in changed:
                        changed.append(item)
                break
            if hit_num:
                continue
            for key, (ch, en) in _L9_TEXT.items():
                v = texts.get(key) or ""
                if not v:
                    continue
                if label.startswith(ch) or low.startswith(en.lower()):
                    if key == "appearance" and lang == "en":
                        v = _appearance_en(v) or v
                    elif key == "appearance":
                        v = _appearance_cn(v) or v
                    _set_para(cells[1].paragraphs[0], v)
                    item = f"{ch} {v}".strip()
                    if item not in changed:
                        changed.append(item)
                    break
    return changed

# ------------------------------------------------------------- 第 2 部分 危害概述

# 模板里那张「CLP 分类」表：第 2 部分的骨架（危类行 + 标签要素那几块）
_L2 = {
    "ch": {
        "tag": "标签要素", "pic": "象形图", "signal": "信号词",
        "haz": "危险性说明", "prev": "预防措施", "resp": "事故响应",
        "none": "根据本法规，本品不分类", "cat": "类别",
        "warn": "警告", "danger": "危险",
    },
    "en": {
        "tag": "Label elements", "pic": "Hazard pictograms", "signal": "Signal word",
        "haz": "Hazard statements", "prev": "Prevention", "resp": "Response",
        "none": "Not classified under this Regulation", "cat": "Category",
        "warn": "Warning", "danger": "Danger",
    },
}

_PIC_DIR = _MSDS_DIR
_PIC_PT = 45.35                       # 模板里 GHS07 那张图的边长（磅）


def find_section2_table(doc):
    """第 2 部分那张表：表头写着第 1272/2008 号法规 / CLP。"""
    for t in doc.tables:
        if not len(t.rows):
            continue
        head = t.rows[0].cells[0].text.lower()
        if "1272/2008" in head or "clp" in head:
            _tidy_section2_head(t)
            return t
    return None


def _tidy_section2_head(tbl) -> None:
    """表头那格（根据第 1272/2008 号法规…）统一成左对齐、无缩进、无字符间距。

    模板是工位从 Word 里存的，表头格带着段落缩进和 run 级字符间距；
    中英混排（中文 + 1272/2008 + CLP）渲染出来就会这儿宽那儿窄，看着没对齐。
    """
    try:
        cell = tbl.rows[0].cells[0]
    except (IndexError, AttributeError):
        return
    for p in cell.paragraphs:
        pf = p.paragraph_format
        pf.alignment = 0          # LEFT
        pf.left_indent = None
        pf.first_line_indent = None
        pf.right_indent = None
        for r in p.runs:
            rPr = r._r.find(
                "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rPr")
            if rPr is None:
                continue
            for spacing in rPr.findall(
                    "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}spacing"):
                rPr.remove(spacing)


def _lang_of_tbl(tbl) -> str:
    for r in tbl.rows:
        if r.cells[0].text.strip().startswith(("标签要素", "象形图", "信号词")):
            return "ch"
    return "en"


def section2_plan(res, lang: str) -> list[tuple[str, str, object]]:
    """把判定结果摊成第 2 部分那一串行：(行类型, 左格文字, 右格内容)。"""
    t = _L2[lang]
    plan: list[tuple[str, str, object]] = []
    if res.empty:
        return [("cls", t["none"], "")]
    for v in res.verdicts:
        plan.append(("cls", v.label(lang), v.cat_text(lang)))
    plan.append(("head", t["tag"], ""))
    if res.pictograms:
        plan.append(("pic", t["pic"], list(res.pictograms)))
    if res.signal:
        plan.append(("signal", t["signal"],
                     t["danger"] if res.signal == "danger" else t["warn"]))
    if res.hcodes:
        plan.append(("head", t["haz"], ""))
        for code in res.hcodes:
            plan.append(("h", code, hz.h_text(code, lang) or code))
    if res.prevention:
        plan.append(("head", t["prev"], ""))
        for code in res.prevention:
            plan.append(("p", code, hz.p_text(code, lang) or code))
    if res.response or res.disposal:
        plan.append(("head", t["resp"], ""))
        for code in res.response + res.disposal:
            plan.append(("p", code, hz.p_text(code, lang) or code))
    return plan


def _cell_value_index(cells) -> int | None:
    """模板这一行里「右格」（写内容的那格）是第几个。

    英文模板里左格常和中间那格合并，读出来是同一块，得跳过，否则会把左格当成右格。
    """
    head = cells[0]._tc
    for j in range(1, len(cells)):
        if cells[j]._tc is head:
            continue
        if cells[j].text.strip():
            return j
    return None


def _protos(tbl, lang: str) -> dict:
    """从模板里挑出各类行的样板，重建时照它们复制，字体字号才不会跑。"""
    L = _L2[lang]
    out: dict[str, tuple] = {}
    for row in list(tbl.rows)[1:]:
        cells = row.cells
        lab = cells[0].text.strip()
        vi = _cell_value_index(cells)
        kind = ""
        if lab[:1] == "H" and lab[1:4].isdigit():
            kind = "h"
        elif lab[:1] == "P" and lab[1:4].isdigit():
            kind = "p"
        elif lab == L["tag"]:
            kind = "head"
        elif lab == L["pic"]:
            kind = "pic"
        elif lab == L["signal"]:
            kind = "signal"
        elif lab in (L["haz"], L["prev"], L["resp"]):
            kind = "head"
        elif vi is not None and cells[vi].text.strip().startswith(L["cat"]):
            kind = "cls"
        if kind and kind not in out:
            if kind == "pic" and vi is None:
                vi = len(cells) - 1
            out[kind] = (copy.deepcopy(row._tr), vi)
    return out


def _fill_picto(cell, codes: list[str], warns: list[str]) -> None:
    """象形图那一格：有图片就插图，没有就把码值写上并提示补图。"""
    p = cell.paragraphs[0]
    for r in list(p.runs):
        r._r.getparent().remove(r._r)
    for extra in list(cell.paragraphs)[1:]:
        extra._p.getparent().remove(extra._p)
    left = []
    for code in codes:
        img = _PIC_DIR / (code + ".png")
        if img.exists():
            p.add_run().add_picture(str(img), height=Pt(_PIC_PT))
        else:
            left.append(code)
    if left:
        p.add_run("、".join(left))
        warns.append("象形图 %s 没有图片文件（放到 config\\msds\\pictograms\\%s.png 就会自动贴上）"
                     % ("、".join(left), left[0]))


def _write_section2(doc, plan, lang: str, warns: list[str]) -> bool:
    """按 plan 重写「CLP 分类」那张表的数据行，表头行原样留着。"""
    tbl = find_section2_table(doc)
    if tbl is None:
        warns.append("模板里找不到第 2 部分那张 CLP 分类表，这一节没有写")
        return False
    protos = _protos(tbl, lang)
    for need in ("cls", "head", "h", "p"):
        if need not in protos:
            warns.append("第 2 部分模板认不出要用的行型（缺 %s），这一节没有重写" % need)
            return False
    head_tr = tbl.rows[0]._tr
    for r in list(tbl.rows)[1:]:
        r._tr.getparent().remove(r._tr)

    prev = head_tr
    for kind, label, value in plan:
        pick = protos.get(kind)
        if pick is None:                       # 模板里没有这种行（比如没有信号词行）
            warns.append("第 2 部分模板里没有「%s」这一行，跳过了" % kind)
            continue
        proto, vi = pick
        tr = copy.deepcopy(proto)
        prev.addnext(tr)
        prev = tr
        row = _Row(tr, tbl)
        cells = row.cells
        _set_lines(cells[0], [label])
        if kind == "pic":
            if vi is not None:
                _fill_picto(cells[vi], list(value), warns)
        elif kind != "head" and vi is not None:
            _set_lines(cells[vi], [str(value)])
    return True

