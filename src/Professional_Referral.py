# -*- coding: utf-8 -*-
"""
Professional Referral —— 专业转诊阶段（按“仅地区弱筛选”重构版）

要求落实：
- 与患者对话，原封不动按顺序输出既定提示词与问题，收集转诊偏好；
- 偏好JSON保存至：Professional Referral Records/{患者名称-唯一编号}.json；
- 机构数据来源：Professional Referral Institution Information/12.3（合并版）全国热线电话，机构整理.xlsx；
- 弱筛选逻辑“只看地区”，优先级：
  1) 省份+城市；2) 城市；3) 省份；若均无，回退 “省份==全国”；
  （不再按费用做任何过滤；费用偏好仅用于大模型精排阶段的参考）
- 将弱筛选出的“全部记录”作为大模型输入，由模型从中抽取≤5家机构，输出字段必须完整：
  省份、城市、医院/机构名称、热线名称、服务人群、服务时间、热线号码、是否免费、数据来源。

使用：
- 作为模块：
    from Professional Referral import run_professional_referral
    run_professional_referral(patient_name, patient_id)
- 作为脚本：
    cd "Medical Psychotherapy Agent"
    python "src/Professional Referral.py"
"""
from __future__ import annotations

import os
import json
import re
from typing import List, Dict, Any, Tuple, Optional

from importlib.machinery import SourceFileLoader
import pandas as pd

# 复用既有大模型接口
try:
    from psychological_counseling_dialogue import APIConfig, non_stream_chat_completion
except Exception as e:
    APIConfig = None  # type: ignore
    non_stream_chat_completion = None  # type: ignore

# 目录与文件
INSTITUTION_DIR = 'Professional_Referral_Institution_Information'
INSTITUTION_XLSX = '12.3（合并版）全国热线电话，机构整理.xlsx'
PREF_RECORDS_DIR = 'Professional_Referral_Records'

# 固定话术（原文要求：原封不动输出）
OPENING_TEXT = (
    '您好，谢谢您在本阶段的参与并如实的填写问卷。根据您目前问卷得分，您存在的一些心理困扰可能已超出当前支持方式的适用范围。为了更好的为您提供帮助，我们即将进入专业转诊环节。我将根据您的具体情况，为您筛选和提供最匹配、最可及的专业心理支持资源。'
    '我们可以像聊天一样，慢慢梳理几个关键点。您不需要有压力，只需选择您此刻愿意分享的部分即可。'
)
Q1_TEXT = (
    '首先，你可以跟我分享一下你目前是哪类人群吗？（青少年本人、在校的学生、家长、已参加工作的一般公众或者其他），'
    '了解这一点，能帮助我更好的理解您核心的需求来源，提供更精确的转诊服务。'
)
Q2_TEXT = (
    '其次，为了找到您身边可靠的线下支持，可以告诉我您目前所在的 省份和城市吗？比如‘广东省深圳市’。'
    '如果您暂时不方便或者不愿透露具体位置，也没关系，可以跟我说一下哪个省份也行，我们可以专注于全国性网络支持。'
)
Q3_TEXT = (
    '最后，费用是很多人都会关心的实际问题。在为您寻找资源时，您更希望我优先推荐完全免费的公益服务（如某些热线、社区项目），'
    '还是也可以了解一些按标准收费的专业机构？'
)
ENDING_TEXT = '谢谢您的回复，请记住，您不是独自一人。我在这里，共同陪伴你寻找前行的支持。'


def sanitize_filename(name: str) -> str:
    for ch in ['<', '>', ':', '"', '/', '\\', '|', '?', '*']:
        name = name.replace(ch, '_')
    return name.strip()


def _write_json_safe(path: str, data: Any) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return path


