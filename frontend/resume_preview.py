"""HTML preview of the tailored resume, close to the generated file.

All resume text is escaped. Lines changed by the AI are highlighted so
the user can see exactly what they are approving.
"""

import html
import re

ARABIC_LETTER = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿ]")
LATIN_LETTER = re.compile(r"[A-Za-z]")

CHANGED_STYLE = "background: #e6f4ea; border-radius: 3px; padding: 0 2px"


def _all_text(resume: dict) -> str:
    parts = [resume["name"], resume.get("headline", "")]
    parts += resume.get("contact", [])

    for section in resume.get("sections", []):
        parts += [section["heading"], section.get("text", "")]
        parts += section.get("items", [])
        for entry in section.get("entries", []):
            parts += [entry.get("title", ""), entry.get("organization", "")]
            parts += entry.get("bullets", [])

    return " ".join(parts)


def is_rtl(resume: dict) -> bool:
    text = _all_text(resume)
    return len(ARABIC_LETTER.findall(text)) > len(LATIN_LETTER.findall(text))


def _line(text: str, changed: set[str]) -> str:
    escaped = html.escape(text)

    if text.strip() in changed:
        return f'<span style="{CHANGED_STYLE}">{escaped}</span>'

    return escaped


def preview_html(resume: dict, improvements: list[dict]) -> str:

    rtl = is_rtl(resume)
    align = "right" if rtl else "left"
    comma = "، " if rtl else ", "
    changed = {item["suggested"].lstrip("•-*· ").strip()
               for item in improvements}

    parts = [
        f'<div style="text-align:center"><b style="font-size:1.4em">'
        f'{html.escape(resume["name"])}</b>'
    ]

    if resume.get("headline"):
        parts.append(f'<br>{html.escape(resume["headline"])}')

    if resume.get("contact"):
        contact = " | ".join(html.escape(item) for item in resume["contact"])
        parts.append(f'<br><small style="color:#555">{contact}</small>')

    parts.append("</div>")

    for section in resume.get("sections", []):

        if section["heading"]:
            heading = section["heading"] if rtl else section["heading"].upper()
            parts.append(
                f'<div style="font-weight:bold; margin-top:12px; '
                f'border-bottom:1px solid #999">{html.escape(heading)}</div>'
            )

        if section["kind"] == "paragraph":
            parts.append(f'<div>{_line(section.get("text", ""), changed)}</div>')

        elif section["kind"] == "list":
            items = comma.join(html.escape(item) for item in section["items"])
            parts.append(f"<div>{items}</div>")

        else:
            for entry in section.get("entries", []):
                title = entry.get("title") or entry.get("organization", "")
                dates = entry.get("dates", "")
                parts.append(
                    f'<div style="margin-top:6px"><b>{html.escape(title)}</b>'
                    + (f' <span style="color:#555">| {html.escape(dates)}'
                       f'</span>' if dates else "")
                    + "</div>"
                )

                subtitle = [entry.get("location", "")] if not entry.get(
                    "title") else [entry.get("organization", ""),
                                   entry.get("location", "")]
                subtitle = comma.join(part for part in subtitle if part)

                if subtitle:
                    parts.append(f"<div><i>{html.escape(subtitle)}</i></div>")

                bullets = "".join(f"<li>{_line(bullet, changed)}</li>"
                                  for bullet in entry.get("bullets", []))
                if bullets:
                    parts.append(f'<ul style="margin:0">{bullets}</ul>')

    body = "\n".join(parts)
    direction = "rtl" if rtl else "ltr"

    return (f'<div dir="{direction}" style="text-align:{align}; '
            f'font-size:0.9em; line-height:1.4">{body}</div>')
