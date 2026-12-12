#!/usr/bin/env python3
"""Real Chromium/Brave tab navigation and native menus in a disposable compositor."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from desktop_test import desktop_test
from always_interactive import focused_previews, scene_ready
from floating_previews import drain, park, ready, seed
from interactive_apps import page_state, spawn
from interactive_bridge import spawn_fixture
from interactive_fullscreen import GeometryProbe, original, require_isolated
from interactive_handoff import Events, monitor_records, source_point
from interactive_previews import active, assert_source, interaction, source_click, start, stopped
from live import command, configure, h, shell, wait
from bridge import BridgeManager
from native_session import NativeSession
from preview import PreviewBridge
from stash import SPECIAL


def status():
    return interaction().get('status', {}).get('status', {})


def plus_button(address):
    """Locate the real plus glyph in the one-tab browser chrome, without app mode."""
    client = h.client(address)
    width, height = client['size'][0], min(60, client['size'][1])
    geometry = '%d,%d %dx%d' % (*client['at'], width, height)
    raw = subprocess.check_output(['grim', '-s', '1', '-t', 'ppm', '-g', geometry, '-'], timeout=5)
    pixels = raw.split(b'\n', 3)[3]
    def light(x, y):
        offset = 3*(y*width+x)
        return sum(pixels[offset:offset+3])/3
    candidates = []
    for y in range(8, min(43, height-7)):
        for x in range(245, min(450, width-7)):
            background = sum(light(x+dx, y+dy) for dx, dy in ((-6,-6),(-6,6),(6,-6),(6,6)))/4
            center = light(x, y)
            sign = 1 if center > background else -1
            arms = [sign*(light(x+dx, y+dy)-background)
                    for distance in (1,2,3) for dx,dy in ((distance,0),(-distance,0),(0,distance),(0,-distance))]
            diagonals = [abs(light(x+dx, y+dy)-background) for dx,dy in ((-4,-4),(-4,4),(4,-4),(4,4))]
            if min(arms) > 35 and max(diagonals) < 30:
                candidates.append((sum(arms)/len(arms)-sum(diagonals)/4, x, y))
    assert candidates, 'Could not locate the real browser New tab plus button'
    _, x, y = max(candidates)
    return x, y


def write_pages(directory, title):
    target = directory/'target.html'
    target.write_text('<!doctype html><title>'+title+' target</title><body style="margin:0;background:#e57722;color:white;font:32px sans-serif">Second local tab</body>')
    page = directory/'initial.html'
    page.write_text('''<!doctype html><meta charset="utf-8"><style>
body{margin:0;background:#2053d8;color:white;font:24px sans-serif}a{display:inline-block;width:240px;height:80px;margin:30px;padding:20px;background:white;color:black}
#edge{position:fixed;right:0;bottom:0;width:64px;height:64px;margin:0;padding:0}
</style><h1>Normal browser tabs</h1><a id="blank" target="_blank" href="target.html">Target blank</a><a id="middle" href="target.html">Middle-click tab</a>
<a id="edge" href="target.html">Menu</a><script>
const title='''+json.dumps(title)+''';function publish(){const b=document.querySelector('#blank').getBoundingClientRect(),m=document.querySelector('#middle').getBoundingClientRect();
document.title=title+'|'+encodeURIComponent(JSON.stringify({width:innerWidth,height:innerHeight,blank:[b.x+b.width/2,b.y+b.height/2],middle:[m.x+m.width/2,m.y+m.height/2]}));}
addEventListener('resize',publish);setInterval(publish,250);publish();</script>''')
    return page


def private(record, before, witness, observer):
    assert active(record), ('Tab navigation ended miniature interaction', interaction())
    assert_source(record, before)
    monitor_records(witness)
    observer.check()


def initial(address, title):
    return page_state(address, title)


def viewport(address, title):
    """Find the page in the actual browser chrome, including one-sided sidebars."""
    state = initial(address, title)
    if not state:
        return None
    client = h.client(address)
    width, height = client['size']
    raw = subprocess.check_output(['grim', '-s', '1', '-t', 'ppm', '-g',
                                   '%d,%d %dx%d' % (*client['at'], width, height), '-'], timeout=5)
    pixels = raw.split(b'\n', 3)[3]
    color = bytes((0x20, 0x53, 0xd8))  # The test page has a solid blue background.
    left, top, right, bottom = width, height, -1, -1
    for y in range(height):
        row = pixels[3*width*y:3*width*(y+1)]
        if row.count(color) > width/5:
            left = min(left, row.find(color)//3)
            right = max(right, row.rfind(color)//3)
            top = min(top, y)
            bottom = y
    if abs(right-left+1-state['width']) <= 1 and abs(bottom-top+1-state['height']) <= 1:
        return left, top, state['width'], state['height']
    return None


def close_tab(session, address, title):
    session.keys('-M', 'ctrl', '-k', 'w', '-m', 'ctrl')
    wait(lambda: initial(address, title), 'Closing the new tab did not return to the original local page')


def hover_tab_shortcut(session, record, title, before, witness, observer):
    session.move(60, 120)
    configure('floatingPreviewInteraction', 'always')
    configure('floatingPreviewKeyboardFocus', 'hover')
    wait(lambda: scene_ready((record, witness)), 'Hover-focused browser input did not register', timeout=150)
    wait(lambda: shell('status')['previewDrops']['status'].get('followPointer'),
         'Browser preview worker did not acknowledge follow-pointer mode')
    assert not focused_previews(session), 'The parked browser acquired focus before pointer entry'
    rect = ready(session, record)['imageRect']
    y = rect['y'] + rect['height']/2
    session.move(rect['x']-8, y)
    session.move(rect['x']+rect['width']/2, y)
    try:
        wait(lambda: focused_previews(session) == [record['id']], 'Hover did not give the browser keyboard focus')
    except AssertionError:
        scene = shell('status')['previewDrops']
        print('Browser pointer-entry diagnostics:', h.read('cursorpos'), rect, scene['status'], scene['targets'], flush=True)
        raise
    session.keys('-M', 'ctrl', '-k', 't', '-m', 'ctrl')
    wait(lambda: 'new tab' in h.client(record['address'])['title'].lower(), 'Ctrl+T without a click did not open a real browser tab')
    assert_source(record, before)
    monitor_records(witness)
    observer.check()
    close_tab(session, record['address'], title)
    assert_source(record, before)
    session.move(60, 120)
    configure('floatingPreviewKeyboardFocus', 'click')
    configure('floatingPreviewInteraction', 'on')


def edge_context_menu(session, record, title, before, witness, observer, page_rect):
    address = record['address']
    client = h.client(address)
    assert not client['xwayland'], 'The native browser menu requires a Wayland source'
    width, height = client['size']
    def frames():
        return int(h.call('repl', 'return hl.plugin.window_stash_preview.status().popupFrames'))
    previous = frames()
    # Only 24 page pixels remain to the right and below the anchor. A normal
    # browser link menu is larger on both axes. The local page has no JS menu.
    left, top, page_width, page_height = page_rect
    source_click(session, record, (left+page_width-24)/width, (top+page_height-24)/height, button=273)
    wait(lambda: frames() > previous, 'The browser edge menu produced no native popup frames')
    private(record, before, witness, observer)
    assert not session.menu()['opened'], 'Right click opened the stash menu instead of the browser menu'
    # Home selects the first link action ("Open link in new tab") independent
    # of translated labels. The browser usually leaves that tab in the background.
    session.keys('-k', 'Home', '-k', 'Return')
    time.sleep(.25)
    if title+' target' not in h.client(address)['title']:
        session.keys('-M', 'ctrl', '-k', 'Tab', '-m', 'ctrl')
    wait(lambda: title+' target' in h.client(address)['title'], 'The native link-menu action did not open the local target')
    private(record, before, witness, observer)
    close_tab(session, address, title)
    private(record, before, witness, observer)


def browser(session, directory, executable, witness, observer):
    title = 'Window Stash normal tab navigation '+executable+' '+str(os.getpid())
    page = write_pages(directory, title)
    stderr = directory/(executable+'.stderr')
    argv = [executable, '--user-data-dir='+str(directory/(executable+'-profile')), '--no-first-run',
            '--no-default-browser-check', '--disable-background-networking', '--disable-component-update',
            '--disable-sync', '--password-store=basic', '--ozone-platform=wayland', '--no-sandbox',
            '--new-window', page.as_uri()]
    address = spawn(session, argv, title, stderr)
    h.dispatch('window.move', window='address:'+address, x=session.monitor['x']+200, y=session.monitor['y']+100, relative=False)
    wait(lambda: h.client(address)['at'] == [session.monitor['x']+200, session.monitor['y']+100],
         'The owned browser did not settle inside the independent test output')
    page_rect = wait(lambda: viewport(address, title), 'Local page pixels did not match the reported browser viewport')
    # Chrome positions this control independently of the page. Read its actual
    # pixels before parking, then forward a real pointer click to the same place.
    plus = plus_button(address)
    record = park(session, address)
    seed(session, record, 180, 150, 440)
    before = original(record)
    control, _ = session.spawn(app='org.windowstash.BrowserTabsControl')
    h.dispatch('focus', window='address:'+control)
    hover_tab_shortcut(session, record, title, before, witness, observer)
    print('PASS '+executable+' Ctrl+T on hover opens a real browser tab without a click and keeps the source stashed', flush=True)
    start(session, record)
    with GeometryProbe(session, record):
        edge_context_menu(session, record, title, before, witness, observer, page_rect)
        print('PASS '+executable+' native bottom-right link menu opens its local target through the miniature and retains the source', flush=True)
        source_point(session, record, *plus)
        wait(lambda: 'new tab' in h.client(address)['title'].lower(), 'Mouse plus did not open a genuine browser tab')
        private(record, before, witness, observer)
        assert status().get('keyboardFocused'), 'Clicking the browser plus did not acquire permitted keyboard focus'
        close_tab(session, address, title)
        private(record, before, witness, observer)
        print('PASS '+executable+' normal-browser mouse plus and Ctrl+W preserve the same interactive preview', flush=True)

        acknowledged = status().get('keyboardActivationAcknowledgements', 0)
        session.keys('-M', 'ctrl', '-k', 't', '-m', 'ctrl')
        wait(lambda: 'new tab' in h.client(address)['title'].lower(), 'Ctrl+T did not open a genuine browser tab')
        wait(lambda: status().get('keyboardActivationAcknowledgements', 0) > acknowledged,
             'The real keyboard-owned tab activation did not reach the native acknowledgement path')
        private(record, before, witness, observer)
        session.keys('-M', 'ctrl', '-M', 'shift', '-k', 'Tab', '-m', 'shift', '-m', 'ctrl')
        wait(lambda: initial(address, title), 'Ctrl+Shift+Tab did not select the original tab')
        private(record, before, witness, observer)
        session.keys('-M', 'ctrl', '-k', 'Tab', '-m', 'ctrl')
        wait(lambda: 'new tab' in h.client(address)['title'].lower(), 'Ctrl+Tab did not select the newly opened tab')
        private(record, before, witness, observer)
        close_tab(session, address, title)
        print('PASS '+executable+' Ctrl+T and tab switching acknowledge redundant focus without restoring the source', flush=True)

        for name, button in (('blank', 272), ('middle', 274)):
            state = wait(lambda: initial(address, title), 'The original tab was not available for local link input')
            inset_x, inset_y = page_rect[:2]
            x, y = state[name]
            if button == 272:
                source_point(session, record, inset_x+x, inset_y+y)
            else:
                source_middle(session, record, inset_x+x, inset_y+y)
            if button == 274:
                time.sleep(.2)
                private(record, before, witness, observer)
                session.keys('-M', 'ctrl', '-k', 'Tab', '-m', 'ctrl')
            wait(lambda: title+' target' in h.client(address)['title'], name+' did not create/select the real local target tab')
            private(record, before, witness, observer)
            close_tab(session, address, title)
            private(record, before, witness, observer)
        print('PASS '+executable+' target-blank and middle-click background tabs remain contained with unchanged source geometry', flush=True)

    # A genuine WM action must retain its explicit restoration meaning even
    # immediately after the browser has acknowledged an ordinary tab action.
    h.dispatch('focus', window='address:'+address)
    wait(lambda: h.client(address)['workspace']['name'] != SPECIAL, 'Explicit WM focus was swallowed by keyboard-owned activation handling')
    wait(stopped, 'Explicit WM focus retained hidden browser input')
    assert not any(value['id'] == record['id'] for value in command('list')['windows'])
    monitor_records(witness);observer.check()
    h.dispatch('window.close', window='address:'+address)
    wait(lambda: not h.client(address), 'Owned normal browser did not close')
    print('PASS '+executable+' explicit WM focus still restores the exact source after tab interactions', flush=True)


def source_middle(session, record, x, y):
    size = h.client(record['address'])['size']
    source_click(session, record, x/size[0], y/size[1], button=274)


@desktop_test('Isolated normal-browser edge menu and tab activation')
def main(apps):
    require_isolated()
    PreviewBridge(h).ensure()
    manager = BridgeManager(h)
    assert manager.native().get('fingerprint') == manager.build(manager.commit())['fingerprint'], 'Refresh the owned native test module before running this checkout'
    with tempfile.TemporaryDirectory(prefix='stash-browser-tabs-') as temporary, NativeSession() as session:
        for key, value in dict(presentation='previews', scope='global', grouping='window', restoreDestination='original',
                               floatingPreviewInteraction='on', floatingPreviewActivation='explicit', floatingPreviewKeyboard='click',
                               floatingPreviewFullscreen='preview', floatingPreviewInteractionFps='60', floatingPreviewControls='always',
                               floatingPreviewUpdate='live', livePreviewCompatibility='enhanced', hoverPreview='off',
                               floatingPreviewSizing='free', floatingPreviewTitles='hidden', floatingPreviewFrame='hidden',
                               floatingPreviewLock='unlocked', floatingPlacement='free', dragMotion='direct', animations='off').items():
            configure(key, value)
        directory = Path(temporary)
        witness = park(session, spawn_fixture(session, directory/'witness.jsonl'))
        seed(session, witness, 850, 150, 280)
        observer = Events()
        try:
            for executable in apps:
                assert shutil.which(executable), 'Requested browser is unavailable: '+executable
                browser(session, directory, executable, witness, observer)
        finally:
            shell('dismiss')
            configure('presentation', 'dock')
            drain()
            wait(lambda: not any(card.get('image', {}).get('captureActive') for surface in shell('status')['surfaces']
                                 for card in surface['floatingPreviews']['cards']) and manager.native().get('owners') == 0, 'Owned captures did not stop before fixture termination')
            observer.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apps', nargs='+', choices=('brave', 'chromium'), default=['brave', 'chromium'])
    main(parser.parse_args().apps)
