"""Test-only Mapper/Tutor fixture for isolated browser acceptance.

This module is never used unless UOS_TEST_MODE=1 and
UNIVERSITY_OS_LEARNING_TEST_MODEL=auto_builder are explicitly set.
"""
from __future__ import annotations

import json
import re


def fixture_model(prompt: str, *, role: str, timeout: float = 180.0) -> dict:
    if role == "mapper":
        answer = json.dumps({
            "title": "Transformer、Attention 与迷你 GPT 实现",
            "objective": "从 attention 数学基础推进到可运行的迷你 GPT 课程项目。",
            "why_now": "当前 ENGR1010J 学习任务需要可运行实现，同时服务于长期 AI/CS 方向。",
            "past_connections": ["已通过项目与课程积累 Python 实现经验"],
            "present_connections": ["ENGR1010J 课程项目（来自本次用户约束）"],
            "future_connections": ["长期 AI/CS research（来自 UOS 目标上下文；没有记录时标为 UNKNOWN）"],
            "observable_outcomes": [
                "解释 Q/K/V 与 scaled dot-product attention",
                "推导 sqrt(d_k) 的数值稳定作用",
                "实现并测试多头 attention",
                "定位 attention mask 形状与广播错误",
                "组合一个可训练的迷你 GPT",
            ],
            "baseline_diagnosis": {
                "demonstrated": ["Python 实现经验（如 UOS Evidence 中有记录）"],
                "known_prerequisites": ["基础线性代数（仅在 Evidence 支持下）"],
                "missing_or_uncertain": ["Transformer 推导", "mask 调试", "训练稳定性"],
                "needs_diagnostic": ["张量形状与反向传播"],
                "reasons": ["未记录 Evidence 的项目一律不标为已掌握"],
            },
            "rounds": [
                {
                    "round_id": "round_1",
                    "title": "Attention 数学与直觉",
                    "reason": "后续实现依赖对 attention 数学对象的准确理解。",
                    "objective": "解释并推导 scaled dot-product attention。",
                    "knowledge_topics": ["Q K V", "点积", "softmax", "sqrt(d_k)"],
                    "prerequisites": [],
                    "practice": "用 3×3 小矩阵手算一次 attention。",
                    "expected_output": "推导、数值例子和常见误区列表。",
                    "exit_criteria": ["能解释缩放与方差", "能手算 softmax 权重"],
                    "estimated_hours": 5,
                },
                {
                    "round_id": "round_2",
                    "title": "实现多头 Attention",
                    "reason": "把数学转成可测试的工程模块。",
                    "objective": "实现单头、多头 attention 和 causal mask。",
                    "knowledge_topics": ["tensor shape", "head split", "mask", "unit test"],
                    "prerequisites": ["round_1"],
                    "practice": "编写固定输入的形状与 mask 测试。",
                    "expected_output": "可运行模块与测试记录。",
                    "exit_criteria": ["形状测试通过", "能定位 mask 广播错误"],
                    "estimated_hours": 7,
                },
                {
                    "round_id": "round_3",
                    "title": "组装迷你 GPT",
                    "reason": "将 attention 放回课程项目的完整模型。",
                    "objective": "组合 embedding、attention、MLP 与训练循环。",
                    "knowledge_topics": ["residual", "layer norm", "causal mask", "training loop"],
                    "prerequisites": ["round_2"],
                    "practice": "训练字符级小模型并记录 loss。",
                    "expected_output": "课程项目原型、实验记录与复盘。",
                    "exit_criteria": ["训练损失下降", "能生成小样本", "记录 Evidence"],
                    "estimated_hours": 10,
                },
            ],
            "workload": {"pace_note": "建议每周 6-8 小时；不自动写日历。"},
            "completion_criteria": ["完成迷你 GPT 原型", "保存实现、测试和复盘 Evidence"],
            "assumptions": ["课程项目允许使用 NumPy 或 PyTorch"],
            "unknowns": ["课程评分 rubric 未在 UOS 中记录"],
        }, ensure_ascii=False)
        return {
            "status": "ok",
            "answer": answer,
            "turn_id": "turn_fixture_mapper",
            "evidence_ids": ["ev_fixture_mapper"],
            "agent_runtime": "test-fixture",
        }
    if role == "tutor":
        if "Create a real lecture-style study handbook" not in prompt:
            if any(term in prompt for term in ("不用概率论", "直观例子", "直观解释")):
                answer = (
                    "## 换个直观说法\n\n"
                    "把 Query 想成“我要找什么”，Key 想成每个候选抽屉上的标签。"
                    "维度越多，标签数量越多，随便相加后的“匹配分数”就越容易变得很大。"
                    "如果不缩放，Softmax 会像一个过于敏感的开关：分数最高那个几乎拿走全部权重。\n\n"
                    "除以 $\\sqrt{d_k}$ 相当于先把不同维度的吵闹程度调回同一音量，"
                    "再让模型比较谁更匹配。\n\n"
                    "## 一个不做概率的解释\n\n"
                    "64 个 0/1 特征相加，最大可能分数是 64；256 个则可到 256。"
                    "缩放让这些分数回到相近的可比较范围。\n\n"
                    "## 检查\n\n"
                    "如果每增加维度都不缩放，你觉得 Softmax 会越来越平均，还是越来越极端？\n\n"
                    "[source: cairn:course:fixture]"
                )
                return {
                    "status": "ok",
                    "answer": answer,
                    "turn_id": "turn_fixture_tutor_intuition",
                    "evidence_ids": ["ev_fixture_tutor_intuition"],
                    "agent_runtime": "test-fixture",
                }
            answer = (
                "## 直接回答\n\n"
                "Scaled Dot-Product Attention（缩放点积注意力）除以 "
                "$\\sqrt{d_k}$，是为了让点积分数的尺度不随维度增大而失控。\n\n"
                "## 为什么需要缩放\n\n"
                "若 $q_i$ 与 $k_i$ 近似独立、均值 0、方差 1，那么点积 "
                "$q\\cdot k=\\sum_i q_i k_i$ 的方差约为 $d_k$。"
                "维度越大，分数越容易很大，Softmax（归一化指数函数）越容易饱和。\n\n"
                "$$\\operatorname{Attention}(Q,K,V)="
                "\\operatorname{softmax}\\left(\\frac{QK^T}{\\sqrt{d_k}}\\right)V$$\n\n"
                "除以 $\\sqrt{d_k}$ 后，方差回到约 1，梯度尺度更稳定。\n\n"
                "## 小例子\n\n"
                "假设两个 64 维向量的点积标准差约为 8；缩放后约为 1。"
                "同样的 Softmax 温度就不会因为维度改变而突然变“硬”。\n\n"
                "## 理解检查\n\n"
                "如果把维度从 64 增加到 256，却不缩放，分数分布和 Softmax 输出会怎样变化？\n\n"
                "[source: cairn:course:fixture]"
            )
            return {
                "status": "ok",
                "answer": answer,
                "turn_id": "turn_fixture_focused_tutor",
                "evidence_ids": ["ev_fixture_focused_tutor"],
                "agent_runtime": "test-fixture",
            }
        source_match = re.search(r'"source_ref"\s*:\s*"([^"]+)"', prompt)
        source_ref = (
            source_match.group(1).replace('\\/', '/')
            if source_match else "cairn:course:fixture"
        )
        sections = []
        for index in range(1, 6):
            sections.append(
                f"## {index}. 学习与应用\n\n"
                "Attention 的核心是把当前查询与一组键比较，再用 softmax 权重汇总值。"
                "缩放项降低点积方差，避免 softmax 饱和。\n\n"
                "### 数学推导\n\n"
                "设 q 与 k 的每个分量独立且方差为 1，则 $q\\\\cdot k$ 的方差为 $d_k$；"
                "除以 $\\sqrt{d_k}$ 后方差回到 1。\n\n"
                "$$\\operatorname{Attention}(Q,K,V)="
                "\\operatorname{softmax}\\left(\\frac{QK^T}{\\sqrt{d_k}}\\right)V$$\n\n"
                "### 例子与练习\n\n"
                "用 3×3 分数矩阵计算 softmax，并验证 causal mask 上三角为零。"
                "实现后再用形状断言与梯度检查验证。\n\n"
                f"[source: {source_ref}]"
            )
        answer = (
            "# Transformer、Attention 与迷你 GPT 学习手册\n\n"
            "本手册按学习轮次组织，区分已验证事实、解释与用户假设。\n\n"
            + "\n\n".join(sections)
            + "\n\n## 复习与掌握标准\n\n"
            "完成推导、实现、测试和复盘，但 Tutor 不会自行授予 VERIFIED 或 RETAINED。"
        )
        return {
            "status": "ok",
            "answer": answer,
            "turn_id": "turn_fixture_tutor",
            "evidence_ids": ["ev_fixture_tutor"],
            "agent_runtime": "test-fixture",
        }
    if role == "examiner":
        if not any(term in prompt for term in (
            "请独立评估以下学习单元答案",
            "学习者原始答案",
            "Examiner 问题：",
        )):
            answer = (
                "## 独立检查题\n\n"
                "如果 Attention 的输入维度从 $d_k=64$ 增加到 $d_k=256$，"
                "而实现中忘记除以 $\\sqrt{d_k}$，请解释这对点积分数、Softmax 权重、"
                "梯度与数值稳定性可能造成的影响，并给出一个最小修复方案。\n\n"
                "请先独立作答。我暂时不会提供答案。"
            )
            return {
                "status": "ok",
                "answer": answer,
                "turn_id": "turn_fixture_examiner_question",
                "evidence_ids": ["ev_fixture_examiner_question"],
                "agent_runtime": "test-fixture",
            }
        answer = (
            "## Examiner 反馈\n\n"
            "### 评分 rubric\n\n"
            "| 维度 | 结果 | 说明 |\n"
            "| --- | --- | --- |\n"
            "| 概念 | 部分满足 | 能说明 QK 点积，但尚未解释 Softmax 饱和。 |\n"
            "| 推理 | 待补证 | 需要补充数值稳定性推导。 |\n"
            "| 迁移 | 未验证 | 尚未给出新问题。 |\n\n"
            "### 已观察优点\n\n"
            "- 保留了原始答案中的正确直觉。\n\n"
            "### 知识缺口\n\n"
            "- 需要说明为什么除以 $\\sqrt{d_k}$ 能控制方差。\n\n"
            "### 下一步\n\n"
            "推导点积方差并用一个小矩阵验证缩放前后 Softmax 的差异。"
        )
        return {
            "status": "ok",
            "answer": answer,
            "turn_id": "turn_fixture_examiner",
            "evidence_ids": ["ev_fixture_examiner"],
            "agent_runtime": "test-fixture",
        }
    raise ValueError(f"unsupported fixture role: {role}")
