import argparse
import json
import re
import shutil
from collections import defaultdict
from pathlib import Path


SIDE_MAP = {
    "正": "pro",
    "正方": "pro",
    "反": "con",
    "反方": "con",
}

STAGE_KEYWORDS = {
    "opening": ("开篇", "陈词一环节", "陈词环节", "立论", "陈词"),
    "free_debate": ("自由辩论", "自由辩", "自由辩论环节"),
    "closing": ("总结陈词", "总结", "结辩", "结论", "结语", "总结陈词环节"),
}

MANUAL_TOPICS = {
    "1.5w逐字稿！该不该利用人性下坠的力量赚钱": "该/不该反对“利用人性下坠的力量挣钱”的商业模式",
    "1.8w文字稿！人生是旷野但生活有轨道": "人生应有轨道/人生应是旷野",
    "1.8w逐字稿 _ 第11届新国辩决赛": "如果注定无法成功，该/不该继续努力",
    "不要轻易地做不可逆的决定": "“生”真的比“死”更重要吗",
    "“生”真的比“死”更重要": "“生”真的比“死”更重要吗",
    "“不需为起点道歉，可以为未来负责”": "任何人都无法选择自己的出生，这是幸运还是不幸",
    "“被精心挑选过的人生，尤其欠我解释”": "任何人都无法选择自己的出生，这是幸运还是不幸",
    "人是目的，不是手段": "语言的边界是/不是人类的边界",
    "“他到底是信佛，还是怕箍？”": "西天取经是让齐天大圣找回/失去自我",
    "“共情是一种对个体独立性的破坏”": "越来越多人与文艺作品中的反派共情，需要/不需要警惕",
    "十年前的爱恨之争十年爱恨辩论盛宴✨": "爱比恨更刻骨铭心",
    "厌蠢是否是一种情绪暴力？": "我“厌蠢”，我错了/我“厌蠢”，我没错",
    "古早辩论赛+1！人性终极追问！": "人性本善/人性本恶？",
    "和“对的人”在一起是一种共创": "“只筛选不改变”的心态有利于/不利于在感情中找到“对的人”",
    "“哲学的黄昏是自由的黎明”": "我们正/未身处哲学的黄昏",
    "“善良者的共情是有立场的”": "在互联网上，共情能力是善良者的奖赏/惩罚",
    "“在最冒险的人生阶段渴望固定安稳”": "对“上岸”的执念有利于/不利于年轻人的成长",
    "“慢慢来，比较快”": "快一点/慢一点更有助于找到人生的答案",
    "“我可以用奔跑代替思考”": "学历贬值的大环境下，我们要/不要继续向上卷",
    "故事的结局重不重要？": "故事的结局重不重要？",
    "“民主的过程即在不断挤压'侠'的生存空间”": "武侠是不是一场梦",
    "“爱情本来就是关于自我的宗教”": "“嗑CP”热潮折射出人们对爱情的更深信仰/更深怀疑",
    "爱欲不可被驯服，因为他者不可被驯服": "爱欲已死/爱欲未死",
    "经典辩题重启！探索人性的善恶": "人性本善/人性本恶？",
    "“许多网络暴力 是在行使错误的正义观”": "网络暴力的根源是恶意/愚蠢",
    "评委连赞9次“精彩”的辩论赛！": "AI的迅猛发展提升了/降低了人类创作者存在的意义",
    "“进或退步得要依托于语言价值观”": "“典孝急乐蚌麻”是语言的进步/退步",
}