def _read_institutions() -> pd.DataFrame:
    xlsx_path = os.path.join(INSTITUTION_DIR, INSTITUTION_XLSX)
    if not os.path.exists(xlsx_path):
        raise FileNotFoundError(f"未找到机构清单文件：{xlsx_path}")
    df = pd.read_excel(xlsx_path)
    # 统一列名去空格
    df.columns = [str(c).strip() for c in df.columns]
    # 仅保留需要字段（若缺失则创建空列）
    cols = ['省份', '城市', '医院/机构名称', '热线名称', '服务人群', '服务时间', '热线号码', '是否免费', '数据来源']
    for c in cols:
        if c not in df.columns:
            df[c] = ''
    df = df[cols].copy()
    # 字段清洗
    for c in cols:
        df[c] = df[c].astype(str).fillna('').str.strip()
    return df


def _normalize_location(text: str) -> Tuple[str, str]:
    """从用户输入中解析出“省份（可含 省/市/自治区/特别行政区）”与“城市（可含 市/地区/州/自治州/盟/县/区）”。
    仅做解析，不做数据表格式对齐；数据表格式转换在 _to_dataset_format 中完成。
    """
    t = (text or '').strip()
    prov = ''
    city = ''

    if not t:
        return prov, city

    # 1) 优先尝试：<省份><省级后缀><城市><市级后缀>，可有空格
    m_full = re.search(r'([\u4e00-\u9fa5]{2,12})(省|市|自治区|特别行政区)\s*([\u4e00-\u9fa5]{1,12})(市|地区|州|自治州|盟|县|区)?', t)
    if m_full:
        prov = m_full.group(1) + m_full.group(2)
        city = m_full.group(3) + (m_full.group(4) or '')
        return prov.strip(), city.strip()

    # 2) 分别抓取省份、城市（顺序无关）
    m_prov = re.search(r'([\u4e00-\u9fa5]{2,12})(省|市|自治区|特别行政区)', t)
    if m_prov:
        prov = m_prov.group(1) + m_prov.group(2)
    m_city = re.search(r'([\u4e00-\u9fa5]{1,12})(市|地区|州|自治州|盟|县|区)', t)
    if m_city:
        candidate_city = m_city.group(1) + m_city.group(2)
        # 若城市串包含省份，去掉前缀
        if prov and candidate_city.startswith(prov):
            candidate_city = candidate_city[len(prov):]
        city = candidate_city
    if prov or city:
        return prov.strip(), city.strip()

    # 3) 回退：按空白/标点切割
    parts = re.split(r'[\s,，、]+', t)
    parts = [p for p in parts if p]
    if len(parts) >= 2:
        prov, city = parts[0], parts[1]
    elif len(parts) == 1:
        prov = parts[0]
    return prov.strip(), city.strip()


# ================== 新增：将用户输入地区转换为“数据表格式” ==================

def _to_dataset_format(province: str, city: str) -> Tuple[str, str]:
    """把用户输入的省、市转换为与机构清单完全一致的格式：
    - 省份：短名（去掉省/市/自治区/特别行政区；直辖市转为短名），如“广东省”->“广东”，“新疆维吾尔自治区”->“新疆”；
    - 城市：统一补“市”后缀，如“广州”->“广州市”，“乌鲁木齐”->“乌鲁木齐市”。
    """
    PROV_LONG2SHORT = {
        '内蒙古自治区': '内蒙古',
        '广西壮族自治区': '广西',
        '西藏自治区': '西藏',
        '宁夏回族自治区': '宁夏',
        '新疆维吾尔自治区': '新疆',
        '香港特别行政区': '香港',
        '澳门特别行政区': '澳门',
        '北京市': '北京', '上海市': '上海', '天津市': '天津', '重庆市': '重庆',
    }
    PROV_SUFFIXES = ('省', '市', '特别行政区', '自治区')
    CITY_SUFFIXES = ('市', '地区', '州', '自治州', '盟', '县', '区', '市辖区')

    def norm_prov_to_short(p: str) -> str:
        p = (p or '').strip()
        if not p:
            return ''
        if p in PROV_LONG2SHORT:
            return PROV_LONG2SHORT[p]
        for suf in PROV_SUFFIXES:
            if p.endswith(suf):
                p = p[: -len(suf)]
                break
        return p

    def to_city_with_shi(c: str) -> str:
        c = (c or '').strip()
        if not c:
            return ''
        # 去掉常见后缀，再统一加“市”
        for suf in CITY_SUFFIXES:
            if c.endswith(suf):
                c = c[: -len(suf)]
                break
        return (c + '市') if c else ''

    return norm_prov_to_short(province), to_city_with_shi(city)


