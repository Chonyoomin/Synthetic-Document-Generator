import json
import os
import stat
import time

import pytest

from synthdoc.avatar_stage import (
    AvatarLease, TrustedAvatars, avatar_plan, cleanup_lease, recover_stale_avatars,
    reject_model_images,
)
from synthdoc.rendering import _safe_html


def source():
    people = [
        dict(identity_id='PERSON_000001', name='Luma Vey', username='luma_vey'),
        dict(identity_id='PERSON_000002', name='Orin Pell', username='orin_pell'),
        dict(identity_id='PERSON_000003', name='Sera Vale', username='sera_vale'),
    ]
    return dict(identity=people[0], identities=people, title='Archive arrangements',
                messages=[
                    dict(message_id='a', sender=people[1]['identity_id'], text='First', timestamp='2026-01-01T12:00:00'),
                    dict(message_id='b', sender=people[1]['identity_id'], text='Second', timestamp='2026-01-01T12:01:00'),
                    dict(message_id='c', sender=people[2]['identity_id'], text='Third', timestamp='2026-01-01T12:02:00'),
                ])


def test_plan_uses_visible_placements_and_stable_identity_recipes():
    content = source()
    first = avatar_plan(content, 'messaging', 'discord', chat_id='case-7')
    second = avatar_plan(content, 'messaging', 'discord', chat_id='case-7')
    assert first == second
    assert set(first['placements']) == {'header', 'message:a', 'message:c'}
    assert first['assets'][first['placements']['header']]['kind'] == 'group'
    assert first['assets'][first['placements']['message:a']]['identity_id'] == 'PERSON_000002'
    assert first['assets'][first['placements']['message:c']]['identity_id'] == 'PERSON_000003'
    assert all(recipe['style_id'] == 'illustration-v1' for recipe in first['assets'].values() if recipe['kind'] == 'identity')
    changed = avatar_plan(content, 'messaging', 'discord', style='abstract', chat_id='case-7')
    assert changed['placements']['message:a'] != first['placements']['message:a']
    assert changed['placements']['header'] == first['placements']['header']


def test_lease_normalizes_assets_restricts_files_and_removes_bytes(tmp_path):
    root = tmp_path / 'avatar-work'
    plan = avatar_plan(source(), 'messaging', 'discord', chat_id='case-7')
    lease = AvatarLease(root, 'job-7', 'artifact-2')
    bundle = lease.generate(plan)
    path = lease.path
    assert stat.S_IMODE(root.stat().st_mode) == 0o700
    assert stat.S_IMODE(path.stat().st_mode) == 0o700
    assert stat.S_IMODE((path / 'lease.json').stat().st_mode) == 0o600
    assert stat.S_IMODE((path / 'active.lock').stat().st_mode) == 0o600
    assert all(stat.S_IMODE((path / f'{key}.png').stat().st_mode) == 0o600 for key in plan['assets'])
    assert all((path / f'{key}.png').read_bytes() == item['bytes'] for key, item in bundle._images.items())
    assert all(item['width'] <= 256 and item['height'] <= 256 for item in bundle.metadata()['assets'])
    header = bundle.context()['header']
    bundle.check_image(dict(src=header['src'], **{
        'data-avatar-key': header['key'], 'data-avatar-placement': 'header',
        'data-avatar-identity': header['identity_id'],
    }))
    for changed in ({'src': 'https://example.com/a.png'}, {'data-avatar-placement': 'message:a'},
                    {'data-avatar-identity': 'PERSON_999999'}):
        attributes = dict(src=header['src'], **{
            'data-avatar-key': header['key'], 'data-avatar-placement': 'header',
            'data-avatar-identity': header['identity_id'],
        })
        attributes.update(changed)
        with pytest.raises(ValueError, match='trusted'):
            bundle.check_image(attributes)
    lease.close()
    assert not path.exists()
    assert bundle._images == {} and bundle._uris == {}


