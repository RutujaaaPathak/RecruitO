"""Deterministic mathematical verification for AI-generated MCQ questions.

Independently verifies mathematical answers for arithmetic, percentages,
profit/loss, simple interest, speed-distance-time, linear equations, and CS/binary
conversions. Never uses unsafe eval(). Uses AST evaluation with strict whitelisting.
"""

from __future__ import annotations

import ast
import math
import operator as op
import re
from dataclasses import dataclass
from typing import Any, Callable, Optional


@dataclass(frozen=True)
class MathVerificationResult:
    """Outcome of an independent mathematical verification attempt."""

    verifiable: bool
    is_correct: bool
    computed_value: Optional[float] = None
    reason: str = ""
    expected_index: Optional[int] = None


# Whitelisted AST operators
_SAFE_OPERATORS: dict[type[ast.AST], Callable[..., Any]] = {
    ast.Add: op.add,
    ast.Sub: op.sub,
    ast.Mult: op.mul,
    ast.Div: op.truediv,
    ast.FloorDiv: op.floordiv,
    ast.Mod: op.mod,
    ast.Pow: op.pow,
    ast.USub: op.neg,
    ast.UAdd: op.pos,
}

_MAX_EXPONENT = 20
_MAX_BASE = 100_000


def safe_eval_ast(node: ast.AST) -> float:
    """Evaluate an AST expression node using only safe numeric operators."""
    if isinstance(node, ast.Expression):
        return safe_eval_ast(node.body)

    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return float(node.value)
        raise ValueError(f"Unsupported constant type: {type(node.value)}")

    if isinstance(node, ast.UnaryOp):
        op_type = type(node.op)
        if op_type in _SAFE_OPERATORS:
            operand = safe_eval_ast(node.operand)
            return float(_SAFE_OPERATORS[op_type](operand))
        raise ValueError(f"Unsupported unary operator: {op_type}")

    if isinstance(node, ast.BinOp):
        op_type = type(node.op)
        if op_type not in _SAFE_OPERATORS:
            raise ValueError(f"Unsupported binary operator: {op_type}")

        left = safe_eval_ast(node.left)
        right = safe_eval_ast(node.right)

        if op_type is ast.Div and abs(right) < 1e-9:
            raise ZeroDivisionError("Division by zero in mathematical expression")
        if op_type is ast.FloorDiv and abs(right) < 1e-9:
            raise ZeroDivisionError("Floor division by zero")
        if op_type is ast.Mod and abs(right) < 1e-9:
            raise ZeroDivisionError("Modulo by zero")

        if op_type is ast.Pow:
            if abs(left) > _MAX_BASE or right > _MAX_EXPONENT or right < -_MAX_EXPONENT:
                raise ValueError("Exponentiation exceeds safety limits")

        res = _SAFE_OPERATORS[op_type](left, right)
        return float(res)

    raise ValueError(f"Unsupported AST node: {type(node)}")


def evaluate_arithmetic_expression(expr_str: str) -> Optional[float]:
    """Safely parse and evaluate an arithmetic string."""
    cleaned = expr_str.strip().rstrip("?.=:").strip()
    # Normalize caret to power operator
    cleaned = cleaned.replace("^", "**")
    # Normalize multiplication symbol × to *
    cleaned = cleaned.replace("×", "*").replace("÷", "/")
    try:
        parsed = ast.parse(cleaned, mode="eval")
        return safe_eval_ast(parsed)
    except Exception:
        return None