WINNERS = {
    "1.5w逐字稿！该不该利用人性下坠的力量赚钱": "pro",
    "1.8w文字稿！人生是旷野但生活有轨道": "pro",
    "1.8w逐字稿 _ 第11届新国辩决赛": "con",
    "不要轻易地做不可逆的决定": "unknown",
    "“生”真的比“死”更重要": "unknown",
    "“不需为起点道歉，可以为未来负责”": "unknown",
    "“被精心挑选过的人生，尤其欠我解释”": "unknown",
    "人是目的，不是手段": "pro",
    "“他到底是信佛，还是怕箍？”": "unknown",
    "“共情是一种对个体独立性的破坏”": "unknown",
    "十年前的爱恨之争十年爱恨辩论盛宴✨": "unknown",
    "厌蠢是否是一种情绪暴力？": "con",
    "古早辩论赛+1！人性终极追问！": "con",
    "和“对的人”在一起是一种共创": "unknown",
    "“哲学的黄昏是自由的黎明”": "con",
    "“善良者的共情是有立场的”": "pro",
    "“在最冒险的人生阶段渴望固定安稳”": "con",
    "“慢慢来，比较快”": "con",
    "“我可以用奔跑代替思考”": "unknown",
    "故事的结局重不重要？": "unknown",
    "“民主的过程即在不断挤压'侠'的生存空间”": "unknown",
    "“爱情本来就是关于自我的宗教”": "pro",
    "爱欲不可被驯服，因为他者不可被驯服": "pro",
    "经典辩题重启！探索人性的善恶": "unknown",
    "“许多网络暴力 是在行使错误的正义观”": "con",
    "评委连赞9次“精彩”的辩论赛！": "pro",
    "“进或退步得要依托于语言价值观”": "unknown",
}


DROP_DUPLICATE_VARIANTS = {
    "“生”真的比“死”更重要",
    "“被精心挑选过的人生，尤其欠我解释”",
}


LEADING_SPEAKER_PREFIXES = {
    "1.5w逐字稿！该不该利用人性下坠的力量赚钱": {
        ("opening", "pro"): "刘淇",
        ("opening", "con"): "胡玲",
        ("closing", "con"): "张源",
        ("closing", "pro"): "雷梦瑶",
    },
    "1.8w文字稿！人生是旷野但生活有轨道": {
        ("opening", "pro"): "申秉男",
        ("opening", "con"): "黄子恩",
        ("closing", "con"): "陈俊櫟",
        ("closing", "pro"): "闫宇辰",
    },
    "1.8w逐字稿 _ 第11届新国辩决赛": {
        ("opening", "pro"): "周士尊",
        ("closing", "pro"): "唐龙",
        ("closing", "con"): "李梦瑶",
    },
    "不要轻易地做不可逆的决定": {
        ("opening", "pro"): "齐",
        ("opening", "con"): "黄思晗",
        ("closing", "pro"): "黄思晗",
        ("closing", "con"): "罗宏琨",
    },
    "古早辩论赛+1！人性终极追问！": {
        ("opening", "pro"): "吴淑燕",
        ("opening", "con"): "姜丰",
        ("closing", "con"): "蒋昌建",
        ("closing", "pro"): "王信国",
    },
    "“哲学的黄昏是自由的黎明”": {
        ("opening", "pro"): "于千干",
        ("opening", "con"): "陈俊耀",
        ("closing", "con"): "陈俊櫟",
        ("closing", "pro"): "尹祺翔",
    },
    "“慢慢来，比较快”": {
        ("opening", "pro"): "王昕酪",
        ("opening", "con"): "朱丹妮",
        ("closing", "con"): "唐龙",
        ("closing", "pro"): "陆瑶",
    },
    "“我可以用奔跑代替思考”": {
        ("opening", "pro"): "侯尤雯",
        ("opening", "con"): "袁青骋",
        ("closing", "pro"): "方振宇",
        ("closing", "con"): "杨昊达",
    },
    "“民主的过程即在不断挤压'侠'的生存空间”": {
        ("opening", "pro"): "熊浩",
        ("opening", "con"): "周玄毅",
        ("closing", "con"): "黄执中",
        ("closing", "pro"): "刘京京",
    },
    "经典辩题重启！探索人性的善恶": {
        ("opening", "con"): "陈铭",
        ("closing", "con"): "周玄毅",
        ("closing", "pro"): "黄执中",
    },
    "“许多网络暴力 是在行使错误的正义观”": {
        ("opening", "pro"): "李笑然",
        ("opening", "con"): "于干干",
        ("closing", "con"): "尹祺翔",
        ("closing", "pro"): "李思成",
    },
}