def test_recovery_skips_live_lease_and_removes_only_stale_owned_lease(tmp_path):
    root = tmp_path / 'avatar-work'
    live = AvatarLease(root, 'job-live', 'artifact-live')
    marker = live.path / 'lease.json'
    data = json.loads(marker.read_text())
    data['created_at'] = time.time() - 3600
    marker.write_text(json.dumps(data))
    now = time.time()
    assert recover_stale_avatars(root, now=now) == []
    assert live.path.exists()
    stale = AvatarLease(root, 'job-stale', 'artifact-stale')
    marker = stale.path / 'lease.json'
    data = json.loads(marker.read_text())
    data['created_at'] = now - 3600
    marker.write_text(json.dumps(data))
    os.close(stale.lock)
    assert recover_stale_avatars(root, now=now) == [stale.lease_id]
    assert not stale.path.exists()
    assert live.path.exists()
    live.close()


def test_untrusted_images_and_unsafe_lease_entries_are_rejected(tmp_path):
    with pytest.raises(ValueError, match='trusted'):
        TrustedAvatars(object(), {'assets': {}, 'placements': {}}, {})
    for value in ({'nested': {'avatar_url': 'https://example.com/a.png'}},
                  {'message': '<img src="data:image/png;base64,abc">'},
                  {'message': 'url(https://example.com/a.png)'},
                  {'content': b'raw-pixels'}):
        with pytest.raises(ValueError):
            reject_model_images(value)
    lease = AvatarLease(tmp_path / 'avatar-work', 'job-7', 'artifact-2')
    (lease.path / 'unexpected.txt').write_text('outside allowlist')
    with pytest.raises(ValueError, match='Unsafe file'):
        cleanup_lease(lease.root, lease.lease_id)
    (lease.path / 'unexpected.txt').unlink()
    lease.close()


def test_generator_bytes_must_pass_normalization_before_lease_storage(tmp_path):
    lease = AvatarLease(tmp_path / 'avatar-work', 'job-7', 'artifact-2')
    plan = avatar_plan(source(), 'messaging', 'discord', chat_id='case-7')
    with pytest.raises(ValueError):
        lease.generate(plan, lambda recipe: (b'<script>unsafe</script>', 'image/png'))
    assert not list(lease.path.glob('*.png'))
    lease.close()


def test_failed_cleanup_holds_lease_until_explicit_recovery(tmp_path, monkeypatch):
    lease = AvatarLease(tmp_path / 'avatar-work', 'job-7', 'artifact-2')
    path = lease.path
    with monkeypatch.context() as patch:
        patch.setattr('synthdoc.avatar_stage.shutil.rmtree', lambda target: (_ for _ in ()).throw(OSError('disk busy')))
        with pytest.raises(OSError, match='disk busy'):
            lease.close()
    assert path.exists()
    assert cleanup_lease(lease.root, lease.lease_id)
    assert not path.exists()


def test_html_guard_accepts_only_exact_trusted_avatar_resources(tmp_path):
    plan = avatar_plan(source(), 'messaging', 'discord', chat_id='case-7')
    lease = AvatarLease(tmp_path / 'avatar-work', 'job-7', 'artifact-2')
    bundle = lease.generate(plan)
    tags = []
    for placement, key in plan['placements'].items():
        source_uri = bundle._uris[key]
        identity_id = plan['assets'][key]['identity_id']
        tags.append(f'<img src="{source_uri}" data-avatar-key="{key}" data-avatar-placement="{placement}" data-avatar-identity="{identity_id}">')
    html = ''.join(tags)
    _safe_html(html, bundle)
    with pytest.raises(ValueError):
        _safe_html(html.replace('data:image/png', 'https://example.com/a.png', 1), bundle)
    with pytest.raises(ValueError):
        _safe_html(html + '<img src="https://example.com/extra.png">', bundle)
    with pytest.raises(ValueError):
        _safe_html(html + '<style>@import "https://example.com/a.css";</style>', bundle)
    lease.close()