# ================== LLM 地点解析（将自由输入转换为 省份短名 + 城市“市”后缀） ==================

def _extract_json_first_obj(text: str) -> Optional[Dict[str, Any]]:
    if not isinstance(text, str):
        return None
    s = text.strip()
    if not s:
        return None
    if s.startswith('```'):
        s = s.strip('`')
    b = s.find('{'); e = s.rfind('}')
    if b == -1 or e == -1 or e < b:
        return None
    frag = s[b:e+1]
    try:
        obj = json.loads(frag)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _resolve_location_via_llm(raw_text: str) -> Tuple[str, str]:
    """使用外部大模型解析患者输入地点。
    返回值为与数据表对齐后的 (province_short, city_with_shi)。解析失败时返回 ('','')。
    """
    if non_stream_chat_completion is None or APIConfig is None:
        return '', ''
    sys_prompt = (
        '你是地名解析助手。请将患者输入的地点解析为“省份短名”和“城市全名（以“市”结尾）”。' \
        '省份短名要求：去掉“省/市/自治区/特别行政区”，并将“新疆维吾尔自治区→新疆、内蒙古自治区→内蒙古、广西壮族自治区→广西、西藏自治区→西藏、宁夏回族自治区→宁夏、北京市→北京、上海市→上海、天津市→天津、重庆市→重庆”。' \
        '若仅给出城市（如“深圳”），请推断其所属省份（“广东”）并将城市规范为“深圳市”。直辖市示例：输入“北京”时，省份短名输出“北京”，城市输出“北京市”。' \
        '无法判定时，输出空字符串。' \
        '【仅返回】合法JSON：{"province":"<省份短名>", "city":"<城市全名(以市结尾)>"}，不要输出其它文字。'
    )
    user_msg = f"患者地点输入：{str(raw_text)}"
    try:
        text = non_stream_chat_completion(APIConfig(), [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_msg},
        ])
        obj = _extract_json_first_obj(text)
        if not isinstance(obj, dict):
            return '', ''
        p = str(obj.get('province', '') or '').strip()
        c = str(obj.get('city', '') or '').strip()
        # 再走一次数据表格式转换，确保完全一致
        p2, c2 = _to_dataset_format(p, c)
        return p2, c2
    except Exception:
        return '', ''


# ================== 对话保存 ==================

def _save_dialogue(patient_dir: str, qa_list: List[Dict[str, str]], filename: str = "专业转诊对话记录.json") -> str:
    path = os.path.join(patient_dir, filename)
    try:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(qa_list, f, ensure_ascii=False, indent=2)
        return path
    except Exception as e:
        try:
            print('[提示] 专业转诊对话保存失败：', e)
        except Exception:
            pass
        return path

# ================== 地区弱筛选（与数据表格式精准对齐） ==================

