"""The page where a user lets an AI assistant order for them. Plain HTML without scripts."""

from __future__ import annotations

import base64
import hashlib
from html import escape

from starlette.responses import HTMLResponse

_STYLE = """
body{margin:0;background:#fafaf9;color:#1c1917;font:16px/1.5 system-ui,sans-serif}
main{box-sizing:border-box;max-width:26rem;margin:8vh auto;padding:1.75rem;background:#fff;
border:1px solid #e7e5e4;border-radius:1rem}
h1{margin:0 0 .75rem;font-size:1.35rem;line-height:1.3}
ul{margin:.5rem 0 1rem;padding-left:1.2rem}
p{margin:.5rem 0}
label{display:block;margin-top:.9rem;font-weight:600}
input{box-sizing:border-box;width:100%;margin-top:.3rem;padding:.65rem .75rem;font:inherit;
border:1px solid #a8a29e;border-radius:.5rem}
button{width:100%;margin-top:1rem;padding:.7rem;font:inherit;font-weight:600;border-radius:.5rem;
border:1px solid #b45309;background:#b0471e;border-color:#b0471e;color:#fff;cursor:pointer}
button.plain{margin-top:.6rem;background:#fff;border-color:#a8a29e;color:#1c1917}
:focus-visible{outline:3px solid #fdba74;outline-offset:2px}
.error{padding:.6rem .75rem;border-radius:.5rem;background:#fff1f2;color:#9f1239}
.small{font-size:.9rem;color:#57534e}
a{color:#9a3412}
"""
_STYLE_HASH = base64.b64encode(hashlib.sha256(_STYLE.encode()).digest()).decode()
_HEADERS = {
    # No form-action: browsers would also apply it to the redirect back to the assistant.
    "Content-Security-Policy": f"default-src 'none'; style-src 'sha256-{_STYLE_HASH}'; "
    "base-uri 'none'; frame-ancestors 'none'",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def sign_in_page(
    *,
    action: str,
    assistant: str,
    returns_to: str,
    web_app: str | None,
    email: str,
    error: str,
    status: int,
) -> HTMLResponse:
    name = escape(assistant)
    problem = f'<p class="error" role="alert">{escape(error)}</p>' if error else ""
    sign_up = (
        f'<p class="small">No account yet? <a href="{escape(web_app)}" target="_blank" '
        'rel="noopener noreferrer">Create one in the Twiggy app</a>, then come back here.</p>'
        if web_app
        else ""
    )
    return _page(
        f"""<h1>Let {name} order from Twiggy for you?</h1>
<p>It will be able to:</p>
<ul><li>search restaurants using your city, diet, allergens and budget</li>
<li>change your cart, and place, track and cancel orders</li></ul>
<p>It cannot see your password or change your profile. It should show you each order and ask before
placing it.</p>
<p class="small">You will return to <strong>{escape(returns_to)}</strong>. Continue only if you
started this from an assistant you trust.</p>
{problem}
<form method="post" action="{escape(action)}">
<label for="email">Email</label>
<input id="email" name="email" type="email" autocomplete="username" required
value="{escape(email)}">
<label for="password">Password</label>
<input id="password" name="password" type="password" autocomplete="current-password" required>
<button name="decision" value="allow">Sign in and allow</button>
<button class="plain" name="decision" value="deny" formnovalidate>Cancel</button>
</form>
{sign_up}""",
        status,
    )


def message_page(message: str) -> HTMLResponse:
    return _page(f"<h1>Twiggy</h1><p>{escape(message)}</p>", 400)


def _page(body: str, status: int) -> HTMLResponse:
    return HTMLResponse(
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>Sign in to Twiggy</title><style>{_STYLE}</style></head>"
        f"<body><main>{body}</main></body></html>",
        status_code=status,
        headers=_HEADERS,
    )
