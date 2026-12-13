import re

import pytest

from synthdoc.handles import generate_handle, validate_handle


def test_explicit_handle_normalizes_once_and_rejects_unsafe_forms():
    assert validate_handle('@QuietMoss7') == 'quietmoss7'
    assert validate_handle('MOSS_7') == 'moss_7'
    for value in ('@@quietmoss', 'ab', 'a' * 25, '_quietmoss', 'quietmoss_',
                  'quiet__moss', '7quietmoss', 'moss123', 'moss.fern',
                  'móssfern', 'admin', 'official_moss', 'quietofficial',
                  'contributor_1', 'person_000001', 'openaiuser', 'reddithelp'):
        with pytest.raises(ValueError):
            validate_handle(value)


def test_generator_is_deterministic_varied_and_digit_free():
    used = set()
    generated = []
    for index in range(1, 101):
        result = generate_handle(f'PERSON_{index:06d}', 'series-7', used)
        assert result == generate_handle(f'PERSON_{index:06d}', 'series-7', used)
        assert result['handle_recipe_version'] == 1
        assert result['handle_seed'] == 'series-7'
        assert re.fullmatch(r'[a-z]+(?:_[a-z]+)?', result['handle'])
        assert result['handle'].count('_') <= 1
        used.add(result['handle'])
        generated.append(result)
    assert len(used) == 100
    assert len({item['handle_family'] for item in generated}) == 4
    assert len({item['handle_family'] for item in generated[:4]}) >= 2
    assert any('_' in item['handle'] for item in generated[:4])
    assert any('_' not in item['handle'] for item in generated[:4])


def test_collision_retries_lexically_without_mutating_pool():
    first = generate_handle('PERSON_000001', 'series-7', set())
    occupied = {first['handle']}
    second = generate_handle('PERSON_000001', 'series-7', occupied)
    assert second['handle'] != first['handle']
    assert second['handle_family'] == first['handle_family']
    assert occupied == {first['handle']}
    assert not any(character.isdigit() for character in second['handle'])
    with pytest.raises(ValueError, match='unique handle'):
        generate_handle('PERSON_000001', 'series-7', occupied, attempt_limit=1)


def test_bad_identity_seed_and_limit_fail_clearly():
    for args in [('PERSON_BAD', 'seed', set(), 64), ('PERSON_000001', '', set(), 64),
                 ('PERSON_000001', 'seed', set(), 0), ('PERSON_000001', 'seed', [], 64)]:
        with pytest.raises(ValueError):
            generate_handle(*args)
