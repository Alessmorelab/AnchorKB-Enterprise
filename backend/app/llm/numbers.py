"""找出回答中由计算得出的数字，并与独立重算的结果比对。比对由程序完成，不依赖模型判断。"""

import math
import re

from app.core.calc import calculate_steps

# 编号、型号中的数字（P8、v3、SHA256）不是数值
_NUMBER = re.compile(r"(?<![A-Za-z0-9_.@])\d[\d,]*(?:\.\d+)?(?![\d,]*[A-Za-z_])")
_CHINESE = re.compile(r"[零〇一二两三四五六七八九十百千万]+")
_DIGITS = {c: i for i, c in enumerate("零一二三四五六七八九")} | {"〇": 0, "两": 2}
_UNITS = {"十": 10, "百": 100, "千": 1000}
_SUFFIX = re.compile(r"\s*(万|亿|[%％]|个?百分点)")
_DISCOUNT = re.compile(r"(\d(?:\.?\d)?|[一二三四五六七八九]{1,2})\s*折")
_FACTORS = {"万": (1e4,), "亿": (1e8, 1e4)}


def chinese_number(text: str) -> int:
    total = section = digit = 0
    for char in text:
        if char in _DIGITS:
            digit = _DIGITS[char]
        elif char == "万":
            total, section, digit = (total + section + digit) * 10000, 0, 0
        else:
            section, digit = section + (digit or 1) * _UNITS[char], 0
    return total + section + digit


def _variants(text: str, match: re.Match) -> set[float]:
    """“2,400 万”既是 2400，也是 24000000；“5%”既是 5，也是 0.05。"""
    value = float(match.group().replace(",", ""))
    unit = _SUFFIX.match(text, match.end())
    if unit is None:
        return {value}
    return {value, *(value * f for f in _FACTORS.get(unit[1], (0.01,)))}


def _values(text: str) -> set[float]:
    found = {float(chinese_number(m)) for m in _CHINESE.findall(text)}
    for match in _NUMBER.finditer(text):
        found |= _variants(text, match)
    # “7 折”“八五折”即 70%、85%
    for shown in _DISCOUNT.findall(text):
        digits = "".join(str(_DIGITS.get(c, c)) for c in shown.replace(".", ""))
        rate = float(f"0.{digits}")
        found |= {rate, round(rate * 100, 4)}
    return found


def derived_numbers(answer: str, known: str) -> dict[str, set[float]]:
    """回答中有、而问题和原文中都没有的数字，附带按单位换算后的值。"""
    plain = re.sub(r"\[\d+\]|《[^》]*》|(?:19|20)\d\d\s*年", " ", answer)
    sources = _values(known)
    result = {}
    for match in _NUMBER.finditer(plain):
        token = match.group().rstrip(",")
        value = float(token.replace(",", ""))
        variants = _variants(plain, match)
        # 个位整数多为条目计数，由核验模型判断
        if len(variants) == 1 and value < 10 and "." not in token:
            continue
        # 三位以上的数字允许由原文四舍五入而来
        rounding = 0.5 * 10 ** -len(token.partition(".")[2]) if value >= 100 else 0
        if not any(
            math.isclose(v, s) or abs(value - s) <= rounding
            for v in variants
            for s in sources
        ):
            result.setdefault(token, set()).update(variants)
    return result


def evaluate(expression: str) -> list[float]:
    """返回算式每一步的结果，无法计算时为空。容忍夹带的单位和等号右侧的结果。"""
    left = re.split(r"[=＝≈]", expression)[0]
    try:
        return calculate_steps(re.sub(r"[一-鿿￥¥\s]", "", left))
    except (ValueError, SyntaxError, TypeError, OverflowError, RecursionError):
        return []


def _shows(answer: str, token: str, variants: set[float], value: float) -> bool:
    """回答中的数字是否就是 value，按显示的小数位数容许四舍五入。"""
    shown = float(token.replace(",", ""))
    if not shown:
        return value == 0
    # 显示精度的一半，换算成相对误差后可用于不同单位
    error = 0.505 * 10 ** -len(token.partition(".")[2]) / shown
    if re.search(rf"(?:约|近|大约)\s*{re.escape(token)}", answer):
        error = max(error, 0.005)
    # 算式可能以万元为单位，而回答写成元
    units = variants | ({shown / 1e4} if shown >= 1e4 else set())
    return any(math.isclose(v, abs(value), rel_tol=error) for v in units)


def unmatched_numbers(
    answer: str, numbers: dict[str, set[float]], values: list[float]
) -> list[str]:
    """与任何一步重算结果都不相符的数字。"""
    return [
        token
        for token, variants in numbers.items()
        if not any(_shows(answer, token, variants, v) for v in values)
    ]


def mentions(answer: str, value: float) -> bool:
    plain = re.sub(r"\[\d+\]", " ", answer)
    return any(
        _shows(plain, m.group().rstrip(","), _variants(plain, m), value)
        for m in _NUMBER.finditer(plain)
    ) or any(chinese_number(m) == value for m in _CHINESE.findall(plain))
