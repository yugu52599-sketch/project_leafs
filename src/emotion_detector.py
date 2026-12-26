"""Detect emotional tone from Japanese text for TTS reference audio selection.

Categories match the available reference audio: normal, excited, cold, doubt.
"""

from __future__ import annotations

import re

# ── emotion keyword sets (Japanese) ─────────────────────────

_EXCITED_PATTERNS = [
    # Exclamation patterns (universal)
    (re.compile(r"[！!]{2,}"), 2.0),
    (re.compile(r"[！!]"), 0.6),
    # Japanese excited
    (re.compile(r"すご[いく]"), 1.5),
    (re.compile(r"やった"), 2.0),
    (re.compile(r"嬉しい|うれしい"), 1.5),
    (re.compile(r"楽しい|たのしい"), 1.2),
    (re.compile(r"最高|さいこう"), 1.8),
    (re.compile(r"大好き|だいすき"), 1.2),
    (re.compile(r"良かった|よかった"), 1.0),
    (re.compile(r"面白い|おもしろい"), 1.0),
    (re.compile(r"ワクワク|わくわく"), 1.5),
    (re.compile(r"ドキドキ|どきどき"), 1.0),
    # Chinese excited
    (re.compile(r"太好了|太棒了"), 1.8),
    (re.compile(r"好开心|好高兴|好快乐"), 1.5),
    (re.compile(r"真[的好]?开心"), 1.2),
    (re.compile(r"太厉害了|好厉害"), 1.5),
    (re.compile(r"哈哈哈|嘿嘿嘿|嘻嘻"), 1.5),
    (re.compile(r"超[级]?喜欢|好喜欢"), 1.2),
    (re.compile(r"真[的]?不错|真好"), 1.0),
    (re.compile(r"好有趣|真好玩"), 1.0),
    (re.compile(r"兴奋|激动"), 1.2),
    (re.compile(r"耶[！!]?"), 1.5),
]

