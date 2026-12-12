#!/usr/bin/env python3
"""Exercise the actual preview controls/mapping with capture and input stubbed."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='stash-interactive-cards-') as directory:
    folder = Path(directory)
    shutil.copytree(ROOT/'ui', folder/'ui')
    for name in ('Commons', 'Ui'):
        (folder/name).symlink_to('/usr/share/omarchy/shell/'+name, target_is_directory=True)
    for name in ('runtime', 'cache', 'config'):
        (folder/name).mkdir(mode=0o700)
    (folder/'ui/StashPreviewImage.qml').write_text('''import QtQuick
Item {
  property var stash
  property var record
  property string mode:"still"
  property bool active:false
  property bool resizing:false
  property int resizeEpoch:0
  property string animations:"off"
  property string animationSpeed:"normal"
  property size sourceSize:Qt.size(640,420)
  readonly property bool eligible:active
  readonly property bool hasContent:active
  property int refreshCount:0
  function contentRect() {return {x:2,y:3,width:width-4,height:height-6}}
  function refreshFrame() {if(active && mode==="still") {refreshCount++;return true};return false}
  function details() {return {captureActive:active,live:active && mode==="live",hasContent:hasContent,sourceSize:sourceSize}}
}
''')
    (folder/'shell.qml').write_text('''pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Window
import QtTest
import Quickshell
import "ui"
import "ui/PreviewInteraction.js" as Interaction

ShellRoot {
  id:root
  property int phase:0
  property var first:({id:"first",phase:"stashed",size:[640,420],title:"First",app:"test"})
  property var second:({id:"second",phase:"stashed",size:[640,420],title:"Second",app:"test"})
  QtObject {
    id:fake
    property var pendingCloseIds:({})
    property var saved:({})
    property string alwaysPreviewActiveId:""
    property string alwaysPreviewHoverId:""
    property string alwaysPreviewKeyboardMonitor:""
    property var previewInteractionRequest:null
    property var previewInteractionPendingRequest:null
    property bool previewInteractionStopping:false
    property bool previewInteractiveResizeReady:true
    property var lifecycleReady:undefined
    property bool deferStop:false
    property var previewInteractionStatus:({state:"idle"})
    property string previewInteractionError:""
    property bool pointerKnown:true
    property point pointerPosition:Qt.point(-1500,200)
    property int begun:0
    property string ended:""
    property string restored:""
    property int contextOpened:0
    signal pointerClicked(real x,real y,int button)
    signal snapshotChanged()
    function groupClosing(group) {return false}
    function positionPending(key) {return false}
    function recordPreviewPosition(m,key,x,y,width) {}
    function restorePreviewWindow(id,screen) {restored=id}
    function openContext(group,screen,point) {contextOpened++}
    function closeGroup(group,screen) {}
    function closeWindows(windows,screen) {}
    function screenMonitor(screen) {return {name:screen,x:-1600,y:50}}
    function previewInteractionMatches(id,monitor,key) {return Interaction.matches(previewInteractionRequest,id,monitor,key)}
    function beginPreviewInteraction(record,monitor,key,rect,excludeRects) {
      begun++;ended=""
      previewInteractionRequest={id:record.id,monitor:monitor,viewKey:key,rect:rect,excludeRects:excludeRects}
      previewInteractionStatus={state:"active",id:record.id}
      pointerPosition=Qt.point(rect.x+rect.width/2,rect.y+rect.height/2)
      return true
    }
    function updatePreviewInteraction(id,monitor,key,rect,excludeRects) {
      if(previewInteractionMatches(id,monitor,key)) previewInteractionRequest={id:id,monitor:monitor,viewKey:key,rect:rect,excludeRects:excludeRects}
    }
    function endPreviewInteraction(reason) {
      ended=reason
      if(deferStop && previewInteractionRequest) {previewInteractionStopping=true;previewInteractionStatus={state:"stopping",reason:reason}}
      else acknowledgeStop()
    }
    function acknowledgeStop() {previewInteractionRequest=null;previewInteractionStopping=false;previewInteractionStatus={state:"ended",reason:ended}}
  }
  Window {
    id:window;width:1280;height:800;visible:true
    TestEvent {id:events}
    StashFloatingPreviews {
      id:previews;stash:fake
      config:({presentation:"previews",animations:"off",floatingPlacement:"free",dragMotion:"physics",floatingPreviewSizing:"free",floatingPreviewScale:"100",floatingPreviewUpdate:"still",floatingPreviewTitles:"hidden",floatingPreviewFrame:"hidden",floatingPreviewLock:"unlocked",floatingPreviewInteraction:"on",floatingPreviewActivation:"explicit",floatingPreviewKeyboard:"mouse",floatingPreviewInteractionFps:"60",floatingPreviewControls:"always"})
      area:({x:0,y:26,width:1280,height:774})
      coordinateRoot:window.contentItem;screenName:"test";monitor:({x:-1600,y:50})
      savedPositions:fake.saved;groups:[{key:"window:first",windows:[root.first]}];active:true
    }
  }
  function check(value,message) {if(!value) throw new Error(message)}
  function near(actual,expected,message) {check(Math.abs(actual-expected)<.1,message+": "+actual+" vs "+expected)}
  function one() {return previews.cardList()[0]}
  function dragToolbar(button,mode) {
    const locked=mode==="locked"
    const rect=one().details().interaction[button+"Rect"],surface=window.contentItem
    const x=Math.round(rect.x+rect.width/2),y=Math.round(rect.y+rect.height/2)
    const left=one().x,top=one().y,dx=left>400 ? -64 : 64,dy=top>300 ? -24 : 24
    events.mousePress(surface,x,y,Qt.LeftButton,Qt.NoModifier,0)
    events.mouseMove(surface,x+3,y+1,0,Qt.LeftButton,Qt.NoModifier)
    check(!one().held,"Pointer jitter started a toolbar drag")
    events.mouseMove(surface,x+dx/2,y+dy/2,0,Qt.LeftButton,Qt.NoModifier)
    check(one().held===!locked,"Toolbar grab ignored placement policy on "+button)
    if(!locked) near(one().x,left+dx/2,"Toolbar drag skipped the first move")
    events.mouseMove(surface,x+dx,y+dy,0,Qt.LeftButton,Qt.NoModifier)
    near(one().x,left+(locked ? 0 : dx),"Toolbar drag lost its horizontal grab point")
    near(one().y,top+(locked ? 0 : dy),"Toolbar drag lost its vertical grab point")
    if(mode==="cancel") {
      setting("floatingPreviewLock","locked")
      check(!one().held,"Locking during a toolbar drag left the preview held")
      setting("floatingPreviewLock","unlocked")
    }
    events.mouseRelease(surface,x+dx,y+dy,Qt.LeftButton,Qt.NoModifier,0)
    check(!one().held && !fake.restored && !fake.contextOpened,"Toolbar drag clicked a button or stayed held")
  }
  function image(card) {return card.children.find(function(item) {return item.objectName==="floating-preview-source"})}
  function find(item,name) {
    if(item.objectName===name) return item
    for(var index=0;index<item.children.length;index++) {var child=find(item.children[index],name);if(child) return child}
    return null
  }
  function setting(key,value) {var next=Object.assign({},previews.config);next[key]=value;previews.config=next}
  Timer {
    interval:35;repeat:true;running:true
    onTriggered: {
      try {
        if(root.phase===0) {
          check(one() && one().interactionEnabled,"Interactive card was not constructed")
          check(one().lifecycleAvailable,"A stub without lifecycle state lost compatibility")
          var interact=find(window.contentItem,"floating-preview-interact")
          fake.lifecycleReady=false
          check(!one().lifecycleAvailable && !interact.enabled,"Lifecycle restart advertised a usable Interact control")
          check(!one().beginNativeInteraction() && fake.begun===0,"Lifecycle restart accepted a new interaction")
          fake.lifecycleReady=true
          check(interact.enabled,"Lifecycle readiness did not re-enable Interact")
          check(!one().titleVisible && !one().frameVisible,"Interaction added permanent title/frame chrome")
          check(one().canResize && one().details().resizeRects.every(function(handle) {return handle.enabled}),
            "Default-off interaction resizing removed ordinary view-only handles")
          setting("floatingPreviewActivation","ignore")
          one().activatePrimary()
          check(fake.restored==="" && fake.begun===0,"Manual ignore restored or activated a passive preview")
          setting("floatingPreviewInteraction","off")
          one().activatePrimary()
          check(fake.restored==="" && !interact.visible,"Off ignore restored or offered manual interaction")
          var restore=find(window.contentItem,"floating-preview-restore")
          check(restore.visible,"Off ignore hid explicit Restore")
          restore.clicked()
          check(fake.restored==="first","Explicit Restore did not work with input disabled")
          fake.restored="";setting("floatingPreviewActivation","click")
          one().activatePrimary()
          check(fake.restored==="first" && fake.begun===0,"Off changed existing first-click installations")
          fake.restored="";setting("floatingPreviewInteraction","always")
          fake.lifecycleReady=false;one().activatePrimary()
          check(fake.restored==="" && fake.begun===0 && !one().beginNativeInteraction(),"Unavailable Always preview restored or started a manual session")
          fake.lifecycleReady=true
          check(restore.visible && !interact.visible && !one().canResize && one().canShortcutResize,
            "Always controls or hidden-handle resize policy is wrong")
          fake.alwaysPreviewHoverId="first"
          check(!one().details().interaction.keyboardFocused,"Hover alone displayed keyboard focus")
          fake.alwaysPreviewActiveId="first";fake.alwaysPreviewKeyboardMonitor="test"
          check(!one().details().interaction.keyboardFocused,"A pointer-only preview displayed keyboard focus")
          setting("floatingPreviewKeyboard","click")
          check(one().details().interaction.keyboardFocused,"Borderless keyboard-focused preview had no focus cue")
          fake.alwaysPreviewKeyboardMonitor="other"
          check(!one().details().interaction.keyboardFocused,"A replica on another monitor claimed keyboard focus")
          fake.alwaysPreviewKeyboardMonitor="test";fake.alwaysPreviewActiveId=""
          check(!one().details().interaction.keyboardFocused,"Focus cue outlived native ownership")
          fake.alwaysPreviewHoverId="";fake.alwaysPreviewKeyboardMonitor="";setting("floatingPreviewKeyboard","mouse")
          setting("floatingPreviewInteractionResize","on")
          check(one().canResize,"Always ignored enabled resize handles")
          setting("floatingPreviewInteractionResize","off")
          var manage=find(window.contentItem,"floating-preview-manage")
          setting("floatingPreviewLock","locked")
          dragToolbar("manage","locked")
          setting("floatingPreviewLock","unlocked")
          dragToolbar("restore")
          events.mouseClick(manage,12,12,Qt.LeftButton,Qt.NoModifier,0)
          check(fake.contextOpened===1,"Always Manage did not open window actions")
          fake.contextOpened=0;restore.clicked()
          check(fake.restored==="first","Always explicit Restore did not restore")
          fake.restored="";setting("floatingPreviewInteraction","on");setting("floatingPreviewActivation","explicit")
          one().activatePrimary()
          check(fake.restored==="first" && fake.begun===0,"Explicit default stopped ordinary click-to-restore")
          fake.restored="";setting("floatingPreviewActivation","click")
          fake.previewInteractiveResizeReady=false
          one().activatePrimary()
          check(fake.restored==="" && fake.begun===1,"First-click activation was forwarded as restore")
          check(!one().canResize && one().nativeExcludeRects().length===1,
            "Missing interaction-resize preference did not preserve full application content")
          check(one().details().resizeRects.every(function(handle) {return !handle.enabled && !handle.visible}),
            "Default-off interaction resizing left distracting active handles")
          var bounds=one().nativeImageRect()
          check(one().shortcutHit(bounds.x+1,bounds.y+1),"Default-off handles kept a dead corner inside application content")
          setting("floatingPreviewInteractionResize","on");one().syncNativeInteraction()
          check(!one().canResize && fake.previewInteractionRequest.excludeRects.length===9,
            "Preparing native support failed to reserve handles before enabling active resizing")
          fake.previewInteractiveResizeReady=true
        } else if(root.phase===1) {
          check(one().interactionActive && !one().canMove && one().canResize,"Active preview did not retain protected resize handles")
          check(image(one()).mode==="live" && previews.config.floatingPreviewUpdate==="still","Active interaction did not force live capture independently")
          check(previews.details().world.bodies[0].frozen,"Active miniature physics was not frozen")
          var request=fake.previewInteractionRequest,details=one().details()
          near(request.rect.x,-1600+one().x+2,"Source mapping ignored negative monitor origin or actual captured inset")
          near(request.rect.y,50+one().y+3,"Source mapping ignored actual captured content origin")
          near(request.rect.width,one().width-4,"Source mapping used card width instead of actual image width")
          check(details.interaction.controlsVisible && request.excludeRects.length===9,"Active controls and eight handles were not excluded from application input")
          details.resizeRects.forEach(function(handle) {
            check(handle.enabled,"An active resize handle was disabled")
            var point={x:-1600+handle.rect.x+handle.rect.width/2,y:50+handle.rect.y+handle.rect.height/2}
            check(request.excludeRects.some(function(rect) {return point.x>=rect.x && point.x<=rect.x+rect.width
              && point.y>=rect.y && point.y<=rect.y+rect.height}),"An active handle would forward its press to the application")
          })
          check(details.interaction.controlsOutside && previews.inputRegions.length===2,"Active controls did not detach into their own bounded input region")
          check(!Interaction.intersection(request.rect,request.excludeRects[0]),"Detached controls still obstruct the interactive application image")
          check(request.excludeRects[0].x>=request.rect.x && request.excludeRects[0].width>0,"Control exclusion escaped the full image transform")
          setting("floatingPreviewInteractionResize","off");one().syncNativeInteraction()
          check(!one().canResize && one().nativeExcludeRects().length===1,
            "Disabling active handles retained reserved application content")
          check(one().details().resizeRects.every(function(handle) {return !handle.enabled && !handle.visible}),
            "Disabling active handles left a visible or enabled resize target")
          check(!one().beginResizeGesture("right",false),"A disabled active handle accepted resizing")
          setting("floatingPreviewInteractionResize","on");one().syncNativeInteraction()
          check(one().canResize && one().nativeExcludeRects().length===9,"Re-enabling active handles lost their protected input bounds")
          dragToolbar("interact")
          dragToolbar("manage","cancel")
          check(one().interactionActive,"Dragging a control ended the Manual session")
          var count=fake.begun;one().activatePrimary();check(fake.begun===count,"Clicking active content rearmed the native owner")
          image(one()).sourceSize=Qt.size(1200,600)
        } else if(root.phase===2) {
          near(one().width/one().height,640/420,"A source aspect update moved the active miniature beneath the pointer")
          var manage=find(window.contentItem,"floating-preview-manage")
          manage.pressed();fake.endPreviewInteraction("outside-click");manage.clicked()
          check(fake.contextOpened===0,"Manage changed into Menu after native input ended before the Qt click")
        } else if(root.phase===3) {
          check(!one().interactionRequested && one().canMove && one().canResize,"Leaving interaction did not recover miniature management")
          check(!previews.details().world.bodies[0].frozen,"Leaving interaction retained frozen physics")
          near(one().width/one().height,2,"Leaving interaction did not apply deferred source proportions")
          check(image(one()).mode==="still","Leaving interaction did not resume the saved capture policy")
          check(image(one()).refreshCount===1,"Acknowledged interaction exit did not refresh the final Still frame exactly once")
          check(root.first.size.join(",")==="640,420","Interaction rewrote the original window dimensions")
          check(one().beginNativeInteraction(),"Explicit re-entry failed")
          var stop=find(window.contentItem,"floating-preview-interact"),begun=fake.begun
          stop.pressed();fake.endPreviewInteraction("outside-click");stop.clicked()
          check(fake.begun===begun && !fake.previewInteractionRequest,"Stop rearmed interaction after native teardown raced the Qt click")
          check(one().beginNativeInteraction(),"Explicit activation after a stopped click failed")
          fake.deferStop=true;one().endNativeInteraction("manage")
          check(one().interactionBusy && !one().canMove && !one().canResize,"Manage enabled miniature gestures before native release acknowledgement")
          previews.groups=[{key:"window:first",windows:[root.second]}]
        } else if(root.phase===4) {
          check(fake.previewInteractionRequest && one().interactionBusy && !one().canMove,"Source replacement unlocked a view with native input still attached")
          check(one().displayRecord.id==="first" && image(one()).record.id==="first","Source replacement displayed another app before releasing the old app's input")
          check(previews.details().world.bodies[0].frozen,"Stopping let the active image move beneath the native hit rectangle")
          fake.acknowledgeStop();fake.deferStop=false
        } else if(root.phase===5) {
          check(!fake.previewInteractionRequest && one().displayRecord.id==="second","Native acknowledgement did not release the old displayed source")
          check(image(one()).refreshCount===1,"Ending the old source refreshed a different replacement window")
          previews.groups=[{key:"app:test",windows:[root.first,root.second]}]
        } else if(root.phase===6) {
          check(!one().beginNativeInteraction(),"A multi-window cover accepted ambiguous application input")
          setting("floatingPreviewActivation","ignore")
          setting("floatingPreviewInteraction","always");one().activatePrimary()
        } else if(root.phase===7) {
          check(previews.expanded && previews.tileList().length===2,"Interactive app group did not expand to exact windows")
          var tile=previews.tileList().find(function(item) {return item.record.id==="second"})
          setting("floatingPreviewKeyboard","click")
          fake.alwaysPreviewActiveId="first";fake.alwaysPreviewKeyboardMonitor="test"
          check(!one().details().interaction.keyboardFocused,"Group cover claimed the first tile's keyboard focus")
          check(previews.tileList().filter(function(t) {return t.details().interaction.keyboardFocused}).map(function(t) {return t.record.id}).join()==="first",
            "Keyboard focus cue did not identify the exact grouped window")
          fake.alwaysPreviewActiveId="";fake.alwaysPreviewKeyboardMonitor="";setting("floatingPreviewKeyboard","mouse")
          fake.restored="";tile.activatePrimary()
          check(fake.restored==="" && !tile.beginNativeInteraction(),"Always group tile restored or armed a manual lease")
          setting("floatingPreviewInteraction","on");setting("floatingPreviewActivation","click")
          check(tile.beginNativeInteraction(),"An exact grouped window could not enter interaction")
          check(fake.previewInteractionRequest.id==="second","Grouped interaction selected the wrong source")
          tile.interactionClipRect={x:0,y:0,width:1,height:1}
        } else if(root.phase===8) {
          check(!fake.previewInteractionRequest,"Clipping an active grouped window retained off-viewport input routing")
          var tile=previews.tileList().find(function(item) {return item.record.id==="second"})
          check(!tile.interactionFullyVisible && !tile.beginNativeInteraction(),"A clipped grouped window could acquire hidden input")
          previews.closeExpansion();setting("floatingPreviewInteraction","off")
        } else if(root.phase===9) {
          check(!one().interactionEnabled && !one().details().interaction.controlsVisible,"Disabled interaction left controls on ordinary previews")
          window.width=320;window.height=240
          previews.area={x:0,y:26,width:320,height:214}
          setting("floatingPreviewInteraction","on");setting("floatingPreviewSizing","preset");setting("floatingPreviewScale","75")
        } else if(root.phase===10) {
          one().activatePrimary()
        } else if(root.phase===11) {
          check(previews.expanded && previews.details().groupOverflow.enabled,"Small-grid fixture did not exercise clipped rows")
          var state=previews.details(),viewport=state.viewportRect
          var partial=state.tiles.find(function(tile) {var r=tile.imageRect;return r.y<viewport.y-.5 || r.y+r.height>viewport.y+viewport.height+.5})
          check(!!partial,"Small-grid fixture has no genuinely clipped thumbnail")
          check(!partial.interaction.fullyVisible,"A newly positioned clipped row retained construction-time visibility")
          var target=previews.tileList().find(function(tile) {return tile.record.id===partial.recordId})
          check(!target.beginNativeInteraction(),"A newly positioned clipped row acquired native input")
          console.log("PREVIEW_INTERACTION_CARDS_QT_PASS");Qt.quit()
        }
        root.phase++
      } catch(error) {console.error("PREVIEW_INTERACTION_CARDS_QT_FAIL: "+error);Qt.exit(1)}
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
    assert result.returncode == 0 and 'PREVIEW_INTERACTION_CARDS_QT_PASS' in output, output
    assert not any(message in output for message in ('Binding loop', 'ReferenceError', 'TypeError', 'Cannot assign', 'Cannot read')), output
    print('Qt interactive cards: explicit/click activation, real image mapping, controls, source identity, independent live capture, frozen physics, grouped input and viewport cleanup passed')
