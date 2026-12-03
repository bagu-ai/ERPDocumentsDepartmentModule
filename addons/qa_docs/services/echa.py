r"""ECHA CHEM 公开数据：EC 号、协调分类（CLP 附件六）、企业自我分类、SCL、M 因子。

移植自成分合规工作台 src/msds.py 的 ECHA 部分（2026-12-04）。口径与工作台一致：

  · 分类 = 「统一分类（harmonized）」与「业界申报里那条标定的（isProminentFlag）」的并集：
    附件六只列它管到的那几条（芳樟醇只列皮肤致敏），其余危类由企业自我分类；
  · SCL / M 因子只在那两条记录里找，不去扫别的申报记录；
  · 接口回 500 是 ECHA 自己抽风，隔几秒重发（2/4/6/8 秒），不能当「没数据」；
    403/401 才是被拦，直接报错。

数据源（用户指定）：https://chem.echa.europa.eu/substance-search?searchText=<CAS>

用法：
    from . import echa
    rec = echa.lookup("4940-11-8")     # → {ok, ec, name, index, clp_en, clp_cn, scl, mf, source, note}
    tox = echa.toxicity("9002-18-0")   # → 第 11/12 部分（注册卷宗，见 toxicity()）
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request

BASE = "https://chem.echa.europa.eu"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


class EchaError(RuntimeError):
    """网络不通 / 被网关拦了 / 接口改版——总之这次没查到，不是「未分类」。"""


# ------------------------------------------------------------------ HTTP

def _get(path: str, tries: int = 5, timeout: int = 25) -> dict:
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
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read().decode("utf-8", "replace")
            try:
                return json.loads(body)
            except ValueError:
                return {"items": []}
        except urllib.error.HTTPError as e:
            if e.code in (400, 404, 405, 204):
                return {"items": []}
            if e.code in (401, 403):
                raise EchaError("ECHA 不让连（HTTP %d）：多半是接口换了或网络被拦" % e.code)
            last = "HTTP %d" % e.code
        except Exception as e:                                   # noqa: BLE001
            last = "%s: %s" % (type(e).__name__, e)
        if i < tries - 1:
            # 2026-12 起 ECHA 接口动不动回 500，隔两秒重发就好
            time.sleep(2 * (i + 1))
    raise EchaError("连不上 ECHA（%s）" % (last or "超时"))


def _items(d) -> list:
    return (d or {}).get("items") or []


# ------------------------------------------------------------------ 分类文字

# CLP 危类 → 中文（没收录的照英文原样写，别瞎翻）
CN_CLASS = {
    "Expl.": "爆炸物", "Flam. Gas": "易燃气体", "Aerosol": "气雾剂",
    "Ox. Gas": "氧化性气体", "Press. Gas": "加压气体", "Flam. Liq.": "易燃液体",
    "Flam. Sol.": "易燃固体", "Self-react.": "自反应物质", "Pyr. Liq.": "发火液体",
    "Pyr. Sol.": "发火固体", "Self-heat.": "自热物质",
    "Water-react.": "遇水放出易燃气体", "Ox. Liq.": "氧化性液体",
    "Ox. Sol.": "氧化性固体", "Org. Perox.": "有机过氧化物",
    "Met. Corr.": "金属腐蚀性", "Acute Tox.": "急性毒性",
    "Skin Corr.": "皮肤腐蚀性", "Skin Irrit.": "皮肤刺激性",
    "Skin Sens.": "皮肤致敏性", "Eye Dam.": "眼损伤", "Eye Irrit.": "眼刺激性",
    "Resp. Sens.": "呼吸道致敏性", "Muta.": "致突变性", "Carc.": "致癌性",
    "Repr.": "生殖毒性", "Lact.": "对哺乳期婴儿的影响",
    "STOT SE": "特异性靶器官毒性(一次接触)", "STOT RE": "特异性靶器官毒性(反复接触)",
    "Asp. Tox.": "吸入危害", "Aquatic Acute": "水生急性",
    "Aquatic Chronic": "水生慢性", "Ozone": "臭氧层",
}
CN_ROUTE = {"Oral": "经口", "Dermal": "皮肤", "Inhalation": "吸入",
            "Dermal/Inhalation": "皮肤/吸入"}

# CLP 附件一 / 附件六的类目顺序：§3 一个物质判出好几类时照这个排
CLP_ORDER = [
    "Expl.", "Flam. Gas", "Aerosol", "Ox. Gas", "Press. Gas",
    "Flam. Liq.", "Flam. Sol.", "Self-react.", "Pyr. Liq.", "Pyr. Sol.",
    "Self-heat.", "Water-react.", "Ox. Liq.", "Ox. Sol.", "Org. Perox.",
    "Met. Corr.", "Acute Tox.", "Skin Corr.", "Skin Irrit.", "Eye Dam.",
    "Eye Irrit.", "Skin Sens.", "Resp. Sens.", "Muta.", "Carc.", "Repr.",
    "Lact.", "STOT SE", "STOT RE", "Asp. Tox.", "Aquatic Acute",
    "Aquatic Chronic", "Ozone",
]

_HAZ_RE = re.compile(r"^(?P<cls>.+?)s+(?P<cat>\d[A-Za-z]?)\s*(?:\((?P<route>[^)]+)\))?$")


def cls_rank(code: str) -> int:
    """这条分类排第几（同类目算同一位，彼此保持原顺序）。"""
    raw = (code or "").replace("*", "").strip()
    for i, key in enumerate(CLP_ORDER):
        if raw.startswith(key):
            return i
    return len(CLP_ORDER)


def cn_hazard(code: str) -> str:
    """'Acute Tox. 4 (Oral)' → '急性毒性4(经口)'；认不出的原样返回。"""
    raw = (code or "").replace("*", "").strip()
    m = _HAZ_RE.match(raw)
    if not m:
        return CN_CLASS.get(raw, raw)
    cls, cat = m.group("cls").strip(), m.group("cat")
    route = (m.group("route") or "").strip()
    cn = CN_CLASS.get(cls)
    if not cn:
        return raw
    out = cn + cat
    if route:
        out += "(%s)" % (CN_ROUTE.get(route)
                         or CN_ROUTE.get(route[:1].upper() + route[1:].lower(), route))
    return out


def join_cls(cn: str, hs) -> str:
    """类名 + H 码：以「)」结尾就贴着写（照工人那版：急性毒性4(经口)H302）。"""
    if not hs:
        return cn
    return cn + ("" if cn.endswith(")") else " ") + " ".join(hs)


def sort_hazards(haz):
    """[(危类, [H码])] 按 CLP 类序排。"""
    return sorted(haz, key=lambda x: cls_rank(x[0]))


def en_text(haz) -> str:
    return " / ".join("%s%s" % (c, (" " + " ".join(h)) if h else "")
                      for c, h in sort_hazards(haz))


def cn_text(haz) -> str:
    """多条分类之间断行（照工人那版 MSDS 第 3.2 部分）。"""
    return "\n".join(join_cls(cn_hazard(c), h) for c, h in sort_hazards(haz))


# ------------------------------------------------------------------ 查一条物质

def _rml_of(cas: str) -> tuple:
    """CAS → (物质号 rmlId, 索引 {rmlEc, rmlCas, rmlName})。"""
    got = _get("/api-substance/v1/substance?searchText=%s&pageIndex=1&pageSize=100" % cas)
    items = _items(got)
    if not items:
        return "", {}
    idx = items[0].get("substanceIndex") or {}
    for it in items:
        si = it.get("substanceIndex") or {}
        if (si.get("rmlCas") or "").strip() == cas:
            idx = si
            break
    return (idx.get("rmlId") or "").strip(), idx


def _hazards(cid: str, kind: str) -> list:
    """一条分类记录里的全部危类：[(英文危类, [H 码…])]，按接口给的顺序。"""
    out, seen = [], set()
    for it in _items(_get("/api-cnl-inventory/%s/classification/%s" % (kind, cid))):
        code = (it.get("hazardClassAndCategoryCode") or "").replace("*", "").strip()
        if not code or code in seen:
            continue
        seen.add(code)
        out.append((code, [h.get("hazardStatementCode")
                           for h in (it.get("hazardStatements") or [])
                           if h.get("hazardStatementCode")]))
    return out


def _pick_industry(ind: list):
    """业界那堆自我申报里挑一条：先看标定（isProminentFlag），没有按占比最高。"""
    if not ind:
        return None
    pool = [r for r in ind if r.get("isProminentFlag")] or ind
    return sorted(pool, key=lambda x: -(x.get("substanceNotificationPercentage") or 0))[0]


def _scl_mf(chosen, hz_codes):
    """只在统一分类与挑中的业界那条里找 SCL 与 M 因子。"""
    scl, mf, smap, ssrc = [], [], {}, {}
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
    m = "M=%s" % "/".join(str(x) for x in mf) if mf else ""
    return " ; ".join(scl), m, smap, ssrc


def lookup(cas: str) -> dict:
    """查一条 CAS：EC 号、索引号、分类（中英）、SCL、M 因子、来源、提醒。"""
    got = _get("/api-substance/v1/substance?searchText=%s&pageIndex=1&pageSize=100" % cas)
    items = _items(got)
    if not items:
        return {"ok": False, "cas": cas, "note": "ECHA 里没有这个 CAS", "source": ""}
    idx = items[0].get("substanceIndex") or {}
    for it in items:
        si = it.get("substanceIndex") or {}
        if (si.get("rmlCas") or "").strip() == cas:
            idx = si
            break
    rml = (idx.get("rmlId") or "").strip()
    rec = {"ok": True, "cas": cas, "rml": rml,
           "ec": (idx.get("rmlEc") or "").strip(), "name": idx.get("rmlName") or "",
           "index": "-", "clp_en": "", "clp_cn": "", "scl": "", "mf": "",
           "source": "", "note": ""}
    if not rml:
        return dict(rec, ok=False, note="ECHA 只给了名字，没有物质编号")

    harm = _items(_get("/api-cnl-inventory/harmonized/%s/classifications" % rml))
    ind = _items(_get("/api-cnl-inventory/industry/%s/classifications" % rml))
    harm_rec = harm[0] if harm else None
    ind_rec = _pick_industry(ind)

    hz, seen = [], set()

    def add(pairs):
        for code, hs in pairs:
            if code and code not in seen:
                seen.add(code)
                hz.append((code, hs))

    if harm_rec:
        rec["index"] = (harm_rec.get("indexNumber") or "-").strip() or "-"
        add(_hazards(harm_rec.get("classificationId") or "", "harmonized"))
    ind_hz = []
    if ind_rec and not ind_rec.get("notClassifiedOrNoGhs"):
        ind_hz = _hazards(ind_rec.get("classificationId") or "", "industry")
        add(ind_hz)

    rec["clp_en"] = en_text(hz)
    rec["clp_cn"] = cn_text(hz)
    src = []
    if harm_rec:
        src.append("统一分类(附件六)")
    if ind_hz:
        pct = ind_rec.get("substanceNotificationPercentage")
        src.append("业界%s %s%%" % ("标定" if ind_rec.get("isProminentFlag") else "最高",
                                   ("%g" % pct) if pct is not None else "?"))
    rec["source"] = " / ".join(src)
    if not hz:
        rec["note"] = "未分类（没有统一分类，也没有业界申报）"

    chosen = [(k, r) for k, r in (("harmonized", harm_rec), ("industry", ind_rec)) if r]
    scl, mf, smap, ssrc = _scl_mf(chosen, {c for c, _h in hz})
    rec["scl"], rec["mf"] = scl, mf
    rec["scl_map"], rec["scl_map_src"] = smap, ssrc
    return rec


def has_aquatic(hz) -> bool:
    """这套分类里有没有水生危类（M 因子只管 H400/H410 这几条）。"""
    items = ([str(c or "").strip() for c in hz]
             if isinstance(hz, (set, frozenset, list, tuple))
             else [str(hz or "")])
    aqua = re.compile(r"H4(?:00|1[0-3])")
    return any(s.startswith("Aquatic") or aqua.search(s) for s in items)
