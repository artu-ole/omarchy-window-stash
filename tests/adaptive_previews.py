#!/usr/bin/env python3
"""Verify idle capture, wake on source commits and live input in a disposable session."""
import time

from desktop_test import desktop_test
from floating_preview_aspect import require_isolated
from floating_previews import away, card, color, park, seed
from hover_previews import change_color, spawn_color
from live import configure, h, shell, wait
from native_session import NativeSession
from preview import PreviewBridge


@desktop_test('Adaptive preview rendering test')
def main():
    require_isolated()
    PreviewBridge(h).ensure()
    with NativeSession() as session:
        for key, value in dict(presentation='previews', floatingPlacement='free', animations='off',
                               floatingPreviewInteraction='off', floatingPreviewUpdate='adaptive',
                               livePreviewCompatibility='standard', iconOpacity=100).items():
            configure(key, value)
        address = spawn_color(session, 'red')
        record = park(session, address)
        seed(session, record, 250, 190, 340)
        away(session)

        def live():
            return card(session, record)['image']['live']

        color(session, record, 'red')
        wait(lambda: not live(), 'An idle source did not stop streaming')
        assert record['id'] in shell('status')['previewCompatibility']['requestedIds']
        change_color(session, address)
        wait(live, 'Drawing without pointer input did not wake the preview')
        color(session, record, 'green')
        print('PASS idle stream suspension and fresh pixels on background redraw', flush=True)
        for _ in range(10):
            change_color(session, address)
            time.sleep(.12)
            assert live(), 'Changing content went idle'
        color(session, record, 'blue')
        wait(lambda: not live(), 'Preview did not settle again')
        value = card(session, record)
        session.move(value['x']+60, value['y']+60)
        wait(live, 'Hover did not resume live updates')
        away(session)
        wait(lambda: not live(), 'Idle capture remained active after hover')
        configure('floatingPreviewUpdate', 'live')
        wait(live, 'Always live retained the idle limit')
        wait(lambda: not shell('status')['previewCompatibility']['requestedIds'], 'Native lease was retained')
        print('PASS sustained motion, hover wake and policy changes', flush=True)


if __name__ == '__main__':
    main()
