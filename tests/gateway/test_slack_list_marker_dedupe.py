"""Slack list blocks must not be appended a second time.

Flat ``event.text`` keeps the list markers the client typed (``- ``, ``* ``, indented ``◦ ``,
``1) ``) and autolinks phone numbers (``<tel:…|…>``), while the ``rich_text`` block keeps plain
text that :func:`_extract_text_from_slack_blocks` renders as ``• `` / ``N. `` lines. When the two
forms failed to compare equal the whole list was appended again, and the agent told the user
their request "lists the same items twice".
"""

import pytest

from plugins.platforms.slack.adapter import (
    _extract_additional_text_from_slack_blocks,
    _extract_text_from_slack_blocks,
)


def _section(text: str) -> dict:
    return {"type": "rich_text_section", "elements": [{"type": "text", "text": text}]}


def _list(*items: str, style: str = "bullet", indent: int = 0) -> dict:
    return {"type": "rich_text_list", "style": style, "indent": indent,
            "elements": [_section(item) for item in items]}


def _blocks(*elements: dict) -> list:
    return [{"type": "rich_text", "elements": list(elements)}]


@pytest.mark.parametrize(
    ("flat_text", "element"),
    [
        ("출고 요청\n- 닥터넛츠 1박스\n- 스푼 2개\n주소 서울",
         _list("닥터넛츠 1박스", "스푼 2개")),
        ("출고 요청\n* 닥터넛츠 1박스\n* 스푼 2개\n주소 서울",
         _list("닥터넛츠 1박스", "스푼 2개")),
        ("출고 요청\n    ◦ 닥터넛츠 1박스\n    ◦ 스푼 2개\n주소 서울",
         _list("닥터넛츠 1박스", "스푼 2개", indent=1)),
        ("출고 요청\n1) 닥터넛츠 1박스\n2) 스푼 2개\n주소 서울",
         _list("닥터넛츠 1박스", "스푼 2개", style="ordered")),
        # Already-matching shapes keep working.
        ("출고 요청\n• 닥터넛츠 1박스\n• 스푼 2개\n주소 서울",
         _list("닥터넛츠 1박스", "스푼 2개")),
        ("출고 요청\n1. 닥터넛츠 1박스\n2. 스푼 2개\n주소 서울",
         _list("닥터넛츠 1박스", "스푼 2개", style="ordered")),
    ],
)
def test_list_with_different_marker_is_not_appended(flat_text, element):
    blocks = _blocks(_section("출고 요청\n"), element, _section("주소 서울"))
    assert _extract_additional_text_from_slack_blocks(blocks, flat_text) == ""


def test_autolinked_phone_in_list_is_not_appended():
    """Slack autolinks a phone number in flat text only; the block keeps plain text."""
    flat_text = ("*무상출고 건*\n\n• 고객명 : 홍길동\n• 연락처 : <tel:010-1234-5678|010-1234-5678>\n"
                 "• 수량 : 1개\n12/17 2차 발주 필요")
    blocks = _blocks(
        {"type": "rich_text_section", "elements": [
            {"type": "text", "text": "무상출고 건", "style": {"bold": True}},
            {"type": "text", "text": "\n\n"}]},
        _list("고객명 : 홍길동", "연락처 : 010-1234-5678", "수량 : 1개"),
        _section("12/17 2차 발주 필요"),
    )
    assert _extract_additional_text_from_slack_blocks(blocks, flat_text) == ""


def test_autolink_rendered_from_a_link_element_still_dedupes():
    flat_text = "• 메일 : <mailto:a@example.com|a@example.com>"
    blocks = _blocks({"type": "rich_text_list", "style": "bullet", "elements": [
        {"type": "rich_text_section", "elements": [
            {"type": "text", "text": "메일 : "},
            {"type": "link", "url": "mailto:a@example.com", "text": "a@example.com"}]}]})
    assert _extract_additional_text_from_slack_blocks(blocks, flat_text) == ""


def test_list_missing_from_flat_text_is_still_appended():
    """A list the flat text does not contain (different items) is real extra content."""
    flat_text = "출고 요청\n- 닥터넛츠 1박스\n주소 서울"
    element = _list("콤부차 3병", "텀블러 1개")
    blocks = _blocks(_section("출고 요청\n"), element, _section("주소 서울"))
    assert _extract_additional_text_from_slack_blocks(blocks, flat_text) == "• 콤부차 3병\n• 텀블러 1개"


def test_rendering_itself_keeps_bullets():
    blocks = _blocks(_list("a", "b"), _list("c", style="ordered"))
    assert _extract_text_from_slack_blocks(blocks) == "• a\n• b\n1. c"
