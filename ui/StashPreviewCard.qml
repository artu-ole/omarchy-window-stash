pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import qs.Commons
import qs.Commons as Commons
import qs.Ui as Ui
import "Motion.js" as Motion
import "FloatingPreviewModel.js" as Geometry
import "PreviewInteraction.js" as Interaction

// The captured content and its input controls are separate so a later
// interactive-preview mode can replace input routing without changing capture.
Item {
  id:card
  required property var stash
  required property var config
  required property var group
  required property Item coordinateRoot
  required property string screenName
  property bool captureAllowed:true
  property bool deferCapture:false
  property bool interactive:true
  property bool retiring:false
  property bool movable:true
  property bool resizable:true
  property bool held:false
  property bool moving:false
  property bool resizing:false
  property bool resizeFreeAspect:false
  property bool resizeModifierGesture:false
  property string resizeGestureCorner:""
  property var resizeResume:null
  property var resizeBufferedDelta:null
  property bool shortcutMoving:false
  property bool resizePhysicalReleased:false
  readonly property bool resizeResumePending:!!resizeResume
  readonly property bool resizeDuringInteraction:config.floatingPreviewInteractionResize==="on"
  readonly property string resizePolicy:JSON.stringify(config)
  property bool sourceResizeActive:false
  property bool expandedTile:false
  property bool folding:false
  property bool unfolding:false
  property real stageIconSize:48
  property var stageOrigin:null
  property bool keyboardSelected:false
  property real maximumHeight:100000
  property real presence:0
  property var sourceSizes:({})
  property real aspectOverride:0
  property int appliedGeometryEpoch:0
  property int zoomFrameEpoch:0
  property bool awaitingGeometryCapture:false
  property real expectedSourceAspect:0
  readonly property string geometryWatchKey:"geometry:"+String(Date.now())+":"+String(Math.random())
  property var interactionClipRect:null
  property string claimedInteractionKey:""
  property var leasedRecord:null
  property bool hadNativeInteraction:false
  property int interactionGeometryRevision:0
  property var managementArea:({x:0,y:0,width:coordinateRoot.width,height:coordinateRoot.height})
  readonly property var record:group && group.windows.length ? group.windows[0] : null
  readonly property var displayRecord:interactionBusy && leasedRecord ? leasedRecord : record
  readonly property string geometryIdentityKey:displayRecord ? [displayRecord.id,displayRecord.address,displayRecord.pid,displayRecord.stableId].join(":") : ""
  readonly property var geometryRecord:Geometry.geometryRecord(displayRecord,sourceSizes)
  readonly property string key:"preview:"+(group ? group.key : "")
  readonly property string animations:config.animations || "full"
  readonly property string animationSpeed:config.animationSpeed || "normal"
  readonly property bool titleVisible:config.floatingPreviewTitles==="shown"
  readonly property bool frameVisible:config.floatingPreviewFrame==="shown"
  readonly property var popupColors:Commons.Color.popups
  readonly property var fonts:Style.font
  readonly property var desktop:DesktopEntries.heuristicLookup(displayRecord ? String(displayRecord.app || "") : "")
  readonly property var dimensions:Geometry.dimensions(width,geometryRecord,{x:0,y:0,width:Math.max(1,width),height:Math.max(1,maximumHeight)},titleVisible,frameVisible,aspectOverride)
  readonly property var sourceGeometryState:displayRecord && typeof stash.previewGeometryState==="function" ? stash.previewGeometryState(displayRecord.id) : null
  readonly property bool sourceGeometryPending:!!sourceGeometryState && (sourceGeometryState.pending
    || (sourceGeometryState.ready && appliedGeometryEpoch!==sourceGeometryState.captureRevision))
  readonly property bool zoomPending:!!sourceGeometryState && !!sourceGeometryState.zoomWidth && (sourceGeometryPending || awaitingGeometryCapture)
  readonly property real sourceWidth:resizeBufferedDelta?.width || (zoomPending && sourceGeometryState.zoomWidth)
    || sourceGeometryState?.size?.[0] || record?.size?.[0] || 0
  readonly property int zoomPercent:sourceWidth && record?.size?.[0] ? Math.round(100*record.size[0]/sourceWidth) : 100
  readonly property bool geometryReady:!resizing && ((!sourceGeometryState && !(displayRecord && displayRecord.previewResized) && customFrameMatches()) || (sourceGeometryState && sourceGeometryState.ready && appliedGeometryEpoch===sourceGeometryState.captureRevision
    && !awaitingGeometryCapture && frameMatchesGeometry()))
  readonly property string geometryReason:resizing ? "Finish resizing to interact" : !geometryReady
    ? sourceGeometryState ? sourceGeometryState.reason || "Waiting for a fresh preview frame…" : "Updating preview proportions…" : ""
  readonly property bool alwaysInteraction:config.floatingPreviewInteraction==="always" && !!group && group.windows.length===1
  readonly property bool clickThrough:!expandedTile && group?.windows.length===1 && !!displayRecord && !!stash.clickThroughIds?.[displayRecord.id]
  onClickThroughChanged: {
    if(clickThrough) endNativeInteraction("click-through")
    inputChanged()
  }
  readonly property bool interactionEnabled:!clickThrough && (config.floatingPreviewInteraction==="on" || config.floatingPreviewInteraction==="always") && typeof stash.beginPreviewInteraction==="function"
  readonly property bool lifecycleAvailable:typeof stash.lifecycleReady!=="boolean" || stash.lifecycleReady
  readonly property bool interactionOwned:typeof stash.endPreviewInteraction==="function" && !!stash.previewInteractionRequest
    && stash.previewInteractionRequest.monitor===screenName && stash.previewInteractionRequest.viewKey===(claimedInteractionKey || key)
  readonly property bool interactionQueued:typeof stash.previewInteractionPendingMatches==="function" && !!record
    && stash.previewInteractionPendingMatches(record.id,screenName,key)
  readonly property bool interactionBusy:interactionOwned || interactionQueued
  readonly property bool interactionRequested:interactionOwned && !!displayRecord && stash.previewInteractionRequest.id===displayRecord.id
  readonly property bool interactionActive:interactionRequested && stash.previewInteractionStatus.state==="active"
  readonly property bool interactionFullyVisible:visibleForInteraction(interactionGeometryRevision)
  readonly property bool alwaysHovered:config.floatingPreviewInteraction==="always" && !!displayRecord && stash.alwaysPreviewHoverId===displayRecord.id
  readonly property bool alwaysFocused:config.floatingPreviewInteraction==="always" && !!displayRecord && stash.alwaysPreviewActiveId===displayRecord.id
  readonly property bool keyboardFocused:alwaysInteraction && alwaysFocused && captureAllowed && interactive && !retiring
    && config.floatingPreviewKeyboard==="click" && stash.alwaysPreviewKeyboardMonitor===screenName
  readonly property bool nativeHovered:alwaysHovered || (interactionRequested && stash.pointerKnown && Geometry.contains(nativeImageRect(),stash.pointerPosition.x,stash.pointerPosition.y))
  readonly property bool hovered:hover.hovered || pointer.containsMouse || nativeHovered
  readonly property bool adaptive:config.floatingPreviewUpdate==="adaptive"
  readonly property bool live:alwaysHovered || alwaysFocused || interactionBusy || resizeResumePending || zoomPending || (sourceResizeActive && config.floatingPreviewResizeRate!=="release")
    || (displayRecord && Array.isArray(stash.previewDropFeedbackIds) && stash.previewDropFeedbackIds.indexOf(displayRecord.id)>=0)
    || (adaptive && (hovered || !displayRecord || !stash.idlePreviews?.[displayRecord.id]))
    || (config.floatingPreviewUpdate || "hover")==="live" || ((config.floatingPreviewUpdate || "hover")==="hover" && hovered)
  readonly property bool moveAvailable:interactive && movable && config.floatingPreviewLock!=="locked" && !retiring && !resizeResumePending
    && (!interactionBusy || interactionActive)
  readonly property bool canMove:moveAvailable && !interactionBusy
  readonly property bool resizeAvailable:interactive && resizable && config.floatingPreviewSizing!=="preset" && config.floatingPreviewLock!=="locked" && !retiring
  readonly property bool canResize:!clickThrough && resizeAvailable && (!alwaysInteraction || resizeDuringInteraction) && (!interactionBusy || (resizeDuringInteraction
    && ((interactionActive && stash.previewInteractiveResizeReady===true) || (resizeResumePending && interactionOwned))))
  readonly property bool canShortcutResize:resizeAvailable && (!interactionBusy
    || ((interactionActive && stash.previewInteractiveResizeReady===true) || (resizeResumePending && interactionOwned)))
  readonly property bool resizeGestureAllowed:canResize || (resizeModifierGesture && canShortcutResize)
  readonly property Region inputRegion:Region { item:card; onChanged:card.inputChanged() }
  readonly property bool controlsOutside:interactionBar.visible && !!interactionBar.placement
  readonly property Region managementRegion:Region { item:interactionBar; onChanged:card.inputChanged() }
  signal inputChanged()
  signal raiseRequested()
  signal movePressed()
  signal moveRequested(real x,real y)
  signal moveReleased()
  signal moveCanceled()
  signal resizePressed(string corner)
  signal resizeRequested(real dx,real dy,string corner)
  signal resizeReleased()
  signal resizeCanceled()
  signal activated()
  signal contextRequested(real x,real y)
  signal closeRequested()
  signal foldRequested()
  signal scrolled(real delta)
  signal sourceAspectObserved(string recordId,real width,real height)
  signal geometryReleased()
  signal sourceGeometryAccepted(var state)
  signal proportionsResetRequested()
  height:dimensions.height
  enabled:interactive && !retiring
  opacity:presence*feedback.visualOpacity
  readonly property real stageMinimumScale:Math.min(1,Math.max(1,stageIconSize)/Math.max(1,width,height))
  scale:Motion.full(animations) ? (folding || unfolding ? stageMinimumScale+(1-stageMinimumScale)*presence : .97+.03*presence) : 1
  transform:Translate {
    x:card.unfolding && card.stageOrigin && Motion.full(card.animations)
      ? (card.stageOrigin.x+card.stageOrigin.width/2-card.x-card.width/2)*(1-card.presence) : 0
    y:card.unfolding && card.stageOrigin && Motion.full(card.animations)
      ? (card.stageOrigin.y+card.stageOrigin.height/2-card.y-card.height/2)*(1-card.presence) : 0
  }
  z:held || resizing ? 20 : hovered ? 10 : 0
  onXChanged:invalidateInteractionGeometry()
  onYChanged:invalidateInteractionGeometry()
  onWidthChanged:invalidateInteractionGeometry()
  onHeightChanged:invalidateInteractionGeometry()
  onPresenceChanged:invalidateInteractionGeometry()
  onScaleChanged:invalidateInteractionGeometry()
  onParentChanged:invalidateInteractionGeometry()
  onHeldChanged:if(!held) geometryReleased()
  onResizingChanged: {
    if(resizing) zoomFeedback.stop()
    else {sizeFeedback.restart();geometryReleased()}
  }
  onMovingChanged:if(!moving) geometryReleased()
  onRetiringChanged: {if(retiring) endNativeInteraction("retiring");presence=retiring && !interactionBusy ? 0 : 1;syncGeometryVisibility()}
  onInteractiveChanged:if (!interactive) {cancelInteraction();endNativeInteraction("preview-disabled")}
  onCaptureAllowedChanged: {if(!captureAllowed) endNativeInteraction("capture-suspended");syncGeometryVisibility();sourceGeometryUpdate.restart()}
  onVisibleChanged: {if(!visible) endNativeInteraction("preview-hidden");syncGeometryVisibility();sourceGeometryUpdate.restart()}
  onRecordChanged: {
    if(interactionOwned && (!record || stash.previewInteractionRequest.id!==record.id)) endNativeInteraction("preview-source-changed")
  }
  onGeometryIdentityKeyChanged: {
    if(resizing || held || moving) cancelInteraction()
    appliedGeometryEpoch=0;zoomFrameEpoch=0;awaitingGeometryCapture=false;expectedSourceAspect=0;syncGeometryVisibility();sourceGeometryUpdate.restart()
  }
  onSourceGeometryStateChanged: {sourceGeometryUpdate.restart();resizeTransactionDelay.restart()}
  onGeometryReadyChanged:resizeTransactionDelay.restart()
  onResizePolicyChanged:if(resizeResumePending) cancelResizeResume()
  onDisplayRecordChanged: {if(displayRecord && displayRecord.previewFolded===true) endNativeInteraction("preview-folded");syncGeometryVisibility();sourceGeometryUpdate.restart()}
  onGroupChanged:if(interactionEnabled && claimedInteractionKey && (!group || group.windows.length!==1)) endNativeInteraction("preview-group-changed")
  onKeyChanged:if(claimedInteractionKey && claimedInteractionKey!==key) endNativeInteraction("preview-replaced")
  onInteractionRequestedChanged: {geometryReleased();interactionGeometry.restart()}
  onInteractionActiveChanged:if(interactionActive) hadNativeInteraction=true
  onInteractionBusyChanged: {
    if(!interactionBusy) {
      var releasedId=leasedRecord ? leasedRecord.id : "",refresh=hadNativeInteraction
      leasedRecord=null;claimedInteractionKey="";hadNativeInteraction=false;presence=retiring ? 0 : 1
      if(refresh && releasedId) Qt.callLater(function() {
        if(card && thumbnail && !card.interactionBusy && card.visible && card.captureAllowed && card.record && card.record.id===releasedId
            && typeof thumbnail.refreshFrame==="function") thumbnail.refreshFrame()
      })
    }
    geometryReleased();interactionGeometry.restart();resizeTransactionDelay.restart()
  }
  onInteractionClipRectChanged:invalidateInteractionGeometry()
  onMoveAvailableChanged:if (!moveAvailable && (held || moving)) cancelInteraction()
  onCanResizeChanged:interactionGeometry.restart()
  onResizeGestureAllowedChanged:if (!resizeGestureAllowed && resizing) cancelInteraction()
  Behavior on presence { NumberAnimation { duration:card.retiring ? Motion.exit(card.animations,card.animationSpeed) : Motion.enter(card.animations,card.animationSpeed);easing.type:Easing.OutCubic } }
  function cancelInteraction() {
    pointer.suppressed=true
    if(held || moving) moveCanceled()
    cancelResizeResume()
    endResizeGesture()
  }
  function interactionIntentEpoch() {return Number(stash.previewInteractionIntentEpoch) || 0}
  function resizeResumeValid() {
    if(!resizeResume || !interactionEnabled || !lifecycleAvailable || !visible || !captureAllowed || !interactive || retiring
        || (!resizeResume.zoom && (!resizeAvailable || stash.previewInteractiveResizeReady!==true || (!resizeDuringInteraction && !resizeResume.shortcut)))
        || !record || record.previewFolded===true || group.windows.length!==1
        || record.id!==resizeResume.id || shortcutIdentity()!==resizeResume.identity || key!==resizeResume.key
        || resizePolicy!==resizeResume.policy || interactionIntentEpoch()!==resizeResume.epoch
        || stash.previewInteractionError || stash.bridgeReloadBusy || stash.stopping
        || (resizeResume.shortcut && stash.previewRightResizeReady!==true)
        || stash.previewInteractionPendingRequest) return false
    var request=stash.previewInteractionRequest
    return !request || (request.id===resizeResume.id && request.monitor===screenName && request.viewKey===resizeResume.key)
  }
  function cancelResizeResume() {
    if(!resizeResume) return
    var waiting=interactionBusy || stash.previewInteractionStopping
    var aborted=waiting && resizing
    // Disable the gesture before dropping its exception to canResize. That
    // binding can synchronously run cancellation while input is still owned.
    if(aborted) {resizing=false;resizeFreeAspect=false;resizeModifierGesture=false;resizeGestureCorner=""}
    resizeResume=null;resizeResumeDeadline.stop();resizeBufferedDelta=null;resizePhysicalReleased=false
    if(aborted) resizeCanceled()
  }
  function flushResizeTransaction() {
    if(!resizeResume) return
    if(!resizeResumeValid() || (sourceGeometryState && !sourceGeometryState.ready
        && sourceGeometryState.pending===false)) {cancelResizeResume();return}
    if(interactionBusy || stash.previewInteractionStopping) return
    if(resizeResume.zoom && resizeBufferedDelta) {
      var zoom=resizeBufferedDelta;resizeBufferedDelta=null
      stash.requestPreviewAspect(record.id,dimensions.aspect,"height",true,zoom.width)
    }
    if(resizing && resizeBufferedDelta) {
      var delta=resizeBufferedDelta;resizeBufferedDelta=null
      resizeRequested(delta.dx,delta.dy,resizeGestureCorner)
    }
    if(resizing && resizePhysicalReleased) finishResizeGesture()
    if(resizing || !resizePhysicalReleased || !geometryReady) return
    // Clearing intent before begin prevents the new owner's epoch from
    // invalidating its own completed transaction.
    resizeResume=null;resizeResumeDeadline.stop();resizePhysicalReleased=false
    beginNativeInteraction()
  }
  function zoomContent(steps,x,y) {
    if(!Geometry.contains(globalRectOf(thumbnail),x,y)) return false
    return changeZoom(steps)
  }
  function changeZoom(steps) {
    if(!record || !visible || !captureAllowed || !interactive || retiring || !lifecycleAvailable || held || moving || resizing
        || record.previewFolded===true || (resizeResumePending && !resizeResume.zoom)
        || (interactionBusy && !interactionActive && !resizeResumePending)
        || (!zoomPending && (!thumbnail.hasContent || !thumbnail.eligible || sourceGeometryPending))) return false
    // Work in logical client pixels. Accumulate from the pending target so
    // fast wheel events aren't lost while the previous configure is in flight.
    if(!Number.isFinite(sourceWidth) || sourceWidth<=0 || !Number.isFinite(steps)) return false
    var ratio=dimensions.aspect
    var maximum=Math.min(8192,8192*ratio,Math.sqrt(16777216*ratio))
    var minimum=Math.min(maximum,Math.max(160,90*ratio))
    var target=Geometry.clamp(steps===0 ? record.size[0] : sourceWidth*Math.pow(1.05,-steps),minimum,maximum)
    sizeFeedback.stop();zoomFeedback.restart()
    if(target===sourceWidth) return true
    if(interactionActive && !resizeResumePending) {
      resizeResume={id:record.id,identity:shortcutIdentity(),key:key,policy:resizePolicy,epoch:stash.beginPreviewResize(),zoom:true}
      resizePhysicalReleased=true;resizeResumeDeadline.restart()
      endNativeInteraction("preview-resize")
    }
    if(resizeResumePending) {
      resizeBufferedDelta={width:target}
      flushResizeTransaction()
      return true
    }
    return stash.requestPreviewAspect(record.id,ratio,"height",true,target)
  }
  function beginResizeGesture(corner,freeAspect,modifierGesture) {
    if(!(modifierGesture ? canShortcutResize : canResize) || resizing || resizeResumePending || held || moving || !visible || !captureAllowed
        || ["left","right","top","bottom","top-left","top-right","bottom-left","bottom-right"].indexOf(corner)<0) return false
    var resume=interactionActive && interactionOwned
    var epoch=typeof stash.beginPreviewResize==="function" ? stash.beginPreviewResize() : interactionIntentEpoch()
    resizeBufferedDelta=null;resizePhysicalReleased=false
    if(resume) resizeResume={id:record.id,identity:shortcutIdentity(),key:key,policy:resizePolicy,epoch:epoch,shortcut:!!modifierGesture}
    resizeModifierGesture=!!modifierGesture
    resizeFreeAspect=!!freeAspect && corner.indexOf("-")>=0
    raiseRequested();resizeGestureCorner=corner;resizing=true;resizePressed(corner)
    if(resume) endNativeInteraction("preview-resize")
    return resizing
  }
  function updateResizeGesture(dx,dy,corner) {
    if(!resizing || !resizeGestureAllowed || corner!==resizeGestureCorner || !Number.isFinite(dx) || !Number.isFinite(dy)) return false
    if(resizeResumePending) {
      resizeBufferedDelta={dx:dx,dy:dy}
      flushResizeTransaction()
    } else resizeRequested(dx,dy,corner)
    return true
  }
  function endResizeGesture() {
    var active=resizing
    if(resizeResumePending) {
      resizePhysicalReleased=true;resizeResumeDeadline.restart()
      flushResizeTransaction()
      if(resizeResumePending || !resizing) return active
    }
    finishResizeGesture()
    return active
  }
  function finishResizeGesture() {
    var active=resizing
    resizing=false
    if(active) resizeReleased()
    resizeFreeAspect=false;resizeModifierGesture=false;resizeGestureCorner=""
    resizeTransactionDelay.restart()
  }
  function rectOf(item) {var p=item.mapToItem(coordinateRoot,0,0);return {x:p.x,y:p.y,width:item.width,height:item.height}}
  function invalidateInteractionGeometry() {
    interactionGeometryRevision++
    inputChanged()
    if(interactionGeometry) interactionGeometry.restart()
  }
  function visibleForInteraction(revision) {
    if(!Number.isFinite(revision)) return false
    if(!interactionClipRect) return true
    var image=rectOf(thumbnail),clip=interactionClipRect
    return image.x>=clip.x-.5 && image.y>=clip.y-.5 && image.x+image.width<=clip.x+clip.width+.5 && image.y+image.height<=clip.y+clip.height+.5
  }
  function visualRectOf(item,rect) {
    rect=rect || {x:0,y:0,width:item.width,height:item.height}
    var first=item.mapToItem(coordinateRoot,rect.x,rect.y),last=item.mapToItem(coordinateRoot,rect.x+rect.width,rect.y+rect.height)
    return {x:first.x,y:first.y,width:last.x-first.x,height:last.y-first.y}
  }
  function globalRectOf(item,rect) {
    var monitor=typeof stash.screenMonitor==="function" ? stash.screenMonitor(screenName) : null
    if(!monitor || !item) return null
    var local=item===coordinateRoot && rect ? rect : visualRectOf(item,rect)
    return {x:monitor.x+local.x,y:monitor.y+local.y,width:local.width,height:local.height}
  }
  function nativeImageRect() {
    var content=typeof thumbnail.contentRect==="function" ? thumbnail.contentRect() : null
    return globalRectOf(thumbnail,content)
  }
  function nativeExcludeRects() {
    var overlays=interactionBar.visible && !controlsOutside ? [globalRectOf(interactionBar)] : []
    var monitor=typeof stash.screenMonitor==="function" ? stash.screenMonitor(screenName) : null
    var clip=monitor && interactionClipRect ? {x:monitor.x+interactionClipRect.x,y:monitor.y+interactionClipRect.y,
      width:interactionClipRect.width,height:interactionClipRect.height} : null
    var excluded=Interaction.exclusions(nativeImageRect(),overlays,clip)
    if(controlsOutside) excluded.push(globalRectOf(coordinateRoot,interactionBar.placement))
    // Reserve management targets before activating native input. Full handle
    // bounds also protect presses in a captured image's letterbox/inset.
    if(resizeAvailable && resizeDuringInteraction) {
      for(var i=0;i<resizeRepeater.count;i++) {
        var corner=resizeRepeater.itemAt(i)
        if(corner && corner.width>0 && corner.height>0) excluded.push(globalRectOf(corner))
      }
      for(var j=0;j<edgeRepeater.count;j++) {
        var edge=edgeRepeater.itemAt(j)
        if(edge && edge.width>0 && edge.height>0) excluded.push(globalRectOf(edge))
      }
    }
    return excluded
  }
  function interactionReady(allowGroup,allowActive) {
    return (!interactionBusy || (allowActive===true && interactionActive)) && interactionEnabled && lifecycleAvailable && geometryReady && !!record
      && record.previewFolded!==true && !(stash.pendingPreviewFoldIds && stash.pendingPreviewFoldIds[record.id])
      && (!unfolding || presence>=.999)
      && (allowGroup || group.windows.length===1) && interactive && visible && captureAllowed && !retiring
      && !held && !moving && !resizing && !resizeResumePending && visibleForInteraction(interactionGeometryRevision) && thumbnail.hasContent && thumbnail.eligible
  }
  function dropSceneEntry() {
    if(clickThrough || !visible || !captureAllowed || presence<=0) return null
    var bounds=globalRectOf(card),image=nativeImageRect(),monitor=typeof stash.screenMonitor==="function" ? stash.screenMonitor(screenName) : null
    if(interactionClipRect && monitor) bounds=Interaction.intersection(bounds,{x:monitor.x+interactionClipRect.x,y:monitor.y+interactionClipRect.y,
      width:interactionClipRect.width,height:interactionClipRect.height})
    if(!Interaction.validRect(bounds)) return null
    // Keep an existing keyboard owner valid during a position-only move.
    // The full-image exclusion blocks pointer input and drops until it settles.
    var positionChanging=alwaysInteraction && (shortcutMoving || held)
    var ready=interactionEnabled && lifecycleAvailable && geometryReady && !!displayRecord && group.windows.length===1
      && displayRecord.phase==="stashed" && displayRecord.previewFolded!==true
      && !(stash.pendingCloseIds && stash.pendingCloseIds[displayRecord.id])
      && !(stash.pendingPreviewFoldIds && stash.pendingPreviewFoldIds[displayRecord.id])
      && (!unfolding || presence>=.999) && presence>=.999 && interactive && !retiring && ((!held && !moving) || positionChanging) && !resizing
      && !resizeResumePending && visibleForInteraction(interactionGeometryRevision) && thumbnail.hasContent && thumbnail.eligible
      && Interaction.validRect(image)
    var value={monitor:screenName,viewKey:key,stackable:config.floatingPreviewOverlap==="allow" && !expandedTile,bounds:bounds,rect:Interaction.validRect(image) ? image : bounds,
      excludeRects:positionChanging && Interaction.validRect(image) ? [image] : nativeExcludeRects(),eligible:!!ready}
    if(ready) value.id=displayRecord.id
    return value
  }
  function dropControlsBlocker() {
    if(!visible || !captureAllowed || !interactionBar.visible || !(controlsOutside || clickThrough)) return null
    var bounds=globalRectOf(interactionBar)
    return Interaction.validRect(bounds) ? {monitor:screenName,viewKey:key+":controls",bounds:bounds,rect:bounds,excludeRects:[],eligible:false} : null
  }
  function shortcutHit(x,y) {
    if(!Geometry.contains(nativeImageRect(),x,y)) return false
    return !nativeExcludeRects().some(function(rect) {return Geometry.contains(rect,x,y)})
  }
  function shortcutSurfaceHit(x,y) {
    if(clickThrough) return false
    var bounds=globalRectOf(card)
    if(interactionClipRect) {
      var monitor=typeof stash.screenMonitor==="function" ? stash.screenMonitor(screenName) : null
      if(!monitor) return false
      bounds=Interaction.intersection(bounds,{x:monitor.x+interactionClipRect.x,y:monitor.y+interactionClipRect.y,
        width:interactionClipRect.width,height:interactionClipRect.height})
    }
    return Geometry.contains(bounds,x,y)
  }
  function shortcutControlHit(x,y) {return interactionBar.visible && Geometry.contains(globalRectOf(interactionBar),x,y)}
  function shortcutResizeCorner(x,y) {
    if(!canResize || !visible || !captureAllowed || held || moving || resizing || (unfolding && presence<.999)) return ""
    if(shortcutControlHit(x,y) || (closeButton.visible && Geometry.contains(globalRectOf(closeButton),x,y))) return ""
    for(var i=0;i<resizeRepeater.count;i++) {
      var handle=resizeRepeater.itemAt(i)
      if(handle && handle.enabled && Geometry.contains(globalRectOf(handle),x,y)) return resizeRepeater.model[i]
    }
    return ""
  }
  function shortcutRightResizeCorner(x,y) {
    if(!canShortcutResize || !visible || !captureAllowed || held || moving || resizing || resizeResumePending
        || (unfolding && presence<.999) || !shortcutSurfaceHit(x,y) || !thumbnail.hasContent || !thumbnail.eligible) return ""
    if(shortcutControlHit(x,y) || (closeButton.visible && Geometry.contains(globalRectOf(closeButton),x,y))) return ""
    var bounds=globalRectOf(card)
    return (y<bounds.y+bounds.height/2 ? "top" : "bottom")+"-"+(x<bounds.x+bounds.width/2 ? "left" : "right")
  }
  function shortcutMoveReady() {
    return moveAvailable && interactionReady(true,true)
  }
  function shortcutIdentity() {
    return JSON.stringify({key:key,tile:expandedTile,windows:group.windows.map(function(window) {
      return [window.id,window.address,window.pid,window.stableId,window.tag,window.phase]
    })})
  }
  function beginNativeInteraction() {
    if(config.floatingPreviewInteraction!=="on" || !interactionReady(false)) return false
    raiseRequested()
    claimedInteractionKey=key
    leasedRecord=record
    var accepted=stash.beginPreviewInteraction(record,screenName,key,nativeImageRect(),nativeExcludeRects())
    if(!accepted) {claimedInteractionKey="";leasedRecord=null}
    return accepted
  }
  function syncNativeInteraction() {
    if(!interactionBusy || !displayRecord) return
    if(!visible || !captureAllowed || !visibleForInteraction(interactionGeometryRevision) || !thumbnail.hasContent || !thumbnail.eligible) {endNativeInteraction("capture-unavailable");return}
    stash.updatePreviewInteraction(displayRecord.id,screenName,claimedInteractionKey || key,nativeImageRect(),nativeExcludeRects())
  }
  function endNativeInteraction(reason) {
    if(typeof stash.endPreviewInteraction!=="function") return
    var resuming=resizeResumePending
    if(reason!=="preview-resize") cancelResizeResume()
    var request=stash.previewInteractionRequest
    var pending=stash.previewInteractionPendingRequest
    if(resuming || (request && request.monitor===screenName && request.viewKey===(claimedInteractionKey || key))
        || (pending && pending.monitor===screenName && pending.viewKey===(claimedInteractionKey || key))) stash.endPreviewInteraction(reason)
    if(!interactionBusy) claimedInteractionKey=""
  }
  function restoreCard() {endNativeInteraction("restore");activated()}
  function activatePrimary() {
    if(interactionBusy || resizeResumePending || alwaysInteraction) return
    if(group.windows.length>1) {activated();return}
    if(config.floatingPreviewActivation==="ignore") return
    if(config.floatingPreviewInteraction==="on" && config.floatingPreviewActivation==="click") beginNativeInteraction()
    else activated()
  }
  function observeSourceAspect() {
    if(!displayRecord || !thumbnail.active || !thumbnail.hasContent || !thumbnail.eligible) return
    if(sourceGeometryState && sourceGeometryState.zoomWidth) return
    var size=thumbnail.sourceSize
    if(Geometry.validSourceSize([size.width,size.height])) sourceAspectObserved(displayRecord.id,size.width,size.height)
  }
  function frameMatchesGeometry() {
    if(!sourceGeometryState) return true
    var size=thumbnail.sourceSize,goal=sourceGeometryState.size,aspect=Number(sourceGeometryState.aspect)
    if(!thumbnail.hasContent || !thumbnail.eligible || !Number.isFinite(aspect) || aspect<=0 || size.width<=0 || size.height<=0) return false
    var scale=goal && goal[0]>0 ? Math.max(1,size.width/goal[0]) : 1
    return Math.abs(size.width-size.height*aspect)<=2*scale
  }
  function customFrameMatches() {
    if(aspectOverride<=0) return true
    var size=thumbnail.sourceSize,original=displayRecord && displayRecord.size
    if(!thumbnail.hasContent || !thumbnail.eligible || size.width<=0 || size.height<=0) return false
    var scale=original && original[0]>0 && original[1]>0 ? Math.max(1,size.width/original[0],size.height/original[1]) : 1
    return Math.abs(size.width-size.height*aspectOverride)<=2*scale
  }
  function syncSourceGeometry() {
    var state=sourceGeometryState
    if(!state || !state.ready || !state.captureRevision || state.captureRevision===appliedGeometryEpoch || resizing || !visible || !captureAllowed || retiring || (displayRecord && displayRecord.previewFolded===true)) return
    // A live capture can deliver the new frame before the native readiness
    // reply. Keep it only if its size changed during this exact zoom.
    var freshZoom=state.zoomWidth && zoomFrameEpoch===state.captureRevision && state.size
      && thumbnail.sourceSize.width===state.size[0] && thumbnail.sourceSize.height===state.size[1] && frameMatchesGeometry()
    var restart=thumbnail.active && !freshZoom
    awaitingGeometryCapture=true;appliedGeometryEpoch=state.captureRevision;expectedSourceAspect=Number(state.aspect)
    sourceGeometryAccepted(state)
    if(restart && typeof thumbnail.restartCapture==="function") thumbnail.restartCapture()
    else checkGeometryFrame()
  }
  function checkGeometryFrame() {
    if(awaitingGeometryCapture && frameMatchesGeometry()) awaitingGeometryCapture=false
  }
  function imageReadyForShape() {return thumbnail.hasContent && thumbnail.eligible}
  function capturedSourceSize() {return thumbnail.sourceSize}
  function syncGeometryVisibility() {
    if(typeof stash.watchPreviewGeometry==="function") stash.watchPreviewGeometry(geometryWatchKey,
      visible && captureAllowed && !retiring && displayRecord && displayRecord.previewFolded!==true ? displayRecord.id : "")
    if(expandedTile && visible && captureAllowed && !retiring && displayRecord && displayRecord.previewResized
        && displayRecord.previewFolded!==true
        && !sourceGeometryState && typeof stash.verifyPreviewGeometry==="function") stash.verifyPreviewGeometry(displayRecord.id)
  }
  function resetProportions() {if(canResize) proportionsResetRequested()}
  function details() {
    var rect=rectOf(card),handles=[]
    var corners=["top-left","top-right","bottom-left","bottom-right"]
    for(var i=0;i<resizeRepeater.count;i++) {var handle=resizeRepeater.itemAt(i);if(handle) handles.push({corner:corners[i],rect:rectOf(handle),visible:handle.opacity>0,enabled:handle.enabled})}
    var edges=["left","right","top","bottom"]
    for(var j=0;j<edgeRepeater.count;j++) {var edge=edgeRepeater.itemAt(j);if(edge) handles.push({corner:edges[j],rect:rectOf(edge),visible:edge.opacity>0,enabled:edge.enabled})}
    return {key:key,z:z,recordId:displayRecord ? displayRecord.id : "",rect:rect,x:rect.x,y:rect.y,width:width,height:height,
      clickThrough:clickThrough,zoomPercent:zoomPercent,feedback:readout.visible ? readoutText.text : "",keyboardBadge:keyboardBadge.visible,
      imageRect:rectOf(thumbnail),resizeRect:handles.length ? handles[3].rect : null,resizeRects:handles,
      titleVisible:titleVisible,frameVisible:frameVisible,hovered:hovered,held:held,moving:moving,resizing:resizing,aspectOverride:aspectOverride,geometryReady:geometryReady,geometryReason:geometryReason,
      groupCount:group ? group.windows.length : 0,visible:visible,presence:presence,image:thumbnail.details(),
      locked:config.floatingPreviewLock==="locked",resizable:canResize,closeRect:rectOf(closeButton),closeVisible:closeButton.visible,
      interaction:{enabled:interactionEnabled,requested:interactionRequested,queued:interactionQueued,busy:interactionBusy,active:interactionActive,fullyVisible:interactionFullyVisible,
        resizeResumePending:resizeResumePending,resizeWaitingRelease:resizeResumePending && resizePhysicalReleased,
        interactEnabled:interactButton.enabled,keyboardFocused:keyboardFocusEdge.visible,
        imageRect:nativeImageRect(),excludeRects:nativeExcludeRects(),controlsVisible:interactionBar.visible,
        controlsOutside:controlsOutside,controlsRect:rectOf(interactionBar),
        interactRect:rectOf(interactButton),restoreRect:rectOf(restoreButton),manageRect:rectOf(manageButton)}}
  }
  HoverHandler {id:hover}
  StashFeedback {
    id:feedback
    animations:card.animations;animationSpeed:card.animationSpeed
    idleOpacity:(card.config.iconOpacity===undefined ? 100 : card.config.iconOpacity)/100
    hot:card.hovered || card.alwaysFocused || card.held || card.resizing || card.interactionBusy || card.resizeResumePending
    down:card.held || card.resizing
  }
  Ui.BorderSurface {
    anchors.fill:parent
    visible:card.frameVisible
    radius:0
    color:card.popupColors.background
    borderSpec:Border.surfaceSpec("popups","border",card.popupColors.border,Style.normalBorderWidth)
  }
  StashPreviewImage {
    id:thumbnail
    objectName:"floating-preview-source"
    x:card.dimensions.inset;y:card.dimensions.inset+card.dimensions.header
    width:Math.max(1,card.width-card.dimensions.inset*2)
    height:Math.max(1,card.height-card.dimensions.header-card.dimensions.inset*2)
    record:card.displayRecord;stash:card.stash
    mode:card.live ? "live" : card.adaptive ? "adaptive" : "still"
    // The parked window also changes size on displays that mirror this preview.
    resizeEpoch:card.sourceGeometryState && card.sourceGeometryState.dragging ? card.sourceGeometryState.epoch : 0
    resizing:card.sourceResizeActive || resizeEpoch!==0 || card.sourceGeometryPending || card.awaitingGeometryCapture
    visible:card.captureAllowed && card.visible && !card.retiring && !!card.displayRecord && card.displayRecord.previewFolded!==true
    active:visible && !card.deferCapture
    animations:card.animations;animationSpeed:card.animationSpeed
    onSourceSizeChanged: {
      if(card.sourceGeometryState?.zoomWidth && hasContent && eligible) card.zoomFrameEpoch=card.sourceGeometryState.epoch
      sourceObservation.restart();interactionGeometry.restart();geometryFrameCheck.restart()
    }
    onHasContentChanged: {sourceObservation.restart();interactionGeometry.restart();geometryFrameCheck.restart()}
  }
  Rectangle {
    id:keyboardFocusEdge
    anchors.fill:thumbnail
    visible:card.keyboardFocused
    color:"transparent"
    border.color:Commons.Color.accent
    border.width:Math.max(1,Math.min(2,Style.focusBorderWidth))
  }
  Rectangle {
    id:keyboardBadge
    visible:card.config.floatingPreviewFocusBadge==="on" && card.config.floatingPreviewKeyboard==="click"
      && (card.keyboardFocused || card.interactionActive) && card.width>=48 && card.height>=32
    x:5;y:5;z:4;width:28;height:22;radius:4
    color:card.popupColors.background;border.color:Commons.Color.accent
    Text {
      anchors.centerIn:parent;text:"⌨";color:card.popupColors.text
      font.family:card.fonts.family;font.pixelSize:16
    }
  }
  Timer {id:zoomFeedback;interval:850}
  Timer {id:sizeFeedback;interval:650}
  Rectangle {
    id:readout
    z:4
    visible:(card.resizing || sizeFeedback.running || zoomFeedback.running) && card.height>=height+6
    anchors.horizontalCenter:parent.horizontalCenter
    anchors.bottom:parent.bottom;anchors.bottomMargin:5
    width:Math.min(card.width,readoutText.implicitWidth+16);height:readoutText.implicitHeight+8;radius:4
    color:card.popupColors.background;border.color:card.popupColors.border
    Text {
      id:readoutText
      anchors.centerIn:parent
      width:Math.max(1,parent.width-8);horizontalAlignment:Text.AlignHCenter
      text:zoomFeedback.running ? card.zoomPercent+"%" : Math.round(card.width)+" × "+Math.round(card.height)
      color:card.popupColors.text;font.family:card.fonts.family;font.pixelSize:card.fonts.caption
      fontSizeMode:Text.HorizontalFit;minimumPixelSize:8;elide:Text.ElideRight
    }
  }
  Timer {id:sourceObservation;interval:0;onTriggered:card.observeSourceAspect()}
  Timer {id:interactionGeometry;interval:0;onTriggered:card.syncNativeInteraction()}
  Timer {id:sourceGeometryUpdate;interval:0;onTriggered:card.syncSourceGeometry()}
  Timer {id:geometryFrameCheck;interval:0;onTriggered:card.checkGeometryFrame()}
  Timer {id:resizeTransactionDelay;interval:0;onTriggered:card.flushResizeTransaction()}
  Timer {id:resizeResumeDeadline;interval:15000;onTriggered:card.cancelResizeResume()}
  Connections {
    target:card.stash
    ignoreUnknownSignals:true
    function onPreviewInteractionIntentEpochChanged() {resizeTransactionDelay.restart()}
    function onPreviewInteractionRequestChanged() {resizeTransactionDelay.restart()}
    function onPreviewInteractionPendingRequestChanged() {resizeTransactionDelay.restart()}
    function onPreviewInteractionStoppingChanged() {resizeTransactionDelay.restart()}
    function onPreviewInteractionErrorChanged() {resizeTransactionDelay.restart()}
    function onPreviewInteractiveResizeReadyChanged() {resizeTransactionDelay.restart();interactionGeometry.restart()}
    function onLifecycleReadyChanged() {resizeTransactionDelay.restart()}
    function onBridgeReloadBusyChanged() {resizeTransactionDelay.restart()}
    function onStoppingChanged() {resizeTransactionDelay.restart()}
    function onPointerClicked(x,y,button) {
      if(!card.resizeResumePending || !card.resizePhysicalReleased) return
      if(Geometry.contains(card.globalRectOf(card),x,y)
          || (interactionBar.visible && Geometry.contains(card.globalRectOf(interactionBar),x,y))) return
      card.cancelResizeResume()
    }
  }
  Rectangle {
    x:card.dimensions.inset;y:card.dimensions.inset
    width:Math.max(0,card.width-card.dimensions.inset*2);height:card.dimensions.header
    visible:card.titleVisible
    color:card.popupColors.background
    Image {
      x:7;y:(parent.height-height)/2;width:18;height:18
      source:Quickshell.iconPath(card.desktop && card.desktop.icon ? String(card.desktop.icon) : "application-x-executable",true)
      sourceSize:Qt.size(width*Screen.devicePixelRatio,height*Screen.devicePixelRatio)
      fillMode:Image.PreserveAspectFit
    }
    Text {
      x:32;y:0;width:Math.max(0,parent.width-64);height:parent.height
      text:card.displayRecord ? card.displayRecord.title : "";textFormat:Text.PlainText
      color:card.popupColors.text;font.family:card.fonts.family;font.pixelSize:card.fonts.bodySmall
      elide:Text.ElideRight;verticalAlignment:Text.AlignVCenter
    }
  }
  Rectangle {
    visible:card.group && card.group.windows.length>1
    x:parent.width-width-6;y:card.dimensions.header+6
    width:Math.max(22,countText.implicitWidth+10);height:22;radius:11
    color:card.popupColors.background
    Text {id:countText;anchors.centerIn:parent;text:String(card.group ? card.group.windows.length : 0);textFormat:Text.PlainText;color:card.popupColors.text;font.family:card.fonts.family;font.pixelSize:card.fonts.caption}
  }
  MouseArea {
    id:pointer
    enabled:!card.clickThrough
    anchors.fill:parent
    acceptedButtons:Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
    hoverEnabled:true
    cursorShape:card.held ? Qt.ClosedHandCursor : card.alwaysInteraction ? Qt.ArrowCursor : Qt.PointingHandCursor
    property point start:Qt.point(0,0)
    property point origin:Qt.point(0,0)
    property bool dragging:false
    property bool suppressed:false
    onPressed:function(mouse) {
      card.raiseRequested()
      start=mapToItem(card.coordinateRoot,mouse.x,mouse.y);origin=Qt.point(card.x,card.y)
      dragging=false;suppressed=card.alwaysInteraction
      if(!suppressed && mouse.button===Qt.LeftButton && card.canMove) card.movePressed()
    }
    onPositionChanged:function(mouse) {
      if(!pressed || pressedButtons!==Qt.LeftButton || suppressed) return
      var p=mapToItem(card.coordinateRoot,mouse.x,mouse.y),dx=p.x-start.x,dy=p.y-start.y
      if(dragging || Math.abs(dx)+Math.abs(dy)>6) {
        dragging=true
        if(card.canMove) card.moveRequested(origin.x+dx,origin.y+dy)
        else suppressed=true
      }
    }
    onReleased:function(mouse) {
      if(suppressed || mouse.button!==Qt.LeftButton || !card.canMove) return
      if(dragging) {suppressed=true;card.moveReleased()}
      else card.moveCanceled()
    }
    onCanceled: {suppressed=true;card.moveCanceled()}
    onClicked:function(mouse) {
      if(suppressed || dragging || card.resizing || card.alwaysInteraction) return
      if(card.interactionBusy || card.resizeResumePending) return
      if(mouse.button===Qt.MiddleButton) card.closeRequested()
      else if(mouse.button===Qt.RightButton) {var p=mapToItem(card.coordinateRoot,mouse.x,mouse.y);card.contextRequested(p.x,p.y)}
      else card.activatePrimary()
    }
    onWheel:function(event) {
      if(card.alwaysInteraction || card.interactionBusy || card.resizeResumePending) {event.accepted=true;return}
      var delta=event.pixelDelta.y || event.pixelDelta.x || event.angleDelta.y || event.angleDelta.x
      card.scrolled(delta);event.accepted=true
    }
  }
  StashActionButton {
    id:closeButton
    objectName:"floating-preview-close"
    z:2
    visible:card.titleVisible && !card.clickThrough && size>0
    x:card.width-width-card.dimensions.inset-3;y:card.dimensions.inset+(card.dimensions.header-height)/2
    size:Math.max(0,Math.min(24,card.dimensions.header-4,card.width-4))
    fontSize:card.fonts.icon;iconText:"×";tooltipText:card.group && card.group.windows.length>1 ? "Close app windows" : "Close window"
    foreground:card.popupColors.text
    animations:card.animations;animationSpeed:card.animationSpeed
    onClicked:card.closeRequested()
  }
  Rectangle {
    anchors.fill:parent
    visible:card.resizing || card.keyboardSelected || card.interactionBusy || card.resizeResumePending
    color:"transparent";border.width:1;border.color:Commons.Color.accent
  }
  Ui.BorderSurface {
    id:interactionBar
    readonly property bool showsInteract:(!card.clickThrough && card.config.floatingPreviewInteraction==="on") || card.interactionBusy
    readonly property int buttonCount:showsInteract ? 3 : 2
    readonly property real buttonSize:Math.max(10,Math.min(24,(card.width-4)/buttonCount,card.height-6))
    readonly property bool hoverTarget:card.held || card.resizing || card.hovered || controlHover.hovered
    onHoverTargetChanged: {
      if(hoverTarget) controlGrace.stop()
      else if(card.alwaysInteraction) controlGrace.restart()
    }
    Timer {id:controlGrace;interval:350}
    HoverHandler {id:controlHover}
    // mapToItem() doesn't track movement. Recompute the detached toolbar's
    // position on the same geometry changes as the preview's input region.
    readonly property var placement:card.clickThrough || card.alwaysInteraction || card.interactionBusy || card.resizeResumePending
      ? placementFor(card.interactionGeometryRevision) : null
    function placementFor(revision) {
      return Interaction.controlsPlacement(card.visualRectOf(card),card.managementArea,width,height)
    }
    parent:card.controlsOutside ? card.coordinateRoot : card
    visible:card.visible && (card.clickThrough || card.interactionEnabled || card.interactionBusy || card.config.floatingPreviewActivation==="ignore") && !!card.displayRecord
      && (card.group.windows.length===1 || card.interactionBusy)
      && (card.clickThrough || hoverTarget || (card.alwaysInteraction && controlGrace.running) || card.config.floatingPreviewControls==="always" || card.interactionBusy || card.resizeResumePending)
    x:card.controlsOutside && placement ? placement.x : Math.max(0,card.width-width-3)
    y:card.controlsOutside && placement ? placement.y : Math.min(3,Math.max(0,card.height-height))
    width:buttonSize*buttonCount+4;height:buttonSize+4
    radius:Math.min(Style.cornerRadius,height/2)
    color:card.popupColors.background
    borderSpec:Border.surfaceSpec("popups","border",card.popupColors.border,Style.normalBorderWidth)
    z:card.controlsOutside ? 10000 : 100
    onXChanged: {card.inputChanged();interactionGeometry.restart()}
    onYChanged: {card.inputChanged();interactionGeometry.restart()}
    onParentChanged: {card.inputChanged();interactionGeometry.restart()}
    onVisibleChanged: {card.inputChanged();interactionGeometry.restart()}
    onWidthChanged:interactionGeometry.restart()
    onHeightChanged:interactionGeometry.restart()
    // Take the grab from a button only after the pointer crosses the drag threshold.
    DragHandler {
      target:null
      acceptedButtons:Qt.LeftButton
      dragThreshold:6
      enabled:card.moveAvailable && !card.resizing
      property point origin
      onGrabChanged:function(transition,point) {
        if(transition===PointerDevice.GrabExclusive) {
          origin=Qt.point(card.x,card.y)
          card.raiseRequested()
          card.movePressed()
          // activeTranslation only updates on the next motion event.
          card.moveRequested(origin.x+point.scenePosition.x-point.scenePressPosition.x,
                             origin.y+point.scenePosition.y-point.scenePressPosition.y)
        } else if(transition===PointerDevice.UngrabExclusive) card.moveReleased()
        else if(transition===PointerDevice.CancelGrabExclusive) card.moveCanceled()
      }
      onActiveTranslationChanged:if(active && card.held)
        card.moveRequested(origin.x+activeTranslation.x,origin.y+activeTranslation.y)
    }
    DragHandler {
      target:null
      acceptedButtons:Qt.RightButton
      dragThreshold:4
      enabled:card.canShortcutResize && !card.held
      property string corner:""
      onGrabChanged:function(transition,point) {
        if(transition===PointerDevice.GrabExclusive) {
          const press=card.mapFromItem(null,point.scenePressPosition.x,point.scenePressPosition.y)
          const edge=(press.y<card.height/2 ? "top" : "bottom")+"-"+(press.x<card.width/2 ? "left" : "right")
          if(!card.beginResizeGesture(edge,true,true)) return
          corner=edge
          card.updateResizeGesture(point.scenePosition.x-point.scenePressPosition.x,point.scenePosition.y-point.scenePressPosition.y,corner)
        } else if(corner && (transition===PointerDevice.UngrabExclusive || transition===PointerDevice.CancelGrabExclusive)) {
          corner=""
          card.endResizeGesture()
        }
      }
      onActiveTranslationChanged:if(active && corner) card.updateResizeGesture(activeTranslation.x,activeTranslation.y,corner)
    }
    MouseArea {
      anchors.fill:parent
      z:2
      acceptedButtons:Qt.MiddleButton | Qt.RightButton
      onWheel:function(event) {
        const steps=event.angleDelta.y/120 || event.pixelDelta.y/40
        if(steps) card.changeZoom(steps)
        event.accepted=true
      }
      onClicked:function(mouse) {
        if(mouse.button===Qt.MiddleButton && !card.held && !card.resizing && !card.retiring) card.foldRequested()
      }
    }
    MouseArea {
      anchors.fill:parent
      // Keep button tooltips out of the way while the toolbar follows the pointer.
      z:card.held || card.resizing ? 1 : 0
      hoverEnabled:card.held || card.resizing
      cursorShape:card.held ? Qt.ClosedHandCursor : card.resizing ? Qt.SizeBDiagCursor : Qt.ArrowCursor
    }
    StashActionButton {
      id:interactButton
      objectName:"floating-preview-interact"
      visible:interactionBar.showsInteract
      property bool activeAtPress:false
      x:2;y:2;size:interactionBar.buttonSize
      iconText:card.interactionBusy || card.resizeResumePending ? "■" : "▶"
      tooltipText:card.interactionBusy || card.resizeResumePending ? "Stop interacting" : !card.lifecycleAvailable ? "Window Stash support is restarting…"
        : !card.geometryReady ? card.geometryReason
        : !card.interactionFullyVisible ? "Scroll this preview fully into view to interact"
        : card.stash.previewInteractionError ? "Interact: "+card.stash.previewInteractionError : "Interact with this window (Super+left click)"
      foreground:card.interactionBusy || card.resizeResumePending ? Commons.Color.accent : card.popupColors.text
      animations:card.animations;animationSpeed:card.animationSpeed
      enabled:card.interactive && (card.interactionBusy || card.resizeResumePending || (card.lifecycleAvailable && card.geometryReady && card.interactionFullyVisible && thumbnail.hasContent && thumbnail.eligible))
      onPressed: {card.raiseRequested();activeAtPress=card.interactionBusy || card.resizeResumePending}
      onCanceled:activeAtPress=false
      onClicked: {
        var stopping=activeAtPress || card.interactionBusy || card.resizeResumePending;activeAtPress=false
        if(stopping) card.endNativeInteraction("stopped");else card.beginNativeInteraction()
      }
    }
    StashActionButton {
      id:restoreButton
      objectName:"floating-preview-restore"
      x:interactionBar.showsInteract ? 2+interactionBar.buttonSize : 2;y:2;size:interactionBar.buttonSize
      iconText:"󰁜";tooltipText:"Restore window"
      foreground:card.popupColors.text;animations:card.animations;animationSpeed:card.animationSpeed
      onClicked:card.restoreCard()
    }
    StashActionButton {
      id:manageButton
      objectName:"floating-preview-manage"
      property bool activeAtPress:false
      x:restoreButton.x+interactionBar.buttonSize;y:2;size:interactionBar.buttonSize
      iconText:card.interactionBusy || card.resizeResumePending ? "󰆾" : "󰍜"
      tooltipText:card.interactionBusy || card.resizeResumePending ? "Stop interacting to move" : "Window actions"
      foreground:card.popupColors.text;animations:card.animations;animationSpeed:card.animationSpeed
      onPressed: {card.raiseRequested();activeAtPress=card.interactionBusy || card.resizeResumePending}
      onCanceled:activeAtPress=false
      onClicked: {
        var managing=activeAtPress || card.interactionBusy || card.resizeResumePending;activeAtPress=false
        if(managing) card.endNativeInteraction("manage")
        else {var point=mapToItem(card.coordinateRoot,width/2,height/2);card.contextRequested(point.x,point.y)}
      }
    }
  }
  Item {
    id:resizeHandles
    objectName:"floating-preview-resize-handles"
    anchors.fill:parent
    Repeater {
      id:edgeRepeater
      model:["left","right","top","bottom"]
      delegate:MouseArea {
        id:edgeHandle
        required property string modelData
        readonly property bool horizontal:modelData==="left" || modelData==="right"
        readonly property real cornerInset:horizontal ? Math.min(18,card.height/3) : Math.min(18,card.width/3)
        width:horizontal ? Math.min(7,card.width/3) : Math.max(0,card.width-cornerInset*2)
        height:horizontal ? Math.max(0,card.height-cornerInset*2) : Math.min(7,card.height/3)
        x:horizontal ? modelData==="left" ? 0 : card.width-width : cornerInset
        y:horizontal ? cornerInset : modelData==="top" ? 0 : card.height-height
        z:1
        enabled:card.canResize && width>0 && height>0
        opacity:enabled && (card.hovered || pressed) ? 1 : 0
        hoverEnabled:true;acceptedButtons:Qt.LeftButton
        cursorShape:horizontal ? Qt.SizeHorCursor : Qt.SizeVerCursor
        property point start:Qt.point(0,0)
        onPressed:function(mouse) {start=mapToItem(card.coordinateRoot,mouse.x,mouse.y);mouse.accepted=card.beginResizeGesture(modelData,false)}
        onPositionChanged:function(mouse) {
          if(!pressed) return
          var p=mapToItem(card.coordinateRoot,mouse.x,mouse.y);card.updateResizeGesture(p.x-start.x,p.y-start.y,modelData)
        }
        onReleased:card.endResizeGesture()
        onCanceled:card.endResizeGesture()
      }
    }
    Repeater {
      id:resizeRepeater
      model:["top-left","top-right","bottom-left","bottom-right"]
      delegate:MouseArea {
        id:resizeHandle
        required property string modelData
        readonly property string corner:modelData
        readonly property bool leftSide:corner.indexOf("left")>=0
        readonly property bool topSide:corner.indexOf("top")>=0
        width:Math.min(18,card.width/3);height:Math.min(18,card.height/3)
        x:leftSide ? 0 : card.width-width;y:topSide ? 0 : card.height-height
        enabled:card.canResize
        opacity:card.canResize && (card.hovered || pressed) ? 1 : 0
        hoverEnabled:true;acceptedButtons:Qt.LeftButton
        cursorShape:leftSide===topSide ? Qt.SizeFDiagCursor : Qt.SizeBDiagCursor
        property point start:Qt.point(0,0)
        Behavior on opacity {NumberAnimation {duration:Motion.duration(card.animations,100,60,card.animationSpeed)}}
        onPressed:function(mouse) {
          start=mapToItem(card.coordinateRoot,mouse.x,mouse.y);mouse.accepted=card.beginResizeGesture(corner,!!(mouse.modifiers & Qt.MetaModifier))
        }
        onPositionChanged:function(mouse) {
          if(!pressed) return
          var p=mapToItem(card.coordinateRoot,mouse.x,mouse.y);card.updateResizeGesture(p.x-start.x,p.y-start.y,corner)
        }
        onReleased:card.endResizeGesture()
        onCanceled:card.endResizeGesture()
        Rectangle {
          x:resizeHandle.leftSide ? 3 : parent.width-10;y:resizeHandle.topSide ? 3 : parent.height-4
          width:7;height:1;color:Commons.Color.accent
        }
        Rectangle {
          x:resizeHandle.leftSide ? 3 : parent.width-4;y:resizeHandle.topSide ? 3 : parent.height-10
          width:1;height:7;color:Commons.Color.accent
        }
      }
    }
  }
  Component.onCompleted: {presence=retiring ? 0 : 1;invalidateInteractionGeometry();syncGeometryVisibility()}
  Component.onDestruction: {
    if(typeof stash.watchPreviewGeometry==="function") stash.watchPreviewGeometry(geometryWatchKey,"")
    cancelInteraction();endNativeInteraction("card-destroyed")
  }
}
