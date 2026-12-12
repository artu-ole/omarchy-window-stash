#!/usr/bin/env python3
"""Exercise shared identity checks and resize recovery with private IPC and capture fixtures."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='stash-preview-capture-') as tmp:
    folder = Path(tmp)
    for name in ('runtime', 'cache', 'config', 'fixtures'):
        (folder/name).mkdir(mode=0o700)
    for name in ('Commons', 'Ui'):
        (folder/name).symlink_to('/usr/share/omarchy/shell/'+name, target_is_directory=True)
    for name in ('StashPreviewImage.qml', 'StashClientLookup.qml'):
        source = (ROOT/'ui'/name).read_text().replace('import Quickshell.Hyprland', 'import "fixtures"')
        (folder/name).write_text(source.replace('import Quickshell.Wayland\n', ''))
    for name in ('PreviewCapture.js', 'Motion.js'):
        shutil.copy(ROOT/'ui'/name, folder/name)

    (folder/'fixtures/qmldir').write_text('singleton Hyprland 1.0 Hyprland.qml\nScreencopyView 1.0 ScreencopyView.qml\n')
    (folder/'fixtures/Hyprland.qml').write_text('''pragma Singleton
import QtQuick
QtObject {
  property var toplevels: ({values:[]})
  property int refreshes:0
  signal rawEvent(var event)
  function refreshToplevels() {refreshes++}
}
''')
    (folder/'fixtures/ScreencopyView.qml').write_text('''import QtQuick
Item {
  property var captureSource
  property bool paintCursor
  property bool live
  property bool hasContent:!!captureSource && captureSource.frames
  implicitWidth:200
  implicitHeight:100
  property size sourceSize:Qt.size(400,200)
  property size constraintSize
  signal stopped()
}
''')
    client = dict(address='ab', pid=42, mapped=True, tags=['window-stash-owned'],
                  workspace={'name': 'special:window-stash'})
    (folder/'clients').write_text(json.dumps([client]))
    (folder/'attempt').write_text('0\n')
    (folder/'hyprctl').write_text('''#!/bin/sh
echo "$*" >> "$CAPTURE_TEST_DIR/calls"
if [ "$*" = "-j clients" ]; then
    read -r attempt < "$CAPTURE_TEST_DIR/attempt"
    attempt=$((attempt + 1))
    echo "$attempt" > "$CAPTURE_TEST_DIR/attempt"
    if [ "$attempt" = 5 ]; then exec sleep 15; fi
fi
sleep 0.1
cat "$CAPTURE_TEST_DIR/clients"
''')
    (folder/'hyprctl').chmod(0o700)
    (folder/'shell.qml').write_text('''pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import "fixtures"
ShellRoot {
  id:root
  property var record:({id:"owned",address:"ab",pid:42,tag:"window-stash-owned",phase:"stashed"})
  property var client:CLIENT
  property var snapshot:({settings:{livePreviewCompatibility:"enhanced"}})
  property var previewCompatibilityStatus:({state:"ready"})
  property int phase:0
  property double phaseStart:0
  function previewCompatibilityRequest(key,id) {}
  property StashClientLookup previewClientLookup:StashClientLookup {
    onGenerationChanged:if (generation===1) {
      // A replacement request during a running lookup must wait for the next snapshot.
      cards.itemAt(5).restartCapture()
      cards.itemAt(6).active=false
    }
    onCompleted:function(batch,clients) {
      if (batch===1) Qt.callLater(function() {
        check(!cards.itemAt(5).eligible,"Late request accepted old batch")
        check(!cards.itemAt(6).eligible,"Closed thumbnail accepted old batch")
      })
    }
  }
  QtObject {id:handle;property bool frames:true;signal closed()}
  Item {
    Repeater {
      id:cards
      model:8
      StashPreviewImage { stash:root; record:root.record; animations:"off"; width:250; height:150 }
    }
  }
  function check(condition,message) {if (!condition) {console.error(message);Qt.exit(1);throw Error(message)}}
  Timer {
    interval:20;repeat:true;running:true
    onTriggered:{
      var first=cards.itemAt(0)
      if (root.phase===0) {
        Hyprland.toplevels={values:[{address:"ab",lastIpcObject:root.client,wayland:handle}]}
        cards.itemAt(7).record=Object.assign({},root.record,{pid:43})
        for(var i=0;i<8;i++) cards.itemAt(i).active=true
      } else if (root.phase===1) {
        if (!cards.itemAt(5).hasContent) return
        check(Hyprland.refreshes===2,"Activation queries were not batched")
        check(first.eligible && cards.itemAt(4).eligible && !cards.itemAt(6).eligible,"Per-card eligibility lost")
        check(cards.itemAt(7).failed && !cards.itemAt(7).eligible,"Wrong owner accepted shared identity")
        first.captureView.children[0].hasContent=false
        check(first.eligible && !first.failed && first.status==="loading","Resize buffer loss permanently ended stream")
      } else if (root.phase===2) {
        first.captureView.children[0].hasContent=true
        check(first.hasContent && Hyprland.refreshes===2,"Buffer recovery restarted capture")
        first.captureView.children[0].stopped()
        check(!first.eligible && !first.hasContent && !first.failed,"Stopped stream was not freshly reverified")
      } else if (root.phase===3) {
        if (!first.hasContent) return
        check(first.eligible && Hyprland.refreshes===3,"A valid stopped stream did not recover")
        first.captureView.children[0].stopped()
        check(first.failed && !first.eligible,"Persistently stopped stream restarted indefinitely")
        cards.itemAt(1).restartCapture()
        Hyprland.rawEvent({name:"openwindow",data:"ab,replacement"})
      } else if (root.phase===4) {
        if (root.previewClientLookup.inFlight || root.previewClientLookup.pending) return
        check(Hyprland.refreshes===4 && cards.itemAt(1).failed && !cards.itemAt(1).eligible,"Address reuse accepted a stale reply")
        first.restartCapture()
      } else if (root.phase===5) {
        if (root.previewClientLookup.inFlight || root.previewClientLookup.pending) return
        check(first.failed && !first.eligible,"Stalled identity query retained capture")
        first.restartCapture()
      } else if (root.phase===6) {
        if (!first.hasContent) return
        check(Hyprland.refreshes===6,"Stalled identity query blocked later capture")
        first.resizing=true
        first.captureView.children[0].hasContent=false
        check(!first.hasContent && !first.contentRect(),"Retained frame enabled input")
      } else if (root.phase===7) {
        if (!first.hasContent) return
        check(Hyprland.refreshes===7 && first.eligible,"A silently ended recording did not recover")
        first.captureView.children[0].hasContent=false
      } else if (root.phase===8) {
        if (!first.hasContent) return
        check(Hyprland.refreshes===8 && first.eligible,"A second resize interruption lost the preview")
        first.mode="live"
        first.resizeEpoch=1
        handle.frames=false
      } else if (root.phase===9) {
        if (!first.retriedStream || !first.eligible) return
        first.captureView.children[0].stopped()
        check(!first.failed && !first.contentRect() && first.acceptedHandle===handle,"An empty replacement killed the resize preview")
        root.phaseStart=Date.now()
      } else if (root.phase===10) {
        if (Date.now()-root.phaseStart<1100) return
        check(Hyprland.refreshes===9 && !first.failed,"Holding the pointer still polled or abandoned capture")
        root.phaseStart=Date.now()
        first.resizeEpoch++
      } else if (root.phase===11) {
        first.resizeEpoch++
        check(first.compatibilityRequested,"Retry dropped the verified rendering lease")
        if (Date.now()-root.phaseStart<100) check(Hyprland.refreshes===9,"Resize retried on every pointer event")
        if (Hyprland.refreshes<10 || !first.eligible) return
        // This replacement silently loses its first frame. Only a new stream can recover.
        first.captureView.children[0].hasContent=false
        handle.frames=true
      } else if (root.phase===12) {
        first.resizeEpoch++
        if (!first.hasContent) return
        check(Hyprland.refreshes===11 && first.eligible,"Capture did not resume during continuous motion")
        first.resizeEpoch=0
        handle.frames=false
      } else if (root.phase===13) {
        if (!first.failed) return
        check(Hyprland.refreshes===12 && !first.eligible && !first.acceptedHandle,"Empty replacement stream retried indefinitely")
        handle.frames=true
        first.restartCapture()
      } else if (root.phase===14) {
        if (!first.hasContent) return
        first.captureView.children[0].stopped()
        check(!first.eligible && !first.hasContent && first.acceptedHandle===handle,"Resize lost the handle guard during revalidation")
        Hyprland.toplevels={values:[]}
        Hyprland.toplevels={values:[{address:"ab",lastIpcObject:root.client,wayland:handle}]}
      } else {
        if (root.previewClientLookup.inFlight || root.previewClientLookup.pending) return
        check(first.failed && !first.eligible && !first.acceptedHandle && !first.compatibilityRequested,"A replaced handle retained capture or rendering")
        console.log("PREVIEW_CAPTURE_QT_PASS");Qt.quit()
      }
      root.phase++
    }
  }
}
'''.replace('CLIENT', json.dumps(client)))
    env = dict(os.environ, PATH=str(folder)+':'+os.environ['PATH'], CAPTURE_TEST_DIR=tmp,
               QT_QPA_PLATFORM='offscreen', XDG_RUNTIME_DIR=str(folder/'runtime'),
               XDG_CACHE_HOME=str(folder/'cache'), XDG_CONFIG_HOME=str(folder/'config'),
               DBUS_SESSION_BUS_ADDRESS='unix:path=/dev/null', QT_QUICK_CONTROLS_STYLE='Basic')
    for key in ('WAYLAND_DISPLAY', 'DISPLAY', 'HYPRLAND_INSTANCE_SIGNATURE'):
        env.pop(key, None)
    result = subprocess.run(['qs', '-p', str(folder/'shell.qml')], env=env, capture_output=True, text=True, timeout=8)
    output = result.stdout+result.stderr
    assert result.returncode == 0 and 'PREVIEW_CAPTURE_QT_PASS' in output, output
    assert not any(error in output for error in ('Binding loop', 'ReferenceError', 'TypeError', 'Cannot assign', 'Cannot read')), output
    calls = (folder/'calls').read_text().splitlines()
    assert calls.count('-j clients') == 14, calls
    print('Qt capture: burst sharing, late activation, stale reply rejection and bounded resize recovery passed')