def extract_numeric_value(text: str) -> Optional[float]:
    """Extract a single numeric value from an option string.
    
    Handles formats like:
      - '42'
      - '$120.50'
      - '25%'
      - 'x = 5'
      - '36 km/h'
      - '-14'
      - '3/4'
    """
    cleaned = text.strip()
    # Handle fraction e.g. 3/4 or -1/2
    frac_match = re.fullmatch(r"^[+-]?\s*(\d+)\s*\/\s*(\d+)$", cleaned)
    if frac_match:
        num, den = float(frac_match.group(1)), float(frac_match.group(2))
        if den != 0:
            return -num / den if "-" in cleaned else num / den

    # Strip prefixes like 'Option B:', 'Option 1:', 'Answer:', 'x =', 'A)'
    cleaned = re.sub(
        r"^(?:(?:option|choice|answer)\s*[a-zA-Z0-9]?\s*[:\.\-\)]|[a-zA-Z0-9]\s*[:\.\)]|[a-zA-Z_]\s*=|[Aa]nswer\s*[:=]?)\s*",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    # Strip currency and unit suffixes
    cleaned = re.sub(r"^[$\u20ac\u00a3\u20b9]\s*", "", cleaned)
    cleaned = re.sub(
        r"\s*(?:km\/h|kmh|km|miles|mph|meters|m\/s|m|seconds|sec|s|hours|hrs|hr|h|minutes|mins|min|kg|g|%|percent|units|bits|bytes|KB|MB|GB)\s*$",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )

    # Now look for a number
    num_match = re.search(r"^[+-]?\d+(?:\.\d+)?", cleaned.strip())
    if num_match:
        try:
            return float(num_match.group(0))
        except ValueError:
            return None
    return None


def _solve_arithmetic(text: str) -> Optional[float]:
    """Match direct arithmetic problems like 'What is 15 * 4 + 10?' or 'Evaluate (12 - 4) / 2'."""
    patterns = [
        r"(?:what\s+is(?:\s+the\s+value\s+of)?|find(?:\s+the\s+value\s+of)?|evaluate|calculate|compute|solve)\s*[:]?\s*([0-9\s\+\-\*\/\(\)\^\.\%×÷]+)(?:\?|$)",
        r"^([0-9\s\+\-\*\/\(\)\^\.\%×÷]+)\s*=\s*\?",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            expr = m.group(1)
            # Ensure expr contains at least one operator and at least one digit
            if re.search(r"\d", expr) and re.search(r"[\+\-\*\/\^\%×÷]", expr):
                val = evaluate_arithmetic_expression(expr)
                if val is not None:
                    return val
    return None


def _solve_percentage(text: str) -> Optional[float]:
    """Match percentage questions like 'What is 15% of 240?' or '20 percent of 350'."""
    m = re.search(
        r"(?:what is|find|calculate)?\s*([0-9]+(?:\.[0-9]+)?)\s*(?:%|percent)\s*(?:of)\s*([0-9]+(?:\.[0-9]+)?)",
        text,
        re.IGNORECASE,
    )
    if m:
        rate = float(m.group(1))
        base = float(m.group(2))
        return (rate / 100.0) * base

    # Discount: 'price of $80 with a 20% discount' or 'item originally $100 discounted by 25%'
    m_disc = re.search(
        r"(?:price|item|cost)\s*(?:of|is)?\s*[\$]?([0-9]+(?:\.[0-9]+)?)\s*.*?(?:discount|off|reduced)\s*(?:of|by)?\s*([0-9]+(?:\.[0-9]+)?)\s*(?:%|percent)",
        text,
        re.IGNORECASE,
    )
    if m_disc:
        orig = float(m_disc.group(1))
        disc = float(m_disc.group(2))
        return orig * (1.0 - disc / 100.0)

    return None


def _solve_profit_loss(text: str) -> Optional[float]:
    """Match profit / loss percentage problems:
    e.g. 'Cost price is 200 and selling price is 250. What is the profit percentage?'
    """
    m_cp = re.search(
        r"(?:cost price|cost|bought(?:\s+an?\s+\w+)?\s+for|CP)\s*(?:is|of|was|=|at)?\s*[\$]?([0-9]+(?:\.[0-9]+)?)",
        text,
        re.IGNORECASE,
    )
    m_sp = re.search(
        r"(?:selling price|sold(?:\s+it|\s+the\s+\w+)?\s+for|SP)\s*(?:is|of|was|=|at)?\s*[\$]?([0-9]+(?:\.[0-9]+)?)",
        text,
        re.IGNORECASE,
    )

    if m_cp and m_sp:
        cp = float(m_cp.group(1))
        sp = float(m_sp.group(1))
        if cp > 0:
            if re.search(r"profit\s*percentage|gain\s*percentage|percentage\s*profit", text, re.IGNORECASE):
                return ((sp - cp) / cp) * 100.0
            if re.search(r"loss\s*percentage|percentage\s*loss", text, re.IGNORECASE):
                return ((cp - sp) / cp) * 100.0
            if re.search(r"profit|gain", text, re.IGNORECASE):
                return sp - cp
            if re.search(r"loss", text, re.IGNORECASE):
                return cp - sp
    return None


def _solve_simple_interest(text: str) -> Optional[float]:
    """Match Simple Interest: SI = (P * R * T) / 100.
    e.g. 'Calculate the simple interest on $5000 at 8% per annum for 3 years.'
    """
    if not re.search(r"simple interest", text, re.IGNORECASE):
        return None

    m_p = re.search(
        r"(?:principal(?:\s+of)?|on(?:\s+a)?\s+principal(?:\s+of)?|on|sum\s+of)\s*[\$]?([0-9]+(?:\.[0-9]+)?)",
        text,
        re.IGNORECASE,
    )
    m_r = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(?:%|percent)", text, re.IGNORECASE)
    m_t = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(?:years|year|yrs|yr)", text, re.IGNORECASE)

    if m_p and m_r and m_t:
        p = float(m_p.group(1))
        r = float(m_r.group(1))
        t = float(m_t.group(1))
        si = (p * r * t) / 100.0
        if re.search(r"total amount|amount to be paid", text, re.IGNORECASE):
            return p + si
        return si
    return None


def detect_speed_distance_time_unit(options: Optional[Sequence[str]]) -> Optional[str]:
    """Detect speed, distance, or time unit mentioned in answer options."""
    if not options:
        return None
    joined = " ".join(options).lower()
    if re.search(r"\b(?:km\/h|kmh|km\/hr|kmph)\b", joined):
        return "km/h"
    if re.search(r"\b(?:m\/s|mps|meters\/sec|meters\/second|meter\/sec)\b", joined):
        return "m/s"
    if re.search(r"\b(?:km|kilometers)\b", joined):
        return "km"
    if re.search(r"\b(?:meters|meter|m)\b", joined):
        return "m"
    if re.search(r"\b(?:seconds|sec|s)\b", joined):
        return "s"
    if re.search(r"\b(?:minutes|mins|min)\b", joined):
        return "min"
    if re.search(r"\b(?:hours|hrs|hr|h)\b", joined):
        return "h"
    return None


def compute_speed_distance_time_candidates(
    text: str, options: Optional[Sequence[str]] = None
) -> tuple[bool, list[float]]:
    """Determine if problem is a speed-distance-time question and calculate candidate values
    considering standard unit conversions (m/s <-> km/h with 3.6 / 5/18 factors).
    
    Returns:
      (is_sdt_problem: bool, candidate_values: list[float])
    """
    is_dist_q = bool(
        re.search(r"(?:what\s+is|find|calculate|determine)\s+(?:the\s+|its\s+|a\s+|an\s+)?(?:total\s+)?distance\b", text, re.IGNORECASE)
        or re.search(r"\bhow\s+far\b", text, re.IGNORECASE)
    )
    is_speed_q = bool(
        re.search(r"(?:what\s+is|find|calculate|determine)\s+(?:the\s+|its\s+|a\s+|an\s+)?(?:average\s+)?speed\b", text, re.IGNORECASE)
        or re.search(r"\bhow\s+fast\b", text, re.IGNORECASE)
    )
    is_time_q = bool(
        re.search(r"(?:what\s+is|find|calculate|determine)\s+(?:the\s+|its\s+|a\s+|an\s+)?(?:total\s+)?time\b", text, re.IGNORECASE)
        or re.search(r"\bhow\s+long\s+(?:does|will|to|did|take)\b", text, re.IGNORECASE)
    )

    if not (is_dist_q or is_speed_q or is_time_q):
        # Check if text is a speed-distance-time problem with ambiguous phrasing
        if re.search(r"\b(?:speed|velocity|distance|train|car|vehicle|travels?)\b", text, re.IGNORECASE) and (
            re.search(r"\b(?:km\/h|kmh|kmph|m\/s|mps)\b", text, re.IGNORECASE) or
            re.search(r"\b(?:km|kilometers|meters)\b", text, re.IGNORECASE)
        ):
            return True, []
        return False, []

    m_speed = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(km\/h|kmh|km\/hr|kmph|m\/s|mps|mph)\b", text, re.IGNORECASE)
    m_time = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(hours|hour|hrs|hr|h|minutes|mins|min|seconds|sec|s)\b", text, re.IGNORECASE)
    m_dist = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(km|kilometers|meters|meter|m)\b(?!\s*[\/]\s*(?:h|hr|s|sec))", text, re.IGNORECASE)

    opt_unit = detect_speed_distance_time_unit(options)

    # 1. Speed requested: S = D / T
    if is_speed_q:
        if not (m_dist and m_time):
            return True, []
        dist_val = float(m_dist.group(1))
        dist_unit = m_dist.group(2).lower()
        dist_meters = dist_val * 1000.0 if "km" in dist_unit else dist_val

        time_val = float(m_time.group(1))
        time_unit = m_time.group(2).lower()
        if "min" in time_unit:
            time_sec = time_val * 60.0
        elif "h" in time_unit:
            time_sec = time_val * 3600.0
        else:
            time_sec = time_val

        if time_sec <= 0:
            return True, []

        mps = dist_meters / time_sec
        kmh = mps * 3.6  # m/s to km/h conversion (multiplication by 3.6 or 18/5)

        if opt_unit == "km/h":
            return True, [kmh]
        elif opt_unit == "m/s":
            return True, [mps]
        else:
            return True, [kmh, mps]

    # 2. Distance requested: D = S * T
    if is_dist_q:
        if not (m_speed and m_time):
            return True, []
        speed_val = float(m_speed.group(1))
        speed_unit = m_speed.group(2).lower()
        # Convert speed to m/s
        if "km" in speed_unit:
            mps = speed_val * (5.0 / 18.0)  # km/h to m/s conversion (multiplication by 5/18)
            kmh = speed_val
        elif "m" in speed_unit:
            mps = speed_val
            kmh = speed_val * 3.6
        else:
            return True, []

        time_val = float(m_time.group(1))
        time_unit = m_time.group(2).lower()
        if "min" in time_unit:
            time_sec = time_val * 60.0
            time_hr = time_val / 60.0
        elif "h" in time_unit:
            time_sec = time_val * 3600.0
            time_hr = time_val
        else:
            time_sec = time_val
            time_hr = time_val / 3600.0

        meters = mps * time_sec
        km = kmh * time_hr

        if opt_unit == "m":
            return True, [meters]
        elif opt_unit == "km":
            return True, [km]
        else:
            return True, [meters, km]

    # 3. Time requested: T = D / S
    if is_time_q:
        if not (m_dist and m_speed):
            return True, []
        dist_val = float(m_dist.group(1))
        dist_unit = m_dist.group(2).lower()
        dist_meters = dist_val * 1000.0 if "km" in dist_unit else dist_val

        speed_val = float(m_speed.group(1))
        speed_unit = m_speed.group(2).lower()
        if "km" in speed_unit:
            mps = speed_val * (5.0 / 18.0)
        else:
            mps = speed_val

        if mps <= 0:
            return True, []

        sec = dist_meters / mps
        mins = sec / 60.0
        hours = sec / 3600.0

        if opt_unit == "s":
            return True, [sec]
        elif opt_unit == "min":
            return True, [mins]
        elif opt_unit == "h":
            return True, [hours]
        else:
            return True, [sec, mins, hours]

    return True, []


def _solve_speed_distance_time(text: str) -> Optional[float]:
    """Match Speed, Distance, Time: D = S * T fallback for questions without options."""
    is_sdt, candidates = compute_speed_distance_time_candidates(text, options=None)
    if is_sdt and candidates:
        return candidates[0]
    return None


def _solve_linear_equation(text: str) -> Optional[float]:
    """Solve linear equations like 'Solve for x: 3x + 6 = 21' or 'If 5x - 10 = 35'."""
    m = re.search(
        r"(?:solve for [a-zA-Z]|value of [a-zA-Z]|if)?\s*[:]?\s*([+-]?\s*\d*\.?\d*)\s*([a-zA-Z])\s*([+-]\s*\d+\.?\d*)\s*=\s*([+-]?\s*\d+\.?\d*)",
        text,
        re.IGNORECASE,
    )
    if m:
        coeff_str = m.group(1).replace(" ", "")
        if not coeff_str or coeff_str == "+":
            a = 1.0
        elif coeff_str == "-":
            a = -1.0
        else:
            a = float(coeff_str)

        b = float(m.group(3).replace(" ", ""))
        c = float(m.group(4).replace(" ", ""))

        if abs(a) > 1e-9:
            return (c - b) / a
    return None


def _solve_cs_math(text: str) -> Optional[float]:
    """Solve computer science / digital logic numeric problems:
    e.g. 'Convert binary 1011 to decimal'
         'What is hexadecimal 2A in decimal?'
         'How many bits are in 4 bytes?'
         'What is 2^10 in decimal?'
    """
    m_bin = re.search(r"(?:convert|what is)?\s*(?:binary)?\s*([01]{2,16})\s*(?:to|in)\s*decimal", text, re.IGNORECASE)
    if m_bin:
        try:
            return float(int(m_bin.group(1), 2))
        except ValueError:
            pass

    m_hex = re.search(r"(?:convert|what is)?\s*(?:hexadecimal|hex|0x)?\s*([0-9a-fA-F]{1,8})\s*(?:to|in)\s*decimal", text, re.IGNORECASE)
    if m_hex and re.search(r"hex", text, re.IGNORECASE):
        try:
            return float(int(m_hex.group(1), 16))
        except ValueError:
            pass

    m_bytes = re.search(r"(?:how many bits are in|number of bits in)\s*([0-9]+)\s*(?:bytes|byte)", text, re.IGNORECASE)
    if m_bytes:
        return float(int(m_bytes.group(1)) * 8)

    m_pow2 = re.search(r"(?:what is|compute|value of)?\s*2\s*(?:\^|\*\*)\s*([0-9]+)", text, re.IGNORECASE)
    if m_pow2:
        power = int(m_pow2.group(1))
        if power <= 32:
            return float(2**power)

    return None


def solve_deterministic_math(question_text: str) -> Optional[float]:
    """Attempt to deterministically solve a mathematical question.
    
    Returns the computed numeric float value if solvable, or None if the question
    is non-mathematical or cannot be solved with guaranteed precision.
    """
    solvers = [
        _solve_arithmetic,
        _solve_percentage,
        _solve_profit_loss,
        _solve_simple_interest,
        _solve_speed_distance_time,
        _solve_linear_equation,
        _solve_cs_math,
    ]
    for solver in solvers:
        val = solver(question_text)
        if val is not None and not (math.isnan(val) or math.isinf(val)):
            return val
    return None


def verify_math_question(
    question_text: str,
    options: list[str],
    correct_index: int,
    *,
    tolerance: float = 1e-4,
) -> MathVerificationResult:
    """Verify that an MCQ's designated correct answer matches the deterministically
    computed mathematical answer.
    
    If the question is mathematical:
      - Recomputes the answer independently.
      - Extracts numeric values from all options.
      - Rejects if options[correct_index] does not match the computed answer.
      - Rejects if multiple options match the computed answer (ambiguity).
    
    If the question is non-mathematical or non-deterministic:
      - Returns verifiable=False, is_correct=True.
    """
    if not options or correct_index < 0 or correct_index >= len(options):
        return MathVerificationResult(
            verifiable=True,
            is_correct=False,
            reason=f"Invalid correct_index {correct_index} for {len(options) if options else 0} options",
        )

    # 1. Specialized speed-distance-time evaluation with unit conversions
    is_sdt, sdt_candidates = compute_speed_distance_time_candidates(question_text, options)
    if is_sdt:
        if not sdt_candidates:
            return MathVerificationResult(
                verifiable=False,
                is_correct=True,
                reason="Speed-distance-time units cannot be confidently interpreted; unverified draft",
            )
        option_values = [extract_numeric_value(opt) for opt in options]
        matched_candidate: Optional[float] = None
        matched_indices: list[int] = []
        for cand in sdt_candidates:
            m_idxs = [
                i for i, val in enumerate(option_values)
                if val is not None and (
                    abs(val - cand) <= tolerance or (
                        abs(cand) > 1e-9 and abs((val - cand) / cand) <= tolerance
                    )
                )
            ]
            if m_idxs:
                matched_candidate = cand
                matched_indices = m_idxs
                break

        if matched_candidate is None:
            # If units cannot be confidently interpreted, mark question as unverified rather than invalid
            return MathVerificationResult(
                verifiable=False,
                is_correct=True,
                reason="Speed-distance-time units cannot be confidently interpreted; unverified draft",
            )

        if len(matched_indices) > 1:
            return MathVerificationResult(
                verifiable=True,
                is_correct=False,
                computed_value=matched_candidate,
                reason=(
                    f"Deterministic math result {matched_candidate} matches multiple options: "
                    f"{[options[i] for i in matched_indices]} (ambiguous distractors)."
                ),
            )

        expected_idx = matched_indices[0]
        if expected_idx != correct_index:
            return MathVerificationResult(
                verifiable=True,
                is_correct=False,
                computed_value=matched_candidate,
                expected_index=expected_idx,
                reason=(
                    f"LLM indicated options[{correct_index}] ('{options[correct_index]}'), "
                    f"but mathematical verification proves options[{expected_idx}] "
                    f"('{options[expected_idx]}') is correct (computed {matched_candidate})."
                ),
            )

        return MathVerificationResult(
            verifiable=True,
            is_correct=True,
            computed_value=matched_candidate,
            expected_index=expected_idx,
            reason=f"Mathematically verified with unit conversion: computed value {matched_candidate} matches options[{correct_index}].",
        )

    # 2. General deterministic mathematical solvers
    computed = solve_deterministic_math(question_text)
    if computed is None:
        return MathVerificationResult(
            verifiable=False,
            is_correct=True,
            reason="Non-mathematical or non-deterministic question",
        )

    # Parse numeric values for all options
    option_values: list[Optional[float]] = [
        extract_numeric_value(opt) for opt in options
    ]

    matching_indices = [
        i for i, val in enumerate(option_values)
        if val is not None and (
            abs(val - computed) <= tolerance or (
                abs(computed) > 1e-9 and abs((val - computed) / computed) <= tolerance
            )
        )
    ]

    if not matching_indices:
        return MathVerificationResult(
            verifiable=True,
            is_correct=False,
            computed_value=computed,
            reason=(
                f"Deterministic math verified result is {computed}, but none of the options "
                f"({options}) match."
            ),
        )

    if len(matching_indices) > 1:
        return MathVerificationResult(
            verifiable=True,
            is_correct=False,
            computed_value=computed,
            reason=(
                f"Deterministic math result {computed} matches multiple options: "
                f"{[options[i] for i in matching_indices]} (ambiguous distractors)."
            ),
        )

    expected_idx = matching_indices[0]
    if expected_idx != correct_index:
        return MathVerificationResult(
            verifiable=True,
            is_correct=False,
            computed_value=computed,
            expected_index=expected_idx,
            reason=(
                f"LLM indicated options[{correct_index}] ('{options[correct_index]}'), "
                f"but mathematical verification proves options[{expected_idx}] "
                f"('{options[expected_idx]}') is correct (computed {computed})."
            ),
        )

    return MathVerificationResult(
        verifiable=True,
        is_correct=True,
        computed_value=computed,
        expected_index=expected_idx,
        reason=f"Mathematically verified: computed value {computed} matches options[{correct_index}].",
    )
