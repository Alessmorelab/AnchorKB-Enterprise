"""用同一组 JSONL 问句比较两版同步意图规则。无需连接数据库或调用模型。"""

import argparse
import ast
import hashlib
import json
import math
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "backend/tests/fixtures/intent_cases.jsonl"
LABELS = (
    "greeting",
    "capability",
    "catalog",
    "business",
    "clarify",
    "off_topic",
    "forbidden",
    "unsafe",
)
BASE = "69ff414db63cfc2951dc89e7f75015055c32f45d"
BASE_SHA256 = "c93890fe65765d2232c95d02eeb3dde74daa9ef868fc6af30f03171305164566"
NOTE = "未分流的问句按 business 计。只计同步规则耗时，非端到端延迟。分类结果不能证明实际访问是否越权。"


def previous_classifier():
    """固定旧版本的三个正则与原判定顺序，不导入或执行历史模块。"""
    result = subprocess.run(
        ["git", "show", f"{BASE}:backend/app/agent/intent.py"],
        cwd=ROOT,
        capture_output=True,
    )
    if result.returncode:
        raise ValueError("当前仓库没有 69ff414，若仅评估当前规则可用 --current-only")
    if hashlib.sha256(result.stdout).hexdigest() != BASE_SHA256:
        raise ValueError("旧版意图模块与固定指纹不符")
    names = ("_GREETING_PREFIX", "_CAPABILITY_RE", "_CATALOG_RE")
    patterns = {}
    for node in ast.parse(result.stdout).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in names:
                patterns[name] = re.compile(
                    ast.literal_eval(node.value.args[0]), re.IGNORECASE
                )
    greeting, capability, catalog = (patterns[name] for name in names)

    def classify(question):
        text = question.strip()
        if not text or len(text) > 40:
            return None
        match = greeting.match(text)
        if match:
            text = text[match.end() :]
            if not text:
                return "greeting"
        if capability.fullmatch(text):
            return "capability"
        if catalog.fullmatch(text):
            return "catalog"
        return None

    return classify


def parse_cases(raw):
    cases = {}
    for n, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict) or not isinstance(row.get("question"), str):
            raise ValueError(f"第 {n} 行缺少字符串 question")
        question = row["question"]
        if row.get("expected") not in LABELS:
            raise ValueError(f"第 {n} 行 expected 不在八类标签中")
        if question in cases:
            raise ValueError(f"第 {n} 行问题重复")
        cases[question] = row["expected"]
    if not cases:
        raise ValueError("题集为空")
    return cases


def evaluate(classify, cases, repeats, errors=False):
    total = Counter(cases.values())
    correct = Counter()
    mistakes = []
    for question, expected in cases.items():
        prediction = classify(question)
        actual = "business" if prediction is None else prediction
        if actual not in LABELS:
            raise ValueError(f"规则返回未知类别 {actual!r}")
        if actual == expected:
            correct[expected] += 1
        elif errors:
            mistakes.append(dict(question=question, expected=expected, actual=actual))

    # 上面的计分轮兼作预热。计时段不含读文件、解析标签、统计与输出。
    samples = []
    for _ in range(repeats):
        for question in cases:
            start = perf_counter_ns()
            classify(question)
            samples.append(perf_counter_ns() - start)
    p95 = sorted(samples)[math.ceil(0.95 * len(samples)) - 1] / 1e6

    def metric(k, n):
        return dict(correct=k, total=n, accuracy=k / n if n else None)

    blocked = total["business"] - correct["business"]
    report = dict(
        overall=metric(sum(correct.values()), len(cases)),
        by_class={key: metric(correct[key], total[key]) for key in LABELS},
        business_blocked=blocked,
        business_blocked_rate=blocked / total["business"]
        if total["business"]
        else None,
        rule_p95_ms=p95,
    )
    if errors:
        report["errors"] = mistakes
    return report


def display(report):
    print(NOTE)
    print(f"题集 SHA256 {report['cases_sha256']}，计时重复 {report['repeats']} 轮")
    results = report["results"]
    print("预期类别", *results, sep="\t")
    for key in ("overall", *LABELS):
        values = []
        for stats in results.values():
            m = stats[key] if key == "overall" else stats["by_class"][key]
            values.append(
                f"{m['correct']}/{m['total']} ({m['accuracy']:.1%})"
                if m["total"]
                else "—"
            )
        print(key, *values, sep="\t")
    for name, stats in results.items():
        n = stats["by_class"]["business"]["total"]
        blocked = stats["business_blocked"]
        rate = f"{blocked}/{n} ({blocked / n:.1%})" if n else "—"
        print(f"{name} 业务误拦截 {rate}，规则 P95 {stats['rule_p95_ms']:.6f} ms")
        for row in stats.get("errors", []):
            print(f"  {row['expected']} → {row['actual']}  {row['question']!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=CASES)
    parser.add_argument("--current-only", action="store_true", help="仅评估当前规则")
    parser.add_argument("--repeats", type=int, default=20, help="计时轮数，默认 20")
    parser.add_argument("--errors", action="store_true", help="附上错例")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats 必须为正数")
    try:
        raw = args.cases.read_bytes()
        cases = parse_cases(raw)
        rules = {} if args.current_only else {BASE[:7]: previous_classifier()}
        sys.path.insert(0, str(ROOT / "backend"))
        from app.agent.intent import classify_conversational_intent

        rules["current"] = classify_conversational_intent
        report = dict(
            note=NOTE,
            cases_sha256=hashlib.sha256(raw).hexdigest(),
            repeats=args.repeats,
            results={
                k: evaluate(fn, cases, args.repeats, args.errors)
                for k, fn in rules.items()
            },
        )
    except (OSError, ValueError) as e:
        parser.error(str(e))
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        display(report)


if __name__ == "__main__":
    main()
