pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import "ui"
import "ui/Model.js" as Model
import "ui/PreviewVisibility.js" as PreviewVisibility
import "ui/PreviewInteraction.js" as PreviewInteraction

Item {
  id: root
  property var shell: null
  readonly property string pluginId: "community.window-stash"
  readonly property string controller: decodeURIComponent(Qt.resolvedUrl("controller/stash.py").toString().replace(/^file:\/\//,""))
  readonly property var controllerCommand: ["python3",controller]
  property string lifecycleOwner: Date.now().toString(16)+"-"+Math.random().toString(16).slice(2)
  property bool stopping:false
  property bool lifecycleReady: false
  property string lifecycleError: ""
  property string lifecycleFailureDetail: ""
  property var lifecycleWarnings: []
  property var activeShortcuts: ({})
  property var snapshot: ({windows: [], monitors: [], settings: {presentation: "floating", scope: "global", grouping: "window", restoreDestination: "current", iconShape: "auto", sizePreset:"100", floatingDirection: "vertical", floatingAnimation:"arc", dragMotion:"physics", dockSide: "bottom", staticDockLock:"locked", floatingPlacement:"edges", dockCorners:"theme", dockCornerRadius:12, iconFrame:"hidden", dockFrame:"hidden", animations:"full", animationSpeed:"normal", dockOpacity:100, iconOpacity:100, hoverPreview:"off", livePreviewCompatibility:"standard", previewSize:"medium", previewPlacement:"auto", previewTitles:"shown", previewDelay:400, previewHideDelay:200, floatingPreviewMonitor:"focused", floatingPreviewSizing:"free", floatingPreviewScale:"100", floatingPreviewUpdate:"hover", floatingPreviewResizeRate:"realtime", floatingPreviewTitles:"hidden", floatingPreviewFrame:"hidden", floatingPreviewLock:"unlocked", floatingPreviewOverlap:"prevent", floatingPreviewSnap:"off", floatingPreviewInteraction:"off", floatingPreviewActivation:"explicit", floatingPreviewKeyboard:"mouse", floatingPreviewKeyboardFocus:"click", floatingPreviewFocusBadge:"off", floatingPreviewInteractionFps:"monitor", floatingPreviewControls:"hover", floatingPreviewFullscreen:"preview", floatingPreviewInteractionResize:"off", floatingPreviewExitShortcut:"CTRL + ALT + Escape"}, positions: {}})
  property var queue: []
  property bool pendingRefresh: false
  property string lastError: ""
  property string dialogKind: ""
  property string dialogScreen: ""
  property var dialogWorkspace: 1
  property var dialogWindows: []
  property string dialogQuery: ""
  property var dialogGroup: null
  property string dialogDestination: ""
  property var surfaces: []
  readonly property string desiredPreviewOutput: {
    const choice=snapshot.settings.floatingPreviewMonitor || "focused"
    if(choice==="all") return ""
    const pinned=snapshot.monitors.find(m=>"output:"+m.name===choice)
    if(pinned) return pinned.name
    return focusedScreen()
  }
  // Keep the grab on its original surface until the physical gesture ends.
  property string previewOutput:""
  function updatePreviewOutput() {
    if(!surfaces.some(s=>s.previewHeld)) previewOutput=desiredPreviewOutput
  }
  onDesiredPreviewOutputChanged:Qt.callLater(updatePreviewOutput)
  property var pressedPointerButtons: ({})
  readonly property bool pointerButtonHeld:Object.keys(pressedPointerButtons).length>0
  property bool pointerKnown:false
  property point pointerPosition:Qt.point(0,0)
  property var bridgeSupportStatus:({state:"unknown"})
  property string bridgeSupportError:""
  property bool bridgeReloadBusy:false
  property string bridgeReloadStage:""
  property bool bridgeReloadComplete:false
  property bool bridgeReloadFailed:false
  property bool bridgeUpdateDeferred:false
  property string bridgeUpdateNotified:""
  property bool bridgeNotificationPending:false
  property int bridgeSupportGeneration:0
  readonly property bool bridgeUpdateRequired:bridgeSupportStatus.state==="update-required"
  readonly property bool bridgeReloadBlocked:bridgeUpdateRequired && bridgeSupportStatus.canReload===false
  readonly property bool bridgeSupportVisible:bridgeUpdateRequired || bridgeReloadBusy || bridgeSupportError!==""
  readonly property string bridgeSupportText:bridgeSupportError || (bridgeReloadBusy
    ? bridgeReloadStage==="building" ? "Building updated preview support…"
      : bridgeReloadStage==="loading" ? "Loading updated preview support…" : "Finishing preview interaction…"
    : "Updated preview support is available. Reload it to apply the update without closing your applications.")
  readonly property bool pointerTracking:root.surfaces.some(function(surface) {
    return surface.previewPending || surface.previewOpen || surface.floatingDockOpen || surface.floatingPreviewsExpanded || surface.contextMenuOpen
  }) || !!previewInteractionRequest
  readonly property StashClientLookup previewClientLookup:StashClientLookup {}
  property var previewCompatibilityRequests: ({})
  property var previewCompatibilityStatus: ({state:"idle",ids:[]})
  property string previewCompatibilityError:""
  readonly property bool capturePollNeeded:snapshot.windows.length>0
    && (snapshot.settings.presentation==="previews" || snapshot.settings.hoverPreview!=="off")
  property var captureState:({known:false,monitors:[],checkedAt:0,error:""})
  property real captureClock:Date.now()
  function captureAllowedFor(screenName) {
    return capturePollNeeded && PreviewVisibility.allowed(captureState,screenName,captureClock)
  }
  readonly property bool captureAllowed:capturePollNeeded && captureState.monitors.some(function(monitor) {
    return !!monitor && root.captureAllowedFor(monitor.name)
  })
  onCapturePollNeededChanged:if (!capturePollNeeded) captureState={known:false,monitors:[],checkedAt:0,error:""}
  readonly property bool adaptivePreviews:snapshot.settings.presentation==="previews" && snapshot.settings.floatingPreviewUpdate==="adaptive"
  property var idlePreviews:({})
  function setPreviewIdle(id,idle) {
    if(!adaptivePreviews || !previewCompatibilityIds.includes(id) || !!idlePreviews[id]===idle) return
    const next=Object.assign({},idlePreviews)
    if(idle) next[id]=true
    else delete next[id]
    idlePreviews=next
  }
  onAdaptivePreviewsChanged: {
    idlePreviews={}
    if(previewCompatibilityWorker) previewCompatibilityWorker.send()
  }
  readonly property var previewCompatibilityIds: {
    var liveSource=snapshot.settings.hoverPreview==="live"
      || (snapshot.settings.presentation==="previews" && ["hover","live"].indexOf(snapshot.settings.floatingPreviewUpdate)>=0)
    if (bridgeReloadBusy || !captureAllowed || !(adaptivePreviews || (liveSource && snapshot.settings.livePreviewCompatibility==="enhanced"))) return []
    var ids=Object.keys(previewCompatibilityRequests).map(function(key) { return root.previewCompatibilityRequests[key] })
    return ids.filter(function(id,index) { return ids.indexOf(id)===index }).sort().slice(0,128)
  }
  readonly property string previewCompatibilityStamp:JSON.stringify(previewCompatibilityIds)
  readonly property PreviewKeeperHost previewCompatibilityWorker:previewKeeper.item as PreviewKeeperHost
  onPreviewCompatibilityStampChanged: {
    const expired=Object.keys(idlePreviews).filter(id=>!previewCompatibilityIds.includes(id))
    if(expired.length) {
      const next=Object.assign({},idlePreviews)
      expired.forEach(id=>delete next[id])
      idlePreviews=next
    }
    if(previewCompatibilityWorker) previewCompatibilityWorker.send()
  }
  property bool contextOpen:false
  property var previewInteractionRequest:null
  property var previewInteractionPendingRequest:null
  property bool previewInteractionStopping:false
  property string previewInteractionStopReason:""
  property var previewInteractionStatus:({state:"idle"})
  property string previewInteractionError:""
  property int previewInteractionSerial:0
  property int previewInteractionIntentEpoch:0
  property var previewGeometryStates:({})
  // Keep the user's scale with the live window across restore/re-stash.
  // A reused address must never inherit the old client's zoom.
  property var previewZoomByAddress:({})
  property var clickThroughIds:({})
  property var previewGeometryDrafts:({})
  property var previewGeometryWatchers:({})
  property var pendingPreviewFoldIds:({})
  property int previewGeometrySerial:0
  property int runningGeometryEpoch:0
  property bool runningGeometryReplied:false
  property bool requestInFlight:false
  property int requestSerial:0
  readonly property string previewInteractionStamp:JSON.stringify(PreviewInteraction.wire(previewInteractionRequest))
  readonly property InteractionHost previewInteractionWorker:interactionKeeper.item as InteractionHost
  onPreviewInteractionStampChanged:if(previewInteractionWorker) previewInteractionWorker.send()
  onCaptureStateChanged:validatePreviewInteraction()
  onCaptureClockChanged:validatePreviewInteraction()
  onSnapshotChanged: {validatePreviewInteraction();prunePreviewGeometry()}
  property string contextScreen:""
  property var contextWorkspace:1
  property point contextPoint:Qt.point(0,0)
  property var contextGroup:null
  property var contextIds:[]
  property int contextSerial:0
  property var pendingCloseIds:({})
  property var runningArgs:[]
  property bool closeNotified:false
  readonly property var shortcutKeys:["minimizeShortcut","restoreLastShortcut","restoreOldestShortcut","searchShortcut"]
  readonly property bool shortcutsBusy:(worker.running && ["shortcut","interaction-exit-shortcut"].indexOf(runningArgs[0])>=0)
    || queue.some(function(args) { return ["shortcut","interaction-exit-shortcut"].indexOf(args[0])>=0 })
  readonly property string shortcutStamp:JSON.stringify(shortcutKeys.map(function(key) { return snapshot.settings[key] }))
  property var deferredSettings:[]
  property string shortcutSyncError:""
  property bool resetConfirmation:false
  property bool resetPositionsOnly:false
  property bool resetting:false
  property int resetSerial:0
  readonly property bool resetBusy:resetting || (worker.running && runningArgs[0]==="reset-settings")
    || queue.some(function(args) { return args[0]==="reset-settings" })
  readonly property bool settingsBusy:resetBusy || shortcutsBusy || previewInteractionStopping || bridgeReloadBusy
  onShortcutStampChanged:shortcutSyncDelay.restart()

  signal pointerClicked(real x,real y,int button)
  signal previewContentPressed(string monitorName,string recordId)
  signal pointerMoved(real x,real y)
  signal shortcutConfigured(string key,string value)
  signal settingsReset()
  signal positionsReset()
  Timer { id:shortcutSyncDelay; interval:0; onTriggered:root.syncShortcuts() }
  function syncShortcuts() {
    if (lifecycle.running && lifecycleReady) lifecycle.write(JSON.stringify({action:"sync"})+"\n")
  }
  function checkpointPreferences() {
    if (lifecycle.running && lifecycleReady) lifecycle.write(JSON.stringify({settings:root.snapshot.settings})+"\n")
  }
  function lifecycleStatus(value) {
    if (value.owner && value.owner!==lifecycleOwner) return
    if (["geometry","list","position","window"].indexOf(value.state)>=0) {
      if(requestInFlight && value.epoch===requestSerial) finishRequest(value.result)
      return
    }
    if (value.state==="error") {
      lifecycleError=value.error || "Window Stash lifecycle support is unavailable"
      lifecycleFailureDetail=String(lifecycleError).slice(-1600)
      lastError=lifecycleError
      return
    }
    if (value.state!=="ready") return
    var first=!lifecycleReady
    lifecycleReady=true; lifecycleError=""
    if (value.warnings) lifecycleWarnings=value.warnings
    if (value.activeShortcuts) activeShortcuts=value.activeShortcuts
    var previous=shortcutSyncError
    shortcutSyncError=Object.keys(value.conflicts || {}).map(function(key) { return value.conflicts[key] }).join("\n")
    if (shortcutSyncError) lastError=shortcutSyncError
    else if (lastError===previous) lastError=""
    if (first) { root.refresh(); root.pump(); root.checkBridgeSupport() }
  }
  Process {
    id:lifecycle
    command:["python3",decodeURIComponent(Qt.resolvedUrl("controller/lifecycle.py").toString().replace(/^file:\/\//,"")),"--owner",root.lifecycleOwner]
    stdinEnabled:true
    running:true
    stdout:SplitParser {
      onRead:function(line) {
        try { root.lifecycleStatus(JSON.parse(line)) }
        catch (error) { root.lifecycleError="Could not read lifecycle support status"; root.lastError=root.lifecycleError }
      }
    }
    stderr:StdioCollector {id:lifecycleStderr}
    onExited:function(code) {
      root.lifecycleReady=false
      if(root.requestInFlight) root.finishRequest(null)
      if (code!==0) {
        root.lifecycleFailureDetail=String(lifecycleStderr.text || root.lifecycleError || "").slice(-1600)
        if(!root.lifecycleError) root.lifecycleError="Window Stash lifecycle support stopped unexpectedly"
        root.lastError=root.lifecycleError
      }
      if (!root.stopping) lifecycleRestart.restart()
    }
  }
  Timer {
    id:lifecycleRestart
    interval:750
    onTriggered:if (!root.stopping) {
      root.lifecycleOwner=Date.now().toString(16)+"-"+Math.random().toString(16).slice(2)
      lifecycle.running=true
    }
  }
  StashClickObserver {
    id:clickObserver
    watching:root.pointerButtonHeld || !!root.previewInteractionRequest || root.surfaces.some(function(s) { return s.floatingDockOpen || s.floatingPreviewsExpanded || s.contextMenuOpen || s.previewOpen })
    tracking:root.pointerTracking
    onMoved:function(x,y) { root.pointerPosition=Qt.point(x,y); root.pointerKnown=true; root.pointerMoved(x,y) }
    onClicked:function(x,y,button) {
      var held=Object.assign({},root.pressedPointerButtons); held[button]=true
      root.pressedPointerButtons=held
      root.surfaces.forEach(function(surface) { surface.beginPointerFocusHold() })
      root.pointerClicked(x,y,button)
    }
    onReleased:function(x,y,button) {
      var held=Object.assign({},root.pressedPointerButtons); delete held[button]
      root.pressedPointerButtons=held
    }
  }
  function resetPointerHold() { root.pressedPointerButtons={}; clickObserver.resetHeld() }

  readonly property bool previewCornerResizeReady:previewShortcut.cornerReady
  readonly property bool previewRightResizeReady:previewShortcut.rightReady
  function previewResizeCursor(serial,corner) {return previewShortcut.setResizeCursor(serial,corner)}
  readonly property bool previewInteractiveResizeReady:previewShortcut.cornerReady && previewShortcut.status.interactiveResize===true
  readonly property var previewDropTargets: {
    if(stopping || bridgeReloadBusy || !lifecycleReady || !PreviewInteraction.enabled(snapshot.settings)) return []
    var values=[]
    surfaces.forEach(function(surface) {values=values.concat(surface.previewDropTargets || [])})
    return values.slice(-128).map(function(value,index) {return Object.assign({},value,{order:index})})
  }
  readonly property string alwaysPreviewActiveId:previewDrops.activeId
  readonly property string alwaysPreviewKeyboardMonitor:previewDrops.keyboardMonitor
  readonly property string alwaysPreviewHoverId:previewDrops.hoverId
  readonly property string previewSceneError:previewDrops.error
  readonly property var previewDropFeedbackIds:previewDrops.feedbackIds
  StashPreviewDropTargets {id:previewDrops;stash:root;targets:root.previewDropTargets}
  StashPreviewShortcut {
    id:previewShortcut
    stash:root
    onGesture:function(serial,phase,x,y) {
      root.surfaces.forEach(function(surface) {surface.handlePreviewShortcut(serial,phase,x,y)})
    }
    onResizeGesture:function(serial,phase,x,y) {
      root.surfaces.forEach(function(surface) {surface.handlePreviewResizeShortcut(serial,phase,x,y)})
    }
    onZoomGesture:function(steps,x,y) {
      root.surfaces.some(function(surface) {return surface.handlePreviewZoom(steps,x,y)})
    }
  }

  function refresh() { refreshDelay.restart() }
  function previewCompatibilityRequest(key,id) {
    var requests=Object.assign({},previewCompatibilityRequests)
    if (id) requests[key]=id
    else delete requests[key]
    previewCompatibilityRequests=requests
  }
  // Authentication services are deliberately private in the host. Use the
  // compositor's passive output state instead of traversing its lock objects.
  // Reserved edges can change without a workspace event. Share the capture
  // monitor query when previews are visible and keep the idle dock poll narrow.
  readonly property bool clearancePollNeeded:(snapshot.settings.presentation==="dock" || snapshot.settings.floatingPlacement!=="free")
    && surfaces.some(function(surface) { return surface.windows.length>0 })
  function updateClearance(monitors) {
    var changed=false
    var next=snapshot.monitors.map(function(current) {
      var output=monitors.find(function(m) { return m && m.name===current.name })
      if (!output || !Array.isArray(output.reserved) || JSON.stringify(current.reserved)===JSON.stringify(output.reserved)) return current
      changed=true
      return Object.assign({},current,{reserved:output.reserved})
    })
    if (changed) snapshot=Object.assign({},snapshot,{monitors:next})
  }
  Loader {
    active:root.capturePollNeeded || root.clearancePollNeeded
    sourceComponent:Item {
      id:monitorPoll
      property bool forCapture:false
      property bool outputReady:false
      property bool exited:false
      property bool completed:false
      property bool timedOut:false
      property int exitCode:-1
      property string output:""
      function begin() {
        root.captureClock=Date.now()
        if (query.running) return
        forCapture=root.capturePollNeeded
        outputReady=false; exited=false; completed=false; timedOut=false; exitCode=-1; output=""
        query.running=true
      }
      function complete() {
        if (!outputReady || !exited || completed || timedOut) return
        completed=true; deadline.stop()
        root.captureClock=Date.now()
        try {
          var monitors=exitCode===0 ? JSON.parse(output) : null
          if (!Array.isArray(monitors)) throw new Error("unreadable")
          if (forCapture && root.capturePollNeeded) root.captureState={known:true,monitors:monitors,checkedAt:root.captureClock,error:""}
          if (root.clearancePollNeeded) root.updateClearance(monitors)
        } catch (error) {
          root.captureState={known:false,monitors:[],checkedAt:root.captureClock,error:"Monitor capture state is unavailable"}
        }
        output=""
        if (root.capturePollNeeded && !forCapture) Qt.callLater(begin)
      }
      Connections {
        target:root
        function onCapturePollNeededChanged() {
          if (root.capturePollNeeded) monitorPoll.begin()
          else monitorPoll.forCapture=false
        }
      }
      Process {
        id:query
        command:["hyprctl","-j","monitors"]
        stdout:StdioCollector { onStreamFinished: { monitorPoll.output=text; monitorPoll.outputReady=true; monitorPoll.complete() } }
        onStarted:deadline.restart()
        onExited:function(code) { monitorPoll.exitCode=code; monitorPoll.exited=true; monitorPoll.complete() }
      }
      Timer {
        id:deadline; interval:2000
        onTriggered: {
          monitorPoll.timedOut=true
          root.captureClock=Date.now()
          root.captureState={known:false,monitors:[],checkedAt:root.captureClock,error:"Monitor capture state timed out"}
          if (query.running) query.signal(9)
        }
      }
      Timer { interval:root.capturePollNeeded ? 500 : 1500; repeat:true; running:true; triggeredOnStart:true; onTriggered:monitorPoll.begin() }
    }
  }
  // The pipe lifetime owns the optional native lease. Hiding the final Live
  // thumbnail destroys the process; EOF/SIGTERM and the native TTL release it.
  Loader {
    id:previewKeeper
    active:root.previewCompatibilityIds.length>0
    sourceComponent:PreviewKeeperHost {}
  }
  component PreviewKeeperHost:Item {
      id:keeperHost
      readonly property bool running:keeper.running
      function send() { if (keeper.running) keeper.write(root.previewCompatibilityStamp+"\n") }
      Process {
        id:keeper
        command:["python3",decodeURIComponent(Qt.resolvedUrl("controller/preview.py").toString().replace(/^file:\/\//,""))]
        stdinEnabled:true
        running:true
        onStarted: {
          root.previewCompatibilityError=""
          root.previewCompatibilityStatus={state:"starting",ids:[]}
          keeperHost.send()
        }
        stdout:SplitParser {
          onRead:function(line) {
            try {
              var value=JSON.parse(line)
              if (["idle","paused","disabled","building","loading","ready","unavailable"].indexOf(value.state)<0) return
              root.previewCompatibilityStatus=value
              if (value.error) root.previewCompatibilityError=String(value.error)
            } catch (error) { root.previewCompatibilityError="Could not read live preview support status" }
          }
        }
        onExited:function(code) {
          root.idlePreviews={}
          if (code!==0 && !root.previewCompatibilityError) root.previewCompatibilityError="Live preview support is unavailable; standard previews remain available"
        }
      }
      Component.onDestruction: {
        root.previewCompatibilityStatus={state:"idle",ids:[]}
        // Image delegates own their request keys. The worker can unload
        // while those delegates still exist (for example during DPMS/lock
        // suspension), and must not mutate the Loader's request dependency.
      }
  }
  function enqueue(args) {
    if(previewInteractionRequest && ["restore","restore-last","restore-oldest","restore-all","minimize","activate","close","close-all","reset-settings","preview-aspect","preview-fold","preview-unfold"].indexOf(args[0])>=0)
      endPreviewInteraction("window-action")
    var next = queue.slice()
    next.push(args)
    queue = next
    pump()
  }
  function previewGeometryCommand(args) {return args && ["preview-aspect","preview-geometry","preview-zoom"].indexOf(args[0])>=0}
  function previewGeometryState(id) {return previewGeometryStates[id] || null}
  function savedPreviewWidth(record) {
    const saved=previewZoomByAddress[record.address]
    return saved && saved.pid===record.pid && saved.stableId===record.stableId && record.size?.[0]
      ? Math.max(1,Math.min(8192,Math.round(record.size[0]*saved.scale))) : 0
  }
  function rememberPreviewWidth(id,width) {
    const record=snapshot.windows.find(w=>w.id===id)
    if(!record?.address || !record.size?.[0] || !(width>0)) return
    if(Math.abs(width-record.size[0])<1) delete previewZoomByAddress[record.address]
    else previewZoomByAddress[record.address]={stableId:record.stableId,pid:record.pid,scale:width/record.size[0]}
  }
  function toggleClickThrough(id) {
    const next=Object.assign({},clickThroughIds)
    if(next[id]) delete next[id]
    else next[id]=true
    clickThroughIds=next
  }
  function previewResizeCadence() {
    switch(snapshot.settings?.floatingPreviewResizeRate) {
    case "immediate": return 0
    case "balanced": return 80
    case "efficient": return 200
    case "release": return -1
    default: return 32
    }
  }
  function previewGeometryVisible(id) {return Object.keys(previewGeometryWatchers).some(function(key) {return root.previewGeometryWatchers[key]===id})}
  function watchPreviewGeometry(key,id) {
    var next=Object.assign({},previewGeometryWatchers)
    if(id) next[key]=id;else delete next[key]
    previewGeometryWatchers=next
    queue=queue.filter(function(args) {return args[0]!=="preview-geometry" || root.previewGeometryVisible(args[1])})
  }
  function verifyPreviewGeometry(id) {
    if(previewGeometryStates[id] || pendingPreviewFoldIds[id] || !snapshot.windows.some(function(record) {return record.id===id && record.phase==="stashed" && record.previewFolded!==true})) return
    var states=Object.assign({},previewGeometryStates)
    states[id]={id:id,epoch:++previewGeometrySerial,ready:false,pending:true,nativeRequired:false,reason:"Checking preview proportions…",captureRevision:0}
    previewGeometryStates=states
    enqueue(["preview-geometry",id])
  }
  function retryPreviewGeometry() {
    Object.keys(previewGeometryStates).forEach(function(id) {
      var state=root.previewGeometryStates[id]
      if(!state.nativeRequired || !root.previewGeometryVisible(id)) return
      if(Number.isFinite(state.requestedAspect)) root.requestPreviewAspect(id,state.requestedAspect,state.axis || "width",true,state.zoomWidth)
      else {
        var next=Object.assign({},root.previewGeometryStates);delete next[id];root.previewGeometryStates=next
        root.verifyPreviewGeometry(id)
      }
    })
  }
  function prunePreviewGeometry() {
    for(const id of Object.keys(clickThroughIds))
      if(!snapshot.windows.some(w=>w.id===id)) toggleClickThrough(id)
    var states=Object.assign({},previewGeometryStates),drafts=Object.assign({},previewGeometryDrafts),changed=false
    Object.keys(states).forEach(function(id) {
      if(!root.snapshot.windows.some(function(record) {return record.id===id && record.phase==="stashed" && record.previewFolded!==true})) {
        delete states[id];delete drafts[id];changed=true
      }
    })
    if(changed) {previewGeometryStates=states;previewGeometryDrafts=drafts}
  }
  function requestPreviewAspect(id,aspect,axis,settle,zoomWidth) {
    aspect=Number(aspect)
    if(typeof id!=="string" || !Number.isFinite(aspect) || aspect<.02 || aspect>50 || ["width","height"].indexOf(axis)<0
        || !snapshot.windows.some(function(record) {return record.id===id && record.phase==="stashed" && record.previewFolded!==true}) || pendingCloseIds[id] || pendingPreviewFoldIds[id]) return false
    if(previewInteractionRequest) endPreviewInteraction("preview-resize")
    var epoch=++previewGeometrySerial,states=Object.assign({},previewGeometryStates),drafts=Object.assign({},previewGeometryDrafts)
    states[id]={epoch:epoch,dragging:!settle,requestedAspect:aspect,axis:axis,ready:false,pending:true,nativeRequired:false,reason:"Updating preview proportions…",captureRevision:0}
    if(zoomWidth) states[id].zoomWidth=zoomWidth
    var args=zoomWidth ? ["preview-zoom",id,aspect,Math.round(zoomWidth)] : ["preview-aspect",id,String(aspect),"--axis",axis]
    drafts[id]=args
    queue=queue.filter(function(args) {return !root.previewGeometryCommand(args) || args[1]!==id})
    previewGeometryStates=states;previewGeometryDrafts=drafts
    // Immediate bypasses the timer. The queue still keeps just the newest
    // target while a request is in flight. Release always wins for this id.
    const cadence=previewResizeCadence()
    if(settle || cadence===0) flushPreviewGeometry(id)
    if(cadence<=0 || !Object.keys(previewGeometryDrafts).length) previewGeometryFlush.stop()
    else if(!previewGeometryFlush.running) previewGeometryFlush.start()
    return true
  }
  function flushPreviewGeometry(onlyId) {
    var drafts=previewGeometryDrafts,remaining={},ready=[]
    Object.keys(drafts).forEach(function(id) {
      if(onlyId && id!==onlyId) remaining[id]=drafts[id]
      else if(root.previewGeometryStates[id]) ready.push(drafts[id])
    })
    previewGeometryDrafts=remaining
    ready.forEach(function(args) {root.enqueue(args)})
  }
  function pollPreviewGeometry() {
    Object.keys(previewGeometryStates).forEach(function(id) {
      var state=root.previewGeometryStates[id]
      if(!state.pending || state.nativeRequired || !root.previewGeometryVisible(id) || root.previewGeometryDrafts[id]
          || ((worker.running || root.requestInFlight) && root.previewGeometryCommand(root.runningArgs) && root.runningArgs[1]===id)
          || root.queue.some(function(args) {return root.previewGeometryCommand(args) && args[1]===id})) return
      root.enqueue(["preview-geometry",id])
    })
  }
  function previewGeometryResult(result,args,epoch) {
    var id=args[1],state=previewGeometryStates[id]
    if(!state || state.epoch!==epoch) return
    runningGeometryReplied=true
    var next=Object.assign({},state);next.id=id
    if(!result || result.ok===false || result.id!==id || typeof result.ready!=="boolean") {
      next.pending=false;next.ready=false;next.reason=result && result.error ? String(result.error) : "Could not verify preview proportions"
    } else {
      next.aspect=Number(result.aspect);next.size=result.size;next.ready=result.ready
      next.nativeRequired=result.nativeRequired===true;next.pending=!next.ready && !next.nativeRequired
      next.reason=result.reason ? String(result.reason) : next.ready ? "" : "Waiting for the application to resize…"
      if(next.ready) {
        next.captureRevision=epoch
        if(next.zoomWidth) rememberPreviewWidth(id,next.size?.[0])
      }
    }
    var states=Object.assign({},previewGeometryStates);states[id]=next;previewGeometryStates=states
  }
  Timer {id:previewGeometryFlush;interval:Math.max(1,root.previewResizeCadence())
    onTriggered:if(root.previewResizeCadence()>0) root.flushPreviewGeometry()}
  Timer {
    interval:Object.values(root.previewGeometryStates).some(state=>state.pending && state.zoomWidth) ? 60 : 150
    repeat:true;running:Object.keys(root.previewGeometryStates).some(function(id) {return root.previewGeometryStates[id].pending && root.previewGeometryVisible(id)})
    onTriggered:root.pollPreviewGeometry()}
  function previewInteractionMatches(id,monitor,key) {return PreviewInteraction.matches(previewInteractionRequest,id,monitor,key)}
  function previewInteractionPendingMatches(id,monitor,key) {return PreviewInteraction.matches(previewInteractionPendingRequest,id,monitor,key)}
  function validInteractionTarget(request) {
    return !!request && lifecycleReady && !bridgeReloadBusy && snapshot.settings.floatingPreviewInteraction==="on" && PreviewInteraction.enabled(snapshot.settings) && captureAllowedFor(request.monitor)
      && !pendingCloseIds[request.id] && !pendingPreviewFoldIds[request.id] && (!previewGeometryStates[request.id] || previewGeometryStates[request.id].ready)
      && snapshot.windows.some(function(window) {return window.id===request.id && window.phase==="stashed" && window.previewFolded!==true})
      && snapshot.monitors.some(function(monitor) {return monitor.name===request.monitor})
  }
  function activatePreviewInteraction(request) {
    if(!validInteractionTarget(request) || previewInteractionRequest || stopping) return false
    previewInteractionError="";previewInteractionStopReason="";previewInteractionStopping=false
    previewInteractionStatus={state:"starting",id:request.id,serial:request.serial}
    previewInteractionRequest=request
    interactionKeeper.active=true
    return true
  }
  function beginPreviewInteraction(record,monitor,key,rect,excludeRects) {
    previewInteractionIntentEpoch++
    if(!record || bridgeReloadBusy || pendingCloseIds[record.id] || pendingPreviewFoldIds[record.id] || !lifecycleReady || !captureAllowedFor(monitor)
        || !snapshot.windows.some(function(window) {return window.id===record.id && window.phase==="stashed" && window.previewFolded!==true})) return false
    var request=PreviewInteraction.request(previewInteractionSerial+1,record.id,monitor,key,rect,excludeRects,snapshot.settings)
    if(!request) return false
    closeContext();closeDialog()
    previewInteractionSerial=request.serial
    if(previewInteractionRequest) {
      previewInteractionPendingRequest=request
      endPreviewInteraction("replaced")
      return true
    }
    return activatePreviewInteraction(request)
  }
  function updatePreviewInteraction(id,monitor,key,rect,excludeRects) {
    if(previewInteractionPendingMatches(id,monitor,key)) {
      previewInteractionPendingRequest=PreviewInteraction.request(previewInteractionPendingRequest.serial,id,monitor,key,rect,excludeRects,snapshot.settings)
      return
    }
    if(!previewInteractionMatches(id,monitor,key)) return
    if(previewInteractionStopping) return
    var request=PreviewInteraction.request(previewInteractionRequest.serial,id,monitor,key,rect,excludeRects,snapshot.settings)
    if(!request) {endPreviewInteraction("geometry-unavailable");return}
    if(JSON.stringify(request)!==JSON.stringify(previewInteractionRequest)) previewInteractionRequest=request
  }
  function endPreviewInteraction(reason) {
    if(reason!=="preview-resize") previewInteractionIntentEpoch++
    if(reason!=="replaced") previewInteractionPendingRequest=null
    if(!previewInteractionRequest) return
    if(previewInteractionStopping) return
    previewInteractionStopping=true;previewInteractionStopReason=reason || "stopped"
    previewInteractionStatus={state:"stopping",id:previewInteractionRequest.id,serial:previewInteractionRequest.serial,reason:previewInteractionStopReason}
    if(previewInteractionWorker) previewInteractionWorker.stop()
    interactionStopDeadline.restart()
  }
  function beginPreviewResize() {
    previewInteractionIntentEpoch++
    previewInteractionPendingRequest=null
    return previewInteractionIntentEpoch
  }
  function finishPreviewInteraction(value) {
    interactionStopDeadline.stop();interactionKillDeadline.stop();interactionExpiryDeadline.stop()
    previewInteractionStatus=value
    previewInteractionRequest=null;previewInteractionStopping=false;previewInteractionStopReason=""
    interactionKeeper.active=false
    Qt.callLater(function() {
      var pending=root.previewInteractionPendingRequest
      if(!pending || root.previewInteractionRequest || root.stopping) return
      root.previewInteractionPendingRequest=null
      root.activatePreviewInteraction(pending)
    })
    Qt.callLater(root.pump)
    Qt.callLater(root.applyDeferredSettings)
  }
  function quarantinePreviewInteraction(reason) {
    if(!previewInteractionRequest) return
    previewInteractionStopping=true;previewInteractionStopReason=reason
    previewInteractionStatus={state:"stopping",id:previewInteractionRequest.id,serial:previewInteractionRequest.serial,reason:reason}
    interactionStopDeadline.stop();interactionKillDeadline.stop()
    // An abnormal worker exit cannot acknowledge native cleanup. Its last
    // renewal expires after 2500 ms; keep management frozen past that limit.
    if(!interactionExpiryDeadline.running) interactionExpiryDeadline.restart()
  }
  function validatePreviewInteraction() {
    if(previewInteractionPendingRequest && !validInteractionTarget(previewInteractionPendingRequest)) previewInteractionPendingRequest=null
    var request=previewInteractionRequest
    if(!request) return
    if(!validInteractionTarget(request)) {
      endPreviewInteraction("preview-unavailable");return
    }
    if(previewInteractionStopping) return
    var next=PreviewInteraction.request(request.serial,request.id,request.monitor,request.viewKey,request.rect,request.excludeRects,snapshot.settings)
    if(JSON.stringify(next)!==JSON.stringify(request)) previewInteractionRequest=next
  }
  function interactionMessage(value,serial) {
    if(!previewInteractionRequest || previewInteractionRequest.serial!==serial) return
    if(!value || ["starting","building","loading","active","ended","idle","unavailable"].indexOf(value.state)<0)
      throw new Error("Invalid interactive preview status")
    if(value.serial!==undefined && value.serial!==serial) return
    if(value.state==="active" && value.id!==previewInteractionRequest.id) throw new Error("Interactive preview target changed")
    if(value.error) previewInteractionError=String(value.error)
    if(["ended","idle"].indexOf(value.state)>=0) {
      // A native outside click permanently ends this activation. Clearing the
      // owner, rather than merely renewing a stale rectangle, prevents re-entry.
      finishPreviewInteraction(value)
    } else if(value.state==="unavailable") quarantinePreviewInteraction("native-unavailable")
    else if(!previewInteractionStopping) previewInteractionStatus=value
  }
  Timer {
    id:interactionStopDeadline;interval:1500
    onTriggered:if(root.previewInteractionRequest && root.previewInteractionStopping) {
      if(root.previewInteractionWorker) root.previewInteractionWorker.terminate(15)
      interactionKillDeadline.restart()
    }
  }
  Timer {
    id:interactionKillDeadline;interval:1000
    onTriggered:if(root.previewInteractionRequest && root.previewInteractionStopping) {
      if(root.previewInteractionWorker) root.previewInteractionWorker.terminate(9)
      root.quarantinePreviewInteraction("release-timeout")
    }
  }
  Timer {
    id:interactionExpiryDeadline;interval:2800
    onTriggered:if(root.previewInteractionRequest) root.finishPreviewInteraction({state:"ended",id:root.previewInteractionRequest.id,
      serial:root.previewInteractionRequest.serial,reason:"native-lease-expired"})
  }
  Loader {
    id:interactionKeeper
    active:false
    sourceComponent:InteractionHost {}
  }
  component InteractionHost:Item {
    id:interactionHost
    readonly property bool running:interactionProcess.running
    property int serial:0
    property bool stopSent:false
    function send() {
      if(!root.previewInteractionStopping && interactionProcess.running && root.previewInteractionRequest && serial===root.previewInteractionRequest.serial)
        interactionProcess.write(root.previewInteractionStamp+"\n")
    }
    function stop() {
      if(interactionProcess.running && !stopSent) {stopSent=true;interactionProcess.write("null\n")}
    }
    function terminate(signal) {if(interactionProcess.running) interactionProcess.signal(signal)}
    Component.onCompleted:serial=root.previewInteractionRequest ? root.previewInteractionRequest.serial : 0
    Process {
      id:interactionProcess
      command:["python3",decodeURIComponent(Qt.resolvedUrl("controller/interaction.py").toString().replace(/^file:\/\//,""))]
      stdinEnabled:true
      running:true
      onStarted: {if(root.previewInteractionStopping) interactionHost.stop();else interactionHost.send()}
      stdout:SplitParser {
        onRead:function(line) {
          try {root.interactionMessage(JSON.parse(line),interactionHost.serial)}
          catch(error) {
            root.previewInteractionError="Could not read interactive preview status"
            root.endPreviewInteraction("invalid-status")
          }
        }
      }
      stderr:StdioCollector {}
      onExited:function(code) {
        if(!root.previewInteractionRequest || root.previewInteractionRequest.serial!==interactionHost.serial) return
        if(code===0) root.finishPreviewInteraction({state:"ended",id:root.previewInteractionRequest.id,serial:interactionHost.serial,
          reason:root.previewInteractionStopReason || "worker-exited"})
        else {
          if(!root.previewInteractionError) root.previewInteractionError="Interactive preview support stopped unexpectedly"
          root.quarantinePreviewInteraction("worker-failed")
        }
      }
    }
  }
  function finishRequest(result) {
    requestDeadline.stop()
    if(previewGeometryCommand(runningArgs)) previewGeometryResult(result,runningArgs,runningGeometryEpoch)
    else if(!result || !result.ok) lastError=result?.error || "Could not update Window Stash"
    else if(runningArgs[0]==="list") {
      snapshot=result
      Qt.callLater(applyDeferredSettings)
    } else if(result.positions) snapshot=Object.assign({},snapshot,{positions:result.positions})
    else {
      lastError=""
      if(result.action==="minimized" && result.window && result.window.id===result.id) {
        const others=snapshot.windows.filter(function(w) {return w.id!==result.id})
        snapshot=Object.assign({},snapshot,{windows:[result.window].concat(others)})
      } else if(result.action==="restored") {
        snapshot=Object.assign({},snapshot,{windows:snapshot.windows.filter(function(w) {return w.id!==result.id})})
      } else previewFoldResult(result)
      if(runningArgs[0]!=="recover-focused" || result.action!=="noop") pendingRefresh=true
    }
    requestInFlight=false
    Qt.callLater(pump)
  }
  Timer {id:requestDeadline;interval:3000;onTriggered:root.finishRequest(null)}
  function pump() {
    if (worker.running || requestInFlight || !lifecycleReady || previewInteractionStopping || bridgeReloadBusy) return
    if (queue.length === 0) {
      if (pendingRefresh) { pendingRefresh = false; enqueue(["list"]) }
      return
    }
    var next = queue.slice()
    var args = next.shift()
    queue = next
    if (args[0]==="list") { pendingRefresh=false; refreshDelay.stop() }
    runningArgs=args; closeNotified=false
    runningGeometryEpoch=previewGeometryCommand(args) && previewGeometryStates[args[1]] ? previewGeometryStates[args[1]].epoch : 0
    runningGeometryReplied=false
    // Reuse the controller for frequent requests. A first-use bridge build
    // can take longer and stays on the standalone worker.
    let request=null
    if(args[0]==="list") request={action:"list"}
    else if(args[0]==="position" || args[0]==="preview-position") {
      const point=args.slice(3,6).map(Number)
      if(args[6]==="--aspect") point.push(Number(args[7]))
      request={action:"position",monitor:args[1],key:args[2],point:point}
    } else if(["minimize","restore","restore-last","restore-oldest","recover-focused"].indexOf(args[0])>=0) {
      request={action:"window",command:args[0]}
      if(args[0]==="restore") {
        request.id=args[1]
        for(let i=2;i<args.length;i+=2) request[args[i].slice(2)]=args[i+1]
      } else if(args[1]==="--stage") request.stage=true
    } else if(previewGeometryCommand(args) && (args[0]!=="preview-aspect" || previewShortcut.status.state==="ready" || bridgeSupportStatus.state==="current")) {
      request={action:"geometry",id:args[1]}
      if(args[0]!=="preview-geometry") {
        request.aspect=Number(args[2])
        request.axis=args[0]==="preview-zoom" ? "height" : args[4]
        if(args[0]==="preview-zoom") request.width=args[3]
      }
    }
    if(request) {
      request.epoch=++requestSerial
      requestInFlight=true
      requestDeadline.interval=request.action==="window" ? 8000 : 3000
      requestDeadline.restart()
      lifecycle.write(JSON.stringify(request)+"\n")
      return
    }
    worker.command = controllerCommand.concat(args)
    worker.running = true
  }
  // Updating the native bridge is a separate, explicit action. Pause every
  // helper before unloading so a live delegate cannot reacquire the old API.
  function checkBridgeSupport() {
    if(stopping || !lifecycleReady || bridgeReloadBusy || bridgeProbe.running) return
    bridgeProbe.generation=bridgeSupportGeneration
    bridgeProbe.running=true
  }
  function bridgeSupportMessage(value) {
    if(!value || ["current","absent","update-required","error","busy"].indexOf(value.state)<0)
      throw new Error("Invalid preview support status")
    bridgeSupportStatus=value
    if(value.state==="error") bridgeSupportError=String(value.error || "Could not check preview support")
    if(value.state==="current" || value.state==="absent") {
      bridgeUpdateDeferred=false
      bridgeUpdateNotified=""
      bridgeNotificationPending=false
      if(value.state==="current") bridgeReloadFailed=false
      if(!bridgeReloadBusy && !bridgeReloadFailed) bridgeSupportError=""
    }
    if(value.state==="update-required") {
      if(value.canReload===false) bridgeSupportError=String(value.error || "This preview extension requires a one-time logout and login to apply the update. Running applications will close.")
      else if(!bridgeReloadFailed && !bridgeReloadBusy) bridgeSupportError=""
      var key=String(value.loadedVersion || "unknown")+":"+String(value.expectedVersion || "unknown")+":"+String(value.canReload!==false)
      if(key!==bridgeUpdateNotified && !bridgeUpdateDeferred) {
        bridgeUpdateNotified=key
        bridgeNotificationPending=true
        beginBridgeNotification()
      }
    }
  }
  function beginBridgeNotification() {
    if(!bridgeNotificationPending || stopping || bridgeReloadBusy || !bridgeUpdateRequired || bridgeUpdateDeferred) return
    if(bridgeNotification.running) {
      if(bridgeNotification.supportsReload===bridgeReloadBlocked) bridgeNotification.signal(15)
      return
    }
    bridgeNotification.supportsReload=!bridgeReloadBlocked
    bridgeNotificationPending=false
    bridgeNotification.running=true
  }
  function deferBridgeUpdate() {bridgeUpdateDeferred=true;bridgeNotificationPending=false}
  function reloadPreviewSupport() {
    if(stopping || bridgeReloadBusy || bridgeReloadBlocked || !lifecycleReady || resetBusy || shortcutsBusy) return false
    bridgeSupportError="";bridgeReloadComplete=false;bridgeReloadFailed=false;bridgeReloadStage="stopping"
    bridgeSupportGeneration++
    bridgeReloadBusy=true;bridgeUpdateDeferred=false
    bridgeNotificationPending=false
    previewInteractionPendingRequest=null
    endPreviewInteraction("bridge-update")
    bridgeReloadWait.restart()
    bridgeReloadWaitDeadline.restart()
    return true
  }
  function beginBridgeReload() {
    if(!bridgeReloadBusy || bridgeReload.running || previewInteractionRequest || previewInteractionStopping || worker.running || requestInFlight) return
    bridgeReloadWait.stop();bridgeReloadWaitDeadline.stop()
    bridgeReloadStage="building"
    bridgeReload.running=true
    bridgeReloadDeadline.restart()
  }
  function bridgeReloadMessage(value) {
    if(!bridgeReloadBusy || !value || ["building","stopping","loading","ready","error","cancelled"].indexOf(value.state)<0) return
    bridgeReloadStage=value.state
    if(value.state==="error" || value.state==="cancelled" || value.ok===false) {
      bridgeReloadComplete=false
      bridgeSupportError=String(value.error || "Could not reload preview support")
    } else if(value.state==="ready" && value.ok===true) {
      bridgeReloadComplete=true
      bridgeSupportStatus=Object.assign({},value,{state:"current"})
    }
  }
  function finishBridgeReload(code) {
    if(!bridgeReloadBusy) return
    bridgeReloadWait.stop();bridgeReloadWaitDeadline.stop();bridgeReloadDeadline.stop();bridgeReloadKillDeadline.stop()
    if(code!==0 || !bridgeReloadComplete) {
      bridgeReloadFailed=true
      if(!bridgeSupportError) bridgeSupportError="Could not reload preview support. Try again, or log out and back in later."
    } else {
      bridgeSupportError="";bridgeUpdateNotified=""
      previewCompatibilityError="";previewInteractionError=""
      previewCompatibilityStatus={state:"idle",ids:[]}
      if(typeof root.retryPreviewGeometry==="function") Qt.callLater(root.retryPreviewGeometry)
    }
    bridgeReloadBusy=false;bridgeReloadStage=""
    Qt.callLater(root.checkBridgeSupport)
    Qt.callLater(root.pump)
    Qt.callLater(root.applyDeferredSettings)
  }
  Timer { id:bridgeReloadWait;interval:40;repeat:true;onTriggered:root.beginBridgeReload() }
  Timer {
    id:bridgeReloadWaitDeadline;interval:10000
    onTriggered:if(root.bridgeReloadBusy && !bridgeReload.running) {
      root.bridgeSupportError="Could not pause preview support while another window action is finishing. Try again when ready."
      root.finishBridgeReload(1)
    }
  }
  Timer {
    id:bridgeReloadDeadline;interval:150000
    onTriggered:if(bridgeReload.running) {
      root.bridgeSupportError="Preview support reload timed out. Try again when ready."
      bridgeReload.signal(15);bridgeReloadKillDeadline.restart()
    }
  }
  Timer {id:bridgeReloadKillDeadline;interval:5000;onTriggered:if(bridgeReload.running) bridgeReload.signal(9)}
  Timer { interval:30000;repeat:true;running:root.lifecycleReady && !root.stopping;onTriggered:root.checkBridgeSupport() }
  Process {
    id:bridgeProbe
    property int generation:0
    command:["python3",decodeURIComponent(Qt.resolvedUrl("controller/bridge.py").toString().replace(/^file:\/\//,"")),"status"]
    stdout:StdioCollector {
      onStreamFinished: {
        if(root.bridgeReloadBusy || root.stopping || bridgeProbe.generation!==root.bridgeSupportGeneration) return
        try {root.bridgeSupportMessage(JSON.parse(text))}
        catch(error) {root.bridgeSupportError="Could not read preview support status"}
      }
    }
    stderr:StdioCollector {}
  }
  Process {
    id:bridgeReload
    command:["python3",decodeURIComponent(Qt.resolvedUrl("controller/bridge.py").toString().replace(/^file:\/\//,"")),"reload","--watch-stdin"]
    stdinEnabled:true
    stdout:SplitParser {
      onRead:function(line) {
        try {root.bridgeReloadMessage(JSON.parse(line))}
        catch(error) {root.bridgeSupportError="Could not read preview support reload status"}
      }
    }
    stderr:StdioCollector {}
    onExited:function(code) {Qt.callLater(function() {root.finishBridgeReload(code)})}
  }
  Process {
    id:bridgeNotification
    property bool supportsReload:true
    command:["notify-send","--app-name=Window Stash","--wait","--expire-time=30000"]
      .concat(supportsReload ? ["--action=reload=Reload preview support","--action=later=Later",
      "Window Stash update ready","Reload preview support to apply the update without closing applications."]
      : ["--action=later=Later","Preview support update requires session restart",
        "Log out and back in when convenient to activate updated preview support. Running applications will close."])
    stdout:StdioCollector {
      onStreamFinished: {
        if(root.stopping) return
        if(!root.bridgeUpdateRequired) return
        if(text.trim()==="reload" && !root.bridgeReloadBlocked) root.reloadPreviewSupport()
        else if(text.trim()==="later") root.deferBridgeUpdate()
      }
    }
    stderr:StdioCollector {}
    onExited:Qt.callLater(root.beginBridgeNotification)
  }
  function screenMonitor(name) {
    for (var i = 0; i < snapshot.monitors.length; i++)
      if (snapshot.monitors[i].name === name) return snapshot.monitors[i]
    return null
  }
  function invocationWorkspace(name) {
    var surface=surfaces.find(function(s) { return s.screen.name===name })
    if (surface && surface.activeWorkspaceId!==-1) return surface.activeWorkspaceId
    var monitor=screenMonitor(name)
    return monitor ? Model.workspaceKey(monitor.activeWorkspace) : 1
  }
  function openContext(group,name,point) {
    var m=screenMonitor(name)
    if (!m || !group) return
    endPreviewInteraction("menu")
    resetConfirmation=false
    contextScreen=name; contextWorkspace=invocationWorkspace(name)
    contextPoint=Qt.point(point.x,point.y)
    contextGroup=Object.assign({},group,{windows:group.windows.slice()})
    contextIds=group.windows.map(function(w) { return w.id })
    contextSerial++; contextOpen=true
  }
  function closeContext() { contextOpen=false }
  function contextWindows() {
    return snapshot.windows.filter(function(w) { return contextIds.indexOf(w.id)>=0 })
  }
  function scopeWindows(name,workspace) {
    var m=screenMonitor(name)
    return Model.visibleWindows(snapshot.windows,workspace===undefined ? invocationWorkspace(name) : workspace,snapshot.settings.scope)
  }
  function scopeCount(name) { return scopeWindows(name).length }
  function groupClosing(group) {
    return group && group.windows.some(function(w) { return !!pendingCloseIds[w.id] })
  }
  function closeWindows(windows,name,workspace) {
    var m=screenMonitor(name)
    if (!m) return
    var ids=windows.map(function(w) { return w.id }).filter(function(id,index,all) {
      return all.indexOf(id)===index && !root.pendingCloseIds[id]
        && root.snapshot.windows.some(function(w) { return w.id===id })
    })
    if (!ids.length) return
    var pending=Object.assign({},pendingCloseIds)
    ids.forEach(function(id) { pending[id]=true })
    pendingCloseIds=pending
    enqueue(["close"].concat(ids,["--monitor",name,"--workspace",String(workspace===undefined ? invocationWorkspace(name) : workspace)]))
  }
  function closeGroup(group,name) { if (group) closeWindows(group.windows,name) }
  function previewFoldIds(windows,folded) {
    return (windows || []).map(function(window) {return typeof window==="string" ? window : window.id})
      .filter(function(id,index,all) {
        return typeof id==="string" && all.indexOf(id)===index && !root.pendingCloseIds[id] && !root.pendingPreviewFoldIds[id]
          && root.snapshot.windows.some(function(window) {return window.id===id && window.phase==="stashed" && (window.previewFolded===true)!==folded})
      }).slice(0,256)
  }
  function foldPreviewWindows(windows,name,origin,key) {
    if(stopping || !lifecycleReady || bridgeReloadBusy || snapshot.settings.presentation!=="previews" || !screenMonitor(name)) return false
    var ids=previewFoldIds(windows,true)
    if(!ids.length) return false
    var surface=surfaces.find(function(item) {return item.screen.name===name})
    if(surface && key && origin && typeof surface.preparePreviewFold==="function") surface.preparePreviewFold(key,origin)
    var pending=Object.assign({},pendingPreviewFoldIds)
    ids.forEach(function(id) {pending[id]=true})
    pendingPreviewFoldIds=pending
    // No queued geometry probe may restart a rendering lease after folding.
    var states=Object.assign({},previewGeometryStates),drafts=Object.assign({},previewGeometryDrafts)
    ids.forEach(function(id) {delete states[id];delete drafts[id]})
    previewGeometryStates=states;previewGeometryDrafts=drafts
    queue=queue.filter(function(args) {return !root.previewGeometryCommand(args) || ids.indexOf(args[1])<0})
    enqueue(["preview-fold"].concat(ids))
    return true
  }
  function unfoldPreviewWindows(windows,name) {
    if(stopping || !lifecycleReady || bridgeReloadBusy || snapshot.settings.presentation!=="previews" || !screenMonitor(name)) return false
    var ids=previewFoldIds(windows,false)
    if(!ids.length) return false
    var pending=Object.assign({},pendingPreviewFoldIds)
    ids.forEach(function(id) {pending[id]=true})
    pendingPreviewFoldIds=pending
    closeContext();closeDialog()
    enqueue(["preview-unfold"].concat(ids))
    return true
  }
  function minimizeAt(x,y) {
    if(stopping || !lifecycleReady || bridgeReloadBusy || contextOpen || dialogKind!==""
        || !Number.isFinite(x) || !Number.isFinite(y)) return {ok:true,action:"noop"}
    if(snapshot.settings.presentation==="previews") {
      for(var index=0;index<surfaces.length;index++) {
        var surface=surfaces[index],target=surface.foldPreviewAt(x,y)
        if(!target || !target.handled) continue
        var accepted=target.ids && target.ids.length && foldPreviewWindows(target.ids,target.screenName,target.origin,target.key)
        return {ok:true,action:accepted ? "preview-fold-queued" : "noop"}
      }
    }
    enqueue(["minimize"])
    return {ok:true,action:"queued"}
  }
  function restoreStage(oldest) {
    var args=[oldest ? "restore-oldest" : "restore-last"]
    if(snapshot.settings.presentation==="previews") args.push("--stage")
    enqueue(args)
  }
  function previewFoldResult(result) {
    if(!result || result.ok===false || ["preview-fold","preview-unfold"].indexOf(result.action)<0
        || typeof result.previewFolded!=="boolean" || !Array.isArray(result.ids)) return
    var ids=result.ids.slice(0,256),next=Object.assign({},snapshot)
    next.windows=snapshot.windows.map(function(window) {
      return ids.indexOf(window.id)>=0 ? Object.assign({},window,{previewFolded:result.previewFolded}) : window
    })
    snapshot=next
  }
  function unfoldContextPreviews() {
    var windows=contextWindows(),name=contextScreen
    unfoldPreviewWindows(windows,name)
  }
  function closeContextWindows() {
    var windows=contextWindows(),name=contextScreen,workspace=contextWorkspace
    closeContext(); closeDialog(); closeWindows(windows,name,workspace)
  }
  function closeContextAll(ids) {
    var windows=scopeWindows(contextScreen,contextWorkspace).filter(w=>ids.includes(w.id)),name=contextScreen,workspace=contextWorkspace
    closeContext(); closeDialog(); closeWindows(windows,name,workspace)
  }
  function restoreContextAll() {
    const name=contextScreen,workspace=contextWorkspace,destination=snapshot.settings.restoreDestination
    const windows=scopeWindows(name,workspace).filter(w=>!pendingCloseIds[w.id])
    closeContext();closeDialog()
    // Reuse the checked single-window restore. Leave the newest entry on top.
    windows.reverse().forEach(w=>enqueue(["restore",w.id,"--to",destination,"--monitor",name,"--workspace",String(workspace)]))
  }
  function interactContext() {
    var windows=contextWindows(),name=contextScreen
    closeContext();closeDialog()
    if(windows.length!==1) return
    var surface=surfaces.find(function(item) {return item.screen.name===name})
    if(surface) Qt.callLater(function() {surface.activatePreviewInteraction(windows[0].id)})
  }
  function restoreContext(destination) {
    var windows=contextWindows(),name=contextScreen,workspace=contextWorkspace,group=contextGroup
    closeContext()
    if (!windows.length) return
    if (windows.length===1) {
      closeDialog()
      enqueue(["restore",windows[0].id,"--to",destination,"--monitor",name,"--workspace",String(workspace)])
    } else {
      openDialog("picker",name,windows,group)
      dialogWorkspace=workspace; dialogDestination=destination
    }
  }
  function notifyCloseError(message) {
    if (closeNotified) return
    closeNotified=true
    Quickshell.execDetached(["notify-send","--app-name=Window Stash","Could not close every stashed window",message])
  }
  function finishWorker(code) {
    if(previewGeometryCommand(runningArgs) && !runningGeometryReplied)
      previewGeometryResult({ok:false,error:"Could not finish resizing this preview"},runningArgs,runningGeometryEpoch)
    if (runningArgs[0]==="close") {
      var pending=Object.assign({},pendingCloseIds)
      for (var i=1;i<runningArgs.length && !String(runningArgs[i]).startsWith("--");i++) delete pending[runningArgs[i]]
      pendingCloseIds=pending; pendingRefresh=true
      if (code!==0) {
        if (!lastError) lastError="Close request failed"
        notifyCloseError(lastError)
      }
    }
    if (["shortcut","interaction-exit-shortcut"].indexOf(runningArgs[0])>=0) pendingRefresh=true
    if(["preview-fold","preview-unfold"].indexOf(runningArgs[0])>=0) {
      var foldPending=Object.assign({},pendingPreviewFoldIds)
      runningArgs.slice(1).forEach(function(id) {delete foldPending[id]})
      pendingPreviewFoldIds=foldPending;pendingRefresh=true
    }
    if (runningArgs[0]==="reset-settings" || runningArgs[0]==="reset-positions") {
      if (resetting && !lastError) lastError="Could not confirm the reset"
      resetting=false; pendingRefresh=true
    }
    Qt.callLater(pump)
  }
  function openDialog(kind, name, windows, group) {
    endPreviewInteraction("dialog")
    resetConfirmation=false
    closeContext()
    var m = screenMonitor(name)
    if (!m) return
    dialogScreen = name
    dialogWorkspace = invocationWorkspace(name)
    dialogWindows = windows || []
    dialogGroup = group || null
    dialogQuery = ""
    dialogDestination = ""
    dialogKind = kind
    if(kind==="settings") checkBridgeSupport()
  }
  function closeDialog() { resetConfirmation=false; dialogKind = ""; dialogGroup = null; dialogQuery = "" }
  function askResetSettings(positionsOnly) {
    if (dialogKind!=="settings" || settingsBusy || deferredSettings.length) return
    lastError=""; resetPositionsOnly=positionsOnly===true;resetConfirmation=true
  }
  function cancelResetSettings() { resetConfirmation=false }
  function resetSettings() {
    if (dialogKind!=="settings" || !resetConfirmation || settingsBusy || deferredSettings.length) return
    resetConfirmation=false; resetting=true; resetSerial++
    if(resetPositionsOnly) {
      enqueue(["reset-positions","--confirm"])
      return
    }
    deferredSettings=[]; lastError=""; shortcutSyncError=""
    enqueue(["reset-settings","--confirm"])
  }
  function restoreWindow(id, destination) {
    var m = screenMonitor(dialogScreen)
    if (!m) return
    var args = ["restore", id, "--monitor", m.name, "--workspace", String(dialogWorkspace)]
    var chosen = destination || dialogDestination
    if (chosen) args = args.concat(["--to", chosen])
    closeDialog()
    enqueue(args)
  }
  function restoreNativePreviewWindow(id) {
    // Native guards stop passive PiP activation before it can expose SPECIAL.
    // The event is an intent only; normal restore revalidates the exact ledger
    // identity and ownership before changing any application window.
    if(typeof id!=="string" || !/^[0-9a-f]{32}$/.test(id) || !lifecycleReady || stopping
        || pendingCloseIds[id] || !snapshot.windows.some(function(window) {return window.id===id && window.phase==="stashed"})) return false
    function sameRestore(args) {return args.length>1 && args[0]==="restore" && args[1]===id}
    if((requestInFlight && sameRestore(runningArgs)) || queue.some(sameRestore)) return false
    var name=focusedScreen()
    if(!screenMonitor(name)) return false
    restorePreviewWindow(id,name)
    return true
  }
  function restorePreviewWindow(id,name) {
    if (!screenMonitor(name) || pendingCloseIds[id] || !snapshot.windows.some(function(w) { return w.id===id })) return
    if (dialogKind==="picker" && dialogScreen===name && dialogWindows.some(function(w) { return w.id===id })) {
      restoreWindow(id,""); return
    }
    closeContext(); closeDialog()
    enqueue(["restore",id,"--monitor",name,"--workspace",String(invocationWorkspace(name))])
  }
  function dismissPreviews(exceptScreen) {
    surfaces.forEach(function(s) { if (s.screen.name!==exceptScreen) s.dismissPreview() })
  }
  function selectGroup(group, name) {
    if (group.windows.length > 1) { openDialog("picker", name, group.windows, group); return }
    openDialog("restore", name, group.windows, group)
    restoreWindow(group.windows[0].id, "")
  }
  function setting(key, value) {
    if (!shell) { lastError = "Shell settings are not available"; return }
    if (resetBusy || resetConfirmation || bridgeReloadBusy) return
    if(previewInteractionRequest) {
      deferredSettings=deferredSettings.concat([[key,value]])
      endPreviewInteraction("settings")
      return
    }
    shortcutSyncError=""
    if (key==="floatingPreviewExitShortcut") {
      lastError=""
      enqueue(["interaction-exit-shortcut",String(value)])
      return
    }
    if (shortcutKeys.indexOf(key)>=0) {
      lastError=""
      enqueue(["shortcut",key,String(value)])
      return
    }
    if (shortcutsBusy) {
      deferredSettings=deferredSettings.concat([[key,value]])
      return
    }
    var options = {presentation:["dock","bubbles","floating","previews"], scope:["global","workspace"],
      restoreDestination:["current","original"], grouping:["window","app"],
      iconShape:["auto","circle","square","rounded","squircle"], sizePreset:["50","75","100","125","150","175","200","250","300"], floatingDirection:["vertical","horizontal"], floatingAnimation:["arc","glide","cascade","spring","swing","matryoshka","matryoshka-hop","jumping"], dragMotion:["physics","direct"], dockSide:["bottom","top","left","right"], staticDockLock:["locked","unlocked"], floatingPlacement:["edges","free"], dockCorners:["theme","custom"], iconFrame:["shown","hidden"], dockFrame:["shown","hidden"], animations:["full","reduced","off"],animationSpeed:["slow","relaxed","normal","fast","ultrafast"]}
    options.hoverPreview=["off","still","live"]; options.livePreviewCompatibility=["standard","enhanced"]; options.previewSize=["small","medium","large"]
    options.previewPlacement=["auto","above","below","left","right"]; options.previewTitles=["shown","hidden"]
    options.floatingPreviewSizing=["free","preset"]; options.floatingPreviewScale=options.sizePreset
    options.floatingPreviewMonitor=["focused","all"].concat(snapshot.monitors.filter(m=>/^[a-zA-Z0-9_.-]{1,128}$/.test(m.name)).map(m=>"output:"+m.name))
    options.floatingPreviewUpdate=["still","hover","adaptive","live"]; options.floatingPreviewTitles=["shown","hidden"]
    options.floatingPreviewResizeRate=["immediate","realtime","balanced","efficient","release"]
    options.floatingPreviewFrame=["shown","hidden"]; options.floatingPreviewLock=["locked","unlocked"]; options.floatingPreviewOverlap=["prevent","allow"]
    options.floatingPreviewSnap=["off","on"]
    options.floatingPreviewInteractionResize=["off","on"]; options.floatingPreviewInteraction=["off","on","always"]; options.floatingPreviewActivation=["explicit","ignore","click"]
    options.floatingPreviewKeyboard=["mouse","click"]; options.floatingPreviewKeyboardFocus=["click","hover"]; options.floatingPreviewInteractionFps=["monitor","30","60","uncapped"]
    options.floatingPreviewControls=["hover","always"]; options.floatingPreviewFullscreen=["preview","desktop"]
    options.floatingPreviewFocusBadge=["off","on"]
    var numericLimits={dockCornerRadius:64,dockOpacity:100,iconOpacity:100,previewDelay:1500,previewHideDelay:1000}
    if (numericLimits[key] !== undefined) {
      if (!/^(0|[1-9][0-9]{0,3})$/.test(String(value)) || Number(value) > numericLimits[key]) {
        lastError = key === "dockCornerRadius" ? "Dock corner radius must be 0–64 pixels"
          : key === "previewDelay" || key === "previewHideDelay" ? key+" must be a whole number from 0 to "+numericLimits[key]+" milliseconds"
          : "Opacity must be a whole percentage from 0 to 100"
        return
      }
      value = Number(value)
    } else if (!options[key] || options[key].indexOf(value) < 0) { lastError = "Invalid stash setting"; return }
    lastError = ""
    // The host replaces the entry with the supplied settings; it does not
    // merge a patch. Keep the other choices intact on every edit.
    var patch = Object.assign({}, snapshot.settings)
    patch[key] = value
    var next = Object.assign({}, snapshot)
    next.settings = patch
    snapshot = next
    shell.updateEntryInline(pluginId, patch)
    checkpointPreferences()
    refresh()
  }
  function applyDeferredSettings() {
    if (settingsBusy || previewInteractionRequest || resetConfirmation || !deferredSettings.length) return
    var edits=deferredSettings.slice(); deferredSettings=[]
    edits.forEach(function(edit) { root.setting(edit[0],edit[1]) })
  }
  function positionPending(key) {
    function targets(args) { return (args[0]==="position" || args[0]==="preview-position") && args[2]===key }
    return (requestInFlight && targets(runningArgs)) || queue.some(targets)
  }
  function recordPosition(monitor, key, x, y) {
    var owner=key.indexOf("dock:static:")===0 || key.indexOf("folded-preview:")===0 ? Model.staticDockMonitorKey(monitor) : Model.monitorKey(monitor)
    enqueue(["position", owner, key, String(Math.round(x)), String(Math.round(y))])
  }
  function recordPreviewPosition(monitor,key,x,y,width,aspect) {
    var args=["preview-position",Model.staticDockMonitorKey(monitor),key,String(Math.round(x)),String(Math.round(y)),String(Math.round(width))]
    if(Number.isFinite(aspect) && aspect>=.02 && aspect<=50) args.push("--aspect",String(aspect))
    enqueue(args)
  }
  function allWindows(name) { openDialog("picker", name, snapshot.windows, null) }
  function focusedScreen() {
    const current=Hyprland.focusedMonitor?.name
    if(current && screenMonitor(current)) return current
    for (var i = 0; i < snapshot.monitors.length; i++)
      if (snapshot.monitors[i].focused) return snapshot.monitors[i].name
    return snapshot.monitors.length ? snapshot.monitors[0].name : ""
  }

  Timer {
    id: refreshDelay
    interval: 70
    onTriggered: {
      if (worker.running || root.requestInFlight || root.queue.length) root.pendingRefresh = true
      else root.enqueue(["list"])
    }
  }
  // A switcher can activate a parked Wayland toplevel directly. Check the
  // compositor's current focus after the initiating transaction completes;
  // never infer activation from a stale UI snapshot or mutate another plugin.
  Timer {
    id:externalActivationDelay
    interval:100
    onTriggered:if (root.lifecycleReady) root.enqueue(["recover-focused"])
  }
  Process {
    id: worker
    stdout: StdioCollector {
      onStreamFinished: {
        try {
          var result = JSON.parse(text)
          if(root.previewGeometryCommand(root.runningArgs)) {root.previewGeometryResult(result,root.runningArgs,root.runningGeometryEpoch);return}
          root.previewFoldResult(result)
          if (result.action==="close" && result.restored>0) { root.closeContext(); root.closeDialog() }
          if (result.ok === false) {
            var message=result.error || "Window action failed"
            if (root.runningArgs[0]==="shortcuts-sync") {
              var previous=root.shortcutSyncError; root.shortcutSyncError=message
              if (!root.lastError || root.lastError===previous) root.lastError=message
            } else root.lastError=message
            if (root.runningArgs[0]==="close") root.notifyCloseError(root.lastError)
          }
          else {
            if (root.runningArgs[0]!=="shortcuts-sync") root.lastError = ""
            else {
              if (root.lastError===root.shortcutSyncError) root.lastError=""
              root.shortcutSyncError=""
            }
            root.pendingRefresh=true
            if (["shortcut","interaction-exit-shortcut"].indexOf(root.runningArgs[0])>=0 && result.key!==undefined && result.binding!==undefined) {
              var next=Object.assign({},root.snapshot), settings=Object.assign({},root.snapshot.settings)
              settings[result.key]=result.binding; next.settings=settings; root.snapshot=next
              root.checkpointPreferences()
              root.shortcutConfigured(result.key,result.binding)
            }
            if (root.runningArgs[0]==="reset-positions" && result.action==="positions-reset" && result.positions) {
              root.snapshot=Object.assign({},root.snapshot,{positions:result.positions})
              root.resetting=false
              root.positionsReset()
            }
            if (root.runningArgs[0]==="reset-settings" && result.action==="settings-reset" && result.settings) {
              var resetSnapshot=Object.assign({},root.snapshot)
              resetSnapshot.settings=Object.assign({},result.settings)
              root.snapshot=resetSnapshot
              root.checkpointPreferences()
              root.resetting=false
              root.settingsReset()
            }
          }
          if (root.runningArgs[0]==="close") root.pendingRefresh=true
        } catch (error) {
          if(root.previewGeometryCommand(root.runningArgs)) {
            root.previewGeometryResult({ok:false,error:"Could not read preview geometry"},root.runningArgs,root.runningGeometryEpoch);return
          }
          root.lastError = "Could not read controller response: " + String(error)
          if (root.runningArgs[0]==="close") root.notifyCloseError(root.lastError)
        }
      }
    }
    onExited: function(exitCode) { root.finishWorker(exitCode) }
  }
  FileView {
    path: root.snapshot.statePath || ""
    watchChanges: true
    onFileChanged: { reload(); root.refresh() }
  }
  FileView {
    path: (Quickshell.env("XDG_CONFIG_HOME") || Quickshell.env("HOME") + "/.config") + "/omarchy/shell.json"
    watchChanges: true
    onFileChanged: { reload(); root.refresh() }
  }
  Connections {
    target: Hyprland
    function onRawEvent(event) {
      if (!event) return
      // Input, hover and drop events have their own handlers. Only a
      // restore can change membership and needs the normal refresh below.
      if(event.name==="window-stash-preview-idle" || event.name==="window-stash-preview-live") {
        root.setPreviewIdle(String(event.data),event.name==="window-stash-preview-idle")
        return
      }
      if (event.name==="window-stash-restore") root.restoreNativePreviewWindow(String(event.data || ""))
      else if (event.name.startsWith("window-stash-")) return
      if (event.name==="closewindow") delete root.previewZoomByAddress["0x"+String(event.data).replace(/^0x/,"")]
      if (event.name==="activewindowv2" && root.snapshot.windows.length) externalActivationDelay.restart()
      if (event.name==="configreloaded") {
        shortcutSyncDelay.restart()
        root.pointerKnown=false; root.resetPointerHold()
      }
      if (event.name==="monitorremoved") root.endPreviewInteraction("monitor-removed")
      if (root.contextOpen && (event.name==="workspace" || event.name==="workspacev2" || event.name==="monitorremoved")) root.closeContext()
      if (event.name === "changeworkspaceid") {
        var parts = String(event.data || "").split(",")
        if (parts.length >= 2) root.enqueue(["rebase", parts[0], parts[1]])
      }
      if (/window|workspace|monitor|fullscreen|configreloaded/.test(String(event.name))) root.refresh()
    }
  }
  Connections {
    target: Quickshell
    function onScreensChanged() { root.endPreviewInteraction("screens-changed"); root.closeContext(); root.closeDialog(); root.refresh() }
  }
  Variants {
    model: Quickshell.screens
    delegate: StashSurface {
      required property var modelData
      screen:modelData
      stash:root
      // Showing a PanelWindow can re-emit its screen change during this binding.
      previewOutput:!root.previewOutput || root.previewOutput===modelData.name
    }
  }
  IpcHandler {
    target: "window-stash"
    function status(): string {
      return JSON.stringify({loaded: true, windows: root.snapshot.windows.length,
        settingsUi:root.surfaces.map(function(s) {return typeof s.previewSettingChoices==="function" ? s.previewSettingChoices() : null}),
        lifecycle:{ready:root.lifecycleReady,owner:root.lifecycleOwner,error:root.lifecycleError,detail:root.lifecycleFailureDetail,warnings:root.lifecycleWarnings},activeShortcuts:root.activeShortcuts,
        windowIds:root.snapshot.windows.map(function(w) { return w.id }),settings: root.snapshot.settings,
        reset:{confirming:root.resetConfirmation,busy:root.resetBusy,serial:root.resetSerial},
        previewCompatibility:{status:root.previewCompatibilityStatus,error:root.previewCompatibilityError,requestedIds:root.previewCompatibilityIds,running:!!root.previewCompatibilityWorker && root.previewCompatibilityWorker.running},
        previewShortcut:{status:previewShortcut.status,error:previewShortcut.error},
        previewDrops:{status:previewDrops.status,error:previewDrops.error,targets:root.previewDropTargets},
        bridgeSupport:{status:root.bridgeSupportStatus,error:root.bridgeSupportError,busy:root.bridgeReloadBusy,stage:root.bridgeReloadStage,
          deferred:root.bridgeUpdateDeferred,checking:bridgeProbe.running},
        previewInteraction:{request:root.previewInteractionRequest,pendingRequest:root.previewInteractionPendingRequest,stopping:root.previewInteractionStopping,
          status:root.previewInteractionStatus,error:root.previewInteractionError,running:!!root.previewInteractionWorker && root.previewInteractionWorker.running},
        previewGeometry:root.previewGeometryStates,
        captureVisibility:{known:root.captureState.known,checkedAt:root.captureState.checkedAt,error:root.captureState.error,
          polling:root.capturePollNeeded,allowed:root.captureAllowed,
          screens:root.snapshot.monitors.map(function(m) { return {name:m.name,allowed:root.captureAllowedFor(m.name)} })},
        clickObserverActive:clickObserver.ready,clickObserverCount:clickObserver.clicks,pressedPointerButtons:Object.keys(root.pressedPointerButtons),
        pointer:{known:root.pointerKnown,tracking:root.pointerTracking,x:root.pointerPosition.x,y:root.pointerPosition.y},
        screens: root.snapshot.monitors.map(function(m) { return m.name }), dialog: root.contextOpen ? "menu" : root.dialogKind, context:{open:root.contextOpen,screen:root.contextScreen,workspace:root.contextWorkspace,ids:root.contextIds}, pendingCloseIds:Object.keys(root.pendingCloseIds), error: root.lastError,
        queueLength: root.queue.length, controllerBusy: worker.running || root.requestInFlight,
        surfaces: root.surfaces.map(function(s) { return s.details() })})
    }
    function settings(): void { root.openDialog("settings", root.focusedScreen(), [], null) }
    function all(): void { root.allWindows(root.focusedScreen()) }
    function dismiss(): void { root.endPreviewInteraction("dismissed"); root.closeContext(); root.closeDialog(); root.surfaces.forEach(function(s) { s.dismissFloatingPreviews() }) }
    function refresh(): void { root.refresh() }
    function configure(key: string, value: string): void { root.setting(key, value) }
    function minimize(): void { Quickshell.execDetached(root.controllerCommand.concat(["minimize","--shortcut"])) }
    function minimizeAt(x: string,y: string): string { return JSON.stringify(root.minimizeAt(Number(x),Number(y))) }
    function restoreLast(): void { root.restoreStage(false) }
    function restoreOldest(): void { root.restoreStage(true) }
    function checkPreviewSupport(): void {root.checkBridgeSupport()}
    function reloadPreviewSupport(): void {root.reloadPreviewSupport()}
    function deferPreviewSupport(): void {root.deferBridgeUpdate()}
  }
  Component.onCompleted: refresh()
  Component.onDestruction: {root.stopping=true;root.endPreviewInteraction("service-stopped")}
}
