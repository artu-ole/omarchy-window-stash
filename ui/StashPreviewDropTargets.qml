pragma ComponentBehavior: Bound
import QtQuick
import Quickshell.Io
import Quickshell.Hyprland
import "PreviewInteraction.js" as Interaction

// One worker owns the visible scene for file drops and Always input. The
// controller reads the user's policy before granting a native input lease.
Item {
  id:drops
  required property var stash
  property var targets:[]
  readonly property bool wanted:!stash.stopping && !stash.bridgeReloadBusy && stash.lifecycleReady && stash.captureAllowed
    && Interaction.enabled(stash.snapshot.settings) && targets.some(function(target) {return target.eligible===true})
  readonly property string requestStamp:JSON.stringify(always ? {targets:targets,always:true,raiseAck:raiseAck} : {targets:targets})
  readonly property string bridgeStamp:JSON.stringify(stash.bridgeSupportStatus)
  property bool attempted:false
  property var status:({state:"idle"})
  property string error:""
  readonly property bool always:wanted && stash.snapshot.settings.floatingPreviewInteraction==="always"
  readonly property bool followPointer:always && stash.snapshot.settings.floatingPreviewKeyboard==="click"
    && stash.snapshot.settings.floatingPreviewKeyboardFocus==="hover"
  onFollowPointerChanged:send()
  property string sceneOwner:""
  property string activeId:""
  property string hoverId:""
  property string keyboardMonitor:""
  property real alwaysRevision:-1
  property real raiseAck:0
  property var earlyPresses:[]
  onAlwaysChanged:clearAlways()
  property string targetId:""
  property string lastTargetId:""
  property string postDropId:""
  property real eventRevision:0
  property real dropRevision:0
  readonly property var feedbackIds:[targetId,postDropId].filter(function(id,index,ids) {return id && ids.indexOf(id)===index})
  onWantedChanged: {
    if(!wanted) {
      startDelay.stop();attempted=false;status={state:"idle"};clearFeedback()
      if(stash.snapshot.settings.floatingPreviewInteraction!=="always") error=""
      if(stash.bridgeReloadBusy) {eventRevision=0;dropRevision=0}
      if(worker.running) {worker.write('{"targets":[]}\n');worker.signal(15)}
    } else startDelay.restart()
  }
  onRequestStampChanged: {
    if(activeId && !eligible(activeId)) {activeId="";keyboardMonitor=""}
    if(hoverId && !eligible(hoverId)) hoverId=""
    if(targetId && !eligible(targetId)) targetId=""
    if(lastTargetId && !eligible(lastTargetId)) lastTargetId=""
    if(postDropId && !eligible(postDropId)) {postDropId="";postDropGrace.stop()}
    // One layout pass can change bounds, image and controls separately.
    // Publish the final scene together. Losing the last target still stops
    // routing synchronously in onWantedChanged.
    if(wanted && worker.running) Qt.callLater(drops.send)
  }
  onBridgeStampChanged:if(stash.bridgeSupportStatus.state==="current" && wanted && !worker.running) {
    attempted=false;eventRevision=0;dropRevision=0;startDelay.restart()
  }
  function begin() {
    if(!wanted || attempted || worker.running) return
    attempted=true;status={state:"starting"};error="";worker.running=true
  }
  function send() {if(wanted && worker.running) worker.write(requestStamp+"\n")}
  function message(value) {
    if(!wanted || !value || ["starting","building","loading","ready","idle","paused","disabled","unavailable"].indexOf(value.state)<0) return
    status=value
    error=value.state==="unavailable" ? String(value.error || (always ? "Always interactive previews are unavailable" : "Preview file drops are unavailable")) : ""
    if(value.state!=="ready") clearAlways()
    if(always && value.state==="ready" && typeof value.sceneOwner==="string" && /^[0-9a-f]{32}$/.test(value.sceneOwner)) {
      if(sceneOwner!==value.sceneOwner) {if(sceneOwner) clearAlways();sceneOwner=value.sceneOwner}
      updateAlways(value.sceneOwner,value.alwaysRevision,value.activeId,value.hoverId,value.keyboardMonitor || "")
      if(earlyPresses.length) {
        var queued=earlyPresses;earlyPresses=[]
        queued.forEach(function(press) {drops.acceptPress(press)})
      }
    }
    if(value.state==="unavailable") clearFeedback()
    if(value.state==="ready" && Number.isSafeInteger(value.targetRevision) && value.targetRevision>eventRevision) {
      eventRevision=value.targetRevision
      targetId=value.dragActive===true && eligible(value.targetId) ? value.targetId : ""
      if(targetId) lastTargetId=targetId
    }
    if(value.state==="ready" && Number.isSafeInteger(value.dropRevision) && value.dropRevision>dropRevision) {
      dropRevision=value.dropRevision
      let id=eligible(value.targetId) ? value.targetId : lastTargetId
      if(id) dropped(id)
    }
  }
  function eligible(id) {return typeof id==="string" && !!id && targets.some(function(target) {return target.eligible===true && target.id===id})}
  function clearAlways() {sceneOwner="";alwaysRevision=-1;raiseAck=0;earlyPresses=[];activeId="";hoverId="";keyboardMonitor=""}
  function updateAlways(owner,revision,active,hovered,monitor) {
    if(!always || !sceneOwner || owner!==sceneOwner || !Number.isSafeInteger(revision) || revision<0
        || revision<alwaysRevision || typeof active!=="string" || typeof hovered!=="string" || typeof monitor!=="string") return false
    alwaysRevision=revision
    activeId=eligible(active) ? active : ""
    hoverId=eligible(hovered) ? hovered : ""
    keyboardMonitor=activeId ? monitor : ""
    return true
  }
  function clearFeedback() {clearAlways();targetId="";lastTargetId="";postDropId="";postDropGrace.stop()}
  function dropped(id) {postDropId=id;postDropGrace.restart()}
  function acceptPress(press) {
    var revision=Number(press[1])
    if(press[0]!==sceneOwner || revision<=raiseAck) return false
    if(eligible(press[2])) stash.previewContentPressed(press.slice(3).join(","),press[2])
    raiseAck=revision
    return true
  }
  function nativeEvent(name,data) {
    if(name==="window-stash-preview-press" && always && stash.snapshot.settings.floatingPreviewOverlap==="allow") {
      var press=String(data || "").split(",")
      if(press.length<4 || !/^[0-9a-f]{32}$/.test(press[0]) || !/^\d+$/.test(press[1])
          || !Number.isSafeInteger(Number(press[1])) || !/^[0-9a-f]{32}$/.test(press[2])) return false
      if(!sceneOwner) {earlyPresses=earlyPresses.concat([press]).slice(-128);return true}
      return acceptPress(press)
    }
    if(name==="window-stash-always" && always) {
      var state=String(data || "").split(",")
      return state.length>=4 && /^\d+$/.test(state[1]) && updateAlways(state[0],Number(state[1]),state[2],state[3],state.slice(4).join(","))
    }
    if(name!=="window-stash-drag-target" || !wanted) return false
    var parts=String(data || "").split(",")
    if(parts.length!==3 || !/^\d+$/.test(parts[0]) || ["enter","leave","drop","end"].indexOf(parts[1])<0) return false
    var revision=Number(parts[0]),phase=parts[1],id=parts[2]
    if(!Number.isSafeInteger(revision) || revision<=eventRevision || revision<=0 || id.length>128
        || ((phase==="enter" || phase==="drop") && !eligible(id))
        || (id && !eligible(id) && id!==targetId && id!==lastTargetId)) return false
    eventRevision=revision
    if(phase==="enter") {targetId=id;lastTargetId=id}
    else if(phase==="drop") {targetId="";lastTargetId=id;dropped(id)}
    else if(!id || targetId===id) targetId=""
    return true
  }
  Timer {id:startDelay;interval:50;onTriggered:drops.begin()}
  Timer {interval:500;repeat:true;running:drops.wanted && worker.running;onTriggered:drops.send()}
  Timer {id:postDropGrace;interval:1500;onTriggered:drops.postDropId=""}
  Connections {
    target:Hyprland
    function onRawEvent(event) {if(event) drops.nativeEvent(event.name,event.data)}
  }
  Process {
    id:worker
    objectName:"preview-drop-targets-worker"
    command:["python3",decodeURIComponent(Qt.resolvedUrl("../controller/drag.py").toString().replace(/^file:\/\//,""))]
    stdinEnabled:true
    onStarted:drops.send()
    stdout:SplitParser {
      onRead:function(line) {
        try {drops.message(JSON.parse(line))}
        catch(error) {drops.message({state:"unavailable",error:"Could not read preview file-drop status"})}
      }
    }
    stderr:StdioCollector {}
    onExited:function(code) {
      if(drops.wanted) drops.clearFeedback()
      if(drops.wanted && code!==0 && !drops.error)
        drops.message({state:"unavailable",error:"Preview file-drop support could not start"})
      if(drops.wanted && !drops.attempted) startDelay.restart()
    }
  }
  Component.onCompleted:if(wanted) startDelay.restart()
  Component.onDestruction:if(worker.running) worker.write('{"targets":[]}\n')
}
