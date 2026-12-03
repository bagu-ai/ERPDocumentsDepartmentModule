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

_HAZ_RE = re.compile(r"^(?P<cls>.+?)\s+(?P<cat>\d[A-Za-z]?)\s*(?:\((?P<route>[^)]+)\))?$")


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




# ================================================================== #
# 第 11 / 12 部分：ECHA 注册卷宗（tox.py 的移植）
# ================================================================== #
#
# CHEM 页面上「Toxicological information」「Ecotoxicological information」两章背后，
# 是一份份「卷宗出版物」：每一节一个静态 HTML，数就在 "Effect concentrations /
# Effect levels" 那块里。分四步拿：
#
#   1. CAS → 物质号   /api-substance/v1/substance?searchText=<cas>…
#   2. 物质号 → 卷宗   /api-dossier-list/v2/dossier?rmlId=<rml>&submissionType=REACH_ALL
#   3. 卷宗 → 目录     /mfe-config/dossierView/mfe-config.json 给 azureStoragePath，
#                      <path><卷宗 id>/index.html 里每一节都挂着文档 id
#   4. 文档 → 数       <path><卷宗 id>/documents/<文档 id>.html
#
# 查不到的写「无数据」；网络不通就报错（不是「无数据」），两者别混。

from lxml import html as LH  # noqa: E402

CONFIG_URL = "/mfe-config/dossierView/mfe-config.json"
DEFAULT_STORE = BASE + "/html-pages/"

# 章节号 → 要的字段（ECHA 卷宗里的固定编号，几万条卷宗都一样）
CHAPTERS = {
    "oral": "7.2.1",       # Acute toxicity: oral
    "inhal": "7.2.2",      # Acute toxicity: inhalation
    "dermal": "7.2.3",     # Acute toxicity: dermal
    "fish": "6.1.1",       # Short-term toxicity to fish
    "daph": "6.1.3",       # Short-term toxicity to aquatic invertebrates
    "algae": "6.1.5",      # Toxicity to aquatic algae and cyanobacteria
    "bio": "5.2.1",        # Biodegradation in water: screening tests
}

NO_CH, NO_EN = "无数据", "No Data"


