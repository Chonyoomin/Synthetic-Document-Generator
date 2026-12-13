import struct

import pytest

from synthdoc.rendering import TemplateRegistry


PLATFORMS = ['', 'imessage', 'whatsapp', 'telegram', 'messenger', 'discord']


def conversation():
    return dict(title='Reading room', chat_title='Eren Solm', identity={'name': 'Luma Vey'}, messages=[
        dict(sender='Luma Vey', text='Can we compare the notes at six?', timestamp='2026-11-25T18:00:00'),
        dict(sender='Eren Solm', text='Yes, the reading room is free.', timestamp='2026-11-25T18:01:00')])


@pytest.mark.parametrize('platform', PLATFORMS)
@pytest.mark.parametrize('theme', ['light', 'dark'])
def test_mobile_status_icons_are_local_vectors(platform, theme):
    html, _, _ = TemplateRegistry().render_html(conversation(), 'messaging', platform, theme=theme)
    assert '▂▄▆' not in html and '◕ ▰' not in html
    for icon in ['cellular', 'wifi', 'battery']:
        assert f'data-status-icon="{icon}"' in html
    assert 'aria-label="Cellular signal, Wi-Fi, battery"' in html
    assert 'fill="currentColor"' in html and 'stroke="currentColor"' in html
    assert 'https://' not in html and 'http://' not in html


@pytest.fixture(scope='module')
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        instance = playwright.chromium.launch(headless=True)
        yield instance
        instance.close()


@pytest.mark.parametrize('platform', PLATFORMS)
@pytest.mark.parametrize('theme', ['light', 'dark'])
def test_real_chromium_mobile_status_icons_align_and_inherit_visible_color(tmp_path, browser, platform, theme):
    html, _, _ = TemplateRegistry().render_html(conversation(), 'messaging', platform, theme=theme)
    page = browser.new_page(viewport={'width': 390, 'height': 844})
    requests = []
    page.route('**/*', lambda route: (requests.append(route.request.url), route.abort()))
    try:
        page.set_content(html)
        metrics = page.evaluate('''() => {
            const row = document.querySelector('.system-status');
            const group = document.querySelector('.system-signals');
            const bounds = element => {
                const rect = element.getBoundingClientRect();
                return {left:rect.left,right:rect.right,top:rect.top,bottom:rect.bottom,width:rect.width,height:rect.height};
            };
            let backgroundElement = row;
            while (backgroundElement && getComputedStyle(backgroundElement).backgroundColor === 'rgba(0, 0, 0, 0)') backgroundElement = backgroundElement.parentElement;
            return {
                row:bounds(row), time:bounds(row.querySelector('b')), group:bounds(group),
                color:getComputedStyle(group).color,
                background:getComputedStyle(backgroundElement).backgroundColor,
                text:group.textContent.trim(),
                icons:[...group.querySelectorAll('svg')].map(icon => ({
                    name:icon.dataset.statusIcon, ...bounds(icon),
                    shapes:[...icon.children].map(shape => ({
                        fill:getComputedStyle(shape).fill, stroke:getComputedStyle(shape).stroke,
                        width:shape.getBBox().width,height:shape.getBBox().height
                    }))
                }))
            };
        }''')
        assert metrics['text'] == ''
        assert [icon['name'] for icon in metrics['icons']] == ['cellular', 'wifi', 'battery']
        assert metrics['group']['left'] > metrics['time']['right']
        assert metrics['group']['right'] <= 390
        assert metrics['row']['top'] <= metrics['group']['top'] < metrics['group']['bottom'] <= metrics['row']['bottom']
        assert len({icon['top'] for icon in metrics['icons']}) == 1
        assert [icon['width'] for icon in metrics['icons']] == [20, 18, 27]
        for index, icon in enumerate(metrics['icons']):
            assert icon['height'] == 14
            if index:
                assert icon['left'] - metrics['icons'][index - 1]['right'] == 5
            for shape in icon['shapes']:
                assert shape['width'] > 0 and shape['height'] > 0
                assert metrics['color'] in (shape['fill'], shape['stroke'])
        assert metrics['color'] != metrics['background']
        path = tmp_path / f'{platform or "generic"}-{theme}.png'
        page.screenshot(path=str(path))
        assert struct.unpack('>II', path.read_bytes()[16:24]) == (390, 844)
        assert requests == []
    finally:
        page.close()
