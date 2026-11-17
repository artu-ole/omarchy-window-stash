pragma ComponentBehavior: Bound
import QtQuick
import Quickshell.Io
import Quickshell.Hyprland
import "PreviewInteraction.js" as Interaction

// This registry grants no pointer/keyboard input. Its pipe lifetime owns the
// visible, exact miniature destinations for ordinary Wayland file drags.
Item {
  id:drops
  required property var stash
  property var targets:[]
  readonly property bool wanted:!stash.stopping && !stash.bridgeReloadBusy && stash.lifecycleReady && stash.captureAllowed
    && Interaction.enabled(stash.snapshot.settings) && targets.some(function(target) {return target.eligible===true})
  readonly property string requestStamp:JSON.stringify({targets:targets})
  readonly property string bridgeStamp:JSON.stringify(stash.bridgeSupportStatus)
  property bool attempted:false
  property var status:({state:"idle"})
  property string error:""
  property string targetId:""
  property string lastTargetId:""
  property string postDropId:""
  property real eventRevision:0
  property real dropRevision:0
  readonly property var feedbackIds:[targetId,postDropId].filter(function(id,index,ids) {return id && ids.indexOf(id)===index})
  onWantedChanged: {
    if(!wanted) {
      startDelay.stop();attempted=false;status={state:"idle"};error="";clearFeedback()
      if(stash.bridgeReloadBusy) {eventRevision=0;dropRevision=0}
      if(worker.running) {worker.write('{"targets":[]}\n');worker.signal(15)}
    } else startDelay.restart()
  }
  onRequestStampChanged: {
    if(targetId && !eligible(targetId)) targetId=""
    if(lastTargetId && !eligible(lastTargetId)) lastTargetId=""
    if(postDropId && !eligible(postDropId)) {postDropId="";postDropGrace.stop()}
    if(wanted && worker.running) send()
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
    error=value.state==="unavailable" ? String(value.error || "Preview file drops are unavailable") : ""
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
  function clearFeedback() {targetId="";lastTargetId="";postDropId="";postDropGrace.stop()}
  function dropped(id) {postDropId=id;postDropGrace.restart()}
  function nativeEvent(name,data) {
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
