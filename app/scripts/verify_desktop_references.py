import argparse
import hashlib
import json
import struct
from pathlib import Path

from synthdoc.contracts import DESKTOP_PLATFORMS
from synthdoc.rendering import TemplateRegistry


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
    expected = {(category, platform, surface, width, height, theme)
                for (category, surface), platforms in DESKTOP_PLATFORMS.items() for platform in platforms
                if platform not in {'slack', 'microsoft_teams'}
                for width, height, theme in [(1440, 900, 'light'), (1280, 800, 'light'), (1280, 800, 'dark')]}
    if historical_manifest_sha256 is not None:
        historical_routes = {(entry['category'], entry['platform'], entry['surface']) for entry in manifest['references'] if not entry['requested_alias']}
        expected = {(*route, width, height, theme) for route in historical_routes
                    for width, height, theme in [(1440, 900, 'light'), (1280, 800, 'light'), (1280, 800, 'dark')]}
    found, aliases, paths = set(), [], set()
    registry = TemplateRegistry()
    for entry in manifest['references']:
        path = root / entry['file']
        assert not path.is_symlink() and path.resolve().is_relative_to(root), path
        assert entry['file'] not in paths, entry['file']
        paths.add(entry['file'])
        data = path.read_bytes()
        assert data[:8] == b'\x89PNG\r\n\x1a\n', path
        assert hashlib.sha256(data).hexdigest() == entry['sha256'], path
        viewport = entry['viewport']
        assert struct.unpack('>II', data[16:24]) == (viewport['width'], viewport['height']), path
        route = entry['category'], entry['platform'], entry['surface']
        assert registry.resolve(*route).template_id == entry['template_id'], path
        current_version = registry.fingerprint(*route)
        if historical_manifest_sha256 is None:
            assert current_version == entry['template_version']
        else:
            saved_version = entry['template_version']
            assert len(saved_version) == 16 and all(char in '0123456789abcdef' for char in saved_version)
            versions[entry['template_id']] = dict(saved=saved_version, current=current_version)
        assert entry['fixture_source'], path
        assert entry['fixture_source'] in manifest['fixture_sources'], path
        key = (*route, viewport['width'], viewport['height'], entry['theme'])
        if entry['requested_alias']:
            assert entry['requested_alias'] == 'hotmail' and route == ('email', 'outlook', 'desktop_web'), entry
            aliases.append(entry)
        else:
            assert key not in found, key
            found.add(key)
    assert found == expected, dict(missing=sorted(expected - found), unexpected=sorted(found - expected))
    assert len(aliases) == 1
    assert manifest['design_count'] == len(expected) // 3 and manifest['reference_count'] == len(found) + len(aliases)
    alias = aliases[0]
    counterpart = next(entry for entry in manifest['references'] if not entry['requested_alias'] and
                       all(entry[key] == alias[key] for key in ['category', 'platform', 'surface', 'viewport', 'theme']))
    assert all(alias[key] == counterpart[key] for key in ['sha256', 'template_id', 'template_version'])
    sheets = manifest['contact_sheets']
    assert len(sheets) == 3
    assert {(sheet['viewport']['width'], sheet['viewport']['height'], sheet['theme']) for sheet in sheets} == {
        (1440, 900, 'light'), (1280, 800, 'light'), (1280, 800, 'dark')}
    for sheet in sheets:
        path = root / sheet['file']
        assert not path.is_symlink() and path.resolve().is_relative_to(root), path
        assert hashlib.sha256(path.read_bytes()).hexdigest() == sheet['sha256'], path
        assert sheet['references'] == len(expected) // 3, path
    result = dict(designs=len(expected) // 3, canonical_captures=len(found), alias_captures=len(aliases), contact_sheets=len(sheets))
    if historical_manifest_sha256 is not None:
        result.update(verification_mode='pinned_historical', manifest_sha256=historical_manifest_sha256, template_versions=versions)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('root', nargs='?', default='output/desktop-surfaces')
    parser.add_argument('--historical-manifest-sha256')
    arguments = parser.parse_args()
    print(json.dumps(validate_references(arguments.root, arguments.historical_manifest_sha256), indent=2))