def clean_ocr_text(text: str) -> str:
    text = (text or "").replace("\u3000", " ")
    text = re.sub(r"\s+", " ", text).strip()
    text = text.replace("一 一 一", "——").replace("一 一", "——")
    text = text.replace(" ：", "：").replace("： ", "：")
    text = text.replace(" ，", "，").replace("， ", "，")
    text = text.replace(" 。", "。").replace("。 ", "。")
    text = text.replace(" ？", "？").replace("？ ", "？")
    text = text.replace(" ！", "！").replace("！ ", "！")
    text = text.replace(" 、", "、").replace("、 ", "、")
    text = text.replace(" ；", "；").replace("； ", "；")
    text = text.replace(" （", "（").replace("（ ", "（")
    text = text.replace(" ）", "）").replace("） ", "）")
    text = text.replace(" “", "“").replace("“ ", "“")
    text = text.replace(" ”", "”").replace("” ", "”")
    text = text.replace(" 《", "《").replace("《 ", "《")
    text = text.replace(" 》", "》").replace("》 ", "》")
    text = re.sub(r"(?<=[\u4e00-\u9fff]) (?=[\u4e00-\u9fff])", "", text)
    text = re.sub(r"(?<=[\u4e00-\u9fff]) (?=[0-9A-Za-z])", "", text)
    text = re.sub(r"(?<=[0-9A-Za-z]) (?=[\u4e00-\u9fff])", "", text)
    text = re.sub(r"(?<=[\u4e00-\u9fff0-9A-Za-z]) (?=[：，。？！、；）】》”])", "", text)
    text = re.sub(r"(?<=[：，。？！、；（【《“]) (?=[\u4e00-\u9fff0-9A-Za-z])", "", text)
    text = text.replace("R0und", "Round").replace("RoUnd", "Round")
    text = re.sub(r"R\s*o\s*u\s*n\s*d", "Round", text, flags=re.I)
    return text.strip()