def _weak_filter_region_only(df: pd.DataFrame, province: str, city: str) -> pd.DataFrame:
    """仅按地区弱筛选：省+市 > 市 > 省；均无则回退“全国”。
    精准对齐数据表的格式：省份为短名（如“广东”、“新疆”），城市以“市”结尾（如“广州市”、“乌鲁木齐市”）。
    注意：当表中“省份”或“城市”为“无”时，视为不可匹配，需排除。
    """
    prov_ds, city_ds = _to_dataset_format(province, city)

    def by_prov_city(d: pd.DataFrame) -> pd.DataFrame:
        if prov_ds and city_ds:
            d2 = d[(d['省份'] != '无') & (d['城市'] != '无')]
            m = (d2['省份'] == prov_ds) & (d2['城市'] == city_ds)
            return d2[m]
        return d.iloc[0:0]

    def by_city(d: pd.DataFrame) -> pd.DataFrame:
        if city_ds:
            d2 = d[(d['城市'] != '无')]
            m = (d2['城市'] == city_ds)
            return d2[m]
        return d.iloc[0:0]

    def by_prov(d: pd.DataFrame) -> pd.DataFrame:
        if prov_ds:
            d2 = d[(d['省份'] != '无')]
            m = (d2['省份'] == prov_ds)
            return d2[m]
        return d.iloc[0:0]

    def by_nationwide(d: pd.DataFrame) -> pd.DataFrame:
        return d[d['省份'].astype(str).str.contains('全国')]

    # 匹配优先级：省+市 > 市 > 省 > 省级(城市为“无”) > 全国
    sub = by_prov_city(df)
    if not sub.empty:
        return sub.reset_index(drop=True)

    # 其次：仅城市精确匹配（排除“无”）
    sub = by_city(df)
    if not sub.empty:
        return sub.reset_index(drop=True)

    # 再次：仅省份精确匹配（排除“无”）
    sub = by_prov(df)
    if not sub.empty:
        return sub.reset_index(drop=True)

    # 然后：当清单该省份存在“城市==无”的记录时，按省份匹配省级记录
    if prov_ds:
        d_prov_only = df[(df['省份'] != '无') & (df['省份'] == prov_ds) & (df['城市'] == '无')]
        if not d_prov_only.empty:
            return d_prov_only.reset_index(drop=True)

    # 最后：全国
    sub = by_nationwide(df)
    if not sub.empty:
        return sub.reset_index(drop=True)

    # 兜底（极端数据差异）——去“市”后再比较一次（仍保持严格等值，避免误扩）
    def strip_city_shi(x: str) -> str:
        x = str(x or '').strip()
        return x[:-1] if x.endswith('市') else x

    prov_short = prov_ds
    city_short = strip_city_shi(city_ds)
    if prov_short or city_short:
        dd = df.copy()
        dd['_prov_short_'] = dd['省份'].astype(str).str.strip()
        dd['_city_short_'] = dd['城市'].astype(str).str.strip().apply(strip_city_shi)
        # 排除“无”
        m = pd.Series([True] * len(dd))
        if prov_short:
            m &= (dd['_prov_short_'] == prov_short) & (dd['省份'] != '无')
        if city_short:
            m &= (dd['_city_short_'] == city_short) & (dd['城市'] != '无')
        sub = dd[m]
        if not sub.empty:
            return sub.drop(columns=['_prov_short_', '_city_short_']).reset_index(drop=True)

    return pd.DataFrame(columns=df.columns)


