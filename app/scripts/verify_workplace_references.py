import argparse
import hashlib
import json
import struct
from pathlib import Path

from synthdoc.rendering import TemplateRegistry


PLATFORMS = ('slack', 'microsoft_teams', 'discord')
CAPTURES = ((1440, 900, 'light'), (1280, 800, 'light'), (1280, 800, 'dark'))


def validate_references(root, historical_manifest_sha256=None):
    root = Path(root).resolve()
    manifest_bytes = (root / 'manifest.json').read_bytes()
    if historical_manifest_sha256 is not None:
        assert len(historical_manifest_sha256) == 64 and all(char in '0123456789abcdef' for char in historical_manifest_sha256)
        assert hashlib.sha256(manifest_bytes).hexdigest() == historical_manifest_sha256, 'Historical manifest digest mismatch'
    manifest = json.loads(manifest_bytes)
    versions = {}
    assert manifest['schema_version'] == 1
    assert manifest['synthetic'] is True and manifest['generation'] == 'offline_fixture'
    expected = {(platform, context, width, height, theme) for platform in PLATFORMS
                for context in ('dm', 'channel') for width, height, theme in CAPTURES}
    paths, found, aliases = set(), {}, []
    registry = TemplateRegistry()

    def png(entry):
        path = root / entry['file']
        assert not path.is_symlink() and path.resolve().is_relative_to(root), path
        assert entry['file'] not in paths, entry['file']
        paths.add(entry['file'])
        data = path.read_bytes()
        assert data[:8] == b'\x89PNG\r\n\x1a\n', path
        assert hashlib.sha256(data).hexdigest() == entry['sha256'], path
        return struct.unpack('>II', data[16:24])

    for entry in manifest['references']:
        viewport = entry['viewport']
        assert png(entry) == (viewport['width'], viewport['height']), entry['file']
        assert entry['category'] == 'messaging' and entry['surface'] == 'desktop_app'
        assert entry['fixture_source'] in manifest['fixture_sources']
        route = entry['category'], entry['platform'], entry['surface']
        assert registry.resolve(*route).template_id == entry['template_id']
        current_version = registry.fingerprint(*route)
        if historical_manifest_sha256 is None:
            assert current_version == entry['template_version']
        else:
            saved_version = entry['template_version']
            assert len(saved_version) == 16 and all(char in '0123456789abcdef' for char in saved_version)
            versions[entry['template_id']] = dict(saved=saved_version, current=current_version)
        key = entry['platform'], entry['context'], viewport['width'], viewport['height'], entry['theme']
        if entry['requested_alias']:
            assert entry['requested_alias'] == 'teams'
            assert key == ('microsoft_teams', 'dm', 1280, 800, 'light')
            aliases.append(entry)
        else:
            assert key not in found, key
            found[key] = entry
    assert set(found) == expected, dict(missing=sorted(expected - found.keys()), unexpected=sorted(found.keys() - expected))
    assert len(aliases) == 1
    assert manifest['design_count'] == 3 and manifest['reference_count'] == 19
    counterpart = found[('microsoft_teams', 'dm', 1280, 800, 'light')]
    assert all(aliases[0][key] == counterpart[key] for key in ('sha256', 'template_id', 'template_version'))
    sheets = manifest['contact_sheets']
    assert len(sheets) == 3
    assert {(sheet['viewport']['width'], sheet['viewport']['height'], sheet['theme']) for sheet in sheets} == set(CAPTURES)
    for sheet in sheets:
        width, height = png(sheet)
        assert width > 0 and height > 0 and sheet['references'] == 6
    result = dict(designs=3, canonical_captures=len(found), alias_captures=len(aliases), contact_sheets=len(sheets))
    if historical_manifest_sha256 is not None:
        result.update(verification_mode='pinned_historical', manifest_sha256=historical_manifest_sha256, template_versions=versions)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('root', nargs='?', default='output/workplace-chat-apps')
    parser.add_argument('--historical-manifest-sha256')
    arguments = parser.parse_args()
    print(json.dumps(validate_references(arguments.root, arguments.historical_manifest_sha256), indent=2))
