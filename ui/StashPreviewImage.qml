pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import Quickshell.Hyprland
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import "Motion.js" as Motion
import "PreviewCapture.js" as Capture

Item {
  id: image
  property var record:null
  property var stash:null
  property string mode:"still"
  property bool active:false
  property bool resizing:false
  property int resizeEpoch:0
  property string animations:"full"
  property string animationSpeed:"normal"
  readonly property var popupColors:Commons.Color.popups
  readonly property var fonts:Style.font
  readonly property var metrics:Style.spacing
  readonly property string identityKey:Capture.key(record)
  readonly property var candidates:Hyprland.toplevels.values
  readonly property var candidate: {
    var wanted=record ? Capture.address(record.address) : ""
    if (!wanted) return null
    for (var i=0;i<candidates.length;i++)
      if (Capture.address(candidates[i].address)===wanted) return candidates[i]
    return null
  }
  readonly property var candidateIpc:candidate ? candidate.lastIpcObject : null
  readonly property var sourceHandle:candidate ? candidate.wayland : null
  property var verifiedClient:null
  property var acceptedHandle:null
  property bool handleAccepted:false
  property bool failed:false
  property bool retriedStream:false
  property string failureReason:""
  property int lookupBatch:0
  property string lookupKey:""
  readonly property bool handleMatches:active && !failed && !!acceptedHandle && sourceHandle===acceptedHandle
    && Capture.matches(record,candidateIpc)
  readonly property bool eligible:handleMatches && Capture.matches(record,verifiedClient)
  readonly property string compatibilityKey:"preview:"+String(Date.now())+":"+String(Math.random())
  // Keep the existing rendering lease while rechecking the same window.
  // Only a freshly verified client can open a replacement capture.
  // An idle adaptive view keeps its lease so the next client commit can
  // wake capture even with the pointer on another monitor.
  readonly property bool compatibilityRequested:handleMatches && (eligible || !!resizeFrame.sourceItem) && !!stash
    && ((mode==="live" && stash.snapshot.settings.livePreviewCompatibility==="enhanced")
      || (mode!=="still" && !!stash.adaptivePreviews))
  function syncCompatibility() { if (stash) stash.previewCompatibilityRequest(compatibilityKey,compatibilityRequested && record ? record.id : "") }
  onCompatibilityRequestedChanged:syncCompatibility()
  onIdentityKeyChanged: { resizeFrame.sourceItem=null; begin(); syncCompatibility() }
  readonly property CaptureItem captureView:captureLoader.item as CaptureItem
  readonly property bool hasContent:!!captureView && captureView.hasContent
  readonly property size sourceSize:hasContent && eligible ? captureView.sourceSize : Qt.size(0,0)
  readonly property string status:failed || (!active && !visible) ? "unavailable" : hasContent ? "ready" : "loading"
  readonly property var desktop:DesktopEntries.heuristicLookup(record ? String(record.app || "") : "")
  readonly property string appIcon:desktop && desktop.icon ? String(desktop.icon) : "application-x-executable"
  visible:active
  clip:true

  function unavailable(reason) {
    if (!active) return
    resizeFrame.sourceItem=null
    failureReason=reason || "stream-ended"
    failed=true; lookupBatch=0; acceptedHandle=null; verifiedClient=null
    deadline.stop()
  }
  function acceptCandidate() {
    if (!active || failed || handleAccepted || !verifiedClient || !candidate || !sourceHandle) return
    if (Capture.matches(record,verifiedClient) && Capture.matches(record,candidateIpc)) {
      handleAccepted=true
      acceptedHandle=sourceHandle
    }
  }
  function begin(retrying) {
    lookupBatch=0; retriedStream=retrying===true
    resizeRetry.epoch=resizeEpoch
    // Keep watching the exact handle behind a retained frame, but require
    // a fresh client lookup before opening the replacement stream.
    verifiedClient=null; failed=false; failureReason=""
    if (!resizeFrame.sourceItem) { handleAccepted=false; acceptedHandle=null }
    deadline.stop()
    if (!active) return
    if (!Capture.validRecord(record)) { unavailable("invalid-record"); return }
    deadline.interval=1000; deadline.restart()
    lookupKey=identityKey
    if (stash && stash.previewClientLookup) lookupBatch=stash.previewClientLookup.request()
  }
  function restartCapture() {begin()}
  function interrupted(reason) {
    if (!eligible) return
    if (!retriedStream) begin(true)
    else if (!resizeEpoch || hasContent) unavailable(reason)
  }
  // An empty replacement may itself have lost a buffer race. While the
  // pointer is still resizing, retry at most once per new target, paced so
  // rapid moves cannot start a client lookup on every frame.
  Timer {
    id:resizeRetry
    property int epoch:0
    interval:150
    running:image.resizeEpoch!==0 && image.resizeEpoch!==epoch && image.retriedStream
      && image.eligible && !image.hasContent
    onTriggered:image.begin(true)
  }
  onResizeEpochChanged: {
    if (!resizeEpoch && retriedStream && eligible && !hasContent) deadline.restart()
  }
  function verified(batch,clients) {
    if (!active || failed || batch!==lookupBatch || lookupKey!==identityKey) return
    lookupBatch=0
    var client=Capture.findClient(record,clients)
    if (!Capture.matches(record,client)) { unavailable("identity-mismatch"); return }
    verifiedClient=client
    acceptCandidate()
  }
  function details() {
    return {animationSpeed:animationSpeed,fadeDuration:captureFade.duration,hasContent:hasContent,status:status,
      sourceSize:{width:sourceSize.width,height:sourceSize.height},
      live:eligible && mode==="live",captureActive:captureLoader.active && !!captureView,recordId:record ? record.id : "",
      failure:failureReason,validRecord:Capture.validRecord(record),candidate:!!candidate,handle:!!sourceHandle,
      nativeIdentity:Capture.matches(record,candidateIpc),verified:!!verifiedClient,eligible:eligible,
      nativeFields:{pid:!!record && !!candidateIpc && candidateIpc.pid===record.pid,
        stable:!!record && !!candidateIpc && Capture.stableId(candidateIpc.stableId)===Capture.stableId(record.stableId),
        parked:!!candidateIpc && !!candidateIpc.workspace && candidateIpc.workspace.name==="special:window-stash",
        mapped:!!candidateIpc && candidateIpc.mapped===true,
        tags:!!candidateIpc && !!candidateIpc.tags ? candidateIpc.tags.length : 0}}
  }
  function contentRect() {
    return captureView && hasContent ? captureView.contentRect() : null
  }
  function refreshFrame() {
    if(!eligible || mode!=="still" || !captureView) return false
    captureView.refreshFrame()
    return true
  }
  onActiveChanged: { resizeFrame.sourceItem=null; begin() }
  onCandidateIpcChanged: {
    if (handleAccepted && !Capture.matches(record,candidateIpc)) unavailable()
    else acceptCandidate()
  }
  onSourceHandleChanged: {
    if (handleAccepted && (!sourceHandle || sourceHandle!==acceptedHandle)) unavailable()
    else acceptCandidate()
  }
  onResizingChanged: {
    if (!resizing) resizeFrame.sourceItem=null
    else if (hasContent && eligible) { retriedStream=false; resizeFrame.save() }
  }
  onSourceSizeChanged:if (resizing && hasContent) Qt.callLater(resizeFrame.save)
  onHasContentChanged: {
    if (hasContent) {
      deadline.stop()
      // Each successful resize frame ends one interruption.
      if (resizing) retriedStream=false
    } else if (active && !failed) {
      // A resize can briefly empty a verified stream, or end its recording
      // without emitting stopped. Give it a chance to refill before retrying.
      deadline.interval=eligible ? 100 : 1000
      deadline.restart()
    }
  }
  Timer {
    id:deadline; interval:1000
    onTriggered: {
      if (image.eligible && image.compatibilityRequested && image.stash
          && ["starting","building","loading"].indexOf(image.stash.previewCompatibilityStatus.state)>=0) { restart(); return }
      if (image.hasContent) return
      if (image.eligible) image.interrupted("frame-timeout")
      else image.unavailable("window-handle-unavailable")
    }
  }
  Connections {
    target:Hyprland
    function onRawEvent(event) {
      if (!image.active || !image.record || !event) return
      if ((event.name==="closewindow" || event.name==="openwindow")
          && Capture.address(String(event.data || "").split(",")[0])===Capture.address(image.record.address)) image.unavailable()
    }
  }
  Connections {
    target:image.acceptedHandle
    function onClosed() { image.unavailable() }
  }

  Connections {
    target:image.stash ? image.stash.previewClientLookup : null
    function onCompleted(batch,clients) { image.verified(batch,clients) }
  }
  component CaptureItem:Item {
    id:stream
    readonly property bool hasContent:view.hasContent
    readonly property size sourceSize:view.sourceSize
    function contentRect() {return {x:view.x,y:view.y,width:view.width,height:view.height}}
    function refreshFrame() {if(!view.live) view.captureFrame()}
    ScreencopyView {
      id:view
      anchors.centerIn:parent
      constraintSize:Qt.size(parent.width,parent.height)
      width:Math.min(parent.width,implicitWidth)
      height:Math.min(parent.height,implicitHeight)
      captureSource:image.acceptedHandle
      paintCursor:false
      live:image.mode==="live"
      onStopped:if (image.captureView===stream) image.interrupted("stream-ended")
    }
  }
  Loader {
    id:captureLoader
    anchors.fill:parent
    active:image.eligible
    sourceComponent:CaptureItem {}
    opacity:image.hasContent ? 1 : 0
    Behavior on opacity {
      enabled:!image.resizing
      NumberAnimation { id:captureFade; duration:Motion.duration(image.animations,140,90,image.animationSpeed); easing.type:Easing.OutCubic }
    }
  }
  // Keep the last verified proportions on the GPU across buffer changes.
  // This image is display-only and never counts as fresh content for input.
  ShaderEffectSource {
    id:resizeFrame
    property bool saving:false
    function save() {
      if (!image.resizing || !image.eligible || !image.hasContent) return
      var rect=image.contentRect()
      if (rect.width<=0 || rect.height<=0) return
      sourceRect=Qt.rect(rect.x,rect.y,rect.width,rect.height)
      sourceItem=captureLoader
      saving=true
      scheduleUpdate()
    }
    live:false
    z:-1
    visible:!!sourceItem && (saving || !image.hasContent)
    onScheduledUpdateCompleted:saving=false
    anchors.centerIn:parent
    readonly property real aspect:sourceRect.height>0 ? sourceRect.width/sourceRect.height : 1
    width:Math.min(parent.width,parent.height*aspect)
    height:width/aspect
  }
  Column {
    anchors.centerIn:parent
    width:Math.max(0,Math.min(parent.width-16,240))
    spacing:image.metrics.sm
    visible:!image.hasContent && !resizeFrame.sourceItem
    Image {
      id:fallback
      anchors.horizontalCenter:parent.horizontalCenter
      width:Math.min(32,parent.width); height:width
      source:Quickshell.iconPath(image.appIcon,true)
      fillMode:Image.PreserveAspectFit
      sourceSize:Qt.size(width*Screen.devicePixelRatio,height*Screen.devicePixelRatio)
      smooth:true
    }
    Text {
      width:parent.width
      text:image.status==="loading" ? "Loading preview…" : "Preview unavailable"
      color:image.popupColors.text
      opacity:.7
      horizontalAlignment:Text.AlignHCenter
      elide:Text.ElideRight
      textFormat:Text.PlainText
      font.family:image.fonts.family
      font.pixelSize:image.fonts.caption
    }
  }
  Component.onCompleted: { begin(); syncCompatibility() }
  Component.onDestruction:if (stash) stash.previewCompatibilityRequest(compatibilityKey,"")
}