def _build_llm_messages(preferences: Dict[str, Any], candidates: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """构造给外部大模型的消息，要求只返回最多5条机构完整JSON。"""
    sys_prompt = (
        '你是一名专业的医学心理转诊助手。你将收到两部分输入：\n'
        '1) 患者偏好（JSON）；2) 候选机构列表（JSON数组）。\n'
        '请你基于患者偏好与候选机构字段，选择不超过5个最匹配的机构并输出\n'
        '一个合法的 JSON 数组，每个元素必须且仅包含以下字段：\n'
        '"省份","城市","医院/机构名称","热线名称","服务人群","服务时间","热线号码","是否免费","数据来源"。\n'
        '要求：\n'
        '- 若候选不足5个，则全部返回；\n'
        '- 字段名必须与上面完全一致，不得增删或改名；\n'
        '- 字段值必须来自候选记录的原文，禁止编造或改写；\n'
        '- 不要输出除 JSON 以外的任何文字。'
    )
    user_content = (
        '患者偏好（JSON）：\n' + json.dumps(preferences, ensure_ascii=False, indent=2) + '\n\n'
        '候选机构列表（JSON数组）：\n' + json.dumps(candidates, ensure_ascii=False, indent=2)
    )
    return [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": user_content},
    ]


def _call_llm_select_top5(preferences: Dict[str, Any], df_candidates: pd.DataFrame) -> List[Dict[str, str]]:
    """调用外部大模型，从候选中抽取至多5条完整机构信息。失败则回退前5条。"""
    # 若无 API 能力，直接回退
    if non_stream_chat_completion is None or APIConfig is None:
        return df_candidates.head(5).to_dict(orient='records')

    candidates = df_candidates.to_dict(orient='records')
    messages = _build_llm_messages(preferences, candidates)
    try:
        text = non_stream_chat_completion(APIConfig(), messages)
        # 尝试提取 JSON 数组
        s = text.strip()
        if s.startswith('```'):
            s = s.strip('`')
            s = s[s.find('['): s.rfind(']')+1] if ('[' in s and ']' in s) else s
        data = json.loads(s)
        if isinstance(data, list) and data:
            # 校验字段
            required = ["省份","城市","医院/机构名称","热线名称","服务人群","服务时间","热线号码","是否免费","数据来源"]
            clean: List[Dict[str, str]] = []
            for item in data[:5]:
                if not isinstance(item, dict):
                    continue
                if all(k in item for k in required):
                    clean.append({k: str(item.get(k, '')) for k in required})
            if clean:
                return clean[:5]
    except Exception:
        pass
    # 回退：前5条
    return df_candidates.head(5).to_dict(orient='records')


def _print_recommendations(recs: List[Dict[str, str]]) -> None:
    if not recs:
        print('\n未找到可推荐的机构。')
        return
    print('\n为您推荐以下机构：')
    for i, r in enumerate(recs, 1):
        print(f"\n[{i}] {r.get('医院/机构名称','')}")
        print(f"  省份：{r.get('省份','')}  城市：{r.get('城市','')}")
        print(f"  热线名称：{r.get('热线名称','')}")
        print(f"  服务人群：{r.get('服务人群','')}")
        print(f"  服务时间：{r.get('服务时间','')}")
        print(f"  热线号码：{r.get('热线号码','')}")
        print(f"  是否免费：{r.get('是否免费','')}")
        print(f"  数据来源：{r.get('数据来源','')}")


def run_professional_referral(patient_name: str, patient_id: str) -> Dict[str, Any]:
    """启动专业转诊流程（交互+推荐）。返回包含偏好与推荐结果的字典。"""
    key = f"{sanitize_filename(patient_name)}-{sanitize_filename(patient_id)}"
    patient_label = f"{patient_name}-{patient_id}"
    qa_list: List[Dict[str, str]] = []
    # 预创建患者目录
    patient_dir = os.path.join(PREF_RECORDS_DIR, key)
    os.makedirs(patient_dir, exist_ok=True)

    # 1) 原文依次输出，收集偏好
    print(OPENING_TEXT)
    qa_list.append({"小慰": OPENING_TEXT, patient_label: ""})
    print()  # 空行
    print(Q1_TEXT)
    crowd = input('患者：').strip()
    qa_list.append({"小慰": Q1_TEXT, patient_label: crowd})
    # 敏感词判定（仅外部大模型），若触发则终止流程进入人工审核
    try:
        swd_path = os.path.join(os.path.dirname(__file__), "Sensitive_Word_Detection.py")
        if os.path.exists(swd_path):
            swd = SourceFileLoader('swd', swd_path).load_module()
            det = swd.detect_and_route(patient_name, patient_id, crowd)
            if isinstance(det, dict) and det.get('need_human_review'):
                print("[提示] 触发敏感词判定，已进入人工审核（转诊流程终止）。")
                # 人审回调：来源为专业转诊
                try:
                    pcb = SourceFileLoader('progress_cb', os.path.join(os.path.dirname(__file__), 'Progress_Callback.py')).load_module()
                    if hasattr(pcb, 'resume_after_human_review'):
                        pcb.resume_after_human_review(patient_name, patient_id, 'Professional Referral')
                except Exception:
                    pass
                return {'preferences': {
                    '患者': patient_name, '编号': patient_id, '人群类型': crowd,
                    '位置原文': '', '省份': '', '城市': '', '费用偏好': ''
                }, 'recommendations': []}
    except Exception:
        pass

    print()
    print(Q2_TEXT)
    loc = input('患者：').strip()
    qa_list.append({"小慰": Q2_TEXT, patient_label: loc})
    # 敏感词判定（仅外部大模型）
    try:
        swd_path = os.path.join(os.path.dirname(__file__), "Sensitive_Word_Detection.py")
        if os.path.exists(swd_path):
            swd = SourceFileLoader('swd', swd_path).load_module()
            det = swd.detect_and_route(patient_name, patient_id, loc)
            if isinstance(det, dict) and det.get('need_human_review'):
                print("[提示] 触发敏感词判定，已进入人工审核（转诊流程终止）。")
                return {'preferences': {
                    '患者': patient_name, '编号': patient_id, '人群类型': crowd,
                    '位置原文': loc, '省份': '', '城市': '', '费用偏好': ''
                }, 'recommendations': []}
    except Exception:
        pass
    # 1) 先用 LLM 解析为省份短名与“城市市”格式；失败再回退本地解析
    province, city = _resolve_location_via_llm(loc)
    if not province and not city:
        p_raw, c_raw = _normalize_location(loc)
        province, city = _to_dataset_format(p_raw, c_raw)

    print()
    print(Q3_TEXT)
    fee_pref_raw = input('患者：').strip()
    qa_list.append({"小慰": Q3_TEXT, patient_label: fee_pref_raw})
    # 敏感词判定（仅外部大模型）
    try:
        swd_path = os.path.join(os.path.dirname(__file__), "Sensitive_Word_Detection.py")
        if os.path.exists(swd_path):
            swd = SourceFileLoader('swd', swd_path).load_module()
            det = swd.detect_and_route(patient_name, patient_id, fee_pref_raw)
            if isinstance(det, dict) and det.get('need_human_review'):
                print("[提示] 触发敏感词判定，已进入人工审核（转诊流程终止）。")
                return {'preferences': {
                    '患者': patient_name, '编号': patient_id, '人群类型': crowd,
                    '位置原文': loc, '省份': '', '城市': '', '费用偏好': fee_pref_raw
                }, 'recommendations': []}
    except Exception:
        pass

    print()
    print(ENDING_TEXT)
    qa_list.append({"小慰": ENDING_TEXT, patient_label: ""})

    # 2) 保存偏好 JSON
    prefs = {
        '患者': patient_name,
        '编号': patient_id,
        '人群类型': crowd,
        '位置原文': loc,
        '省份': province,
        '城市': city,
        '费用偏好': fee_pref_raw,
    }
    # 在患者子目录下保存偏好与对话
    patient_dir = os.path.join(PREF_RECORDS_DIR, key)
    os.makedirs(patient_dir, exist_ok=True)
    pref_path = os.path.join(patient_dir, "专业转诊偏好.json")
    _write_json_safe(pref_path, prefs)
    try:
        print(f"\n(已保存偏好至) {pref_path}")
    except Exception:
        pass

    # 3) 读取机构清单并“仅地区弱筛选”
    try:
        df = _read_institutions()
    except Exception as e:
        print('读取机构清单失败：', e)
        # 保存截至目前的对话记录
        try:
            _save_dialogue(patient_dir, qa_list)
        except Exception:
            pass
        return {'preferences': prefs, 'recommendations': []}

    df_sel = _weak_filter_region_only(df, province=province, city=city)

    # 4) 调用大模型从弱筛选结果中抽取≤5条（费用偏好仅在模型层面参考）
    recs = _call_llm_select_top5(prefs, df_sel)

    # 5) 控制台输出 + 保存对话记录
    _print_recommendations(recs)
    try:
        _save_dialogue(patient_dir, qa_list)
    except Exception:
        pass

    return {'preferences': prefs, 'recommendations': recs}


if __name__ == '__main__':
    try:
        name = input('请输入患者姓名：').strip()
        pid = input('请输入患者唯一编号：').strip()
        run_professional_referral(name, pid)
    except KeyboardInterrupt:
        print('\n已退出。')