def test_failed_lease_marker_write_removes_partial_directory_and_closes_lock(tmp_path,monkeypatch):
    import synthdoc.avatar_stage as avatars
    opened=[]
    original_open=avatars.os.open
    def tracking_open(*args,**kwargs):
        descriptor=original_open(*args,**kwargs)
        opened.append(descriptor)
        return descriptor
    def failing_dump(data,stream):
        stream.write('{')
        raise OSError('marker write failed')
    root=avatars.owned_root(tmp_path/'avatar-work')
    with monkeypatch.context() as patch:
        patch.setattr(avatars.os,'open',tracking_open)
        patch.setattr(avatars.json,'dump',failing_dump)
        with pytest.raises(OSError,match='marker write failed'):
            AvatarLease(root,'job-7','artifact-2')
    assert not list(root.glob('av_*'))
    for descriptor in opened:
        with pytest.raises(OSError):
            os.fstat(descriptor)
    assert recover_stale_avatars(root)==[]
    restarted=AvatarLease(root,'job-new','artifact-new')
    restarted.close()


def test_failed_initialization_cleanup_is_recoverable_after_restart(tmp_path,monkeypatch):
    import synthdoc.avatar_stage as avatars
    from pathlib import Path
    from synthdoc.config import Settings
    from synthdoc.new_workflow import ArtifactWorkflow
    from test_contracts import settings_data
    from test_phone_contract import ChatBackend
    settings=Settings.model_validate(settings_data(tmp_path))
    root=avatars.owned_root(Path(settings.data_dir)/'.avatar-work')
    def failing_dump(data,stream):
        stream.write('{')
        raise OSError('marker write failed')
    def failing_remove(path):
        raise OSError('cleanup unavailable')
    with monkeypatch.context() as patch:
        patch.setattr(avatars.json,'dump',failing_dump)
        patch.setattr(avatars.shutil,'rmtree',failing_remove)
        with pytest.raises(avatars.AvatarCleanupPending) as caught:
            AvatarLease(root,'job-7','artifact-2')
    lease_id=caught.value.lease_id
    path=root/lease_id
    assert (path/'lease.json').read_text()=='{'
    ArtifactWorkflow(settings,ChatBackend())
    assert recover_stale_avatars(root)==[]
    assert recover_stale_avatars(root,now=time.time()+1801)==[lease_id]
    assert not path.exists()
    ArtifactWorkflow(settings,ChatBackend())
    restarted=AvatarLease(root,'job-new','artifact-new')
    restarted.close()


def test_restart_keeps_live_partial_and_unowned_leases_and_refuses_symlinks(tmp_path):
    import synthdoc.avatar_stage as avatars
    root=tmp_path/'avatar-work'
    live=AvatarLease(root,'job-live','artifact-live')
    (live.path/'lease.json').write_text('{')
    unowned=root/('av_'+'f'*32)
    unowned.mkdir()
    (unowned/'lease.json').write_text('{')
    (unowned/'active.lock').touch()
    assert recover_stale_avatars(root,now=time.time()+3600)==[]
    assert live.path.exists() and unowned.exists()
    live.close()
    target=tmp_path/'external'
    target.mkdir()
    (target/'untouched').write_text('keep')
    (root/('av_'+'e'*32)).symlink_to(target,target_is_directory=True)
    with pytest.raises(ValueError,match='symlinks'):
        recover_stale_avatars(root,now=time.time()+3600)
    assert (target/'untouched').read_text()=='keep'
    assert unowned.exists()


def test_root_marker_write_failure_removes_only_new_root(tmp_path,monkeypatch):
    import synthdoc.avatar_stage as avatars
    root=tmp_path/'avatar-work'
    def failing_sync(descriptor):
        raise OSError('marker sync failed')
    with monkeypatch.context() as patch:
        patch.setattr(avatars.os,'fsync',failing_sync)
        with pytest.raises(OSError,match='marker sync failed'):
            AvatarLease(root,'job-7','artifact-2')
    assert not root.exists()
    lease=AvatarLease(root,'job-new','artifact-new')
    lease.close()
