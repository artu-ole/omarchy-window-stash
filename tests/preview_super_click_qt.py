#!/usr/bin/env python3
"""Exercise native shortcut handoff against real Qt preview cards offscreen."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='stash-super-click-qt-') as directory:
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
  property bool available:true
  readonly property bool eligible:active && available
  readonly property bool hasContent:active && available
  function contentRect() {return {x:2,y:3,width:width-4,height:height-6}}
  function refreshFrame() {return true}
  function details() {return {hasContent:hasContent,sourceSize:sourceSize}}
}
''')
    (folder/'shell.qml').write_text('''pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Window
import Quickshell
import "ui"
import "ui/PreviewInteraction.js" as Interaction

ShellRoot {
  id:root
  property int phase:0
  property int serial:0
  property var point:null
  readonly property var sceneTargets:previews.dropScene()
  property var first:({id:"first",address:"0x1",pid:11,stableId:"a",tag:"owned-a",phase:"stashed",size:[640,420],title:"First",app:"test"})
  property var second:({id:"second",address:"0x2",pid:12,stableId:"b",tag:"owned-b",phase:"stashed",size:[640,420],title:"Second",app:"test"})
  QtObject {
    id:fake
    property var pendingCloseIds:({})
    property var states:({})
    property var previewInteractionRequest:null
    property var previewInteractionPendingRequest:null
    property var previewInteractionStatus:({state:"idle"})
    property bool lifecycleReady:true
    property bool previewCornerResizeReady:true
    property bool previewRightResizeReady:true
    property var previewDropFeedbackIds:[]
    property string previewInteractionError:""
    property bool pointerKnown:false
    property point pointerPosition:Qt.point(0,0)
    property int begun:0
    property var shapes:[]
    property var cursors:[]
    function previewResizeCursor(serial,corner) {cursors=cursors.concat([{serial:serial,corner:corner}]);return true}
    property string restored:""
    signal previewContentPressed(string monitorName,string recordId)
    signal pointerClicked(real x,real y,int button)
    signal snapshotChanged()
    function groupClosing(group) {return false}
    function positionPending(key) {return false}
    function recordPreviewPosition() {}
    function restorePreviewWindow(id,screen) {restored=id}
    function openContext() {}
    function closeGroup() {}
    function closeWindows() {}
    function screenMonitor(screen) {return {name:screen,x:-1600,y:50}}
    function previewGeometryState(id) {return states[id] || null}
    function requestPreviewAspect(id,aspect,axis,settle) {shapes=shapes.concat([{id:id,aspect:aspect,axis:axis,settle:settle}]);return true}
    function previewInteractionMatches(id,monitor,key) {return Interaction.matches(previewInteractionRequest,id,monitor,key)}
    function previewInteractionPendingMatches(id,monitor,key) {return Interaction.matches(previewInteractionPendingRequest,id,monitor,key)}
    function beginPreviewInteraction(record,monitor,key,rect,excludeRects) {
      begun++
      var request={id:record.id,monitor:monitor,viewKey:key,rect:rect,excludeRects:excludeRects}
      if(previewInteractionRequest) {previewInteractionPendingRequest=request;return true}
      previewInteractionRequest=request
      previewInteractionStatus={state:"active",id:record.id};return true
    }
    function updatePreviewInteraction() {}
    function endPreviewInteraction() {previewInteractionPendingRequest=null;previewInteractionRequest=null;previewInteractionStatus={state:"idle"}}
  }
  Window {
    id:window;width:1280;height:800;visible:true
    StashFloatingPreviews {
      id:previews;stash:fake
      config:({presentation:"previews",animations:"off",floatingPlacement:"free",dragMotion:"direct",floatingPreviewSizing:"free",floatingPreviewUpdate:"still",floatingPreviewTitles:"hidden",floatingPreviewFrame:"hidden",floatingPreviewLock:"unlocked",floatingPreviewInteraction:"on",floatingPreviewActivation:"explicit",floatingPreviewControls:"always"})
      area:({x:0,y:26,width:1280,height:774});coordinateRoot:window.contentItem;screenName:"test";monitor:({x:-1600,y:50})
      savedPositions:({});groups:[{key:"window:first",windows:[root.first]}];active:true
    }
  }
  function one() {return previews.cardList()[0]}
  function image(card) {return card.children.find(function(child) {return child.objectName==="floating-preview-source"})}
  function check(value,message) {if(!value) throw new Error(message)}
  function checkControls(card) {
    const controls=card.details().interaction.controlsRect
    const expected=Interaction.controlsPlacement(card.visualRectOf(card),previews.area,controls.width,controls.height)
    check(card.controlsOutside && expected && Math.abs(controls.x-expected.x)<.1 && Math.abs(controls.y-expected.y)<.1,
      "Detached controls fell behind the preview: "+JSON.stringify({controls,expected}))
    check(card.shortcutControlHit(previews.monitor.x+expected.x+2,previews.monitor.y+expected.y+2),
      "The moving toolbar lost its hit region")
    const target=sceneTargets.find(item=>item.viewKey===card.key+":controls")
    check(target && Math.abs(target.bounds.x-previews.monitor.x-expected.x)<.1 && Math.abs(target.bounds.y-previews.monitor.y-expected.y)<.1,
      "The moving toolbar left its drop blocker behind")
  }
  function setting(key,value) {var next=Object.assign({},previews.config);next[key]=value;previews.config=next}
  function press(card) {
    var rect=card.nativeImageRect();point={x:rect.x+rect.width*.35,y:rect.y+rect.height*.7};serial++
    return previews.handleActivationShortcut(serial,"press",point.x,point.y)
  }
  function release() {return previews.handleActivationShortcut(serial,"release",point.x,point.y)}
  function endInput() {fake.endPreviewInteraction()}
  Timer {
    interval:35;repeat:true;running:true
    onTriggered: {
      try {
        if(root.phase===0) {
          check(one().interactionReady(false),"Initial preview is unavailable")
          check(press(one()) && fake.begun===0,"Shortcut press acquired application input before physical release")
          check(release() && fake.begun===1,"Completed shortcut did not acquire exact preview input")
          check(fake.previewInteractionRequest.id==="first" && !fake.restored,"Shortcut restored or selected another source")
          check(!one().held && !one().resizing,"Shortcut started a miniature gesture")
          check(!release() && fake.begun===1,"Duplicate release rearmed the input owner")
          endInput()
        } else if(root.phase===1) {
          fake.lifecycleReady=false
          check(!press(one()),"Unavailable lifecycle accepted a shortcut press")
          fake.lifecycleReady=true
          check(!release() && fake.begun===1 && !fake.restored,"Rejected press silently activated after lifecycle recovered")
          check(press(one()),"Ready lifecycle rejected shortcut")
          fake.lifecycleReady=false
          check(!release() && fake.begun===1,"Release bypassed newly unavailable lifecycle")
          fake.lifecycleReady=true
          fake.states={first:{ready:false,reason:"configure-pending"}}
          check(!press(one()) && !release(),"Unacknowledged geometry accepted native input")
          fake.states={}
          image(one()).available=false
          check(!press(one()) && !release(),"Missing capture accepted native input")
          image(one()).available=true
        } else if(root.phase===2) {
          check(press(one()),"Cancel fixture failed to arm")
          previews.handleActivationShortcut(serial,"cancel",point.x,point.y)
          check(!release() && fake.begun===1,"Cancelled native gesture activated on a later release")
          check(press(one()),"Wrong-serial fixture failed to arm")
          check(!previews.handleActivationShortcut(serial+1,"release",point.x,point.y),"Unmatched release activated a pending shortcut")
          check(press(one()),"Outside-release fixture failed to arm")
          check(!previews.handleActivationShortcut(serial,"release",-9999,-9999),"Outside release activated a preview")
          check(press(one()),"Transient-block fixture failed to arm")
          previews.blocked=true;previews.blocked=false
          check(!release(),"A temporarily blocked view replayed its old shortcut")
          check(press(one()),"Transient-capture fixture failed to arm")
          previews.captureAllowed=false;previews.captureAllowed=true
          check(!release(),"A temporarily hidden capture replayed its old shortcut")
          check(press(one()),"Policy-toggle fixture failed to arm")
          setting("floatingPreviewInteraction","off");setting("floatingPreviewInteraction","on")
          check(!release(),"A disabled/re-enabled view replayed its old shortcut")
          var exclusion=one().nativeExcludeRects()[0]
          check(!!exclusion,"Control-exclusion fixture has no visible overlay")
          check(!previews.handleActivationShortcut(++serial,"press",exclusion.x+exclusion.width/2,exclusion.y+exclusion.height/2),"Management controls were treated as application content")
          check(press(one()),"Moving-source fixture failed to arm")
          one().x+=10
          check(!release(),"A moved preview accepted an outdated shortcut target")
        } else if(root.phase===3) {
          check(press(one()),"Replacement fixture failed to arm")
          previews.groups=[{key:"window:first",windows:[root.second]}]
        } else if(root.phase===4) {
          check(!release() && fake.begun===1,"Source replacement activated the new source from an old press")
          check(press(one()),"Same-ID identity-change fixture failed to arm")
          previews.groups=[{key:"window:first",windows:[Object.assign({},root.second,{pid:99})]}]
        } else if(root.phase===5) {
          check(!release() && fake.begun===1,"Changed source identity reused a pending press")
          setting("floatingPreviewInteraction","off")
          check(!press(one()) && !release(),"Disabled interaction accepted shortcut input")
          setting("floatingPreviewInteraction","on");setting("floatingPreviewLock","locked")
          check(press(one()) && previews.handleActivationShortcut(serial,"move",point.x+3,point.y+2) && release() && fake.begun===2,"Locked placement prevented shortcut interaction after pointer jitter")
          endInput();setting("floatingPreviewLock","unlocked")
          previews.groups=[{key:"app:test",windows:[root.first,root.second]}]
        } else if(root.phase===6) {
          check(press(one()) && release(),"Group-cover shortcut failed")
          check(fake.begun===2 && !fake.restored,"Group cover guessed a member or restored the group")
        } else if(root.phase===7) {
          check(previews.expanded && previews.tileList().length===2,"Group cover did not open exact-window selection")
          var tile=previews.tileList().find(function(item) {return item.record.id==="second"})
          check(press(tile) && release(),"Exact grouped tile could not use shortcut input")
          check(fake.previewInteractionRequest.id==="second" && fake.begun===3,"Grouped shortcut selected the wrong member")
        } else if(root.phase===8) {
          var replacement=previews.tileList().find(function(item) {return item.record.id==="first"})
          check(press(replacement) && release(),"An inactive exact tile could not replace another active miniature")
          check(fake.previewInteractionRequest.id==="second" && fake.previewInteractionPendingRequest.id==="first" && fake.begun===4,"Replacement shortcut selected the wrong source or replaced an unreleased owner")
          endInput()
          var tile=previews.tileList().find(function(item) {return item.record.id==="second"})
          tile.interactionClipRect={x:0,y:0,width:1,height:1}
          check(!press(tile) && !release(),"Clipped group tile accepted invisible input")
          check(!fake.restored,"A rejected shortcut fell through to restore")
          previews.closeExpansion();setting("floatingPreviewTitles","shown")
          previews.groups=[{key:"window:first",windows:[root.first]},{key:"window:second",windows:[root.second]}]
        } else if(root.phase===9) {
          var covers=previews.cardList(),front=covers.find(function(item) {return item.record.id==="first"}),back=covers.find(function(item) {return item.record.id==="second"})
          check(!!front && !!back,"Overlapping-card fixture is incomplete")
          back.x=160;back.y=120;back.z=0;front.x=160;front.y=160;front.z=200
          var frontImage=front.nativeImageRect(),chrome={x:frontImage.x+frontImage.width*.35,y:50+front.y+front.dimensions.header/2}
          check(back.shortcutHit(chrome.x,chrome.y) && front.shortcutSurfaceHit(chrome.x,chrome.y) && !front.shortcutHit(chrome.x,chrome.y),"Title-overlap fixture does not separate visible chrome from the covered image")
          check(!previews.handleActivationShortcut(++serial,"press",chrome.x,chrome.y),"Front title chrome allowed a shortcut to fall through to another source")
          image(front).available=false
          var content={x:frontImage.x+frontImage.width*.35,y:frontImage.y+20}
          check(back.shortcutHit(content.x,content.y) && front.shortcutHit(content.x,content.y),"Capture-overlap fixture does not overlap source images")
          check(!previews.handleActivationShortcut(++serial,"press",content.x,content.y) && fake.begun===4,"An unavailable front source let input fall through to the source behind")
          previews.groups=[{key:"window:first",windows:[root.first]}]
          setting("floatingPreviewInteraction","off")
          setting("floatingPreviewTitles","hidden")
        } else if(root.phase===10) {
          var cover=one();cover.x=200;cover.y=200;cover.width=280
          var handles=cover.details().resizeRects,corner=handles.find(function(handle) {return handle.corner==="bottom-right"}).rect
          point={x:-1600+corner.x+corner.width/2,y:50+corner.y+corner.height/2};serial++
          fake.previewCornerResizeReady=false
          check(!previews.handleActivationShortcut(serial,"press",point.x,point.y) && !cover.resizing,"A legacy bridge without motion support began corner resizing")
          fake.previewCornerResizeReady=true
          check(previews.handleActivationShortcut(serial,"press",point.x,point.y) && cover.resizing && cover.resizeFreeAspect,"Super corner did not start free resize with interaction off")
          check(fake.cursors.length===1 && fake.cursors[0].serial===serial && fake.cursors[0].corner==="bottom-right","Accepted Super+left corner did not confirm the resize cursor")
          var ratio=cover.width/cover.height,anchorX=cover.x,anchorY=cover.y
          check(previews.handleActivationShortcut(serial,"move",point.x+120,point.y+10),"Native corner motion was rejected")
          check(Math.abs(cover.width/cover.height-ratio)>.2 && cover.x===anchorX && cover.y===anchorY,"Super corner did not independently reshape around its opposite corner")
          check(previews.handleActivationShortcut(serial,"drag-release",point.x+140,point.y+20),"Native corner drag release was rejected")
          check(!cover.resizing && !cover.resizeFreeAspect && !previews.resizeShortcut,"Free resize did not release its gesture")
          check(fake.shapes.length>=2 && fake.shapes[fake.shapes.length-1].settle && fake.begun===4 && !fake.restored,"Corner resize did not settle the source or leaked activation/restore")
          var rect=cover.details().resizeRects.find(function(handle) {return handle.corner==="top-left"}).rect
          point={x:-1600+rect.x+rect.width/2,y:50+rect.y+rect.height/2};serial++
          check(previews.handleActivationShortcut(serial,"press",point.x,point.y),"Second native corner resize did not begin")
          previews.blocked=true;previews.blocked=false
          check(!cover.resizing && !previews.resizeShortcut,"Blocking a corner drag retained a stuck gesture")
          check(!previews.handleActivationShortcut(serial,"drag-release",point.x-80,point.y-10),"Cancelled resize replayed a later release")
          setting("floatingPreviewLock","locked")
          check(!previews.handleActivationShortcut(++serial,"press",point.x,point.y),"Locked view-only preview accepted a corner drag")
          setting("floatingPreviewLock","unlocked")
        } else if(root.phase===11) {
          var cover=one();cover.x=350;cover.y=260;cover.width=280;image(cover).available=true
          var quad=[{x:.25,y:.25,dx:-25,dy:-55},{x:.75,y:.25,dx:45,dy:-15},
                    {x:.25,y:.75,dx:-15,dy:35},{x:.75,y:.75,dx:40,dy:10}]
          quad.forEach(function(test) {
            var cursorCount=fake.cursors.length
            var before={x:cover.x,y:cover.y,width:cover.width,height:cover.height},bounds=cover.globalRectOf(cover)
            var x=bounds.x+bounds.width*test.x,y=bounds.y+bounds.height*test.y,id=++serial
            check(previews.handleResizeShortcut(id,"press",x,y),"Right interior drag did not begin")
            check(cover.resizing && cover.resizeFreeAspect,"Right drag was not a free-aspect resize")
            var corner=(test.y<.5 ? "top" : "bottom")+"-"+(test.x<.5 ? "left" : "right")
            check(fake.cursors.length===cursorCount+1 && fake.cursors[cursorCount].serial===id && fake.cursors[cursorCount].corner===corner,"Accepted right drag did not confirm its chosen diagonal")
            check(!previews.handleResizeShortcut(id+1,"move",x+100,y+100) && cover.resizing,"Unrelated serial changed an owned resize")
            check(previews.handleResizeShortcut(id,"move",x+test.dx,y+test.dy),"Right resize motion was rejected")
            var expectedW=before.width+(test.x<.5 ? -test.dx : test.dx),expectedH=before.height+(test.y<.5 ? -test.dy : test.dy)
            check(Math.abs(cover.width-expectedW)<1 && Math.abs(cover.height-expectedH)<1,"Right resize did not follow independent pointer axes")
            var anchorX=before.x+(test.x<.5 ? before.width : 0),anchorY=before.y+(test.y<.5 ? before.height : 0)
            check(Math.abs(cover.x+(test.x<.5 ? cover.width : 0)-anchorX)<1 && Math.abs(cover.y+(test.y<.5 ? cover.height : 0)-anchorY)<1,"Right resize moved its opposite anchor")
            check(previews.handleResizeShortcut(id,"drag-release",x+test.dx,y+test.dy) && !cover.resizing,"Right resize did not finish")
            check(fake.cursors.length===cursorCount+2 && fake.cursors[cursorCount+1].serial===id && fake.cursors[cursorCount+1].corner==="","Right drag did not clean its exact cursor")
          })
          var bounds=cover.globalRectOf(cover),x=bounds.x+bounds.width*.7,y=bounds.y+bounds.height*.7
          var rejectedCursorCount=fake.cursors.length
          fake.previewRightResizeReady=false
          check(!previews.handleResizeShortcut(++serial,"press",x,y),"A legacy bridge accepted right resizing")
          fake.previewRightResizeReady=true
          setting("floatingPreviewSizing","preset")
          check(!previews.handleResizeShortcut(++serial,"press",x,y),"Preset sizing accepted right resizing")
          setting("floatingPreviewSizing","free");setting("floatingPreviewLock","locked")
          check(!previews.handleResizeShortcut(++serial,"press",x,y),"Locked placement accepted right resizing")
          setting("floatingPreviewLock","unlocked")
          check(fake.cursors.length===rejectedCursorCount,"A locked/preset/legacy rejection requested a resize cursor")
          check(previews.handleResizeShortcut(++serial,"press",x,y),"Cancel fixture did not begin")
          check(previews.handleResizeShortcut(serial,"cancel",x,y) && !cover.resizing && !previews.resizeShortcut,"Right cancellation retained an owned drag")
          check(!previews.handleResizeShortcut(serial,"release",x,y),"Cancelled right resize replayed its release")
          check(fake.begun===4 && !fake.restored,"Right resize activated or restored the application")
          previews.drafts={};cover.shapeAnchor=null;cover.aspectOverride=0;cover.width=280
          setting("floatingPreviewInteraction","on")
        } else if(root.phase===12) {
          var cover=one(),scene=previews.dropScene(),entry=scene.find(function(item) {return item.viewKey===cover.key})
          check(entry && entry.eligible && entry.id==="first" && entry.bounds.width===cover.width,"Ready exact preview was not a native drop destination: "+JSON.stringify({scene:scene,details:cover.details(),interactive:cover.interactive,presence:cover.presence,record:cover.record}))
          check(entry.rect.x<0 && entry.monitor==="test" && entry.excludeRects.length<=16,"Drop geometry lost global coordinates or bounded control exclusions")
          setting("floatingPreviewLock","locked")
          check(previews.dropScene().some(function(item) {return item.id==="first" && item.eligible}),"Placement locking disabled application file drops")
          fake.previewDropFeedbackIds=["first"]
          check(cover.live && image(cover).mode==="live","Passive drag feedback did not refresh a Snapshot preview")
          fake.previewDropFeedbackIds=[]
          check(!cover.live && image(cover).mode==="still","Drag feedback changed the saved snapshot policy")
          image(cover).available=false
          entry=previews.dropScene().find(function(item) {return item.viewKey===cover.key})
          check(entry && !entry.eligible && !entry.id,"Unready preview did not remain an identity-free occlusion blocker")
          image(cover).available=true
          fake.pendingCloseIds={first:true}
          check(!previews.dropScene().find(function(item) {return item.viewKey===cover.key}).eligible,"Closing source stayed eligible for DND")
          fake.pendingCloseIds={}
          check(cover.beginNativeInteraction(),"Active target fixture could not enter interaction")
          check(previews.dropScene().some(function(item) {return item.id==="first" && item.eligible}),"An active exact preview disappeared from drop routing")
          endInput()
          setting("floatingPreviewInteraction","off")
          check(!previews.dropScene().length,"Disabled interactive previews retained drop targets")
          setting("floatingPreviewInteraction","on")
          previews.captureAllowed=false
          check(!previews.dropScene().length,"Hidden/DPMS preview retained drop targets")
          previews.captureAllowed=true
          previews.groups=[{key:"app:test",windows:[root.first,root.second]}]
        } else if(root.phase===13) {
          var cover=one(),scene=previews.dropScene()
          check(scene.some(function(item) {return item.viewKey===cover.key && !item.eligible && !item.id}),"Group cover guessed a DND destination")
          previews.expandedKey="app:test"
        } else if(root.phase===14) {
          var scene=previews.dropScene(),eligible=scene.filter(function(item) {return item.eligible})
          check(eligible.length===2 && eligible.some(function(item) {return item.id==="first"}) && eligible.some(function(item) {return item.id==="second"}),"Expanded app group did not publish exact-window drop targets")
          check(eligible.every(function(item) {return item.order>scene.find(function(item) {return item.viewKey==="preview:app:test"}).order}),"Expanded tiles were not in front of their group cover")
          var tile=previews.tileList()[0];tile.interactionClipRect={x:0,y:0,width:1,height:1}
          check(!previews.dropScene().some(function(item) {return item.id===tile.record.id && item.eligible}),"Clipped group tile advertised invisible drop content")
          previews.closeExpansion()
          previews.groups=[{key:"window:first",windows:[root.first]}]
          setting("floatingPreviewSizing","preset")
          setting("floatingPreviewInteraction","always")
          setting("floatingPreviewControls","hover")
          setting("floatingPreviewLock","unlocked")
        } else if(root.phase===15) {
          var cover=one(),left=cover.x,top=cover.y,before=fake.begun
          check(press(cover),"Preset always-interactive miniature could not arm a move")
          check(previews.handleActivationShortcut(serial,"move",point.x+3,point.y+2) && !cover.held && cover.x===left,"Small pointer jitter moved the preview")
          var dx=left>400 ? -320 : 320
          check(previews.handleActivationShortcut(serial,"move",point.x+dx,point.y+20) && cover.held,"Crossing the threshold did not pin the miniature")
          check(Math.abs(cover.x-left-dx)<1 && Math.abs(cover.y-top-20)<1,"Movement did not follow the original grab position")
          checkControls(cover)
          var heldTarget=cover.dropSceneEntry()
          check(heldTarget.eligible && heldTarget.id==="first" && JSON.stringify(heldTarget.excludeRects)==JSON.stringify([heldTarget.rect]),"Moving did not preserve the keyboard source and block pointer input")
          check(fake.cursors[fake.cursors.length-1].corner==="move","Moving used the wrong cursor")
          check(previews.handleActivationShortcut(serial,"drag-release",point.x+dx,point.y+20) && !cover.held,"Move retained a stale grab after release")
          var settledTarget=cover.dropSceneEntry()
          check(settledTarget.eligible && JSON.stringify(settledTarget.excludeRects)!==JSON.stringify([settledTarget.rect]),"Settled image did not accept pointer input again")
          check(fake.begun===before && !fake.restored,"Moving a preview leaked activation or restoration")
          setting("floatingPreviewLock","locked")
          check(!(press(cover) && previews.handleActivationShortcut(serial,"drag-release",point.x-100,point.y)),"Locked preview accepted a move")
          setting("floatingPreviewLock","unlocked")
          setting("floatingPreviewInteraction","on")
        } else if(root.phase===16) {
          var cover=one()
          check(cover.beginNativeInteraction() && cover.interactionActive,"Could not start manual session")
          var left=cover.x,top=cover.y,dx=left>400 ? -80 : 80,dy=top>300 ? -30 : 30
          check(press(cover) && previews.handleActivationShortcut(serial,"move",point.x+dx,point.y+dy),"Manual active miniature rejected a move")
          dx*=2
          check(previews.handleActivationShortcut(serial,"move",point.x+dx,point.y+dy),"Manual drag stopped after one move")
          check(Math.abs(cover.x-left-dx)<1 && Math.abs(cover.y-top-dy)<1 && cover.held,"Manual move used the wrong coordinates")
          checkControls(cover)
          check(previews.handleActivationShortcut(serial,"drag-release",point.x+dx,point.y+dy) && !cover.held && cover.interactionActive,"Moving interrupted the manual input session")
          check(!fake.restored && previews.drafts[cover.key],"Move did not retain the miniature and save its placement")
          endInput()
          setting("floatingPreviewInteraction","always")
          setting("floatingPreviewControls","always")
          setting("floatingPlacement","edges")
          setting("animations","full")
        } else if(root.phase===17) {
          var cover=one(),dx=420-cover.x,dy=210-cover.y
          check(press(cover) && previews.handleActivationShortcut(serial,"move",point.x+dx,point.y+dy),"Could not drag an edge-gravity preview")
          check(previews.handleActivationShortcut(serial,"drag-release",point.x+dx,point.y+dy) && cover.moving && !cover.held,"Edge gravity did not continue after release")
          var target=cover.dropSceneEntry()
          check(target.eligible && JSON.stringify(target.excludeRects)===JSON.stringify([target.rect]),"Moving to an edge accepted content input before settling")
          fake.pendingCloseIds={first:true}
          check(!cover.dropSceneEntry().eligible,"An unavailable moving source retained keyboard eligibility")
          fake.pendingCloseIds={}
        } else if(root.phase===18) {
          var cover=one(),target=cover.dropSceneEntry()
          checkControls(cover)
          if(cover.moving) {
            check(JSON.stringify(target.excludeRects)===JSON.stringify([target.rect]),"Gravity registered a stale clickable position");return
          }
          check(target.eligible && JSON.stringify(target.excludeRects)!==JSON.stringify([target.rect]),"Gravity left a settled image blocked")
          setting("floatingPlacement","free")
          setting("floatingPreviewSizing","free")
          setting("animations","off")
        } else if(root.phase===19) {
          var cover=one(),r=cover.nativeImageRect(),x=r.x+r.width*.75,y=r.y+r.height*.7,id=++serial
          check(previews.handleResizeShortcut(id,"press",x,y) && previews.handleResizeShortcut(id,"move",x+44,y+19),"Could not start the pending resize")
          fake.previewRightResizeReady=false
          check(!cover.resizing && !previews.resizeShortcut,"Capability change failed to immediately cancel the resize")
          fake.previewRightResizeReady=true
          check(!previews.handleResizeShortcut(id,"drag-release",x+60,y+40),"A stale release applied after capabilities returned")
          previews.area={x:0,y:26,width:310,height:210}
          previews.groups=[{key:"window:first",windows:[root.first]},{key:"window:second",windows:[root.second]}]
        } else if(root.phase===20) {
          var cover=previews.cardList().find(c=>c.visible),r=cover.nativeImageRect(),x=r.x+r.width*.75,y=r.y+r.height*.7,id=++serial
          check(previews.layout.pages===2 && previews.layout.page===0,"Failed to prepare two pages")
          check(previews.handleResizeShortcut(id,"press",x,y) && previews.handleResizeShortcut(id,"move",x-40,y-19),"Could not resize on the original page")
          previews.page=1
          check(!cover.resizing && !previews.resizeShortcut && previews.layout.page===1,"Switching the visible page did not immediately cancel its gesture")
          previews.page=0
          check(!previews.handleResizeShortcut(id,"drag-release",x+60,y+40),"Returning to a page revived a stale gesture")
          previews.area={x:0,y:26,width:1280,height:774}
          setting("floatingPreviewInteraction","always")
          setting("floatingPreviewOverlap","allow")
          previews.groups=[{key:"test:first",windows:[root.first]},{key:"test:second",windows:[root.second]}]
          previews.savedPositions={"preview:test:first":[130,160,280],"preview:test:second":[210,160,280]}
        } else if(root.phase===21) {
          var a=previews.cardForKey("preview:test:first"),b=previews.cardForKey("preview:test:second")
          check(a && b && Math.abs(a.x-130)<=1 && Math.abs(b.x-210)<=1,"Overlap coordinates: "+JSON.stringify(previews.details().cards.map(c=>[c.key,c.x,c.y])))
          var hit=a.nativeImageRect(),x=hit.x+220,y=hit.y+80
          check(previews.shortcutFrontAt(x,y)===a,"Newer group should cover the shared pixels")
          fake.previewContentPressed(previews.screenName,"second")
          var scene=previews.dropScene().filter(e=>e.eligible)
          check(b.z>a.z && previews.shortcutFrontAt(x,y)===b && scene[scene.length-1].id==="second","Native and visual stacking diverged on click")
          fake.previewContentPressed("another-monitor","first")
          check(b.z>a.z,"A click on a different monitor raised this monitor's copy")
          a.raiseRequested()
          check(a.z>b.z && previews.shortcutFrontAt(x,y)===a,"Passive press did not restore the frontmost card")
          console.log("PREVIEW_SUPER_CLICK_QT_PASS");Qt.quit()
        }
        root.phase++
      } catch(error) {console.error("PREVIEW_SUPER_CLICK_QT_FAIL: "+error);Qt.exit(1)}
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
    try:
        result = subprocess.run(['qs', '-p', str(folder/'shell.qml')], env=env,
                                capture_output=True, text=True, timeout=10)
    except subprocess.TimeoutExpired as error:
        raise AssertionError((error.stdout or b'')+(error.stderr or b'')) from error
    output = result.stdout+result.stderr
    assert result.returncode == 0 and 'PREVIEW_SUPER_CLICK_QT_PASS' in output, output
    assert not any(message in output for message in ('Binding loop', 'ReferenceError', 'TypeError', 'Cannot assign', 'Cannot read')), output
    print('Qt Super-click: exact content/identity/release routing, readiness, cancellation, controls, lock, app selection and clipped-tile guards passed')
