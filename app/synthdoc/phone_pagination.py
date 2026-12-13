from functools import lru_cache


def split_offsets(lines, blocks, height, capture_count=None, limit=24):
    if not lines or height <= 0:
        raise ValueError('Phone content requires visible measured text lines')
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise ValueError('Phone capture limit must be positive')
    if capture_count is not None and (not isinstance(capture_count, int) or isinstance(capture_count, bool) or capture_count < 1):
        raise ValueError('capture_count must be a positive integer')
    lines = sorted(lines, key=lambda item: (item['top'], item['bottom'], item['id']))
    blocks = sorted(blocks, key=lambda item: (item['top'], item['bottom'], item['id']))
    if len({item['id'] for item in lines}) != len(lines) or len({item['id'] for item in blocks}) != len(blocks):
        raise ValueError('Phone measurements contain duplicate IDs')
    block_map = {item['id']: item for item in blocks}
    if any(item['bottom'] <= item['top'] or item['bottom'] - item['top'] > height for item in lines):
        raise ValueError('A required text line exceeds the phone content pane')
    if any(item['bottom'] <= item['top'] for item in blocks) or any(item['block'] not in block_map for item in lines):
        raise ValueError('Phone measurements contain invalid message blocks')
    oversized = {item['id'] for item in blocks if item['bottom'] - item['top'] > height + .1}
    required_spans = [(item['top'], item['bottom']) for item in blocks if item['id'] not in oversized]
    required_spans += [(item['top'], item['bottom']) for item in lines if item['block'] in oversized]
    union = 0.0
    right = float('-inf')
    for top, bottom in sorted(required_spans):
        union += max(0, bottom - max(top, right))
        right = max(right, bottom)
    lower_bound = int((union - .1) // height) + 1 if union > .1 else 1
    if lower_bound > limit and len(required_spans) > 100:
        raise ValueError(f'Phone capture limit {limit} is below required coverage of at least {lower_bound} captures')
    candidates = sorted({0.0, *(round(max(0, item['top']), 3) for item in lines),
                         *(round(max(0, item['top']), 3) for item in blocks)})
    semantic = {round(max(0, item['top']), 3) for item in blocks}
    units = [(item['top'], 'block', item['id']) for item in blocks if item['id'] not in oversized]
    units += [(item['top'], 'line', item['id']) for item in lines if item['block'] in oversized]
    units.sort(key=lambda item: (item[0], item[1], item[2]))
    required = (1 << len(units)) - 1
    visible_lines = []
    visible_blocks = []
    coverage = []
    for offset in candidates:
        full = {item['id'] for item in blocks if item['top'] >= offset - .1 and item['bottom'] <= offset + height + .1}
        shown = {item['id'] for item in lines if
                 (item['block'] in full or item['block'] in oversized) and
                 item['top'] >= offset - .1 and item['bottom'] <= offset + height + .1}
        visible_blocks.append(full)
        visible_lines.append(shown)
        coverage.append(sum(1 << index for index, unit in enumerate(units)
                            if unit[2] in (full if unit[1] == 'block' else shown)))

    def first_missing(mask):
        return next((unit[0] for index, unit in enumerate(units) if not mask & (1 << index)), None)

    def successors(index, mask):
        first = first_missing(mask)
        if first is None:
            return []
        result = []
        for target in range(index + 1, len(candidates)):
            if candidates[target] > first + .1:
                break
            overlap = max(0, candidates[index] + height - candidates[target])
            crossing = any(item['id'] in oversized and item['top'] < candidates[index] + height - .1
                           and item['bottom'] > candidates[target] + .1 for item in blocks)
            if crossing and overlap > height * .15 + .1:
                continue
            if coverage[target] & ~mask:
                result.append(target)
        return result

    start = 0
    if not coverage[start]:
        start = next((index for index, mask in enumerate(coverage) if mask), -1)
        if start < 0:
            raise ValueError('Phone content has no useful complete message or line position')
    chosen = [start]
    mask = coverage[start]
    while mask != required:
        options = successors(chosen[-1], mask)
        if not options:
            raise ValueError('Phone text cannot be covered at complete message or line boundaries')
        target = options[-1]
        chosen.append(target)
        mask |= coverage[target]
    minimum = len(chosen)
    if minimum > limit:
        raise ValueError(f'Phone capture limit {limit} is below required coverage minimum {minimum}')
    if capture_count is not None:
        if capture_count < minimum or capture_count > limit:
            raise ValueError(f'capture_count must be between coverage minimum {minimum} and configured limit {limit}')
        if capture_count != minimum:
            states = 0
            @lru_cache(maxsize=None)
            def search(index, covered, remaining):
                nonlocal states
                states += 1
                if states > 20000:
                    raise ValueError('Phone pagination search limit 20000 states exceeded for capture_count')
                if remaining == 0:
                    return () if covered == required else None
                if covered == required:
                    return None
                options = successors(index, covered)
                options.sort(key=lambda item: (candidates[item] in semantic, candidates[item]), reverse=True)
                for target in options:
                    result = search(target, covered | coverage[target], remaining - 1)
                    if result is not None:
                        return (target, *result)
                return None

            rest = search(start, coverage[start], capture_count - 1)
            if rest is None:
                raise ValueError('capture_count exceeds the finite useful advancing page positions')
            chosen = [start, *rest]
    if len(chosen) > 1:
        prior = 0
        for index in chosen[:-1]:
            prior |= coverage[index]
        tail = [index for index in successors(chosen[-2], prior) if prior | coverage[index] == required]
        last_bottom = max(item['bottom'] for item in blocks)
        complete_tail = [index for index in tail if candidates[index] + height >= last_bottom]
        clear_tail = [index for index in complete_tail if candidates[index] + height >= last_bottom + 14]
        tail = clear_tail or complete_tail or tail
        if tail:
            chosen[-1] = min(tail, key=lambda index: candidates[index])
    return [dict(offset=candidates[index],
                 line_ids=[item['id'] for item in lines if item['id'] in visible_lines[index]],
                 block_ids=[item['id'] for item in blocks if item['id'] in visible_blocks[index]],
                 first_content_id=next(item['block'] for item in lines if item['id'] in visible_lines[index]),
                 last_content_id=next(item['block'] for item in reversed(lines) if item['id'] in visible_lines[index]),
                 overlap=0 if position == 0 else max(0, candidates[chosen[position - 1]] + height - candidates[index]))
            for position, index in enumerate(chosen)]


def iphone_peek_offsets(lines, blocks, height, capture_count=None, limit=24):
    baseline = split_offsets(lines, blocks, height, limit=limit)
    if len(baseline) == 1:
        return split_offsets(lines, blocks, height, capture_count, limit)
    if capture_count is not None and (isinstance(capture_count, bool) or not isinstance(capture_count, int) or not 1 <= capture_count <= limit):
        raise ValueError('capture_count must be positive and within the configured capture limit')
    ordered = sorted(blocks, key=lambda item: (item['top'], item['id']))
    messages = [item for item in ordered if item['id'].startswith('message-')]
    if len(messages) < 2:
        return split_offsets(lines, blocks, height, capture_count, limit)
    oversized = {item['id'] for item in ordered if item['bottom'] - item['top'] > height + .1}
    units = [(item['id'], item['top'], item['bottom'], 'block') for item in ordered if item['id'] not in oversized]
    units += [(item['id'], item['top'], item['bottom'], 'line') for item in lines if item['block'] in oversized]
    units.sort(key=lambda item: (item[1], item[2], item[0]))
    required = (1 << len(units)) - 1

    def peek_at(offset):
        return next((item for item in messages if item['top'] >= offset - .1 and
                     6 <= offset + height - item['top'] and item['bottom'] > offset + height + .1 and
                     any(prior['bottom'] <= item['top'] + .1 and prior['top'] >= offset - .1 for prior in messages if prior['id'] != item['id'])), None)

    def continuation(offset):
        return any(item['id'] in oversized and item['top'] <= offset + .1 and item['bottom'] > offset + height + .1 for item in messages)

    def admissible(plan):
        for current, following in zip(plan, plan[1:]):
            peek = peek_at(current['offset'])
            if peek is None:
                if not continuation(current['offset']):
                    return False
            elif not (following['offset'] < peek['bottom'] and following['offset'] + height > peek['top']):
                return False
        return True

    if capture_count in (None, len(baseline)) and admissible(baseline):
        return baseline
    candidates = sorted({0.0, *(entry['offset'] for entry in baseline),
                         *(round(max(0, item['top']), 3) for item in lines),
                         *(round(max(0, item['top']), 3) for item in ordered),
                         *(round(max(0, item['bottom'] - height), 3) for item in ordered),
                         *(round(max(0, item['top'] + 6 - height), 3) for item in messages)})
    coverage = [sum(1 << index for index, (_, top, bottom, _) in enumerate(units)
                    if top >= offset - .1 and bottom <= offset + height + .1) for offset in candidates]
    peeks = [peek_at(offset) for offset in candidates]
    first_top = units[0][1]
    starts = [index for index, offset in enumerate(candidates) if offset <= first_top + .001 and coverage[index]]
    starts.sort(key=lambda index: (candidates[index] == 0, candidates[index]), reverse=True)
    states = 0

    @lru_cache(maxsize=None)
    def search(index, mask, remaining):
        nonlocal states
        states += 1
        if states > 20000:
            raise ValueError('iPhone bubble peek pagination search limit 20000 states exceeded')
        if remaining == 0:
            return () if mask == required else None
        if mask == required or peeks[index] is None and not continuation(candidates[index]):
            return None
        missing_top = next(unit[1] for number, unit in enumerate(units) if not mask & (1 << number))
        options = []
        for target in range(index + 1, len(candidates)):
            offset = candidates[target]
            if offset > missing_top + .1:
                break
            if not coverage[target] & ~mask:
                continue
            peek = peeks[index]
            if peek is not None and not (offset < peek['bottom'] and offset + height > peek['top']):
                continue
            overlap = max(0, candidates[index] + height - offset)
            if overlap > height * .15 + .1 and any(item['id'] in oversized and item['top'] < candidates[index] + height - .1 and item['bottom'] > offset + .1 for item in ordered):
                continue
            options.append(target)
        options.sort(key=lambda target: (candidates[target] in {item['offset'] for item in baseline}, candidates[target]), reverse=True)
        for target in options:
            rest = search(target, mask | coverage[target], remaining - 1)
            if rest is not None:
                return (target, *rest)
        return None

    chosen = None
    for count in [capture_count] if capture_count is not None else range(len(baseline), limit + 1):
        for start in starts:
            rest = search(start, coverage[start], count - 1)
            if rest is not None:
                chosen = (start, *rest)
                break
        if chosen is not None:
            break
    if chosen is None:
        raise ValueError('capture_count and native iPhone geometry cannot provide useful captures with a visible next-bubble peek and complete coverage; revise message wrapping or the requested capture count/limit')
    result = []
    for position, index in enumerate(chosen):
        offset = candidates[index]
        full = {item['id'] for item in ordered if item['top'] >= offset - .1 and item['bottom'] <= offset + height + .1}
        shown = [item for item in lines if (item['block'] in full or item['block'] in oversized) and item['top'] >= offset - .1 and item['bottom'] <= offset + height + .1]
        result.append(dict(offset=offset, line_ids=[item['id'] for item in shown], block_ids=sorted(full),
                           first_content_id=shown[0]['block'], last_content_id=shown[-1]['block'],
                           overlap=0 if position == 0 else max(0, candidates[chosen[position - 1]] + height - offset)))
    return result
