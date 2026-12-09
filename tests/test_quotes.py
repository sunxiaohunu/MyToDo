"""每日格言词库与按日期选取逻辑的单元测试。"""

from datetime import date

from sticky_tasks.i18n import LANG_EN, LANG_ZH
from sticky_tasks.quotes import load_quotes, pick_quote


def test_quote_lists_are_filled_unique_and_attributed():
    for lang in (LANG_ZH, LANG_EN):
        items = load_quotes(lang)
        assert len(items) >= 20
        for text, _author in items:
            assert text.strip()
        texts = [text for text, _ in items]
        assert len(set(texts)) == len(texts)
    # 英文词库每条都带作者;中文允许省略出处
    assert all(author.strip() for _, author in load_quotes(LANG_EN))


def test_quote_files_skip_heading_and_note_lines():
    assert load_quotes(LANG_ZH)[0] == (
        "生命就是欲望，不是什么意义。欲望是所有生命的主题。", "《舞台春秋》",
    )
    assert load_quotes(LANG_EN)[0] == ("Well begun is half done.", "Aristotle")


def test_english_quote_with_inner_dash_keeps_author_split():
    items = load_quotes(LANG_EN)
    carpe = [q for q in items if q[0].startswith("Carpe diem")][0]
    assert carpe == ("Carpe diem — seize the day.", "Horace")


def test_pick_quote_is_stable_within_the_same_day():
    day = date(2026, 12, 9)
    assert pick_quote(day, LANG_ZH) == pick_quote(day, LANG_ZH)


def test_pick_quote_changes_on_the_next_day():
    assert (pick_quote(date(2026, 12, 9), LANG_ZH)
            != pick_quote(date(2026, 12, 10), LANG_ZH))


def test_pick_quote_unknown_language_falls_back_to_chinese():
    day = date(2026, 12, 9)
    assert pick_quote(day, "xx") == pick_quote(day, LANG_ZH)
