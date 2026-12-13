#!/usr/bin/env python3
"""Mouse-only controls, remembered zoom and actual click-through in a disposable desktop."""
from pathlib import Path
import tempfile
import time

from desktop_test import desktop_test
from floating_preview_aspect import require_isolated, shaped, spawn
from floating_previews import card, drain, park, seed
from interactive_bridge import events, scroll, spawn_fixture
from live import command, configure, h, shell, wait
from native_session import NativeSession
from preview import PreviewBridge


@desktop_test('Preview toolbar, zoom and click-through test')
def main():
    require_isolated()
    PreviewBridge(h).ensure()
    with NativeSession() as session, tempfile.TemporaryDirectory() as directory:
        for key, value in dict(presentation='previews', floatingPlacement='free', animations='off',
                               floatingPreviewSizing='free', floatingPreviewLock='unlocked', dragMotion='direct',
                               floatingPreviewTitles='hidden', floatingPreviewFrame='hidden',
                               floatingPreviewInteraction='always', floatingPreviewKeyboard='click',
                               floatingPreviewKeyboardFocus='hover', floatingPreviewFocusBadge='on',
                               floatingPreviewControls='hover', floatingPreviewInteractionResize='off',
                               floatingPreviewUpdate='live', livePreviewCompatibility='enhanced').items():
            configure(key, value)
        beneath = Path(directory)/'beneath.log'
        control = spawn_fixture(session, beneath)
        address = spawn(session, Path(directory)/'source.log')
        original = h.client(address)['size']
        record = park(session, address)
        at = h.client(control)['at']
        seed(session, record, at[0]-session.monitor['x']+150, at[1]-session.monitor['y']+200, 400)
        shaped(session, record)

        def current():
            return card(session, record)

        def toolbar():
            rect = current()['interaction']['manageRect']
            x, y = round(rect['x']+rect['width']/2), round(rect['y']+rect['height']/2)
            session.move(x-1, y)
            session.move(x, y)
            return x, y

        def action(*names):
            session.click(current()['interaction']['manageRect'])
            wait(lambda: session.menu()['opened'] and session.menu()['progress'] > .99, 'Manage did not open')
            for name in names:
                wait(lambda: any(a['id'] == name and a['enabled'] for a in session.menu()['actions']), 'Missing '+name)
                session.click(session.action(name)['rect'])
            wait(lambda: not session.menu()['opened'], 'Menu action did not finish')

        # Cross the old gap slowly, then briefly miss the toolbar to its left.
        preview = current()
        session.move(preview['x']+preview['width']-14, preview['y']+20)
        wait(lambda: current()['interaction']['controlsVisible'], 'Hover did not reveal the toolbar')
        bar = current()['interaction']['controlsRect']
        session.move(bar['x']+bar['width']-14, preview['y']-3)
        time.sleep(.45)
        assert current()['interaction']['controlsVisible'], 'Toolbar disappeared at the preview edge'
        session.move(bar['x']-6, bar['y']+12)
        time.sleep(.24)
        assert current()['interaction']['controlsVisible'], 'A brief miss hid the toolbar'
        toolbar()
        time.sleep(.45)
        assert current()['interaction']['controlsVisible'], 'Returning to the toolbar did not cancel hiding'
        session.move(bar['x']-6, bar['y']+12)
        wait(lambda: not current()['interaction']['controlsVisible'], 'Toolbar stayed visible after leaving')
        print('PASS slow toolbar crossing, brief miss, re-entry and dismissal', flush=True)
        configure('floatingPreviewControls', 'always')

        before = current()
        x, y = toolbar()
        session.pointer.button(True, 273)
        try:
            session.move(x+18, y-12)
            wait(lambda: current()['resizing'], 'Right toolbar drag did not start')
            session.move(x+80, y-30)
            wait(lambda: current()['width'] > before['width']+70, 'Toolbar drag did not resize')
            assert '×' in current()['feedback']
        finally:
            session.pointer.button(False, 273)
        shaped(session, record)
        action('aspect', 'square')
        wait(lambda: abs(current()['aspectOverride']-1) < .01, 'Square preset did not apply')
        shaped(session, record)
        print('PASS right toolbar drag, size indicator and aspect preset', flush=True)

        before = current()
        toolbar()
        for _ in range(3):
            scroll(session.pointer, -15)
        wait(lambda: current()['zoomPercent'] > 110, 'Toolbar wheel did not zoom')
        assert '%' in current()['feedback']
        after = shaped(session, record)
        assert all(abs(after[k]-before[k]) < 2 for k in ('width', 'height', 'x', 'y'))
        drain()
        session.click(after['interaction']['restoreRect'])
        wait(lambda: not shell('status')['windowIds'] and h.client(address)['size'] == original,
             'Zoom changed the desktop geometry')
        record = park(session, address)
        reopened = shaped(session, record)
        assert abs(reopened['zoomPercent']-after['zoomPercent']) <= 1, (reopened['zoomPercent'], after['zoomPercent'])
        action('reset-zoom')
        wait(lambda: current()['zoomPercent'] == 100, 'Zoom reset failed')
        reset = shaped(session, record)
        assert abs(reset['aspectOverride']-1) < .01, 'Zoom reset also reset proportions'
        print('PASS fixed-frame zoom, feedback, restore, remembered zoom and independent reset', flush=True)

        session.move(reset['x']+90, reset['y']+90)
        wait(lambda: current()['keyboardBadge'], 'Focused preview did not indicate keyboard ownership')
        action('click-through')
        wait(lambda: current()['clickThrough'] and not current()['keyboardBadge'], 'Click-through retained input')
        before = len(events(beneath, 'press'))
        session.click(current()['imageRect'])
        wait(lambda: len(events(beneath, 'press')) > before, 'Click did not reach the window behind the card')
        action('click-through')
        wait(lambda: not current()['clickThrough'], 'Toolbar could not turn off click-through')
        print('PASS keyboard cue, click-through and recovery from the toolbar', flush=True)

        session.click(current()['interaction']['restoreRect'], 274)
        def folded():
            return any(w['id'] == record['id'] and w.get('previewFolded') for w in command('list')['windows'])
        wait(folded, 'Middle toolbar click did not fold')
        shell('restoreLast')
        wait(lambda: not folded() and current(), 'Folded card did not unfold')
        shaped(session, record)
        action('fold-preview')
        wait(folded, 'Menu did not fold')
        assert h.client(address)
        print('PASS toolbar and context folding leave the application running', flush=True)


if __name__ == '__main__':
    main()
