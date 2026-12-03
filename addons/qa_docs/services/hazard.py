"""第 2 部分「危害概述」的判定引擎 —— EC 1272/2008（CLP）附件一的加和规则。

第 3 部分那张表是「一个组分一行」，第 2 部分是「整个混合物判成哪几类」，两件事
输入不同：后者要拿含量加权求和，还要处理 SCL、M 因子和 1%、10%、25% 这些门槛。
规则与文字表都放在这里，出问题只改这一处。

判定口径（和公司现有 MSDS 逐条对过）：
  · 加权用组分「本来」的含量：客户版第 3 部分印的是档位（15.000-20.000），
    但代入的是档位背后的那个数（15.552）；表里本来就是区间时取上限（最坏情况）。
  · 两版同一个口径、同一个结论；客户版与海关版的差别只在第 3 部分「含量」
    那一列怎么写（档位 / 具体值），不影响第 2 部分判成哪几类。
  · SCL 按危类套、按来源挑：ECHA 上挂的限值是按危类分开挂的（L-薄荷醇一条管
    Skin Irrit. 2、另一条管 Eye Irrit. 2；芳樟醇那条只管 Eye Irrit. 2），所以只卡
    它管的那一类，不拿一条去卡整条物质。来源默认只认附件六（统一分类、法定）；
    业界自报的（CNL 里带申报占比、没有 Index 号）默认不套——L-薄荷醇 12.312% 时
    按那条 C > 25 % 会把皮肤 2 / 眼 2 判丢，而工人手里四份 MSDS 都写着这两类。
    口径在 config/forms.yaml 的 hazard.scl（harmonized / all / off）。
  · 水生按附件一表 4.1.2 三行加和，「慢性 1」那一栏里同时装慢性 1 类和急性 1 类，
    两类都乘各自的 M 因子（4.1.3.5.5.5 加权求和）。HU-72165-2 客户版复算：
    100×1×0.369 + 10×0.369 + 10×(0.288×3) + 0.108 + 0.756 = 50.094 ≥ 25
    → 慢性 3（H412 / P273 / P501，按表 4.1.4 不挂象形图、不写信号词）。

覆盖的危类：
  3.1 急性毒性 · 3.2 皮肤腐蚀/刺激 · 3.3 眼损伤/刺激 · 3.4 致敏 ·
  3.8 STOT 单次 · 3.9 STOT 反复 · 3.5/3.6/3.7 致癌/致突变/生殖毒性 ·
  3.10 吸入危害 · 4.1 水生环境
物理危类（2.x）不在这里判：那要看混合物自己的闪点/燃烧性，不由组分相加。

不知道的就写进 notes，不猜：SCL 认不出、P 码没收录文字、pH 例外没数据、物理危类
要不要分类，都留话给操作员。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------- 危类文字

FAM_LABEL = {
    "skin": ("皮肤腐蚀/刺激", "Skin corrosion/irritation"),
    "sens": ("皮肤致敏", "Skin sensitization"),
    "eye": ("严重眼损伤/眼刺激", "Serious eye damage/eye irritation"),
    "resp": ("呼吸道致敏", "Respiratory sensitization"),
    "at": ("急性毒性", "Acute toxicity"),
    "stot_se": ("特异性靶器官毒性（一次接触）", "STOT - single exposure"),
    "stot_re": ("特异性靶器官毒性（反复接触）", "STOT - repeated exposure"),
    "carc": ("致癌性", "Carcinogenicity"),
    "muta": ("致突变性", "Germ cell mutagenicity"),
    "repr": ("生殖毒性", "Reproductive toxicity"),
    "asp": ("吸入危害", "Aspiration hazard"),
    "aq_acute": ("危害水生环境，急性", "Hazardous to the aquatic environment - acute"),
    "aq_chronic": ("危害水生环境，长期(慢性)",
                   "Hazardous to the aquatic environment - long-term (chronic)"),
}

# 第 2 部分里危类的先后：皮肤 → 致敏 → 眼 → ... → 水生（与现有四份 MSDS 一致）
ORDER = ("skin", "sens", "eye", "resp", "at", "stot_se", "stot_re",
         "carc", "muta", "repr", "asp", "aq_acute", "aq_chronic")

AT_ROUTE = {"Oral": ("（经口）", " (oral)"),
            "Dermal": ("（皮肤）", " (dermal)"),
            "Inhalation": ("（吸入）", " (inhalation)")}

# ---------------------------------------------------------------- H 码文字

H_TEXT = {
    "H220": ("极易燃气体", "Extremely flammable gas"),
    "H222": ("极易燃气雾剂", "Extremely flammable aerosol"),
    "H225": ("高度易燃液体和蒸气", "Highly flammable liquid and vapour"),
    "H226": ("易燃液体和蒸气", "Flammable liquid and vapour"),
    "H228": ("易燃固体", "Flammable solid"),
    "H272": ("可能加剧燃烧；氧化剂", "May intensify fire; oxidizer"),
    "H290": ("可能腐蚀金属", "May be corrosive to metals"),
    "H300": ("吞咽致命", "Fatal if swallowed"),
    "H301": ("吞咽会中毒", "Toxic if swallowed"),
    "H302": ("吞咽有害", "Harmful if swallowed"),
    "H304": ("吞咽并进入呼吸道可能致命", "May be fatal if swallowed and enters airways"),
    "H310": ("皮肤接触致命", "Fatal in contact with skin"),
    "H311": ("皮肤接触会中毒", "Toxic in contact with skin"),
    "H312": ("皮肤接触有害", "Harmful in contact with skin"),
    "H314": ("造成严重皮肤灼伤和眼损伤", "Causes severe skin burns and eye damage"),
    "H315": ("造成皮肤刺激", "Causes skin irritation"),
    "H317": ("可能引起皮肤过敏反应", "May cause an allergic skin reaction"),
    "H318": ("造成严重眼损伤", "Causes serious eye damage"),
    "H319": ("造成严重眼刺激", "Causes serious eye irritation"),
    "H330": ("吸入致命", "Fatal if inhaled"),
    "H331": ("吸入会中毒", "Toxic if inhaled"),
    "H332": ("吸入有害", "Harmful if inhaled"),
    "H334": ("吸入可能导致过敏或哮喘病症状或呼吸困难",
             "May cause allergy or asthma symptoms or breathing difficulties if inhaled"),
    "H335": ("可能造成呼吸道刺激", "May cause respiratory irritation"),
    "H336": ("可能造成昏昏欲睡或眩晕", "May cause drowsiness or dizziness"),
    "H340": ("可能导致遗传性缺陷", "May cause genetic defects"),
    "H341": ("怀疑可能导致遗传性缺陷", "Suspected of causing genetic defects"),
    "H350": ("可能致癌", "May cause cancer"),
    "H351": ("怀疑致癌", "Suspected of causing cancer"),
    "H360": ("可能对生育能力或胎儿造成伤害", "May damage fertility or the unborn child"),
    "H361": ("怀疑对生育能力或胎儿造成伤害",
             "Suspected of damaging fertility or the unborn child"),
    "H370": ("会损害器官", "Causes damage to organs"),
    "H371": ("可能损害器官", "May cause damage to organs"),
    "H372": ("长期或反复接触会对器官造成损害",
             "Causes damage to organs through prolonged or repeated exposure"),
    "H373": ("长期或反复接触可能对器官造成损害",
             "May cause damage to organs through prolonged or repeated exposure"),
    "H400": ("对水生生物毒性极大", "Very toxic to aquatic life"),
    "H410": ("对水生生物毒性极大并具有长期持续影响",
             "Very toxic to aquatic life with long lasting effects"),
    "H411": ("对水生生物有毒并具有长期持续影响",
             "Toxic to aquatic life with long lasting effects"),
    "H412": ("对水生生物有害并具有长期持续影响",
             "Harmful to aquatic life with long lasting effects"),
    "H413": ("可能对水生生物造成长期持续有害影响",
             "May cause long lasting harmful effects to aquatic life"),
}

# ---------------------------------------------------------------- P 码文字

P_TEXT = {
    "P201": ("使用前取得专用说明", "Obtain special instructions before use"),
    "P202": ("在阅读并明了所有安全措施前切勿搬动", "Do not handle until all safety precautions have been read and understood"),
    "P210": ("远离热源/火花/明火/热表面。禁止吸烟", "Keep away from heat/sparks/open flames/hot surfaces. - No smoking"),
    "P233": ("保持容器密闭", "Keep container tightly closed"),
    "P240": ("容器和接收设备接地/等势联接", "Ground/bond container and receiving equipment"),
    "P241": ("使用防爆的电气/通风/照明设备", "Use explosion-proof electrical/ventilating/lighting equipment"),
    "P242": ("使用不产生火花的工具", "Use only non-sparking tools"),
    "P243": ("采取防止静电放电的措施", "Take precautionary measures against static discharge"),
    "P260": ("不要吸入粉尘/烟/气体/气雾/蒸气/喷雾", "Do not breathe dust/fume/gas/mist/vapours/spray"),
    "P261": ("避免吸入粉尘/烟/气体/气雾/蒸气/喷雾。", "Avoid breathing dust/fume/gas/mist/vapours/spray."),
    "P262": ("严防进入眼中、接触皮肤或衣服", "Do not get in eyes, on skin, or on clothing"),
    "P264": ("作业后彻底清洗手部和其它身体相关部位。", "Wash hands and other parts of the body (if related) thoroughly after handling"),
    "P264 + P265": ("作业后彻底清洗手部和其它身体相关部位。勿触碰眼睛。", "Wash hands and other parts of the body (if related) thoroughly after handling.Do not touch eyes."),
    "P270": ("使用本产品时不要进食、饮水或吸烟", "Do not eat, drink or smoke when using this product"),
    "P271": ("只能在室外或通风良好处使用", "Use only outdoors or in a well-ventilated area"),
    "P272": ("受沾染的工作服不得带出工作场地。", "Contaminated work clothing should not be allowed out of the workplace."),
    "P273": ("避免释放到环境中。", "Avoid release to the environment."),
    "P280": ("戴防护眼罩/面具。", "Wear eye protection/face protection."),
    "P281": ("按要求使用个体防护装备", "Use personal protective equipment as required"),
    "P285": ("如通风不足，须戴呼吸防护装置", "In case of inadequate ventilation wear respiratory protection"),
    "P301 + P310": ("如吞咽：立即呼救解毒中心或就医", "IF SWALLOWED: Immediately call a POISON CENTER or doctor/physician"),
    "P301 + P312": ("如吞咽：如感不适，呼救解毒中心或就医", "IF SWALLOWED: Call a POISON CENTER or doctor/physician if you feel unwell"),
    "P301 + P330 + P331": ("如吞咽：漱口。不要催吐", "IF SWALLOWED: rinse mouth. Do NOT induce vomiting"),
    "P302 + P352": ("如皮肤沾染:用大量肥皂和水清洗。", "IF ON SKIN: Wash with plenty of soap and water."),
    "P303 + P361 + P353": ("如皮肤（或头发）沾染：立即脱掉所有沾染的衣服。用水清洗皮肤/淋浴", "IF ON SKIN (or hair): Remove/Take off immediately all contaminated clothing. Rinse skin with water/shower"),
    "P304 + P340": ("如吸入：将患者移到空气新鲜处并保持呼吸舒适的姿势休息", "IF INHALED: Remove victim to fresh air and keep at rest in a position comfortable for breathing"),
    "P304 + P341": ("如吸入：如呼吸困难，将患者移到空气新鲜处并保持呼吸舒适的姿势休息", "IF INHALED: If breathing is difficult, remove victim to fresh air and keep at rest in a position comfortable for breathing"),
    "P305 + P351 + P338": ("如进入眼睛:用水小心冲洗几分钟。如戴隐形眼镜并可方便地取出，取出隐形眼镜。继续冲洗。", "IF IN EYES: Rinse cautiously with water for several minutes. Remove contact lenses, if present and easy to do. Continue rinsing."),
    "P308 + P311": ("如接触或有疑虑：呼救解毒中心或就医", "IF exposed or concerned: Call a POISON CENTER or doctor/physician"),
    "P308 + P313": ("如接触或有疑虑：请就医", "IF exposed or concerned: Get medical advice/attention"),
    "P310": ("立即呼救解毒中心或就医", "Immediately call a POISON CENTER or doctor/physician"),
    "P311": ("呼救解毒中心或就医", "Call a POISON CENTER or doctor/physician"),
    "P312": ("如感不适，呼救解毒中心或就医", "Call a POISON CENTER or doctor/physician if you feel unwell"),
    "P313": ("请就医", "Get medical advice/attention"),
    "P314": ("如感不适，请就医", "Get medical advice/attention if you feel unwell"),
    "P321": ("具体治疗（见本标签上的急救说明）", "Specific treatment (see first aid instructions on this label)"),
    "P330": ("漱口", "Rinse mouth"),
    "P331": ("不要催吐", "Do NOT induce vomiting"),
    "P332 + P313": ("如出现皮肤刺激:请就医。", "If skin irritation occurs: Get medical help."),
    "P333 + P317": ("如出现皮肤刺激或皮疹:请就医。", "If skin irritation or rash occurs: Get medical help."),
    "P337 + P317": ("如眼刺激持续:请就医。", "If eye irritation persists: Get medical help."),
    "P342 + P311": ("如出现呼吸系统症状：呼救解毒中心或就医", "If experiencing respiratory symptoms: Call a POISON CENTER or doctor/physician"),
    "P361 + P364": ("立即脱掉所有沾染的衣服，清洗后方可重新使用", "Take off immediately all contaminated clothing and wash it before reuse"),
    "P362 + P364": ("脱掉沾染的衣服，清洗后方可重新使用", "Take off contaminated clothing and wash it before reuse"),
    "P363": ("沾染的衣服清洗后方可重新使用", "Wash contaminated clothing before reuse"),
    "P370 + P378": ("火灾时：使用适当的灭火剂灭火", "In case of fire: Use appropriate media for extinction"),
    "P391": ("收集溢出物", "Collect spillage"),
    "P403 + P233": ("存放在通风良好的地方。保持容器密闭", "Store in a well-ventilated place. Keep container tightly closed"),
    "P405": ("存放处须加锁", "Store locked up"),
    "P410": ("防日光照射", "Protect from sunlight"),
    "P411": ("贮存温度不超过 50 摄氏度", "Store at temperatures not exceeding 50 degrees C"),
    "P501": ("将内容物/容器交由认可的废物处理厂处置。", "Dispose of contents/container to an approved waste disposal plant."),
}

# 同一组里的先后（与现有四份 MSDS 的排法一致：P264 在前，P280 在 P264+P265 之后）
PREV_ORDER = ["P260", "P264", "P261", "P272", "P264 + P265", "P280", "P273",
              "P201", "P202", "P210", "P233", "P240", "P241", "P242", "P243",
              "P262", "P270", "P271", "P281", "P285", "P403 + P233", "P405"]
RESP_ORDER = ["P302 + P352", "P332 + P313", "P362 + P364", "P333 + P317",
              "P305 + P351 + P338", "P337 + P317",
              "P301 + P310", "P301 + P312", "P301 + P330 + P331", "P303 + P361 + P353",
              "P304 + P340", "P304 + P341", "P308 + P311", "P308 + P313",
              "P310", "P311", "P312", "P313", "P314", "P321", "P330", "P331",
              "P342 + P311", "P361 + P364", "P363", "P370 + P378", "P391"]
DISP_ORDER = ["P501"]


def _t(table: dict, code: str, lang: str) -> str:
    pair = table.get(code)
    if not pair:
        return ""
    return pair[1] if lang == "en" else pair[0]


def h_text(code: str, lang: str) -> str:
    return _t(H_TEXT, code, lang)


def p_text(code: str, lang: str) -> str:
    return _t(P_TEXT, code, lang)


def _sort_codes(codes, order) -> list[str]:
    """按 master 顺序排，没登记的排到后面（按码值），保持确定性。"""
    seen: list[str] = []
    for c in codes:
        if c and c not in seen:
            seen.append(c)
    idx = {c: i for i, c in enumerate(order)}
    return sorted(seen, key=lambda c: (idx.get(c, 10 ** 6), c))


# ---------------------------------------------------------------- 解析一条分类

_PART_RE = re.compile(
    r"^(?P<cls>[A-Za-z][A-Za-z.]*(?:\s[A-Za-z.]+)*?)\s+(?P<cat>\d[A-Za-z]?)"
    r"\s*(?:\((?P<route>[^)]*)\))?\s*(?P<h>(?:[HE]\d{3}[a-z]?\s*)*)$")


def _norm_route(raw: str) -> str:
    raw = (raw or "").strip()
    if not raw:
        return ""
    first = re.split(r"[/,]", raw)[0].strip()
    for key in AT_ROUTE:
        if key.lower() == first.lower():
            return key
    return first


# 英文危类 → (family, 分类别用的键)。没列进来的危类（物理危类等）不参与加和。
_CLS_MAP = {
    "Skin Corr.": "skin_corr",
    "Skin Irrit.": "skin_irrit",
    "Eye Dam.": "eye_dam",
    "Eye Irrit.": "eye_irrit",
    "Skin Sens.": "sens",
    "Resp. Sens.": "resp",
    "Acute Tox.": "at",
    "STOT SE": "stot_se",
    "STOT RE": "stot_re",
    "Carc.": "carc",
    "Muta.": "muta",
    "Repr.": "repr",
    "Asp. Tox.": "asp",
    "Aquatic Acute": "aq_acute",
    "Aquatic Chronic": "aq_chronic",
}

# _CLS_MAP 把皮肤/眼拆成四个细分档，写提示语时并回 FAM_LABEL 的合并档
_FAM_GROUP = {"skin_corr": "skin", "skin_irrit": "skin",
              "eye_dam": "eye", "eye_irrit": "eye"}

# 分类（1A/1B/1C/1/2/3/4）→ 归到哪一档，用哪个 H 码
_FAM_H = {
    "skin_corr": {1: "H314"},
    "skin_irrit": {"2": "H315"},
    "eye_dam": {"1": "H318"},
    "eye_irrit": {"2": "H319"},
    "sens": {"1": "H317", "1A": "H317", "1B": "H317"},
    "resp": {"1": "H334"},
    "stot_se": {"1": "H370", "2": "H371", "3": "H335"},
    "stot_re": {"1": "H372", "2": "H373"},
    "carc": {"1A": "H350", "1B": "H350", "2": "H351"},
    "muta": {"1A": "H340", "1B": "H340", "2": "H341"},
    "repr": {"1A": "H360", "1B": "H360", "2": "H361"},
    "asp": {"1": "H304"},
    "aq_acute": {"1": "H400"},
    "aq_chronic": {"1": "H410", "2": "H411", "3": "H412", "4": "H413"},
}

_AT_H = {
    "Oral": {"1": "H300", "2": "H300", "3": "H301", "4": "H302"},
    "Dermal": {"1": "H310", "2": "H310", "3": "H311", "4": "H312"},
    "Inhalation": {"1": "H330", "2": "H330", "3": "H331", "4": "H332"},
}

def h_of(v: "Verdict") -> str:
    """一个判定该配哪个 H 码（第 2 部分、第 11/12 部分共用这一处）。"""
    if v.fam == "at":
        return _AT_H.get(v.route, {}).get(v.cat, "")
    if v.fam == "skin":
        return "H315" if v.cat == "2" else "H314"
    if v.fam == "eye":
        return "H318" if v.cat == "1" else "H319"
    return _FAM_H.get(v.fam, {}).get(v.cat, "")


def h_sentence(v: "Verdict", lang: str = "ch") -> str:
    """一个判定写成一句话，照模板的写法：「造成皮肤刺激。(类别 2)」。

    H 码查不到文字就返回空串，调用方自己决定退到什么写法。
    """
    code = h_of(v)
    txt = h_text(code, lang) if code else ""
    if not txt:
        return ""
    cat = ("Category %s" % v.cat) if lang == "en" else ("类别 %s" % v.cat)
    return txt + ("." if lang == "en" else "。") + "(" + cat + ")"


# 表 3.1.2 的分类上限（mg/kg 或 mg/l）：口服 / 经皮 / 吸入（蒸气）。
# 每条途径一套，不能拿口服那套去套吸入——吸入是 mg/l，量级差三个数量级。
_AT_CUT = {
    "Oral": (5, 50, 300, 2000),
    "Dermal": (50, 200, 1000, 2000),
    "Inhalation": (0.5, 2.0, 10.0, 20.0),
}

# 表 3.1.2 的换算点估计（mg/kg 或 mg/l）
_AT_POINT = {
    "Oral": {"1": 0.5, "2": 5, "3": 100, "4": 500},
    "Dermal": {"1": 5, "2": 50, "3": 300, "4": 1100},
    "Inhalation": {"1": 0.05, "2": 0.5, "3": 3, "4": 11},
}


@dataclass
class Entry:
    cls: str
    cat: str
    route: str
    hcodes: tuple[str, ...]


def parse_clp(text: str) -> list[Entry]:
    """'Skin Irrit. 2 H315 / Aquatic Chronic 3 H412' → [Entry, Entry]。"""
    out: list[Entry] = []
    for part in re.split(r"\s+/\s+", (text or "").strip()):
        part = part.strip()
        if not part or part in ("-", "未分类", "Not Classified", "Not classified"):
            continue
        m = _PART_RE.match(part)
        if not m:
            continue
        hcodes = tuple(re.findall(r"[HE]\d{3}[a-z]?", m.group("h") or ""))
        out.append(Entry(m.group("cls").strip(), m.group("cat"), _norm_route(m.group("route")), hcodes))
    return out


# ---------------------------------------------------------------- 一条组分

@dataclass
class Comp:
    name: str
    weight: float
    clp: str
    mf: float = 1.0
    scl: str = ""                                    # 整条限值原文，只用来写说明
    scl_map: dict[str, str] = field(default_factory=dict)   # {危类: 限值}，判定按危类卡


def mf_of(text: str) -> float:
    """'M:1' / 'M:1/10' → 1.0 / 10.0（取大的那个，偏保守）。冒号、等号都认。"""
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", (text or "").replace("M=", ""))]
    return max(nums) if nums else 1.0


# 特定浓度限值（SCL）在 ECHA 上是按危类分条挂的：「Eye Irrit. 2: 30 % ≤ C < 100 %」
# 只管眼刺激，不能拿去卡同一条物质的皮肤致敏。所以按危类存、按危类查。
_OP_NORM = (("≥", ">="), ("≤", "<="), ("＞", ">"), ("＜", "<"))


def _hz_key(text: str) -> str:
    """'Skin Irrit. 2' / 'SkinIrrit.2' / 'skin irrit. 2 *' → 'skinirrit.2'。"""
    return re.sub(r"[\s\*]+", "", str(text or "")).lower()


def _scl_bounds(text: str) -> tuple[float | None, bool, float | None, bool]:
    """限值原文 → (下限, 含下限, 上限, 含上限)；一条都没有就 (None, True, None, True)。

    'C > 25.0 %'            → (25.0, False, None, True)
    '30.0 % ≤ C < 100.0 %'  → (30.0, True, 100.0, False)
    区间那种必须两头都认：「≤ 100 %」单独读成上限，会把 1.26% 的芳樟醇当成
    「没到 100% 所以算」——正好读反。
    """
    t = re.sub(r"\s+", "", str(text or ""))
    for a, b in _OP_NORM:
        t = t.replace(a, b)
    lo = hi = None
    lo_i = hi_i = True
    m = re.search(r"C(>=|>)(\d+(?:\.\d+)?)%", t)
    if m:
        lo, lo_i = float(m.group(2)), m.group(1) == ">="
    else:
        m = re.search(r"(\d+(?:\.\d+)?)%(<=|<)C", t)
        if m:
            lo, lo_i = float(m.group(1)), m.group(2) == "<="
        else:
            m = re.search(r"(>=|>)(\d+(?:\.\d+)?)%", t)      # 省了 C 的写法
            if m:
                lo, lo_i = float(m.group(2)), m.group(1) == ">="
    m = re.search(r"C(<=|<)(\d+(?:\.\d+)?)%", t)
    if m:
        hi, hi_i = float(m.group(2)), m.group(1) == "<="
    return lo, lo_i, hi, hi_i


def _gate_ok(weight: float, scl: str) -> bool:
    """浓度落在限值区间里，这条分类才算；认不出的限值不把行踢掉（宁可算进去）。"""
    lo, lo_i, hi, hi_i = _scl_bounds(scl)
    if lo is not None and (weight < lo or (weight == lo and not lo_i)):
        return False
    if hi is not None and (weight > hi or (weight == hi and not hi_i)):
        return False
    return True


def scl_hit(comp: "Comp", entry: Entry) -> str:
    """这条分类在这条组分上踩没踩 SCL；踩了返回那条限值原文，没踩返回 ""。

    只看这个危类自己那条限值——薄荷醇「Skin Irrit. 2: C > 25 %」不该影响它的
    其它分类，芳樟醇「Eye Irrit. 2: 30–100 %」更不该把它的皮肤致敏一并卡掉。
    """
    key = _hz_key("%s %s" % (entry.cls, entry.cat))
    for k, v in (comp.scl_map or {}).items():
        if v and _hz_key(k) == key and not _gate_ok(comp.weight, v):
            return v
    return ""


def scl_map_of(rec: dict, policy: str = "harmonized") -> dict[str, str]:
    """ECHA 记录 → {危类: 限值}，按口径只留允许套的那几条。

    harmonized（默认）= 只套附件六（统一分类、法定）挂的限值：全欧盟一刀切，
      混合物分类必须照用。
    all = 业界自报的一起套（CNL 清单里带申报占比、没有 Index 号的那些）。
    off = 一条都不套。
    业界自报的默认不套，理由写在模块说明里（薄荷醇那条会把已交付的四份 MSDS 判反）。
    """
    if not isinstance(rec, dict):
        return {}
    mp = rec.get("scl_map")
    if not isinstance(mp, dict) or not mp:
        return {}
    if policy == "off":
        return {}
    src = rec.get("scl_map_src") or {}
    if policy == "all":
        return {k: v for k, v in mp.items() if v}
    return {k: v for k, v in mp.items() if v and src.get(k) == "harmonized"}


# ---------------------------------------------------------------- 判定

@dataclass
class Verdict:
    fam: str
    cat: str
    route: str = ""

    def label(self, lang: str) -> str:
        cn, en = FAM_LABEL[self.fam]
        if self.fam == "at" and self.route:
            extra = AT_ROUTE.get(self.route, ("", ""))[1 if lang == "en" else 0]
            return (en + extra) if lang == "en" else (cn + extra)
        return en if lang == "en" else cn

    def cat_text(self, lang: str) -> str:
        return ("Category " + self.cat) if lang == "en" else ("类别 " + self.cat)


@dataclass
class Result:
    verdicts: list[Verdict] = field(default_factory=list)
    hcodes: list[str] = field(default_factory=list)
    pictograms: list[str] = field(default_factory=list)
    signal: str = ""                  # danger / warning / 空
    prevention: list[str] = field(default_factory=list)
    response: list[str] = field(default_factory=list)
    disposal: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not self.verdicts

    def summary(self, lang: str = "ch") -> str:
        if not self.verdicts:
            return "未分类" if lang != "en" else "Not classified"
        return " / ".join("%s %s" % (v.label(lang), v.cat_text(lang)) for v in self.verdicts)

    def codes_text(self, lang: str = "ch") -> str:
        return " ".join(self.hcodes)


def _p_codes(fam: str, cat: str, route: str) -> tuple[list[str], list[str], list[str]]:
    """一个危类要配哪几组 P 码（附件四的常规取法，与现有四份 MSDS 一致）。"""
    prev: list[str] = []
    resp: list[str] = []
    disp: list[str] = []
    if fam == "skin" and cat in ("1A", "1B", "1C"):
        prev = ["P260", "P264", "P280"]
        resp = ["P301 + P330 + P331", "P303 + P361 + P353", "P363", "P305 + P351 + P338", "P310"]
    elif fam == "skin":
        prev = ["P264", "P280"]
        resp = ["P302 + P352", "P332 + P313", "P362 + P364"]
    elif fam == "eye" and cat == "1":
        prev = ["P280"]
        resp = ["P305 + P351 + P338", "P310"]
    elif fam == "eye":
        prev = ["P264", "P264 + P265", "P280"]
        resp = ["P305 + P351 + P338", "P337 + P317"]
    elif fam == "sens":
        prev = ["P261", "P272", "P280"]
        resp = ["P333 + P317", "P362 + P364"]
    elif fam == "resp":
        prev = ["P261", "P285"]
        resp = ["P304 + P341", "P342 + P311"]
    elif fam == "at":
        if route == "Oral":
            prev = ["P264", "P270"]
            resp = ["P301 + P310", "P330"] if cat in ("1", "2") else ["P301 + P312", "P330"]
        elif route == "Dermal":
            prev = ["P262", "P280"]
            resp = ["P302 + P352", "P310"] if cat in ("1", "2") else ["P302 + P352", "P312"]
        else:
            prev = ["P261", "P271"]
            resp = ["P304 + P340", "P311"] if cat in ("1", "2") else ["P304 + P340", "P312"]
    elif fam == "stot_se" and cat == "3":
        prev = ["P261", "P271"]
        resp = ["P304 + P340", "P312"]
    elif fam in ("stot_se", "stot_re"):
        prev = ["P260", "P264", "P270"]
        resp = ["P308 + P311", "P311"] if fam == "stot_se" else ["P314"]
    elif fam in ("carc", "muta", "repr"):
        prev = ["P201", "P202", "P280"]
        resp = ["P308 + P313"]
    elif fam == "asp":
        resp = ["P301 + P310", "P331", "P310"]
    elif fam in ("aq_acute", "aq_chronic"):
        prev = ["P273"]
        disp = ["P501"]
        if fam == "aq_acute" or cat in ("1", "2"):
            resp = ["P391"]
    return prev, resp, disp


def _pictograms(verdicts: list[Verdict]) -> list[str]:
    pics: list[str] = []
    for v in verdicts:
        if v.fam == "skin" and v.cat in ("1A", "1B", "1C"):
            pics.append("GHS05")
        elif v.fam in ("skin", "sens"):
            pics.append("GHS07")
        elif v.fam == "eye":
            pics.append("GHS05" if v.cat == "1" else "GHS07")
        elif v.fam == "resp":
            pics.append("GHS08")
        elif v.fam == "at":
            pics.append("GHS06" if v.cat in ("1", "2", "3") else "GHS07")
        elif v.fam == "stot_se" and v.cat == "3":
            pics.append("GHS07")
        elif v.fam in ("stot_se", "stot_re", "carc", "muta", "repr", "asp"):
            pics.append("GHS08")
        elif v.fam == "aq_acute" or (v.fam == "aq_chronic" and v.cat in ("1", "2")):
            pics.append("GHS09")
    order = ["GHS01", "GHS02", "GHS03", "GHS04", "GHS05", "GHS06", "GHS07", "GHS08", "GHS09"]
    return _sort_codes(pics, order)


def _signal(verdicts: list[Verdict]) -> str:
    """表 3.1.3 / 3.2.5 / 3.3.5 / 3.4.4 / 3.9.5 等：有「危险」档就写危险，否则警告。

    水生类不给信号词（表 4.1.4：急性1、慢性1-4 都只挂象形图或不挂，不写信号词）。
    """
    danger = False
    any_cls = False
    for v in verdicts:
        # 表 4.1.4：急性1、慢性1 → 警告；慢性2/3/4 一律「No signal word is used」
        if v.fam == "aq_acute" and v.cat == "1":
            any_cls = True
            continue
        if v.fam == "aq_chronic":
            if v.cat == "1":
                any_cls = True
            continue
        any_cls = True
        if v.fam == "skin" and v.cat in ("1A", "1B", "1C"):
            danger = True
        elif v.fam == "eye" and v.cat == "1":
            danger = True
        elif v.fam == "resp":
            danger = True
        elif v.fam == "at" and v.cat in ("1", "2", "3"):
            danger = True
        elif v.fam in ("stot_se", "stot_re") and v.cat == "1":
            danger = True
        elif v.fam in ("carc", "muta", "repr", "asp"):
            danger = True
    if danger:
        return "danger"
    return "warning" if any_cls else ""


def _aq1_names(comps: list["Comp"]) -> list[str]:
    """哪些组分带「水生急性 1」——它们要折进表 4.1.2 的「慢性 1」栏，note 里点名用。"""
    out: list[str] = []
    for c in comps:
        if c.weight <= 0:
            continue
        for e in parse_clp(c.clp):
            if _CLS_MAP.get(e.cls) == "aq_acute" and e.cat == "1" and c.name not in out:
                out.append(c.name)
    return out


def classify(comps: list[Comp]) -> Result:
    """按附件一逐类加和，判出混合物该写哪几行。"""
    res = Result()
    sums: dict[tuple[str, str], float] = {}
    for c in comps:
        if c.weight <= 0:
            continue
        for e in parse_clp(c.clp):
            fam = _CLS_MAP.get(e.cls)
            if not fam:
                continue
            hit = scl_hit(c, e)
            if hit:
                # 只跳过这一条分类：同一物质别的危类（如芳樟醇的皮肤致敏）照算
                lab = FAM_LABEL.get(_FAM_GROUP.get(fam, fam), (e.cls,))[0]
                res.notes.append("%s 在 %g%% 时不在 SCL（%s）区间内，不计入「%s」"
                                 % (c.name, c.weight, hit, lab))
                continue
            key = (fam, e.cat)
            w = c.weight * (c.mf if (fam in ("aq_acute", "aq_chronic") and e.cat == "1") else 1.0)
            sums[key] = sums.get(key, 0.0) + w

    def s(fam: str, cats=None) -> float:
        return sum(v for (f, c), v in sums.items() if f == fam and (cats is None or c in cats))

    # 3.2 皮肤腐蚀/刺激
    corr = s("skin_corr")
    corr_a = s("skin_corr", {"1A"})
    corr_ab = s("skin_corr", {"1A", "1B"})
    irrit = s("skin_irrit", {"2"})
    if corr_a >= 5:
        res.verdicts.append(Verdict("skin", "1A"))
    elif corr_ab >= 5:
        res.verdicts.append(Verdict("skin", "1B"))
    elif corr >= 5:
        res.verdicts.append(Verdict("skin", "1C"))
    elif corr >= 1 or irrit >= 10 or (10 * corr + irrit) >= 10:
        res.verdicts.append(Verdict("skin", "2"))

    # 3.4 皮肤致敏（≥1.0%，Note 2）
    sens = s("sens")
    if sens >= 1.0:
        res.verdicts.append(Verdict("sens", "1"))

    # 3.3 眼损伤/眼刺激（皮肤腐蚀1 也计入）
    eye1 = s("eye_dam", {"1"}) + corr
    eye2 = s("eye_irrit", {"2"})
    if eye1 >= 3:
        res.verdicts.append(Verdict("eye", "1"))
    elif eye1 >= 1 or eye2 >= 10 or (10 * eye1 + eye2) >= 10:
        res.verdicts.append(Verdict("eye", "2"))

    # 3.4 呼吸道致敏
    resp = s("resp", {"1"})
    if resp >= 1.0:
        res.verdicts.append(Verdict("resp", "1"))

    # 3.1 急性毒性（只有 1-3 类合计 ≥1% 才算 ATE）
    for route in ("Oral", "Dermal", "Inhalation"):
        # 途径要分开：sums 里只记了 (at, 类别)，途径信息在每条分类里，重新扫一遍
        tot = 0.0
        denom = 0.0
        for c in comps:
            if c.weight <= 0:
                continue
            for e in parse_clp(c.clp):
                if _CLS_MAP.get(e.cls) != "at" or e.cat not in ("1", "2", "3"):
                    continue
                if _norm_route(e.route) != route:
                    continue
                if scl_hit(c, e):
                    continue
                tot += c.weight
                denom += c.weight / _AT_POINT[route][e.cat]
        if tot >= 1.0 and denom > 0:
            ate = 100.0 / denom
            cat = ""
            for c, cut in zip(("1", "2", "3", "4"), _AT_CUT[route]):
                if ate <= cut:
                    cat = c
                    break
            if cat:
                res.verdicts.append(Verdict("at", cat, route))

    # 3.8 STOT 单次 / 3.9 STOT 反复
    if s("stot_se", {"1"}) >= 1.0:
        res.verdicts.append(Verdict("stot_se", "1"))
    elif s("stot_se", {"2"}) >= 1.0:
        res.verdicts.append(Verdict("stot_se", "2"))
    elif s("stot_se", {"3"}) >= 20.0:
        res.verdicts.append(Verdict("stot_se", "3"))
    if s("stot_re", {"1"}) >= 10.0:
        res.verdicts.append(Verdict("stot_re", "1"))
    elif s("stot_re", {"2"}) >= 10.0:
        res.verdicts.append(Verdict("stot_re", "2"))

    # 3.5 / 3.6 / 3.7 CMR：1A/1B ≥0.1%，2 ≥1%
    for fam in ("carc", "muta", "repr"):
        c1 = s(fam, {"1A", "1B"})
        c2 = s(fam, {"2"})
        if c1 >= 0.1:
            res.verdicts.append(Verdict(fam, "1"))
        elif c2 >= 1.0:
            res.verdicts.append(Verdict(fam, "2"))

    # 3.10 吸入危害（≥10%）
    if s("asp", {"1"}) >= 10.0:
        res.verdicts.append(Verdict("asp", "1"))

    # 4.1 水生环境（附件一 4.1.3.5.5.4 / 表 4.1.2）
    # 「慢性 1」那一栏不止装慢性 1 类的组分，急性 1 类的也要乘 M 折进来；少折这一项，
    # HU-72165-2 客户版就只剩 13.194（< 25），慢性 3 整行连同 H412、P273、P501 一起丢。
    aq_a1 = s("aq_acute", {"1"})                 # 急性 1 类，权重已乘 M
    chr1 = s("aq_chronic", {"1"})                # 慢性 1 类，权重已乘 M
    pool1 = chr1 + aq_a1                         # 表 4.1.2 左栏的「慢性 1」
    c2 = s("aq_chronic", {"2"})
    c3 = s("aq_chronic", {"3"})
    c4 = s("aq_chronic", {"4"})
    if aq_a1 >= 25:
        res.verdicts.append(Verdict("aq_acute", "1"))
    if pool1 >= 25:
        res.verdicts.append(Verdict("aq_chronic", "1"))
    elif 10 * pool1 + c2 >= 25:
        res.verdicts.append(Verdict("aq_chronic", "2"))
    elif 100 * pool1 + 10 * c2 + c3 >= 25:
        res.verdicts.append(Verdict("aq_chronic", "3"))
        if not chr1 and aq_a1:
            res.notes.append(
                "慢性 3 是靠急性 1 类组分（%s）乘 M 折进「慢性 1」栏算出来的："
                "100×M×%.3f（急性1 折入）+ 10×%.3f（慢性2 合计）+ %.3f（慢性3 合计）"
                " = %.3f ≥ 25；按表 4.1.4 只挂 H412，不再挂象形图与信号词"
                % ("、".join(_aq1_names(comps)), aq_a1, c2, c3,
                   100 * pool1 + 10 * c2 + c3))
    elif chr1 + c2 + c3 + c4 >= 25:              # 表 4.1.2 第 4 行不加 M
        res.verdicts.append(Verdict("aq_chronic", "4"))

    # 排序 + H 码 + 象形图 + 信号词 + P 码
    idx = {f: i for i, f in enumerate(ORDER)}
    res.verdicts.sort(key=lambda v: (idx.get(v.fam, 99), v.cat, v.route))
    hs: list[str] = []
    prev: list[str] = []
    resp_codes: list[str] = []
    disp: list[str] = []
    for v in res.verdicts:
        code = h_of(v)
        if code:
            hs.append(code)
        a, b, c = _p_codes(v.fam, v.cat, v.route)
        prev += a
        resp_codes += b
        disp += c
    res.hcodes = hs
    res.pictograms = _pictograms(res.verdicts)
    res.signal = _signal(res.verdicts)
    res.prevention = _sort_codes(prev, PREV_ORDER)
    res.response = _sort_codes(resp_codes, RESP_ORDER)
    res.disposal = _sort_codes(disp, DISP_ORDER)
    for code in res.hcodes:
        if not h_text(code, "ch"):
            res.notes.append("H 码 %s 没有中文文字，照英文原样写" % code)
    for code in res.prevention + res.response + res.disposal:
        if not p_text(code, "ch"):
            res.notes.append("P 码 %s 没有收录文字，照码值写" % code)
    if not res.verdicts:
        res.notes.append("按附件一逐类加和，混合物不构成分类（物理危类仍要看混合物自己的实测数据）")
    return res