def compact(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def matchable(text: str) -> str:
    text = compact(text)
    return (
        text.replace("辯", "辩")
        .replace("辮", "辩")
        .replace("論", "论")
        .replace("陳", "陈")
        .replace("詞", "词")
        .replace("詢", "询")
        .replace("結", "结")
        .replace("總", "总")
        .replace("調", "调")
    )


def parse_filename(name: str):
    match = re.search(r"_(\d+)_", name)
    if not match:
        raise ValueError(f"Cannot parse page number from {name}")
    title = name[: match.start()]
    page = int(match.group(1))
    duplicate = "(1)" in Path(name).stem
    variant = f"{title} (1)" if duplicate else title
    return title, variant, page, duplicate


def order_page_lines(page: dict):
    width = float(page.get("width") or 1)
    raw_lines = []
    for line in page.get("lines", []):
        text = clean_ocr_text(line.get("text", ""))
        if not text:
            continue
        raw_lines.append(
            {
                "text": text,
                "x": float(line.get("x") or 0),
                "y": float(line.get("y") or 0),
                "w": float(line.get("w") or 0),
                "h": float(line.get("h") or 0),
            }
        )
    if not raw_lines:
        return []

    right_lines = [ln for ln in raw_lines if ln["x"] > width * 0.45]
    left_lines = [ln for ln in raw_lines if ln["x"] < width * 0.35]
    median_width = sorted(ln["w"] for ln in raw_lines)[len(raw_lines) // 2]
    two_col = len(left_lines) >= 8 and len(right_lines) >= 8 and median_width < width * 0.62

    if not two_col:
        return sorted(raw_lines, key=lambda ln: (ln["y"], ln["x"]))

    split = width / 2
    full_width = [ln for ln in raw_lines if ln["w"] > width * 0.70]
    column_lines = [ln for ln in raw_lines if ln["w"] <= width * 0.70]

    top_full = []
    rest_full = []
    if column_lines:
        first_col_y = min(ln["y"] for ln in column_lines)
        for ln in full_width:
            (top_full if ln["y"] < first_col_y else rest_full).append(ln)

    left = [ln for ln in column_lines if ln["x"] + ln["w"] / 2 < split]
    right = [ln for ln in column_lines if ln["x"] + ln["w"] / 2 >= split]
    ordered = (
        sorted(top_full, key=lambda ln: (ln["y"], ln["x"]))
        + sorted(left, key=lambda ln: (ln["y"], ln["x"]))
        + sorted(right, key=lambda ln: (ln["y"], ln["x"]))
        + sorted(rest_full, key=lambda ln: (ln["y"], ln["x"]))
    )
    return ordered


def line_records_for_group(pages):
    records = []
    for page in sorted(pages, key=lambda p: parse_filename(p["file"])[2]):
        _, _, page_no, _ = parse_filename(page["file"])
        for line in order_page_lines(page):
            records.append(
                {
                    "file": page["file"],
                    "page": page_no,
                    "text": line["text"],
                    "x": line["x"],
                    "y": line["y"],
                    "w": line["w"],
                    "h": line["h"],
                }
            )
    return records


def infer_topic(lines, fallback_title):
    header_lines = []
    for line in lines[:16]:
        text = line["text"]
        c = matchable(text)
        if c.startswith(("正方", "反方", "评审", "评委", "Round")):
            break
        if len(c) >= 5:
            header_lines.append(text)

    def is_metadata(text):
        c = matchable(text)
        return (
            bool(re.match(r"^20\d{2}", c))
            or "bilib" in c.lower()
            or "新国辩" in c
            or "国际华语" in c
            or "辩论赛" in c
            or "邀请赛" in c
            or "公开赛" in c
            or "老友赛" in c
        )

    preferred = []
    fallback_candidates = []
    for text in header_lines:
        c = matchable(text)
        if is_metadata(text):
            continue
        fallback_candidates.append(text)
        if any(token in c for token in ("/", "该", "不该", "是否", "还是", "比", "更", "重不重要")):
            preferred.append(text)

    if preferred:
        return preferred[0]
    if fallback_candidates:
        return fallback_candidates[0]
    title = fallback_title.replace(" (1)", "")
    title = re.sub(r"^\d+(?:\.\d+)?w(?:逐字稿|文字稿)?[！!_ ]*", "", title)
    return title


def infer_positions(lines):
    pro = ""
    con = ""
    for line in lines[:16]:
        text = line["text"]
        c = compact(text)
        if c.startswith("正方") and not pro:
            pro = text
        elif c.startswith("反方") and not con:
            con = text
    return pro, con


def normalize_stage_marker(text):
    c = matchable(text)
    has_round = bool(re.search(r"Round[：: ]*\d", text, re.I))
    short = len(c) <= 42
    if "质询" in c or "盘问" in c or "攻辩" in c:
        return None
    if "自由辩" in c and (has_round or c.startswith("自由辩")):
        return "free_debate"
    if any(k in c for k in ("总结陈词", "总结", "结辩", "结论", "结语")) and (
        has_round
        or c.startswith(("总结陈词", "总结环节", "结辩", "结论", "结语"))
        or re.match(r"^(正方|反方).*(总结|结辩|结论)", c)
    ):
        return "closing"
    if any(k in c for k in ("开篇", "陈词一环节", "陈调一环节", "陈词环节", "立论")) and (
        has_round
        or c.startswith(("开篇", "立论", "陈词一环节", "陈调一环节", "陈词环节"))
        or re.match(r"^(正方|反方).*(开篇|立论|陈词|陈调)", c)
    ):
        return "opening"
    # In these transcripts Round 1 is the opening statement in most files.
    if re.search(r"Round[：: ]*1", text, re.I) and "质询" not in c:
        return "opening"
    return None


def extract_side_prefix(text):
    ctext = matchable(text)
    match = re.match(r"^(正方|反方|正|反)(?:[一二三四1-4]辩)?(?:问|答|申论|结辩|总结|陈词|开篇)?[：:·.．]", ctext)
    if match:
        side = SIDE_MAP.get(match.group(1))
        # Remove the same prefix from the original text conservatively.
        stripped = re.sub(
            r"^\s*(正方|反方|正|反)\s*(?:[一二三四1-4]\s*辩)?\s*(?:问|答|申论|结辩|总结|陈词|开篇)?\s*[：:·.．]\s*",
            "",
            text,
            count=1,
        )
        if stripped == text and "：" in text:
            stripped = text.split("：", 1)[1].strip()
        return side, stripped.strip()
    match = re.match(r"^((?:正|反)方)[一二三四1-4](?:辩|辨|辮|辛粼|年粼|粼)", ctext)
    if match:
        stripped = re.sub(
            r"^\s*(正方|反方)\s*[一二三四1-4]\s*(?:辩|辨|辮|辛粼|年粼|粼)\s*[：:·.．、，]?\s*",
            "",
            text,
            count=1,
        )
        return SIDE_MAP.get(match.group(1)), stripped.strip()
    return None, text


SPEAKER_MARKER_RE = re.compile(
    r"(?:正方|反方|正|反)\s*(?:[一二三四1-4]\s*)?(?:辩|辨|辮)?\s*(?:问|答)?\s*[：:·.．]"
    r"|(?:正方|反方)\s*[一二三四1-4]\s*(?:辛粼|年粼|粼)"
)


def split_inline_speakers(text):
    matches = list(SPEAKER_MARKER_RE.finditer(text))
    if not matches:
        return [text]
    if len(matches) == 1 and matches[0].start() == 0:
        return [text]
    parts = []
    if matches[0].start() > 0:
        prefix = text[: matches[0].start()].strip()
        if prefix:
            parts.append(prefix)
    for idx, match in enumerate(matches):
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        part = text[match.start() : end].strip()
        if part:
            parts.append(part)
    return parts


def strip_stage_heading(text, stage):
    if stage == "opening":
        pattern = r"^\s*(正方|反方)\s*[一二三四1-4]?\s*(?:辩|辨|辮)?\s*(?:开篇|陈词|立论)\s*[）).。:：、，]?\s*"
    elif stage == "closing":
        pattern = r"^\s*(正方|反方)\s*[一二三四1-4]?\s*(?:辩|辨|辮)?\s*(?:总结陈词|总结|结辩|结论|结语)\s*[）).。:：、，]?\s*"
    else:
        return text
    stripped = re.sub(pattern, "", text, count=1).strip()
    return re.sub(r"^[）).。:：、，\s]+", "", stripped).strip()


def infer_side_from_heading(text):
    c = matchable(text)
    pro_positions = [pos for token in ("正方", "止方") if (pos := c.find(token)) != -1]
    pro_at = min(pro_positions) if pro_positions else -1
    con_at = c.find("反方")
    if pro_at == -1 and con_at == -1:
        return None
    if pro_at != -1 and (con_at == -1 or pro_at < con_at):
        return "pro"
    return "con"


def contains_unwanted_stage(text):
    c = matchable(text)
    unwanted = ("质询", "盘问", "对辩", "攻辩", "驳论", "申论", "小结", "攻辩小结", "评委")
    if "自由辩" in c or "总结" in c or "结辩" in c:
        return False
    if not any(word in c for word in unwanted):
        return False
    has_round = bool(re.search(r"Round[：: ]*\d", text, re.I))
    starts_as_stage = c.startswith(
        ("质询一环节", "质询环节", "盘问", "对辩", "攻辩", "驳论", "申论", "小结", "攻辩小结", "评委")
    )
    labelled_stage = bool(
        re.match(r"^(正方|反方)?[一二三四1-4]?辩?(质询一环节|质询环节|盘问|对辩|攻辩|驳论|申论|小结)", c)
    )
    has_stage_shape = "环节" in c or "VS" in c
    return has_round or starts_as_stage or labelled_stage or has_stage_shape


def assign_stage_segments(lines):
    segments = []
    active_stage = None
    active_side = None
    active_text = []

    def flush():
        nonlocal active_stage, active_side, active_text
        text = "".join(part.strip() for part in active_text).strip()
        if active_stage and active_side and text:
            segments.append({"side": active_side, "stage": active_stage, "text": text})
        active_side = None
        active_text = []

    expanded_lines = []
    for rec in lines:
        for text_part in split_inline_speakers(rec["text"].strip()):
            next_rec = dict(rec)
            next_rec["text"] = text_part
            expanded_lines.append(next_rec)

    for rec in expanded_lines:
        text = rec["text"].strip()
        c = compact(text)
        stage_marker = normalize_stage_marker(text)

        if stage_marker:
            flush()
            active_stage = stage_marker
            # Some headings include the first speaker label.
            side, remainder = extract_side_prefix(text)
            explicit_prefix = side is not None
            if not side:
                side = infer_side_from_heading(text)
                remainder = "" if stage_marker == "free_debate" else strip_stage_heading(text, stage_marker)
            if side and remainder and len(compact(remainder)) > 3 and "Round" not in remainder:
                active_side = side
                active_text = [remainder]
            elif side or explicit_prefix:
                active_side = side
                active_text = []
            continue

        if contains_unwanted_stage(text):
            flush()
            active_stage = None
            continue

        if not active_stage:
            # Opening and closing can be marked only by speaker labels in some files.
            if re.match(r"^(正方|反方)[一二三四1-4]?辩.*(开篇|立论|陈词)", c):
                active_stage = "opening"
            elif re.match(r"^(正方|反方)[一二三四1-4]?辩.*(结辩|总结|结论)", c):
                active_stage = "closing"
            else:
                continue

        side, content = extract_side_prefix(text)
        if side:
            if active_stage == "free_debate":
                flush()
                active_side = side
                active_text = [content]
            else:
                if active_side != side:
                    flush()
                    active_side = side
                    active_text = [content]
                else:
                    active_text.append(content)
            continue

        # Drop page/list headings and metadata once inside a stage.
        if c.startswith(("正方：", "反方：", "评审", "评委")):
            continue
        if re.match(r"^Round[0-9:： ]", text, re.I):
            continue
        if active_side:
            active_text.append(text)

    flush()
    return segments


def collapse_opening_closing(segments):
    buckets = {}
    first_index = {}
    for idx, seg in enumerate(segments):
        key = (seg["stage"], seg["side"])
        if seg["stage"] in ("opening", "closing"):
            buckets.setdefault(key, []).append(seg["text"])
            first_index.setdefault(key, idx)

    output = []
    emitted = set()
    for idx, seg in enumerate(segments):
        key = (seg["stage"], seg["side"])
        if seg["stage"] not in ("opening", "closing"):
            output.append(seg)
            continue
        if key in emitted or first_index.get(key) != idx:
            continue
        emitted.add(key)
        output.append({"side": seg["side"], "stage": seg["stage"], "text": "".join(buckets[key])})
    return output


def build_groups(ocr_pages, unique_titles=False):
    groups = defaultdict(list)
    for page in ocr_pages:
        title, variant, _page_no, _dup = parse_filename(page["file"])
        groups[title if unique_titles else variant].append(page)
    if not unique_titles:
        return groups

    deduped = {}
    for title, pages in groups.items():
        by_page = defaultdict(list)
        for page in pages:
            _title, _variant, page_no, duplicate = parse_filename(page["file"])
            by_page[page_no].append((duplicate, page))
        selected = []
        for page_no in sorted(by_page):
            candidates = sorted(by_page[page_no], key=lambda item: (item[0], item[1]["file"]))
            selected.append(candidates[0][1])
        deduped[title] = selected
    return deduped


def natural_group_key(name):
    return name.replace("“", "").replace("”", "")


def topic_for_variant(variant, inferred):
    key = variant.replace(" (1)", "")
    return MANUAL_TOPICS.get(key, inferred)


def merged_segments(primary, continuation):
    opening = [seg for seg in primary if seg["stage"] == "opening"]
    rest = [seg for seg in continuation if seg["stage"] != "opening"]
    return opening + rest


def strip_leading_speaker_prefixes(variant, segments):
    prefixes = LEADING_SPEAKER_PREFIXES.get(variant, {})
    if not prefixes:
        return segments
    cleaned = []
    for seg in segments:
        next_seg = dict(seg)
        prefix = prefixes.get((seg["stage"], seg["side"]))
        if prefix and next_seg["text"].startswith(prefix):
            remainder = next_seg["text"][len(prefix) :].lstrip(" ：:，,、。.．")
            if remainder:
                next_seg["text"] = remainder
        cleaned.append(next_seg)
    return cleaned


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ocr", default=r"D:\fcc\Debate agent\temp\ocr_raw.json")
    parser.add_argument("--out", default=r"D:\fcc\Debate agent\debate_json_output")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--unique-titles", action="store_true")
    parser.add_argument("--merge-continuations", action="store_true")
    args = parser.parse_args()

    ocr_pages = json.loads(Path(args.ocr).read_text(encoding="utf-8"))
    groups = build_groups(ocr_pages, unique_titles=args.unique_titles)
    out_dir = Path(args.out)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    topic_stats = []
    debug_dir = out_dir / "_debug_text"
    if args.debug:
        debug_dir.mkdir(exist_ok=True)

    prepared = []
    for idx, (variant, pages) in enumerate(sorted(groups.items(), key=lambda kv: natural_group_key(kv[0])), 1):
        lines = line_records_for_group(pages)
        topic = topic_for_variant(variant, infer_topic(lines, variant.replace(" (1)", "")))
        pro_position, con_position = infer_positions(lines)
        segments = collapse_opening_closing(assign_stage_segments(lines))
        prepared.append(
            {
                "idx": idx,
                "variant": variant,
                "pages": pages,
                "lines": lines,
                "topic": topic,
                "pro_position": pro_position,
                "con_position": con_position,
                "segments": segments,
                "merged_from": [],
                "stat_pages": pages,
            }
        )

    by_variant = {item["variant"]: item for item in prepared}
    if args.merge_continuations:
        continuation_pairs = [
            ("不要轻易地做不可逆的决定", "“生”真的比“死”更重要"),
            ("“不需为起点道歉，可以为未来负责”", "“被精心挑选过的人生，尤其欠我解释”"),
        ]
        for opening_group, continuation_group in continuation_pairs:
            if opening_group in by_variant and continuation_group in by_variant:
                opening_item = by_variant[opening_group]
                continuation_item = by_variant[continuation_group]
                combined = merged_segments(opening_item["segments"], continuation_item["segments"])
                merged_pages = opening_item["pages"] + continuation_item["pages"]
                for item in (opening_item, continuation_item):
                    item["segments"] = combined
                    item["topic"] = opening_item["topic"]
                    item["pro_position"] = opening_item["pro_position"]
                    item["con_position"] = opening_item["con_position"]
                    item["merged_from"] = [opening_group, continuation_group]
                    item["stat_pages"] = merged_pages

    write_items = [item for item in prepared if item["variant"] not in DROP_DUPLICATE_VARIANTS]
    for idx, item in enumerate(write_items, 1):
        variant = item["variant"]
        pages = item["stat_pages"]
        lines = item["lines"]
        segments = strip_leading_speaker_prefixes(variant, item["segments"])
        output_file = f"input({idx}).json"
        (out_dir / output_file).write_text(
            json.dumps(segments, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        stat_row = {
            "file": output_file,
            "source_group": variant,
            "topic": item["topic"],
            "pro": item["pro_position"],
            "con": item["con_position"],
            "winner": WINNERS.get(variant, "unknown"),
            "pages": sorted(parse_filename(p["file"])[2] for p in pages),
            "items": len(segments),
        }
        if item["merged_from"]:
            stat_row["merged_from"] = item["merged_from"]
        topic_stats.append(stat_row)
        if args.debug:
            debug_text = "\n".join(
                f"{rec['page']:02d} {rec['y']:07.2f} {rec['x']:07.2f} {rec['text']}" for rec in lines
            )
            (debug_dir / f"input({idx}).txt").write_text(debug_text, encoding="utf-8")

    (out_dir / "topics.json").write_text(
        json.dumps(topic_stats, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    summary = {
        "output_dir": str(out_dir),
        "groups": len(write_items),
        "files": len(topic_stats),
        "items_min": min((row["items"] for row in topic_stats), default=0),
        "items_max": max((row["items"] for row in topic_stats), default=0),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