_COLD_PATTERNS = [
    # Short/dismissive responses
    (re.compile(r"ふん[、。]?"), 1.5),
    (re.compile(r"別に[、。]?"), 1.5),
    (re.compile(r"知らない|しらない"), 1.2),
    (re.compile(r"どうでも[いいよい]"), 1.5),
    (re.compile(r"うるさい"), 1.5),
    (re.compile(r"放っておいて|ほっておいて"), 2.0),
    (re.compile(r"関係ない|かんけいない"), 1.5),
    (re.compile(r"嫌[いだな]|きらい"), 1.0),
    (re.compile(r"疲れた|つかれた"), 0.8),
    (re.compile(r"面倒|めんどう"), 1.2),
    (re.compile(r"うんざり"), 1.5),
    # Sad/cold expressions
    (re.compile(r"寂しい|さびしい|淋しい"), 1.0),
    (re.compile(r"辛い|つらい"), 1.0),
    (re.compile(r"悲しい|かなしい"), 1.0),
    (re.compile(r"消えたい|きえたい"), 2.0),
    # Angry / accusatory / jealous (common speech)
    (re.compile(r"許さない|ゆるさない"), 2.0),
    (re.compile(r"むかつく"), 1.8),
    (re.compile(r"ふざけ[るんな]"), 1.8),
    (re.compile(r"いい加減|いいかげん"), 1.5),
    (re.compile(r"勝手[にだな]"), 1.5),
    (re.compile(r"邪魔|じゃま"), 1.5),
    (re.compile(r"最低|さいてい"), 1.8),
    (re.compile(r"ひどい"), 1.2),
    (re.compile(r"くそ|クソ"), 2.0),
    (re.compile(r"ばか|バカ|馬鹿"), 1.8),
    (re.compile(r"嘘[つだ]|うそ[つだ]"), 1.5),
    (re.compile(r"やめて[よ]?"), 1.2),
    (re.compile(r"ほっといて"), 1.5),
    (re.compile(r"あっち[行い]け?"), 2.0),
    (re.compile(r"来ないで|こないで"), 1.5),
    # Jealousy / possessiveness
    (re.compile(r"よそ見|よそみ"), 1.5),
    (re.compile(r"他の[人子]|ほかの[人子]"), 1.2),
    (re.compile(r"見[て]?た[のんだよわ]"), 0.6),
    (re.compile(r"気づい[てた]"), 0.5),
    (re.compile(r"[私俺僕あたし]の[方ほう]が"), 0.8),
    (re.compile(r"取ら[れな]"), 0.8),
    (re.compile(r"誰[がの]|だれ[がの]"), 0.5),
    # Assertive endings (spoken angrily)
    (re.compile(r"[よわの]$", re.MULTILINE), 0.4),
    (re.compile(r"[！!]$", re.MULTILINE), 0.3),
    (re.compile(r"だろう$|でしょ$"), 0.4),
    # Short blunt sentences (angry/sharp)
    (re.compile(r"^(.[^。！？!?]{1,10}[。！!]$)", re.MULTILINE), 0.4),
    # Chinese cold / angry / jealous
    (re.compile(r"别以为|以为了不起"), 1.5),
    (re.compile(r"不[会要想能]?理你"), 1.5),
    (re.compile(r"走开|滚[开蛋]"), 2.0),
    (re.compile(r"讨厌|烦[死人]了"), 1.2),
    (re.compile(r"真[的]?烦|好烦"), 1.2),
    (re.compile(r"够了|别说了"), 1.5),
    (re.compile(r"随便[你我他她]?"), 1.2),
    (re.compile(r"无所谓|不在乎"), 1.0),
    (re.compile(r"关我什么事|不关我事"), 1.5),
    (re.compile(r"懒得[理管]"), 1.5),
    (re.compile(r"不[会要想]?管你"), 1.3),
    (re.compile(r"不要[再]?烦我"), 1.8),
    (re.compile(r"你好烦|你烦不烦"), 1.5),
    (re.compile(r"[你我他她]?太过分了"), 1.8),
    (re.compile(r"可[恶恨气]|过分"), 1.5),
    (re.compile(r"生气|火大|受够了"), 1.5),
    (re.compile(r"骗[我人]|说谎|撒谎"), 1.3),
    (re.compile(r"别碰|别动|别管"), 1.5),
    (re.compile(r"滚出去|出去"), 1.8),
    (re.compile(r"看别人|看其他|看别的"), 1.2),
    (re.compile(r"吃醋|嫉妒|羡慕"), 1.0),
    (re.compile(r"我[才就]是"), 0.5),
    (re.compile(r"凭什么"), 1.2),
    (re.compile(r"[你我他]?等着瞧"), 1.8),
    # Sadness in Chinese
    (re.compile(r"好[难过]?想哭|好伤心"), 1.2),
    (re.compile(r"孤单|寂寞|难过|伤心|难受"), 1.0),
    (re.compile(r"不要[我他她]了"), 1.5),
    (re.compile(r"不[会再要]?[回来找]"), 0.5),
]

# Structural: many short sentences → cold/angry tone
def _short_sentence_ratio(text: str) -> float:
    """Ratio of short sentences (≤15 chars) to total — high = terse/angry."""
    sents = re.split(r"[。！!？?\n]+", text)
    sents = [s.strip() for s in sents if s.strip()]
    if not sents:
        return 0.0
    short = sum(1 for s in sents if len(s) <= 15)
    return short / len(sents)

_DOUBT_PATTERNS = [
    # Question marks
    (re.compile(r"[？?]"), 0.5),
    # Japanese uncertainty
    (re.compile(r"かも[しれな]"), 0.8),
    (re.compile(r"かもしれない"), 0.8),
    (re.compile(r"だろう[か]?"), 0.6),
    (re.compile(r"ですか[ね]?"), 0.5),
    (re.compile(r"わかりません|分かりません"), 0.8),
    (re.compile(r"よく[わ分]からない"), 1.0),
    (re.compile(r"どうして"), 0.8),
    (re.compile(r"なぜ"), 0.8),
    (re.compile(r"本当[に]?[？?]?"), 0.5),
    (re.compile(r"不思議|ふしぎ"), 0.8),
    # Chinese uncertainty / doubt
    (re.compile(r"也许|可能|大概|或许"), 0.8),
    (re.compile(r"不太确定|不清楚|不知道"), 0.8),
    (re.compile(r"为什么|为啥|怎么[会回]"), 0.8),
    (re.compile(r"真的[吗嘛]?"), 0.6),
    (re.compile(r"是吗|对吧|是吧"), 0.5),
    (re.compile(r"不太[会懂行能]"), 0.6),
    (re.compile(r"奇怪|搞不懂|不明白"), 0.8),
    (re.compile(r"到底是|究竟"), 0.6),
    (re.compile(r"难道"), 0.7),
]


