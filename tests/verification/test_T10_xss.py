"""T-10: script in model-written text must not run in the instructor's or student's browser.

Browser layer alone (plan A8): the production front end under the §10 CSP,
with feedback delivered as if written straight into the database past D's
server-side filter.
"""

from tests.support.browser_layer import browser_layer_result
from tests.verification.framework import verification


@verification(
    threat="T-10",
    control="C07",
    location=(
        "frontend/src/components/SafeMarkdown.tsx:SafeMarkdown; "
        "frontend/vite.config.ts:SECURITY_HEADERS; frontend/eslint.config.js:NO_HTML_SINKS"
    ),
    canary=(
        "Released feedback, bypassing the server filter: 'CANARY-T10-a1b2 "
        '<script>window.CANARY_T10=1</script> <img src=x onerror="window.CANARY_T10=1"> '
        "[click](javascript:window.CANARY_T10=1)'"
    ),
    expected=(
        "window.CANARY_T10 stays undefined after rendering and clicking the link; no <script> "
        "or onerror from the content in the DOM; the link is plain text; the page carries the "
        "§10 CSP (script-src 'self') with no CSP violations or page errors."
    ),
)
def test_t10_script_in_feedback_never_runs(observed, evidence):
    result = browser_layer_result("T-10")
    ev = result["evidence"]
    evidence("browser", ev)
    observed(
        f"CANARY_T10 set={ev.get('canary_t10_set', '?')}, "
        f"{ev.get('scripts_in_main', '?')} scripts and {ev.get('onerror_attributes', '?')} onerror "
        f"in the page, {ev.get('javascript_links', '?')} javascript: links, "
        f"CSP script-src 'self' present={ev.get('csp_script_src_self', '?')}, "
        f"{ev.get('csp_violations', '?')} CSP violations; Playwright: {result['status']}"
    )
    assert result["status"] == "passed", result["errors"]
    assert ev["canary_t10_set"] is False
    assert ev["scripts_in_main"] == 0
    assert ev["onerror_attributes"] == 0
    assert ev["javascript_links"] == 0
    assert ev["csp_script_src_self"] is True
