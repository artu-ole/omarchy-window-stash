#!/usr/bin/env python3
"""Check passive file-drop registry lifetime and live feedback offscreen."""
import os
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
source = (ROOT/'ui/StashPreviewDropTargets.qml').read_text()
source = source.replace('  Process {', '  FakeProcess {')
source = source.replace('  required property var stash', '''
  component FakeProcess:Item {
    property bool running:false
    property bool stdinEnabled:false
    property var command:[]
    property var stdout:null
    property var stderr:null
    property int starts:0
    property int kills:0
    property var writes:[]
    signal started()
    signal exited(int code)
    onRunningChanged:if(running) {starts++;started()}
    function write(value) {writes=writes.concat([JSON.parse(value)])}
    function finish(code) {running=false;exited(code)}
    function signal(number) {kills++;finish(number)}
  }
  required property var stash''')

with tempfile.TemporaryDirectory(prefix='stash-drop-targets-') as directory:
    folder = Path(directory)
    for name in ('runtime', 'cache', 'config'):
        (folder/name).mkdir(mode=0o700)
    (folder/'StashPreviewDropTargets.qml').write_text(source)
    (folder/'PreviewInteraction.js').write_text((ROOT/'ui/PreviewInteraction.js').read_text())
    (folder/'shell.qml').write_text('''pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
ShellRoot {
  id:root
  property int phase:0
  property int ticks:0
  QtObject {
    id:fake
    property bool stopping:false
    property bool bridgeReloadBusy:false
    property bool lifecycleReady:true
    property bool captureAllowed:true
    property var raised:[]
    function previewContentPressed(monitor,id) {raised=raised.concat([monitor+"/"+id])}
    property var bridgeSupportStatus:({state:"current"})
    property var snapshot:({settings:{presentation:"previews",floatingPreviewInteraction:"off"}})
  }
  StashPreviewDropTargets {
    id:drops;stash:fake
    targets:[{id:"first",monitor:"test",viewKey:"preview:first",bounds:{x:-1280,y:50,width:280,height:180},
      rect:{x:-1280,y:50,width:280,height:180},excludeRects:[],order:0,eligible:true}]
  }
  function check(value,message) {if(!value) throw new Error(message)}
  function process() {return drops.children.find(function(item) {return item.objectName==="preview-drop-targets-worker"})}
  function enable(value) {fake.snapshot={settings:{presentation:"previews",floatingPreviewInteraction:value ? "on" : "off"}}}
  function setting(key,value) {fake.snapshot={settings:Object.assign({},fake.snapshot.settings,{[key]:value})}}
  Timer {
    interval:30;repeat:true;running:true
    onTriggered: {
      try {
        root.ticks++
        if(root.phase===0) {
          check(!drops.wanted && process().starts===0,"Disabled interaction started a file-drop helper")
          check(!drops.nativeEvent("window-stash-drag-target","1,enter,first"),"Disabled registry accepted hover feedback")
          enable(true);root.phase=1;root.ticks=0
        } else if(root.phase===1 && root.ticks>=4) {
          check(drops.wanted && process().starts===1 && process().running,"Eligible passive preview did not start its own registry")
          check(process().command[0]==="python3" && process().command.length===2,"Registry helper invocation is malformed")
          check(process().writes.length>=1 && process().writes[0].targets[0].id==="first","Initial registry scene was not sent")
          drops.message({state:"ready",targetId:"",targetRevision:0,dropRevision:0,dragActive:false})
          var invalid=["","0,enter,first","1.5,enter,first","NaN,enter,first","1,unknown,first","1,enter,unknown","1,drop,","1,enter,first,extra"]
          invalid.forEach(function(value) {check(!drops.nativeEvent("window-stash-drag-target",value),"Malformed/unknown drag event accepted: "+value)})
          check(!drops.nativeEvent("other","1,enter,first"),"Unrelated native event changed DND state")
          check(drops.nativeEvent("window-stash-drag-target","1,enter,first") && drops.feedbackIds[0]==="first","Target enter did not refresh the passive preview")
          check(!drops.nativeEvent("window-stash-drag-target","1,leave,first") && drops.feedbackIds.length===1,"Stale event cleared a current hover")
          check(drops.nativeEvent("window-stash-drag-target","2,leave,first") && !drops.feedbackIds.length,"Target leave retained live capture")
          check(drops.nativeEvent("window-stash-drag-target","3,enter,first"),"Second drag could not enter target")
          check(drops.nativeEvent("window-stash-drag-target","4,drop,first"),"Drop did not trigger post-drop capture")
          check(drops.nativeEvent("window-stash-drag-target","5,end,first") && drops.feedbackIds[0]==="first","Protocol end cut off post-drop capture")
          root.phase=2;root.ticks=0
        } else if(root.phase===2 && root.ticks>=55) {
          check(!drops.feedbackIds.length,"Post-drop capture did not return to the saved policy")
          check(process().writes.length>=4,"Registry did not renew its bounded native lease")
          drops.message({state:"ready",targetId:"first",targetRevision:6,dropRevision:1,dragActive:true})
          check(drops.feedbackIds[0]==="first","Helper status could not recover a missed native event")
          drops.targets=drops.targets.map(function(target) {return Object.assign({},target,{eligible:false})})
          check(!drops.wanted && !process().running && !drops.feedbackIds.length,"Unready scene retained routing/live feedback")
          check(process().writes[process().writes.length-1].targets.length===0 && process().kills===1,"Losing the last target did not clear and close its registry")
          drops.targets=drops.targets.map(function(target) {return Object.assign({},target,{eligible:true})})
          root.phase=3;root.ticks=0
        } else if(root.phase===3 && root.ticks>=4) {
          check(process().starts===2,"Recovered target did not reacquire its own registry")
          drops.message({state:"unavailable",error:"Reload preview support"});process().finish(1)
          check(drops.error==="Reload preview support","Native capability failure lost update guidance")
          root.phase=4;root.ticks=0
        } else if(root.phase===4 && root.ticks>=10) {
          check(process().starts===2,"Failed support restarted in a loop")
          fake.bridgeReloadBusy=true
          check(!drops.wanted && !drops.feedbackIds.length,"Bridge reload retained file-drop routing")
          fake.bridgeReloadBusy=false;fake.bridgeSupportStatus={state:"current",version:"new"}
          root.phase=5;root.ticks=0
        } else if(root.phase===5 && root.ticks>=4) {
          check(process().starts===3,"Completed bridge update did not retry drop support")
          check(drops.nativeEvent("window-stash-drag-target","1,enter,first"),"New bridge inherited an obsolete event revision")
          fake.captureAllowed=false
          check(!drops.wanted && !process().running && !drops.feedbackIds.length,"DPMS/lock retained passive drop targets")
          fake.captureAllowed=true;root.phase=6;root.ticks=0
        } else if(root.phase===6 && root.ticks>=4) {
          check(process().starts===4,"Visible capture did not restore the drop registry")
          fake.snapshot={settings:{presentation:"previews",floatingPreviewInteraction:"always"}}
          var writes=process().writes.length
          setting("floatingPreviewKeyboardFocus","hover")
          check(process().writes.length===writes,"Pointer-only input renewed an inapplicable focus policy")
          setting("floatingPreviewKeyboard","click")
          check(process().writes.length===writes+1 && JSON.stringify(process().writes[writes])===drops.requestStamp,
            "Enabling follow-pointer focus did not immediately renew the existing scene request")
          setting("dockOpacity",50)
          check(process().writes.length===writes+1,"An unrelated setting renewed the focus policy")
          setting("floatingPreviewKeyboardFocus","click")
          check(process().writes.length===writes+2,"Leaving follow-pointer focus did not immediately renew")
          var owner="a".repeat(32)
          drops.message({state:"ready",sceneOwner:owner,activeId:"",hoverId:"first",alwaysRevision:1})
          check(drops.hoverId==="first" && drops.activeId==="","Hover stole active focus")
          check(drops.nativeEvent("window-stash-always",owner+",2,first,,DP-1"),"Always press event lost")
          drops.message({state:"ready",sceneOwner:owner,activeId:"",hoverId:"first",alwaysRevision:1})
          check(drops.activeId==="first" && !drops.hoverId && drops.keyboardMonitor==="DP-1","Stale renewal overrode native input")
          check(!drops.nativeEvent("window-stash-always","b".repeat(32)+",3,,first"),"Unrelated scene received feedback")
          check(drops.nativeEvent("window-stash-always",owner+",3,first,first,") && !drops.keyboardMonitor && drops.activeId==="first",
            "Losing actual keyboard focus left a cue on the still-active preview")
          drops.message({state:"ready",sceneOwner:owner,activeId:"first",hoverId:"",keyboardMonitor:"DP-1",alwaysRevision:4})
          check(drops.keyboardMonitor==="DP-1","Status renewal could not recover a missed focus event")
          fake.snapshot={settings:{presentation:"previews",floatingPreviewInteraction:"always",floatingPreviewOverlap:"allow"}}
          var id="c".repeat(32),press=owner+",7,"+id+",DP-1"
          drops.targets=drops.targets.map(function(t) {return Object.assign({},t,{id:id})})
          drops.clearAlways()
          check(drops.nativeEvent("window-stash-preview-press",press) && !fake.raised.length,"Early press bypassed owner verification")
          drops.message({state:"ready",sceneOwner:owner,activeId:"",hoverId:"",alwaysRevision:0})
          check(fake.raised[0]==="DP-1/"+id && drops.raiseAck===7 && JSON.parse(drops.requestStamp).raiseAck===7,
            "The first validated press was not acknowledged")
          check(!drops.nativeEvent("window-stash-preview-press",press) && fake.raised.length===1,"An old press redelivered")
          check(!drops.nativeEvent("window-stash-preview-press","b".repeat(32)+",8,"+id+",DP-1"),"A foreign press raised a window")
          enable(false)
          check(!drops.hoverId && !drops.activeId && !drops.keyboardMonitor,"Disabled Always retained native focus")
          check(!drops.wanted && !process().running,"Interaction Off retained a passive DND destination")
          fake.stopping=true
          console.log("PREVIEW_DROP_TARGETS_QT_PASS");Qt.quit()
        }
      } catch(error) {console.error("PREVIEW_DROP_TARGETS_QT_FAIL: "+error);Qt.exit(1)}
    }
  }
}
''')
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen', QT_QPA_PLATFORMTHEME='generic',
               QT_QUICK_CONTROLS_STYLE='Basic', QSG_RHI_BACKEND='software',
               XDG_RUNTIME_DIR=str(folder/'runtime'), XDG_CACHE_HOME=str(folder/'cache'),
               XDG_CONFIG_HOME=str(folder/'config'), DBUS_SESSION_BUS_ADDRESS='unix:path=/dev/null')
    for key in ('WAYLAND_DISPLAY', 'DISPLAY', 'HYPRLAND_INSTANCE_SIGNATURE'):
        env.pop(key, None)
    result = subprocess.run(['qs', '-p', str(folder/'shell.qml')], env=env,
                            capture_output=True, text=True, timeout=10)
    output = result.stdout+result.stderr
    assert result.returncode == 0 and 'PREVIEW_DROP_TARGETS_QT_PASS' in output, output
    assert not any(value in output for value in ('Binding loop', 'ReferenceError', 'TypeError', 'Cannot assign', 'Cannot read')), output
    print('Qt preview drops: independent scene lease, bounded renewals, exact feedback, post-drop capture, policy/DPMS/reload cleanup and capability recovery passed')