def detect_emotion(text: str) -> str:
    """Return the dominant emotion: 'normal', 'excited', 'cold', or 'doubt'.

    Uses keyword matching + structural analysis (sentence length patterns).
    """
    scores = {"excited": 0.0, "cold": 0.0, "doubt": 0.0}

    for pattern, weight in _EXCITED_PATTERNS:
        scores["excited"] += len(pattern.findall(text)) * weight

    for pattern, weight in _COLD_PATTERNS:
        scores["cold"] += len(pattern.findall(text)) * weight

    for pattern, weight in _DOUBT_PATTERNS:
        scores["doubt"] += len(pattern.findall(text)) * weight

    # Structural: 2+ short sentences, most being short → terse/cold
    sents = [s.strip() for s in re.split(r"[。！!？?\n]+", text) if s.strip()]
    ssr = _short_sentence_ratio(text)
    if len(sents) >= 2 and ssr >= 0.7:
        scores["cold"] += 1.0
    elif len(sents) >= 2 and ssr >= 0.5:
        scores["cold"] += 0.5

    # Count question marks for doubt
    q_count = text.count("?") + text.count("？")
    if q_count >= 2:
        scores["doubt"] += 0.8

    # Many exclamation marks → excited
    ex_count = text.count("!") + text.count("！")
    if ex_count >= 2:
        scores["excited"] += 1.2

    # Find the strongest emotion
    best = max(scores, key=scores.get)  # type: ignore[arg-type]
    if scores[best] >= 1.0:
        return best
    return "normal"


def detect_emotion_for_voice(text: str, voice_mode: str = "mutsumi", emotion_ref_dir: str = "") -> dict:
    """Return the reference audio config dict for the detected emotion.

    Args:
        text: Text to analyze.
        voice_mode: voice id ('mutsumi' / 'mortis' / other character voice id).
        emotion_ref_dir: optional per-voice ref dir (characters/<id>/emotions/<voice_id>);
            reference_texts.json is looked up in its parent directory.

    Returns:
        {'emotion': str, 'ref_wav': str, 'prompt_text': str, 'prompt_lang': str}
    """
    import json
    from pathlib import Path

    emotion = detect_emotion(text)

    project_root = Path(__file__).resolve().parent.parent
    if emotion_ref_dir:
        ref_root = Path(emotion_ref_dir).expanduser()
        if not ref_root.is_absolute():
            ref_root = project_root / ref_root
        ref_json = ref_root.parent / "reference_texts.json"
    else:
        ref_json = project_root / "characters" / "mutsumi" / "emotions" / "reference_texts.json"
    try:
        all_refs = json.loads(ref_json.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        all_refs = []
    if not isinstance(all_refs, list):
        all_refs = []

    def _matches(char_match, emo_match) -> list[dict]:
        out = []
        for r in all_refs:
            if not isinstance(r, dict):
                continue
            if r.get("character") == char_match and r.get("emotion") == emo_match:
                if r.get("file") and r.get("text") is not None:
                    if (ref_json.parent / str(r["file"])).is_file():
                        out.append(r)
        return out

    # Find matching reference for this character + emotion
    candidates = _matches(voice_mode, emotion)
    if not candidates:
        # Fallback to normal emotion for this character
        candidates = _matches(voice_mode, "normal")
    if not candidates:
        # Ultimate fallback: no reference audio for this character, but still
        # report the detected emotion so speakers without ref audio (e.g. RVC
        # prosody) can react to it.
        return {
            "emotion": emotion,
            "ref_wav": "",
            "prompt_text": "",
            "prompt_lang": "ja",
        }

    chosen = candidates[0]
    voice_dir = ref_json.parent
    return {
        "emotion": emotion,
        "ref_wav": str((voice_dir / chosen["file"]).resolve()),
        "prompt_text": chosen["text"],
        "prompt_lang": "ja",
    }
