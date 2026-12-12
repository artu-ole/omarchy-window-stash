#!/usr/bin/env python3
"""Exercise shortcut preparation and native event validation without a desktop."""
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT/'ui/StashPreviewShortcut.qml').read_text()
source = source.replace('  Process {', '  FakeProcess {')
source = source.replace('  required property var stash', '''
  component FakeProcess:Item {
    property bool running:false
    property var command:[]
    property var stdout:null
    property var stderr:null
    property int starts:0
    property int kills:0
    signal exited(int code)
    onRunningChanged:if(running) starts++
    function finish(code) {running=false;exited(code)}
    function signal(number) {kills++;finish(number)}
  }
  required property var stash''')

with tempfile.TemporaryDirectory(prefix='stash-shortcut-keeper-') as directory:
    folder = Path(directory)
    for name in ('runtime', 'cache', 'config'):
        (folder/name).mkdir(mode=0o700)
    (folder/'StashPreviewShortcut.qml').write_text(source)
    (folder/'PreviewInteraction.js').write_text((ROOT/'ui/PreviewInteraction.js').read_text())
    (folder/'shell.qml').write_text('''pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
ShellRoot {
  id:root
  property int phase:0
  property int ticks:0
  property var received:[]
  property var resized:[]
  property var zooms:[]
  QtObject {
    id:fake
    property bool stopping:false
    property bool bridgeReloadBusy:false
    property bool lifecycleReady:true
    property bool captureAllowed:true
    property var bridgeSupportStatus:({state:"absent"})
    property var snapshot:({settings:{presentation:"previews",floatingPreviewInteraction:"off",floatingPreviewSizing:"preset"},windows:[{id:"one",phase:"stashed"}]})
  }
  StashPreviewShortcut {
    id:shortcut;stash:fake
    onGesture:function(serial,phase,x,y) {root.received=root.received.concat([{serial:serial,phase:phase,x:x,y:y}])}
    onResizeGesture:function(serial,phase,x,y) {root.resized=root.resized.concat([{serial:serial,phase:phase,x:x,y:y}])}
    onZoomGesture:function(steps,x,y) {root.zooms=root.zooms.concat([[steps,x,y]])}
  }
  function check(value,message) {if(!value) throw new Error(message)}
  function process() {return shortcut.children.find(function(item) {return item.objectName==="preview-shortcut-prepare"})}
  function cursorProcess() {return shortcut.children.find(function(item) {return item.objectName==="preview-resize-cursor"})}
  function enabled(value) {fake.snapshot={settings:{presentation:"previews",floatingPreviewInteraction:value ? "on" : "off",floatingPreviewSizing:"preset"},windows:[{id:"one",phase:"stashed"}]}}
  Timer {
    interval:30;repeat:true;running:true
    onTriggered: {
      try {
        root.ticks++
        if(root.phase===0) {
          check(!shortcut.wanted && process().starts===0,"Disabled interaction loaded native code")
          check(!shortcut.nativeEvent("window-stash-super-click","1,press,100,200"),"Disabled shortcut accepted a gesture")
          enabled(true);root.phase=1;root.ticks=0
        } else if(root.phase===1 && root.ticks>=6) {
          check(shortcut.wanted && process().starts===1 && process().running,"Standard/Still activation did not prepare before the first click")
          check(process().command[process().command.length-1]==="--prepare","Preparation tried to create an input owner")
          shortcut.message({state:"building"});check(shortcut.status.state==="building","Build progress was lost")
          shortcut.message({state:"ready"});process().finish(0)
          check(shortcut.status.state==="ready" && !shortcut.error,"Prepared support did not become ready")
          root.phase=2;root.ticks=0
        } else if(root.phase===2 && root.ticks>=6) {
          check(process().starts===1,"Snapshot updates repeatedly prepared native support")
          var invalid=["","0,press,1,2","-1,press,1,2","4294967296,press,1,2","1.5,press,1,2","NaN,press,1,2",
            "1,unknown,1,2","1,press,NaN,2","1,press,1,Infinity","1,press,,2","1,press,1, ","1,press,1000001,2","1,press,1,2,3"]
          invalid.forEach(function(value) {check(!shortcut.nativeEvent("window-stash-super-click",value),"Malformed event accepted: "+value)})
          check(!shortcut.nativeEvent("custom","1,press,1,2"),"Unrelated event accepted")
          for(const data of ["0,1,2","1,,2","1,NaN,2","-9,1,2","1,2,3,4"]) {
            check(!shortcut.nativeEvent("window-stash-super-zoom",data),"Invalid zoom accepted")
          }
          check(shortcut.nativeEvent("window-stash-super-zoom","-0.5,-1200,12.25")
            && JSON.stringify(root.zooms)==="[[-0.5,-1200,12.25]]","Zoom lost fractional steps or global position")
          check(!shortcut.nativeEvent("window-stash-super-resize","1,press,1,2") && !root.resized.length,"A click-only/preset policy accepted right resize")
          check(root.received.length===0,"Invalid events reached the cards")
          check(shortcut.nativeEvent("window-stash-super-click","4294967295,press,-1200.5,260.25"),"Valid negative-origin event rejected")
          check(shortcut.nativeEvent("window-stash-super-click","4294967295,release,-1200.5,260.25"),"Valid release rejected")
          check(shortcut.nativeEvent("window-stash-super-click","2,cancel,-1200,260"),"Valid cancellation rejected")
          check(shortcut.nativeEvent("window-stash-super-click","3,move,-1200,260"),"Valid drag motion rejected")
          check(shortcut.nativeEvent("window-stash-super-click","3,drag-release,-1200,260"),"Valid drag release rejected")
          check(root.received.length===5 && root.received[0].x===-1200.5,"Event parser lost exact global coordinates")
          enabled(false);enabled(true);root.phase=3;root.ticks=0
        } else if(root.phase===3 && root.ticks>=6) {
          check(process().starts===2,"Enabling interaction did not retry support")
          shortcut.message({state:"unavailable",error:"Reload preview support"});process().finish(1)
          check(shortcut.error==="Reload preview support","Legacy bridge update guidance was lost")
          root.phase=4;root.ticks=0
        } else if(root.phase===4 && root.ticks>=6) {
          check(process().starts===2,"Failed support retried in a loop")
          fake.bridgeReloadBusy=true
          check(!shortcut.wanted && !shortcut.nativeEvent("window-stash-super-click","3,press,1,2"),"Reload permitted a new activation")
          fake.bridgeReloadBusy=false;fake.bridgeSupportStatus={state:"current",loadedVersion:"new"}
          root.phase=5;root.ticks=0
        } else if(root.phase===5 && root.ticks>=6) {
          check(process().starts===3 && process().running,"Completed native reload did not prepare the shortcut again")
          fake.captureAllowed=false
          check(!process().running && process().kills===1 && shortcut.status.state==="idle","Hiding previews did not cancel preparation")
          fake.captureAllowed=true;root.phase=6;root.ticks=0
        } else if(root.phase===6 && root.ticks>=6) {
          check(process().starts===4,"Resuming visible previews did not prepare support")
          shortcut.message({state:"ready"});process().finish(0)
          enabled(false)
          check(!shortcut.wanted,"Preset-only previews prepared disabled interaction")
          fake.snapshot={settings:{presentation:"previews",floatingPreviewInteraction:"off",floatingPreviewSizing:"free"},windows:[{id:"one",phase:"stashed"}]}
          check(shortcut.resizeWanted && shortcut.wanted,"View-only free previews did not prepare corner gestures")
          root.phase=7;root.ticks=0
        } else if(root.phase===7 && root.ticks>=6) {
          check(process().starts===5,"View-only corner gestures did not prepare native support")
          shortcut.message({state:"ready"})
          check(!shortcut.cornerReady,"A stale click-only ready message claimed corner drag support")
          shortcut.message({state:"ready",cornerResize:true});process().finish(0)
          check(shortcut.cornerReady && !shortcut.rightReady,"Legacy corner support claimed right resize")
          check(!shortcut.cursorReady && !shortcut.setResizeCursor(10,"top-left") && cursorProcess().starts===0,"An older bridge received an unsupported cursor command")
          check(!shortcut.nativeEvent("window-stash-super-resize","1,press,1,2"),"An older bridge accepted a right resize event")
          shortcut.message({state:"ready",cornerResize:true,rightResize:true})
          check(shortcut.rightReady,"Verified right resize support did not become ready")
          var invalid=["0,press,1,2","1,unknown,1,2","1,move,NaN,2","1,release,1,Infinity","1,cancel,1,2,3"]
          invalid.forEach(function(value) {check(!shortcut.nativeEvent("window-stash-super-resize",value),"Malformed right event accepted")})
          ;["press","move","drag-release","release","cancel"].forEach(function(phase) {
            check(shortcut.nativeEvent("window-stash-super-resize","17,"+phase+",-1200.5,260.25"),"Right resize phase rejected: "+phase)
          })
          check(root.resized.length===5 && root.received.length===5 && root.resized[0].x===-1200.5,"Right resize stream mixed with activation or lost coordinates")
          shortcut.message({state:"ready",cornerResize:true,rightResize:true,resizeCursor:true})
          check(shortcut.cursorReady,"Verified resize cursor support was unavailable")
          ;[0,-1,1.5,4294967296,Infinity,"12"].forEach(function(serial) {
            check(!shortcut.setResizeCursor(serial,"top-left"),"Malformed cursor serial accepted")
          })
          ;["left","unknown","top-left'}) end; error('injected",null].forEach(function(corner) {
            check(!shortcut.setResizeCursor(10,corner),"Unvalidated corner entered Lua")
          })
          check(cursorProcess().starts===0,"Rejected cursor data launched a process")
          ;["top-left","top-right","bottom-left","bottom-right"].forEach(function(corner,index) {
            var serial=700+index
            check(shortcut.setResizeCursor(serial,corner),"Accepted cursor corner was rejected")
            var command=cursorProcess().command
            check(command[0]==="hyprctl" && command[1]==="repl" && command[2].indexOf("serial="+serial)>=0 && command[2].indexOf("corner='"+corner+"'")>=0,"Resize confirmation used the wrong serial/corner or a shell")
            cursorProcess().finish(0)
            check(shortcut.setResizeCursor(serial,"") && cursorProcess().command[2].indexOf("corner=''")>=0,"Terminal resize did not decline its cursor")
            cursorProcess().finish(0)
          })
          check(cursorProcess().starts===8,"Cursor updates launched per-move or duplicate processes")
          check(shortcut.setResizeCursor(710,"top-left") && shortcut.setResizeCursor(711,"bottom-right"),"Busy cursor process lost its pending latest request")
          check(shortcut.nativeEvent("window-stash-super-resize","711,release,1,2"),"Release fixture did not reach the cursor queue")
          cursorProcess().finish(0)
          check(cursorProcess().starts===9 && !shortcut.pendingCursor,"A queued confirmation ran after its physical release")
          check(shortcut.setResizeCursor(712,"top-left"),"Policy cancellation fixture did not begin")
          enabled(true)
          check(!shortcut.resizeWanted && !shortcut.cornerReady && !shortcut.rightReady && !shortcut.cursorReady,"Preset sizing retained resize support")
          check(!shortcut.setResizeCursor(713,"bottom-left"),"Preset sizing confirmed an unaccepted gesture")
          check(shortcut.setResizeCursor(712,""),"A policy change prevented cleanup of its prior cursor")
          cursorProcess().finish(0)
          check(cursorProcess().starts===11 && cursorProcess().command[2].indexOf("serial=712,corner=''")>=0,"The pending terminal cleanup was discarded")
          cursorProcess().finish(0)
          root.phase=8;root.ticks=0
        } else if(root.phase===8 && root.ticks>=6) {
          check(process().starts===6,"Switching to click-only gestures did not recheck support")
          shortcut.message({state:"ready"});process().finish(0)
          fake.snapshot={settings:{presentation:"previews",floatingPreviewInteraction:"on",floatingPreviewSizing:"free"},windows:[{id:"one",phase:"stashed"}]}
          check(shortcut.wanted && !shortcut.cornerReady,"Size policy change reused an old capability result")
          root.phase=9;root.ticks=0
        } else if(root.phase===9 && root.ticks>=6) {
          check(process().starts===7,"Enabling free sizing while interaction stayed on did not recheck corner support")
          shortcut.message({state:"ready",cornerResize:true});process().finish(0)
          check(shortcut.cornerReady,"Rechecked free-corner gestures were unavailable")
          fake.bridgeSupportStatus={state:"current",loadedVersion:"newer"}
          check(!shortcut.cornerReady,"Reloading a bridge kept stale capability readiness")
          root.phase=10;root.ticks=0
        } else if(root.phase===10 && root.ticks>=6) {
          check(process().starts===8,"A native upgrade did not recheck an already-ready shortcut")
          shortcut.message({state:"ready",cornerResize:true,interactiveResize:true,rightResize:true});process().finish(0)
          check(shortcut.cornerReady && shortcut.rightReady && shortcut.status.interactiveResize,"Rechecked native upgrade lost interactive/right resizing support")
          fake.snapshot={settings:{presentation:"previews",floatingPreviewInteraction:"off",floatingPreviewLock:"locked"},windows:[{id:"one",phase:"stashed"}]}
          check(!shortcut.wanted,"Locked view-only previews prepared corner gestures")
          fake.stopping=true
          check(!shortcut.wanted,"Plugin shutdown left activation enabled")
          console.log("PREVIEW_SHORTCUT_KEEPER_QT_PASS");Qt.quit()
        }
      } catch(error) {console.error("PREVIEW_SHORTCUT_KEEPER_QT_FAIL: "+error);Qt.exit(1)}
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
    assert result.returncode == 0 and 'PREVIEW_SHORTCUT_KEEPER_QT_PASS' in output, output
    assert not any(message in output for message in ('Binding loop', 'ReferenceError', 'TypeError', 'Cannot assign', 'Cannot read')), output
    print('Qt shortcut preparation: opt-in lifecycle, one attempt, native reload recovery, cancellation and bounded native-event validation passed')
