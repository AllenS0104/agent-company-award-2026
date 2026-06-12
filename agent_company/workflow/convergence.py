"""工作流收敛检测 — 判断讨论是否已达成共识"""

from __future__ import annotations

import logging
import re

from ..core.models import Message, Role

logger = logging.getLogger(__name__)

# 共识/一致指标关键词
_AGREEMENT_KEYWORDS = [
    "同意", "赞同", "agree", "consensus", "一致",
    "支持", "没有异议", "方案可行", "approve", "lgtm",
    "好的方案", "可以接受", "认同",
]

# 分歧/冲突指标关键词
_DISAGREEMENT_KEYWORDS = [
    "反对", "disagree", "不同意", "质疑", "challenge",
    "不可行", "风险太大", "有问题", "reject", "但是",
    "然而", "however", "缺陷", "concern",
]


def compute_convergence_score(messages: list[Message]) -> float:
    """计算讨论收敛度分数 (0.0 ~ 1.0)

    基于三个维度：
    1. 内容重复度 — 后几轮消息与前面内容的重叠程度
    2. 情绪倾向 — 共识关键词 vs 分歧关键词的比例
    3. 新观点密度 — 新观点越少说明越收敛

    Returns:
        0.0 = 完全发散, 1.0 = 完全收敛
    """
    if len(messages) < 3:
        return 0.0

    # 只看非系统消息
    agent_msgs = [
        m for m in messages
        if m.agent_role not in (Role.MODERATOR, Role.PLANNER, Role.JUDGE)
        and m.content.strip()
    ]
    if len(agent_msgs) < 3:
        return 0.0

    # 维度 1: 内容重复度 (用 n-gram 重叠)
    overlap_score = _content_overlap(agent_msgs)

    # 维度 2: 共识 vs 分歧比例
    sentiment_score = _sentiment_ratio(agent_msgs)

    # 维度 3: 新观点密度递减
    novelty_score = _novelty_decay(agent_msgs)

    # 加权组合
    score = 0.3 * overlap_score + 0.4 * sentiment_score + 0.3 * novelty_score
    return min(1.0, max(0.0, score))


def has_converged(messages: list[Message], threshold: float = 0.7) -> bool:
    """判断讨论是否已收敛"""
    score = compute_convergence_score(messages)
    converged = score >= threshold
    if converged:
        logger.info("[Convergence] Score %.2f >= %.2f — discussion converged", score, threshold)
    return converged


def _content_overlap(msgs: list[Message]) -> float:
    """计算后半段消息与前半段的内容重叠度"""
    mid = len(msgs) // 2
    if mid == 0:
        return 0.0

    early_words = set()
    for m in msgs[:mid]:
        early_words.update(_tokenize(m.content))

    if not early_words:
        return 0.0

    late_words = set()
    for m in msgs[mid:]:
        late_words.update(_tokenize(m.content))

    if not late_words:
        return 0.0

    overlap = len(early_words & late_words)
    return overlap / max(len(late_words), 1)


def _sentiment_ratio(msgs: list[Message]) -> float:
    """共识关键词占比"""
    agree_count = 0
    disagree_count = 0

    for m in msgs:
        text = m.content.lower()
        for kw in _AGREEMENT_KEYWORDS:
            if kw in text:
                agree_count += 1
        for kw in _DISAGREEMENT_KEYWORDS:
            if kw in text:
                disagree_count += 1

    total = agree_count + disagree_count
    if total == 0:
        return 0.5  # 中性

    return agree_count / total


def _novelty_decay(msgs: list[Message]) -> float:
    """新观点密度是否递减（递减 = 收敛）"""
    if len(msgs) < 4:
        return 0.0

    seen_words: set[str] = set()
    novelty_per_msg: list[float] = []

    for m in msgs:
        words = _tokenize(m.content)
        if not words:
            novelty_per_msg.append(0.0)
            continue
        new_words = words - seen_words
        novelty_per_msg.append(len(new_words) / max(len(words), 1))
        seen_words.update(words)

    # 比较前半 vs 后半的平均 novelty
    mid = len(novelty_per_msg) // 2
    early_avg = sum(novelty_per_msg[:mid]) / max(mid, 1)
    late_avg = sum(novelty_per_msg[mid:]) / max(len(novelty_per_msg) - mid, 1)

    if early_avg <= 0:
        return 0.5

    # novelty 下降幅度越大，收敛度越高
    decay_ratio = 1.0 - (late_avg / early_avg)
    return max(0.0, min(1.0, decay_ratio))


def _tokenize(text: str) -> set[str]:
    """简单分词 — 中英文混合"""
    # 英文: 按空格分词
    # 中文: 按字拆分 (简单方案)
    words = set()
    for token in re.split(r'\s+', text.lower()):
        token = token.strip(".,;:!?\"'()[]{}#@")
        if len(token) >= 2:
            words.add(token)
        # 中文字符逐字
        for ch in token:
            if '\u4e00' <= ch <= '\u9fff':
                words.add(ch)
    return words
