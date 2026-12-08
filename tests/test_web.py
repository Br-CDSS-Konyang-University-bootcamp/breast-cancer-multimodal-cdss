"""web/modules/<id>/ 화면 파일이 web/README.md의 세 가지 규칙을 지키는지."""
import re

import pytest

from server import registry

WEB_MODULES = registry.ROOT / "web" / "modules"


def strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S).strip()


@pytest.mark.parametrize("module_id", registry.ORDER)
def test_panel_files_exist(module_id):
    for name in ("panel.html", "panel.css", "panel.js"):
        assert (WEB_MODULES / module_id / name).is_file(), f"web/modules/{module_id}/{name} 없음"


@pytest.mark.parametrize("module_id", registry.ORDER)
def test_panel_html_is_fragment(module_id):
    html = (WEB_MODULES / module_id / "panel.html").read_text(encoding="utf-8").lower()
    found = re.findall(r"<(html|head|body|script|link|style)\b", html)
    assert not found, f"{module_id}/panel.html에 {found} 태그 (조각 HTML만)"


@pytest.mark.parametrize("module_id", registry.ORDER)
def test_panel_css_is_scoped(module_id):
    css = strip_comments((WEB_MODULES / module_id / "panel.css").read_text(encoding="utf-8"))
    prefix = f'[data-module="{module_id}"]'
    assert css.startswith(prefix), f"{module_id}/panel.css는 {prefix} {{ }}로 시작해야 함"
    # 맨 바깥 블록 하나: 중괄호 깊이가 파일 끝에서만 0으로 돌아와야 한다
    depth, closed_at = 0, None
    for i, ch in enumerate(css):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                closed_at = i
                break
    assert closed_at == len(css) - 1, f"{module_id}/panel.css: {prefix} 블록 밖에 규칙이 있음"


@pytest.mark.parametrize("module_id", registry.ORDER)
def test_panel_js_exports_mount(module_id):
    js = (WEB_MODULES / module_id / "panel.js").read_text(encoding="utf-8")
    assert re.search(r"export\s+(async\s+)?function\s+mount\s*\(", js), f"{module_id}/panel.js에 export function mount 없음"
