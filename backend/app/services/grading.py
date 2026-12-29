"""What a sandbox result means for a candidate. Shared by the synchronous requests and the workers."""
from app.services.coding_tests import compute_problem_score


def unavailable(result, cases):
    """The runner failed. This is never the candidate's fault."""
    return bool(result.error or result.compile_stderr=="Sandbox unavailable" or any(c.exit_code==-1 and c.status=="runtime_error" for c in result.test_results)
                or len(result.test_results)!=len(cases) and not result.compile_error)


def verdict(result):
    """The stored grade. Hidden inputs and outputs are not part of it. None means a problem without test cases."""
    if result is None or result.compile_error:
        detail = result.compile_stderr if result else "This problem has no hidden test cases configured."
        cases = result.test_results if result else []
        return dict(status="error",score=0,passed_cases=sum(c.passed for c in cases),total_cases=len(cases),execution_time_ms=result.total_time_ms if result else None,
            error_message=detail[:2000] or "Compilation failed",results=[case(c) for c in cases])
    passed, total = sum(c.passed for c in result.test_results), len(result.test_results)
    return dict(status="passed" if total and passed==total else "failed",score=compute_problem_score(passed,total),passed_cases=passed,total_cases=total,
        execution_time_ms=result.total_time_ms,error_message=None,results=[case(c) for c in result.test_results])


def case(c):
    return dict(case_index=c.case_index,passed=c.passed,status=c.status,time_ms=c.time_ms)


def solved_with(usage):
    """How a practice problem was first solved, from the help that was open when the code was submitted."""
    views = set(usage.get("views",[]))
    if usage.get("legacy"):
        return "unknown"
    if views & {"python","java","cpp"}:
        return "answer"
    return "hints" if views else "independent"
