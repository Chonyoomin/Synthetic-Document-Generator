import pytest

from synthdoc.phone_pagination import split_offsets


def measured(blocks, line_tops):
    return ([dict(id=f'{block}:{index}', block=block, top=top, bottom=top + 12)
             for block, tops in line_tops.items() for index, top in enumerate(tops)],
            [dict(id=block, top=top, bottom=bottom) for block, top, bottom in blocks])


def test_fitting_messages_are_covered_whole_and_partial_text_is_excluded():
    lines, blocks = measured([('first', 0, 80), ('second', 80, 180), ('third', 180, 230)],
                             {'first': [15], 'second': [100, 140], 'third': [185, 205]})
    pages = split_offsets(lines, blocks, 200)
    assert len(pages) == 2
    assert pages[0]['block_ids'] == ['first', 'second']
    assert pages[0]['line_ids'] == ['first:0', 'second:0', 'second:1']
    assert 'third' in pages[1]['block_ids']
    assert {'third:0', 'third:1'} <= set(pages[1]['line_ids'])
    assert [page['offset'] for page in pages] == sorted({page['offset'] for page in pages})


def test_fitting_message_requires_full_capture_even_when_all_text_would_fit():
    lines, blocks = measured([('first', 0, 90), ('second', 100, 210)],
                             {'first': [20], 'second': [120, 160]})
    pages = split_offsets(lines, blocks, 200)
    assert len(pages) == 2
    assert pages[0]['line_ids'] == ['first:0']
    assert pages[1]['block_ids'] == ['second']
    assert set(pages[1]['line_ids']) == {'second:0', 'second:1'}


def test_oversized_message_uses_complete_lines_without_dropping_any():
    lines, blocks = measured([('long', 0, 510)], {'long': list(range(10, 500, 35))})
    pages = split_offsets(lines, blocks, 200)
    assert len(pages) > 1
    assert all('long' not in page['block_ids'] for page in pages)
    assert {line['id'] for line in lines} == {line_id for page in pages for line_id in page['line_ids']}
    assert all(page['line_ids'] for page in pages)
    assert pages == split_offsets(lines, blocks, 200)


def test_explicit_count_is_exact_useful_and_bounded_by_coverage():
    lines, blocks = measured([(str(index), index * 100, index * 100 + 90) for index in range(5)],
                             {str(index): [index * 100 + 15] for index in range(5)})
    minimum = split_offsets(lines, blocks, 200)
    exact = split_offsets(lines, blocks, 200, capture_count=len(minimum) + 1)
    assert len(minimum) == 3
    assert len(exact) == 4
    seen = set()
    for page in exact:
        current = set(page['block_ids'])
        assert current - seen
        seen |= current
    assert seen == {str(index) for index in range(5)}
    with pytest.raises(ValueError, match='coverage minimum 3'):
        split_offsets(lines, blocks, 200, capture_count=2)
    with pytest.raises(ValueError, match='useful advancing'):
        split_offsets(lines, blocks, 200, capture_count=6)
    with pytest.raises(ValueError, match='capture limit 2.*required coverage minimum 3'):
        split_offsets(lines, blocks, 200, limit=2)


def test_bad_measurements_and_counts_fail_before_page_selection():
    lines, blocks = measured([('a', 0, 100)], {'a': [10]})
    with pytest.raises(ValueError, match='positive integer'):
        split_offsets(lines, blocks, 200, capture_count=0)
    with pytest.raises(ValueError, match='positive'):
        split_offsets(lines, blocks, 200, limit=0)
    with pytest.raises(ValueError, match='duplicate IDs'):
        split_offsets(lines + lines, blocks, 200)
    with pytest.raises(ValueError, match='invalid message blocks'):
        split_offsets([dict(id='x', block='missing', top=10, bottom=20)], blocks, 200)


def test_large_chat_reports_coverage_limit_before_candidate_search():
    lines, blocks = measured([(str(index), index * 60, index * 60 + 50) for index in range(10000)],
                             {str(index): [index * 60 + 10] for index in range(10000)})
    with pytest.raises(ValueError, match='limit 24.*at least 625 captures'):
        split_offsets(lines, blocks, 800, limit=24)
