"""公式识别：Windows OCR 取文本，再按符号表 + 上下标/分数启发式转成 LaTeX。

Windows OCR 只认字，不认数学排版，所以这里做三件事：
  1. 归一：全角转半角、上标数字（² ³ …）下标数字、常见误认（孓 -> ≤）;
  2. 符号映射：× ÷ ± ≤ ≥ ≠ √ ∫ Σ Π π θ α β γ λ μ σ ω ° ½ 等 -> LaTeX 命令;
  3. 结构启发：^ _ 后面的记号加大括号，a/b 变成 \\frac{a}{b}。
输出统一用 $$ 包裹；识别不到文本时返回空串并在 stderr 说明。
"""
from __future__ import annotations

import re
import sys
import unicodedata

from PySide6.QtGui import QImage

from .table import Word, ocr_words

DEFAULT_LANG = "zh-Hans"

# 单字符符号表（键都是单字符，替换顺序无关）。√ 有参数时由 _SQRT_RE 变成 \sqrt{...}，
# 这里留 \surd 作为裸符号的兜底，避免生成 \sqrt{} 这种空参数非法 LaTeX。
SYMBOLS: dict[str, str] = {
    "×": r"\times",
    "÷": r"\div",
    "·": r"\cdot",
    "⋅": r"\cdot",
    "±": r"\pm",
    "∓": r"\mp",
    "≤": r"\leq",
    "≥": r"\geq",
    "≠": r"\neq",
    "≈": r"\approx",
    "≡": r"\equiv",
    "∞": r"\infty",
    "√": r"\surd",
    "∫": r"\int",
    "∬": r"\iint",
    "∮": r"\oint",
    "Σ": r"\sum",
    "∑": r"\sum",
    "Π": r"\prod",
    "∏": r"\prod",
    "→": r"\to",
    "⇒": r"\Rightarrow",
    "⇔": r"\Leftrightarrow",
    "π": r"\pi",
    "θ": r"\theta",
    "α": r"\alpha",
    "β": r"\beta",
    "γ": r"\gamma",
    "λ": r"\lambda",
    "μ": r"\mu",
    "σ": r"\sigma",
    "ω": r"\omega",
    "δ": r"\delta",
    "Δ": r"\Delta",
    "φ": r"\phi",
    "ρ": r"\rho",
    "τ": r"\tau",
    "η": r"\eta",
    "ε": r"\epsilon",
    "Ω": r"\Omega",
    "°": r"^{\circ}",
    "²": "^{2}",
    "³": "^{3}",
    "¹": "^{1}",
    "⁰": "^{0}",
    "⁴": "^{4}",
    "⁵": "^{5}",
    "⁶": "^{6}",
    "⁷": "^{7}",
    "⁸": "^{8}",
    "⁹": "^{9}",
    "₀": "_{0}",
    "₁": "_{1}",
    "₂": "_{2}",
    "₃": "_{3}",
    "₄": "_{4}",
    "₅": "_{5}",
    "₆": "_{6}",
    "₇": "_{7}",
    "₈": "_{8}",
    "₉": "_{9}",
    "½": r"\frac{1}{2}",
    "⅓": r"\frac{1}{3}",
    "¼": r"\frac{1}{4}",
    "¾": r"\frac{3}{4}",
}

# Windows OCR 在 zh-Hans 下把 ≤ 认成孓/飞（实测），这类单字误认先纠回来
_OCR_REPAIRS: dict[str, str] = {"孓": "≤", "飞": "≤", "≦": "≤", "≧": "≥"}

# 行首的 × 几乎都是把变量 x 认错了（×2 这种写法在公式里不成立）
_LEADING_TIMES_RE = re.compile(r"^×\s*(?=[\w(])")

# 全角区（！到～）按 NFKC 折成 ASCII：０ -> 0、＝ -> =、／ -> /
_FULLWIDTH = {code: unicodedata.normalize("NFKC", chr(code)) for code in range(0xFF01, 0xFF5F)}

_ASCII_OPS: tuple[tuple[str, str], ...] = (
    ("<=", r"\leq"),
    (">=", r"\geq"),
    ("!=", r"\neq"),
    ("->", r"\to"),
    ("=>", r"\Rightarrow"),
)

# √ 的参数：数字 / 单字母（可带 ^ 或 ² 这类上标）/ 括号组
_SQRT_RE = re.compile(
    r"√\s*(\([^()]*\)|\d+(?:\.\d+)?|[A-Za-z](?:\^\{[^{}]*\}|[⁰¹²³⁴⁵⁶⁷⁸⁹])?)"
)

# 上下标：x^2 -> x^{2}，h_1 -> h_{1}，前面已经带 {} 的不会被二次包裹
_SCRIPT_RE = re.compile(r"([_^])\s?([A-Za-z0-9]+)")