def _http(url_or_path: str, tries: int = 5, timeout: int = 30) -> str:
    """取一段 HTML/JSON。传 / 开头的路径拼 ECHA 主机，传 http(s) 直接取。"""
    url = url_or_path if url_or_path.startswith("http") else BASE + url_or_path
    last = ""
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept": "text/html,application/json,*/*",
                "Accept-Language": "en-US,en;q=0.9",
                "Referer": BASE + "/",
            })
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (400, 404):
                return ""            # 这节没有 = 没有，不是错
            if e.code in (401, 403):
                raise EchaError("ECHA 不让连（HTTP %d）：多半是接口换了或网络被拦" % e.code)
            last = "HTTP %d" % e.code
        except Exception as e:                                   # noqa: BLE001
            last = "%s: %s" % (type(e).__name__, e)
        if i < tries - 1:
            time.sleep(2 * (i + 1))
    raise EchaError("连不上 ECHA 的卷宗（%s）" % (last or "超时"))


_STORE_CACHE = {"url": ""}


def _store() -> str:
    """卷宗 HTML 放在哪儿（配置里有就照配置，没有就用默认）。"""
    if _STORE_CACHE["url"]:
        return _STORE_CACHE["url"]
    try:
        raw = _http(CONFIG_URL)
        cfg = json.loads(raw) if raw.strip().startswith("{") else {}
        base = (cfg.get("azureStoragePath") or "").strip()
        if base:
            _STORE_CACHE["url"] = base if base.endswith("/") else base + "/"
            return _STORE_CACHE["url"]
    except Exception:                                            # noqa: BLE001
        pass
    _STORE_CACHE["url"] = DEFAULT_STORE
    return DEFAULT_STORE


def _dossiers(rml: str) -> list:
    """物质号 → 卷宗 id 列表（先「已注册 + Article 10 - full」）。"""
    got = _get("/api-dossier-list/v2/dossier?rmlId=%s&submissionType=REACH_ALL"
               "&pageIndex=1&pageSize=100" % rml)
    items = _items(got)

    def rank(d):
        info = (d.get("reachAllDossierInfo") or d.get("reachDossierInfo") or {})
        sub = (info.get("dossierSubtype") or "").lower()
        status = (d.get("registrationStatus") or "").lower()
        return (0 if "full" in sub else 1,
                0 if "active" in status else 1,
                str(d.get("registrationNumber") or ""))

    out = []
    for d in sorted(items, key=rank):
        aid = (d.get("dataDomainEntitySurrogateId")
               or d.get("assetExternalId") or "").strip()
        if aid and aid not in out:
            out.append(aid)
    return out


def _pages(aid: str) -> dict:
    """卷宗的目录：章节号 → [(小节名, 文档 id), …]。"""
    store = _store()
    raw = _http("%s%s/index.html" % (store, aid))
    if not raw:
        raise EchaError("卷宗 %s 的目录打不开" % aid[:8])
    doc = LH.fromstring(raw)
    out = {}
    chapter = ""
    for el in doc.iter():
        cls = (el.get("class") or "")
        if el.tag == "button" and "das-nav-header" in cls:
            chapter = re.sub(r"\s+", " ", el.text_content()).strip()
        elif el.tag == "a" and "das-leaf" in cls:
            href = (el.get("href") or "").strip()
            if href:
                leaf = re.sub(r"\s+", " ", el.text_content()).strip()
                out.setdefault(chapter, []).append((leaf, href))
    return out


def _docs(pages: dict, head: str) -> list:
    """挑出章节号等于 head 的那些小节（先研究记录，后 Summary）。"""
    got = []
    for chap, leaves in pages.items():
        m = re.match(r"^(\d+(?:\.\d+)*)\s", chap)
        if not m or m.group(1) != head:
            continue
        got.extend(leaves)
    got.sort(key=lambda x: 0 if re.match(r"^\d", x[0]) else 1)
    return got


def _txt(el) -> str:
    return re.sub(r"\s+", " ", el.text_content()).strip() if el is not None else ""


_EMPTY = {"[empty]", "[not publishable]", "not publishable", "n.a.", "n/a", "-", "--", ""}


def _clean(s: str) -> str:
    """ECHA 的空值写成 [Empty] / [Not publishable]，不清理就会被当成数据填进去。"""
    s = (s or "").strip()
    return "" if s.lower() in _EMPTY else s


def _field_any(scope, label: str) -> str:
    """整篇里找某个字段（种属这种字段跟效应块不在同一层）。"""
    for f in scope.xpath('//div[contains(@class,"das-field")]'):
        lab = f.xpath('./div[contains(@class,"das-field_label")]')
        if _txt(lab[0] if lab else None) != label:
            continue
        val = f.xpath('./div[contains(@class,"das-field_value")]')
        return _clean(_txt(val[0] if val else None))
    return ""


def _field(scope, label: str) -> str:
    """块里某个字段的值（按字段标题对）。"""
    for f in scope.xpath('./div[contains(@class,"das-field")]'):
        lab = f.xpath('./div[contains(@class,"das-field_label")]')
        if _txt(lab[0] if lab else None) != label:
            continue
        val = f.xpath('./div[contains(@class,"das-field_value")]')
        return _clean(_txt(val[0] if val else None))
    return ""


def _is_key(scope) -> bool:
    for f in scope.xpath('./div[contains(@class,"das-field")]'):
        lab = f.xpath('./div[contains(@class,"das-field_label")]')
        if _txt(lab[0] if lab else None) != "Key result":
            continue
        if f.xpath('.//*[contains(@class,"das-value_checkbox-checked")]'):
            return True
    return False


_QUAL = {">=": "≥", ">": ">", "<": "<", "≤": "≤", "ca.": "", "ca": ""}
_QTY_RE = re.compile(r"^(?P<q>>=|>=|>|<|≤|ca\.)?\s*(?P<v>[\d][\d.,]*"
                     r"(?:\s*[-–]\s*[\d.,]+)?)\s*(?P<u>[^\d\s].*)?$")
_UNIT = {"mg/kg": "mg/kg", "mg/kg bw": "mg/kg", "ml/kg": "mL/kg", "ml/kg bw": "mL/kg",
         "mg/l": "mg/L", "mg/l air": "mg/L", "µg/l": "µg/L", "ug/l": "µg/L",
         "mg/m3": "mg/m³", "mg/m3 air": "mg/m³", "mg/m³ air": "mg/m³",
         "mg/m3 4h": "mg/m³", "ppm": "ppm", "mg/cm2": "mg/cm²"}
_SP_CN = {"rat": "鼠", "mouse": "小鼠", "rabbit": "兔", "guinea pig": "豚鼠",
          "hamster": "仓鼠", "dog": "狗", "monkey": "猴", "cat": "猫"}
_SP_EN = {"rat": "Rat", "mouse": "Mouse", "rabbit": "Rabbit", "guinea pig": "Guinea pig",
          "hamster": "Hamster", "dog": "Dog", "monkey": "Monkey", "cat": "Cat"}


def _unit(u: str) -> str:
    # 卷宗里常带尾巴：mg/L air (nominal)、mg/m3 4h —— 括号里那是说明，不是单位
    u = re.sub(r"\s*\([^)]*\)", "", (u or "").strip()).strip()
    u = re.sub(r"^other\s*:?\s*", "", u, flags=re.I).strip()
    return _UNIT.get(u.lower(), u)


_MASS = {"g/kg": ("mg/kg", 1000), "g/kg bw": ("mg/kg", 1000),
         "g/l": ("mg/L", 1000), "g/l air": ("mg/L", 1000)}


def _scale(val: str, unit: str):
    """g/kg → mg/kg（×1000，区间两端都乘）。"""
    hit = _MASS.get((unit or "").strip().lower())
    if not hit or not val:
        return val, unit
    new, k = hit
    out = []
    for piece in re.split(r"([-–])", val):
        if piece in ("-", "–"):
            out.append(piece)
            continue
        try:
            n = float(piece) * k
        except ValueError:
            out.append(piece)
            continue
        out.append("%d" % n if abs(n - round(n)) < 1e-9 else "%g" % n)
    return "".join(out), new


def _num(v: str) -> str:
    return (v or "").replace(",", "").replace(" ", "")


def _qual(q: str) -> str:
    q = (q or "").strip()
    return _QUAL.get(q, q)


def _split(text: str):
    """'&gt; 85 mg/L' / 'ca. 1,220 mg/kg bw' → ('>', '85', 'mg/L')。"""
    m = _QTY_RE.match((text or "").strip())
    if not m:
        return "", "", ""
    q = _qual(m.group("q") or "")
    val, unit = _scale(_num(m.group("v")), _unit(m.group("u") or ""))
    return q, val, unit


def _tox_blocks(doc) -> list:
    return doc.xpath('//section[contains(@class,"EffectLevels")]')


def _conc_blocks(doc) -> list:
    return doc.xpath('//section[contains(@class,"EffectConcentrations")]')


def _pick_desc(blocks: list, want: tuple) -> list:
    """急性毒性那几块先按 descriptor（LD50/LC50）精确挑；挑不到放宽到 other:*。"""
    if not want:
        return blocks
    exact = [b for b in blocks if _field(b, "Dose descriptor") in want]
    if exact:
        return exact
    return [b for b in blocks
            if _field(b, "Dose descriptor").lower().startswith("other")]


def _tox_value(doc, want: tuple, species: str = "") -> dict:
    """急性毒性：LD50/LC50 + 值 + 种属。"""
    blocks = _tox_blocks(doc)
    blocks.sort(key=lambda b: 0 if _is_key(b) else 1)
    blocks = _pick_desc(blocks, want)
    sp = species or _field_any(doc, "Species")
    for b in blocks:
        desc = _field(b, "Dose descriptor")
        if want and desc not in want and not desc.lower().startswith("other"):
            continue
        if not desc:
            continue
        lo = b.xpath('.//span[contains(@class,"lower")]')
        if not lo:
            continue
        q = lo[0].xpath('.//span[contains(@class,"qualifier")]')
        v = lo[0].xpath('.//span[contains(@class,"value")]')
        up = b.xpath('.//span[contains(@class,"upper")]')
        uv = up[0].xpath('.//span[contains(@class,"value")]') if up else []
        un = b.xpath('.//span[contains(@class,"unit")]')
        val = _num(_txt(v[0]) if v else "")
        if not val:
            continue
        hi = _num(_txt(uv[0]) if uv else "")
        if hi and hi != val:
            val = "%s-%s" % (val, hi)
        unit = _unit(_txt(un[0]) if un else "")
        val, unit = _scale(val, unit)
        return {"desc": desc, "q": _qual(_txt(q[0]) if q else ""),
                "v": val, "u": unit, "sp": sp}
    return {}


def _conc_value(doc, want: tuple, pref_dur: str = "") -> dict:
    """生态毒性：LC50/EC50 + 暴露时间 + 值（关键研究 → 标准时长 → descriptor 先后）。"""
    best, best_key = {}, None
    for b in _conc_blocks(doc):
        desc = _field(b, "Dose descriptor")
        if want and desc not in want:
            continue
        q, v, u = _split(_field(b, "Effect conc."))
        if not v:
            continue
        dur = re.sub(r"\s+", "", _field(b, "Duration"))
        d_rank = want.index(desc) if desc in want else 99
        key = (0 if _is_key(b) else 1, 0 if (pref_dur and dur == pref_dur) else 1, d_rank)
        if best_key is None or key < best_key:
            best_key = key
            best = {"desc": desc, "dur": dur, "q": q, "v": v, "u": u}
    return best


def _fmt_tox(got: dict, lang: str) -> str:
    if not got:
        return NO_EN if lang == "en" else NO_CH
    sp = got.get("sp") or ""
    name = (_SP_EN if lang == "en" else _SP_CN).get(sp.lower(), "")
    if not name and sp:
        name = sp[:1].upper() + sp[1:] if lang == "en" else sp
    out = got["q"] + got["v"] + got["u"]
    return "%s(%s)" % (out, name) if name else out


def _fmt_conc(got: dict, lang: str) -> str:
    if not got:
        return NO_EN if lang == "en" else NO_CH
    return "%s(%s)%s%s%s" % (got["desc"], got["dur"], got["q"], got["v"], got["u"])


def _bio_of(pages: dict, store: str, aid: str) -> str:
    """持久性和降解性：readily / not / 空。"""
    for _leaf, did in _docs(pages, CHAPTERS["bio"]):
        raw = _http("%s%s/documents/%s.html" % (store, aid, did))
        if not raw:
            continue
        doc = LH.fromstring(raw)
        for f in doc.xpath('//div[contains(@class,"das-field")]'):
            lab = f.xpath('./div[contains(@class,"das-field_label")]')
            if _txt(lab[0] if lab else None) != "Interpretation of results":
                continue
            val = f.xpath('./div[contains(@class,"das-field_value")]')
            txt = _txt(val[0] if val else None).lower()
            if not txt:
                continue
            if "readily biodegradable" in txt and "not readily" not in txt:
                return "readily"
            if "not readily biodegradable" in txt or "inherently" in txt:
                return "not"
    return ""


def _leaves(pages: dict, head: str, n: int = 3) -> list:
    """章节里的小节按可信度排：「研究充分性未说明」那页排到最后再读。"""
    got = _docs(pages, head)
    return ([x for x in got if "No specified study adequacy" not in x[0]]
            + [x for x in got if "No specified study adequacy" in x[0]])[:n]


def _read_ves(pages: dict, aid: str, store: str) -> dict:
    """把一个卷宗里第 11/12 部分要的几项都读出来（读到就停）。"""
    rec = {}
    spec = (("oral", ("LD50",), ""), ("inhal", ("LC50", "LD50"), ""),
            ("dermal", ("LD50",), ""),
            ("fish", ("LC50", "LC0", "EC50", "EC10", "NOEC"), "96h"),
            ("daph", ("EC50", "EC10", "NOEC", "LC50"), "48h"),
            ("algae", ("EC50", "EC10", "NOEC", "LC50"), "72h"))
    for key, want, pref in spec:
        for _leaf, did in _leaves(pages, CHAPTERS[key]):
            raw = _http("%s%s/documents/%s.html" % (store, aid, did))
            if not raw:
                continue
            doc = LH.fromstring(raw)
            v = (_conc_value(doc, want, pref) if pref else _tox_value(doc, want))
            if not v:
                continue
            if pref:
                rec[key + "_en"] = _fmt_conc(v, "en")
                rec[key + "_ch"] = _fmt_conc(v, "ch")
            else:
                rec[key + "_en"] = _fmt_tox(v, "en")
                rec[key + "_ch"] = _fmt_tox(v, "ch")
            break
    bio = _bio_of(pages, store, aid)
    if bio:
        rec["bio"] = bio
    return rec


TOX_FIELDS = ("oral", "dermal", "inhal", "fish", "daph", "algae")


def _score(rec: dict) -> int:
    return sum(1 for k in TOX_FIELDS if rec.get(k + "_ch"))


def toxicity(cas: str) -> dict:
    """一条 CAS 的毒性数：卷宗可能好几份，取前 20 份里「六项填得最全」的那份。"""
    rec = {"ok": False, "note": ""}
    rml, _idx = _rml_of(cas)
    if not rml:
        rec["note"] = "ECHA 里没有这个 CAS"
        return rec
    rec["rml"] = rml
    aids = _dossiers(rml)
    if not aids:
        rec["note"] = "ECHA 上没有公开的注册卷宗"
        return rec
    store = _store()
    best = {}
    for aid in aids[:20]:
        pages = _pages(aid)
        if not pages:
            continue
        got = _read_ves(pages, aid, store)
        if _score(got) > _score(best):
            best = got
            best["dossier"] = aid
        if _score(best) >= len(TOX_FIELDS):
            break
    if best:
        best["ok"] = True
        rec.update(best)
    else:
        rec["note"] = "ECHA 卷宗里没读到这六项"
    return rec

# ------------------------------------------------------------------ 文件缓存
#
# 生成一份 MSDS 要查十几个 CAS、每个 CAS 还要翻卷宗，现场查太慢（每份 2~5 秒）。
# 查过的按 CAS 记在 data_dir/qa_docs/echa_cache.json 里，下次直接用；缓存里没有才联网。

import os  # noqa: E402


def _cache_path(name: str) -> str:
    from odoo.tools import config as odoo_config

    base = odoo_config["data_dir"] or "."
    dirname = os.path.join(base, "qa_docs")
    os.makedirs(dirname, exist_ok=True)
    return os.path.join(dirname, name)


def _load_cache(name: str) -> dict:
    path = _cache_path(name)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            got = json.load(fh)
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_cache(name: str, data: dict) -> None:
    path = _cache_path(name)
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError:
        pass


def lookup_cached(cas: str) -> dict:
    """带缓存的分类查询（CAS → EC/分类/SCL/M 因子）。"""
    cache = _load_cache("echa_classification_cache.json")
    if cas in cache:
        return cache[cas]
    rec = lookup(cas)
    cache[cas] = rec
    _save_cache("echa_classification_cache.json", cache)
    return rec


def toxicity_cached(cas: str) -> dict:
    """带缓存的卷宗毒性查询（第 11/12 部分）。"""
    cache = _load_cache("echa_toxicity_cache.json")
    if cas in cache:
        return cache[cas]
    rec = toxicity(cas)
    cache[cas] = rec
    _save_cache("echa_toxicity_cache.json", cache)
    return rec


def has_aquatic(hz) -> bool:
    """这套分类里有没有水生危类（M 因子只管 H400/H410 这几条）。"""
    items = ([str(c or "").strip() for c in hz]
             if isinstance(hz, (set, frozenset, list, tuple))
             else [str(hz or "")])
    aqua = re.compile(r"H4(?:00|1[0-3])")
    return any(s.startswith("Aquatic") or aqua.search(s) for s in items)