import hashlib
import importlib
import json
import struct

import pytest

from synthdoc.contracts import DESKTOP_PLATFORMS
from synthdoc.rendering import TemplateRegistry


@pytest.fixture(params=['desktop','workplace'])
def catalog(tmp_path,request):
    family=request.param
    module=importlib.import_module('scripts.verify_'+family+'_references')
    registry=TemplateRegistry()
    viewports=[(1440,900,'light'),(1280,800,'light'),(1280,800,'dark')]
    routes=[(category,platform,surface) for (category,surface),platforms in DESKTOP_PLATFORMS.items() for platform in platforms if platform not in {'slack','microsoft_teams'}] if family=='desktop' else [('messaging',platform,'desktop_app') for platform in ('slack','microsoft_teams','discord')]
    contexts=[''] if family=='desktop' else ['dm','channel']
    references=[]
    def png(name,width,height):
        data=b'\x89PNG\r\n\x1a\n'+b'\0'*8+struct.pack('>II',width,height)
        (tmp_path/name).write_bytes(data)
        return dict(file=name,sha256=hashlib.sha256(data).hexdigest())
    for category,platform,surface in routes:
        for context in contexts:
            for width,height,theme in viewports:
                references.append(dict(category=category,platform=platform,surface=surface,context=context,requested_alias='',viewport=dict(width=width,height=height),theme=theme,template_id=registry.resolve(category,platform,surface).template_id,template_version=registry.fingerprint(category,platform,surface),fixture_source='fixture',**png(str(len(references))+'.png',width,height)))
    alias_platform='outlook' if family=='desktop' else 'microsoft_teams'
    alias=dict(next(entry for entry in references if entry['platform']==alias_platform and entry['surface']==('desktop_web' if family=='desktop' else 'desktop_app') and entry['viewport']['width']==1280 and entry['theme']=='light'))
    alias.update(requested_alias='hotmail' if family=='desktop' else 'teams',**png('alias.png',1280,800))
    references.append(alias)
    sheets=[dict(viewport=dict(width=width,height=height),theme=theme,references=len(routes)*len(contexts),**png(f'sheet-{width}-{theme}.png',width,height)) for width,height,theme in viewports]
    manifest=dict(schema_version=1,synthetic=True,generation='offline_fixture',design_count=len(routes),reference_count=len(references),fixture_sources={'fixture':'offline test'},references=references,contact_sheets=sheets)
    path=tmp_path/'manifest.json'
    path.write_text(json.dumps(manifest))
    return module,tmp_path,path,manifest


def test_strict_current_and_pinned_historical_versions_are_distinct(catalog,monkeypatch):
    module,root,path,manifest=catalog
    assert module.validate_references(root)['canonical_captures']==len(manifest['references'])-1
    pin=hashlib.sha256(path.read_bytes()).hexdigest()
    monkeypatch.setattr(TemplateRegistry,'fingerprint',lambda *args:'0'*16)
    with pytest.raises(AssertionError):
        module.validate_references(root)
    result=module.validate_references(root,pin)
    assert result['verification_mode']=='pinned_historical'
    assert all(entry['saved']!='0'*16 and entry['current']=='0'*16 for entry in result['template_versions'].values())


@pytest.mark.parametrize('defect',['manifest','artifact','wrong_pin'])
def test_historical_pin_retains_manifest_and_artifact_integrity(catalog,defect):
    module,root,path,manifest=catalog
    pin=hashlib.sha256(path.read_bytes()).hexdigest()
    if defect=='manifest':
        manifest['references'][0]['template_version']='0'*16
        path.write_text(json.dumps(manifest))
    elif defect=='artifact':
        (root/manifest['references'][0]['file']).write_bytes(b'changed')
    else:
        pin='0'*64
    with pytest.raises(AssertionError):
        module.validate_references(root,pin)


def test_historical_desktop_pin_preserves_saved_route_matrix_after_registry_extension(catalog):
    module,root,path,manifest=catalog
    if module.__name__!='scripts.verify_desktop_references':
        return
    removed=[entry for entry in manifest['references'] if entry['category']=='forum']
    manifest['references']=[entry for entry in manifest['references'] if entry['category']!='forum']
    routes={(entry['category'],entry['platform'],entry['surface']) for entry in removed}
    manifest['design_count']-=len(routes)
    manifest['reference_count']-=len(removed)
    for sheet in manifest['contact_sheets']:
        sheet['references']-=len(routes)
    path.write_text(json.dumps(manifest))
    pin=hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(AssertionError):
        module.validate_references(root)
    result=module.validate_references(root,pin)
    assert result['designs']==manifest['design_count']
    assert result['canonical_captures']==manifest['design_count']*3
    manifest['references'].pop(0)
    manifest['reference_count']-=1
    path.write_text(json.dumps(manifest))
    with pytest.raises(AssertionError):
        module.validate_references(root,hashlib.sha256(path.read_bytes()).hexdigest())
