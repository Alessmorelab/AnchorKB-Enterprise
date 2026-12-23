"""只支持数字运算的安全计算器，供智能体工具与数值复核共用。"""

import ast
import operator
import re
from typing import Any

_BIN_OPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS: dict[type[ast.unaryop], Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
_SAFE_FUNCS: dict[str, Any] = {
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
}


def calculate_steps(expression: str) -> list[float]:
    """纯 AST 安全数值计算，仅允许常量与四则/幂/基础聚合运算。

    返回算式中的常量和每一步运算的结果，最后一项为整个算式的值。
    """
    cleaned = (
        expression.strip()
        .replace("，", ",")
        .replace("×", "*")
        .replace("÷", "/")
        .replace("％", "%")
        .replace("（", "(")
        .replace("）", ")")
    )
    # 千位分隔符去掉，但 min(a, b) 的参数分隔逗号要保留
    if not re.search(r"[a-z]\(", cleaned):
        cleaned = cleaned.replace(",", "")
    # 将百分数写法（如 65.6%）安全转换为 (65.6/100)
    cleaned = re.sub(r"(\d+(?:\.\d+)?)%", r"(\1/100)", cleaned)
    if not cleaned or len(cleaned) > 160:
        raise ValueError("计算表达式为空或过长")

    tree = ast.parse(cleaned, mode="eval")
    nodes = list(ast.walk(tree))
    if len(nodes) > 80:
        raise ValueError("计算表达式过于复杂")

    results = []

    def _eval(node: ast.AST) -> float:
        value = _operate(node)
        if isinstance(node, (ast.Constant, ast.BinOp, ast.Call)):
            results.append(value)
        return value

    def _operate(node: ast.AST) -> float:
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
            return float(_UNARY_OPS[type(node.op)](_eval(node.operand)))
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 20:
                raise ValueError("指数绝对值超过安全上限 20")
            if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
                raise ValueError("除数不能为 0")
            return float(_BIN_OPS[type(node.op)](left, right))
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in _SAFE_FUNCS
            and not node.keywords
        ):
            args = [_eval(arg) for arg in node.args]
            if node.func.id == "round":
                if len(args) == 1:
                    return float(round(args[0]))
                if len(args) == 2:
                    return float(round(args[0], int(args[1])))
                raise ValueError("round 参数数量错误")
            return float(_SAFE_FUNCS[node.func.id](*args))
        raise ValueError(f"不支持的运算节点: {type(node).__name__}")

    value = _eval(tree.body)
    return [*results, value]


def safe_calculate(expression: str) -> tuple[str, float]:
    value = calculate_steps(expression)[-1]
    formatted = f"{value:,.4f}".rstrip("0").rstrip(".")
    return formatted, value