# OCR 经常把上标压成普通数字（x² 读成 x2）。只在“孤立单字母 + 1~2 位数字 + 后面不是字母数字”时认上标，
# H2O、log2、1e5 这类不会被误伤。
_EXP_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z])(\d{1,2})(?![A-Za-z0-9])")

# 分数用的原子：整体 frac / 带参数的 LaTeX 命令 / 括号组 / 数字 / 单字母
_ATOM = (
    r"(?:\\frac\{[^{}]*\}\{[^{}]*\}"
    r"|\\[a-zA-Z]+(?:\{[^{}]*\})?"
    r"|\([^()]*\)"
    r"|\d+(?:\.\d+)?"
    r"|[A-Za-z])"
)
_FRAC_RE = re.compile(
    rf"(?<![\w.\\{{}}])(?P<num>{_ATOM})\s*/\s*(?P<den>{_ATOM})(?![\w.])"
)


def _strip_parens(atom: str) -> str:
    """(a+b) 进 \\frac 的分子分母后，外层括号只是分组用的，去掉更贴近原式排版。"""
    if atom.startswith("(") and atom.endswith(")"):
        return atom[1:-1]
    return atom


def _normalize(text: str) -> str:
    """全角、误认、空白归一；不动 ² ³ 这些上标字符（留给符号表处理）。"""
    out = text.translate(_FULLWIDTH)
    for bad, good in _OCR_REPAIRS.items():
        out = out.replace(bad, good)
    out = re.sub(r"\s+", " ", out).strip()
    return _LEADING_TIMES_RE.sub("x", out)


def _fractions(text: str) -> str:
    """a/b -> \\frac{a}{b}；链式按左结合迭代，最多 8 层。"""

    def replace(match: re.Match[str]) -> str:
        num = _strip_parens(match.group("num"))
        den = _strip_parens(match.group("den"))
        return "\\frac{" + num + "}{" + den + "}"

    for _ in range(8):
        replaced = _FRAC_RE.sub(replace, text)
        if replaced == text:
            break
        text = replaced
    return text


def latex_from_text(text: str) -> str:
    """纯文本（OCR 输出或手输）转 LaTeX 正文，不含 $$ 包裹；空输入返回空串。"""
    out = _normalize(text)
    if not out:
        return ""
    out = _SQRT_RE.sub(lambda m: "\\sqrt{" + m.group(1) + "}", out)
    # 替换时补一个尾空格：LaTeX 控制词后紧跟字母会粘成未定义命令（\times + b -> \timesb）
    for symbol, command in SYMBOLS.items():
        out = out.replace(symbol, command + " ")
    for ascii_form, command in _ASCII_OPS:
        out = out.replace(ascii_form, command + " ")
    out = re.sub(r"(?<=[\w)]) *\* *(?=[\w(])", r" \\cdot ", out)  # 乘号只夹在两侧有操作数时认
    out = _EXP_RE.sub(lambda m: f"{m.group(1)}^{{{m.group(2)}}}", out)
    out = _SCRIPT_RE.sub(lambda m: f"{m.group(1)}{{{m.group(2)}}}", out)
    out = _fractions(out)
    out = re.sub(r"\s+(?=[+\-=<>])", "", out)  # 收紧运算符前的空格，读起来更像公式
    out = re.sub(r"\s+(?=[}\]])", "", out)  # 符号替换留下的尾空格不要留在括号里
    return re.sub(r"\s{2,}", " ", out).strip()


def _joined_text(words: list[Word]) -> str:
    """公式按单行处理：全部词按 x 排序直接拼（LaTeX 里空格无意义，拼紧才好认上标）。"""
    return "".join(w.text for w in sorted(words, key=lambda w: w.x))


def formula_to_latex(image: QImage, lang: str = DEFAULT_LANG) -> str:
    """截图里的公式转 LaTeX（$$ 包裹）；识别不到时返回空串并在 stderr 说明。"""
    words = ocr_words(image, lang)
    text = _joined_text(words)
    if not text:
        print(f"formula_to_latex: 未识别到公式文本（lang={lang}）", file=sys.stderr)
        return ""
    inner = latex_from_text(text)
    if not inner:
        print(f"formula_to_latex: OCR 文本无法转成 LaTeX（原文 {text!r}）", file=sys.stderr)
        return ""
    return f"$$\n{inner}\n$$"

def formula_auto(image, cfg) -> str:
    """按 cfg.ocr_engine 选引擎；本地识别为空且允许回退时走大模型。"""
    engine = (getattr(cfg, "ocr_engine", "auto") or "auto").lower()
    if engine == "vlm":
        from .ai import vision_formula
        return vision_formula(cfg.api, image)
    try:
        tex = formula_to_latex(image, getattr(cfg, "ocr_lang", "zh-Hans"))
    except Exception:
        if engine == "windows":
            raise
        tex = ""
    if tex.strip() or engine == "windows":
        return tex
    from .ai import vision_formula
    return vision_formula(cfg.api, image)
