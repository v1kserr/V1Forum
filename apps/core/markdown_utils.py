from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.token import STANDARD_TYPES
from pygments.util import ClassNotFound
import markdown as md
import nh3

ALLOWED_TAGS = {
    "p", "br", "hr",
    "h1", "h2", "h3", "h4", "h5", "h6",
    "ul", "ol", "li",
    "blockquote", "pre", "code", "span", "div",
    "strong", "b", "em", "i", "del", "s",
    "table", "thead", "tbody", "tr", "th", "td",
    "a",
}

ALLOWED_ATTRIBUTES = {
    "a": {"href", "title"},
}

PYGMENTS_TOKEN_CLASSES = {cls for cls in STANDARD_TYPES.values() if cls}
ALLOWED_CLASSES = {
    "div": {"codehilite"},
    "span": PYGMENTS_TOKEN_CLASSES,
    "code": {
        "language-python", "language-javascript", "language-typescript",
        "language-bash", "language-sql", "language-html", "language-css",
        "language-json", "language-yaml", "language-go", "language-rust",
        "language-cpp", "language-c", "language-java", "language-plaintext",
    },
}

ALLOWED_CODE_LANGUAGES = (
    ("plaintext", "Plain Text"),
    ("python", "Python"),
    ("javascript", "JavaScript"),
    ("typescript", "TypeScript"),
    ("bash", "Bash / Shell"),
    ("sql", "SQL"),
    ("html", "HTML"),
    ("css", "CSS"),
    ("json", "JSON"),
    ("yaml", "YAML"),
    ("go", "Go"),
    ("rust", "Rust"),
    ("cpp", "C++"),
    ("c", "C"),
    ("java", "Java"),
)
ALLOWED_LANGUAGE_KEYS = {lang for lang, _ in ALLOWED_CODE_LANGUAGES}


def sanitize_html(raw_html: str) -> str:
    """Strictly sanitizes HTML against XSS using nh3 allowlists."""
    return nh3.clean(
        raw_html,
        tags=ALLOWED_TAGS,
        clean_content_tags={"script", "style", "iframe", "object", "embed"},
        attributes=ALLOWED_ATTRIBUTES,
        allowed_classes=ALLOWED_CLASSES,
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer nofollow",
        strip_comments=True,
    )


def render_safe_markdown(text: str) -> str:
    """Renders Markdown to strictly sanitized HTML with Pygments syntax highlighting."""
    if not text:
        return ""
    html = md.markdown(
        text,
        extensions=["fenced_code", "codehilite", "tables", "sane_lists"],
        extension_configs={
            "codehilite": {
                "css_class": "codehilite",
                "guess_lang": False,
                "linenums": False,
            }
        },
    )
    return sanitize_html(html)


def highlight_code_snippet(code: str, language: str = "plaintext") -> str:
    """Highlights a chat/inline code snippet safely on the server."""
    safe_lang = language if language in ALLOWED_LANGUAGE_KEYS else "plaintext"
    try:
        lexer = get_lexer_by_name(safe_lang, stripall=False)
    except ClassNotFound:
        lexer = get_lexer_by_name("text", stripall=False)
    formatter = HtmlFormatter(cssclass="codehilite", wrapcode=True)
    raw_html = highlight(code, lexer, formatter)
    return sanitize_html(raw_html)
