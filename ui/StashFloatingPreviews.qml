pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import qs.Commons
import qs.Commons as Commons
import "FloatingPreviewModel.js" as Geometry
import "Model.js" as Model

Item {
  id:previews
  required property var stash
  required property var config
  required property var area
  required property Item coordinateRoot
  required property string screenName
  required property var monitor
  required property var savedPositions
  property var groups:[]
  readonly property var previewGroups:groups.map(function(group) {
    return Object.assign({},group,{windows:group.windows.filter(function(record) {return record.previewFolded!==true})})
  }).filter(function(group) {return group.windows.length>0})
  readonly property var foldedGroups:groups.map(function(group) {
    return Object.assign({},group,{key:"folded-preview:"+group.key,windows:group.windows.filter(function(record) {return record.previewFolded===true})})
  }).filter(function(group) {return group.windows.length>0})
  property var foldOrigins:({})
  property var previousFoldedIds:({})
  property var unfoldArrivals:({})
  property bool active:false
  property bool blocked:false
  property bool captureAllowed:true
  readonly property bool allowOverlap:config.floatingPreviewOverlap==="allow"
  // Front to back on this output. New groups start above existing cards.
  property var stacking:[]
  function syncStack() {
    var keys=previewGroups.map(function(group) {return group.key})
    var next=allowOverlap ? keys.filter(function(key) {return stacking.indexOf(key)<0})
      .concat(stacking.filter(function(key) {return keys.indexOf(key)>=0})) : []
    if(JSON.stringify(next)!==JSON.stringify(stacking)) stacking=next
  }
  function raiseGroup(key) {
    var index=stacking.indexOf(key)
    if(!allowOverlap || index<0) return
    var manual=stash.previewInteractionRequest
    if(manual && manual.monitor===screenName && manual.viewKey!=="preview:"+key
        && !(expandedKey===key && expandedRecords.some(function(w) {return w.id===manual.id}))) stash.endPreviewInteraction("outside-click")
    if(index===0) return
    stacking=[key].concat(stacking.slice(0,index),stacking.slice(index+1))
  }
  onPreviewGroupsChanged:syncStack()
  onAllowOverlapChanged: {
    syncStack()
    // Repack from saved coordinates. Settling the old simulation would
    // overwrite deliberate overlap as the new layout moves the cards apart.
    cancelBodyShortcut();finishResizeShortcut()
    cardList().forEach(function(card) {
      if(card.held || card.moving || card.resizing) card.cancelInteraction()
      world.remove(card.key);card.registered=false
    })
    scheduleLayout()
  }
  property var drafts:({})
  property var pendingDrafts:({})
  property var observedSizes:({})
  property var pendingSizes:({})
  property var expandedObservedSizes:({})
  property var expandedPendingSizes:({})
  property int page:0
  property string expandedKey:""
  property int selectedIndex:0
  property bool keyboardSelection:false
  property string pendingInteractionId:""
  property int interactionAttempts:0
  property var activationShortcut:null
  property var resizeShortcut:null
  property bool invalidatingShortcut:false
  readonly property bool interacting:typeof stash.endPreviewInteraction==="function" && (!!stash.previewInteractionRequest || !!stash.previewInteractionPendingRequest || !!stash.alwaysPreviewActiveId)
  property int regionRevision:0
  property var inputRegions:[]
  readonly property string animations:config.animations || "full"
  readonly property string animationSpeed:config.animationSpeed || "normal"
  readonly property var popupColors:Commons.Color.popups
  readonly property var fonts:Style.font
  readonly property var layoutOptions:({titles:config.floatingPreviewTitles==="shown",frame:config.floatingPreviewFrame==="shown",
    sizing:config.floatingPreviewSizing || "free",scale:Number(config.floatingPreviewScale || "100"),edges:config.floatingPlacement!=="free",overlap:allowOverlap,page:page})
  readonly property var geometryGroups:Geometry.geometryGroups(collection.entries,observedSizes)
  readonly property var preliminary:Geometry.layout(geometryGroups,savedPositions,drafts,area,layoutOptions)
  readonly property bool overflow:preliminary.pages>1
  readonly property var layoutArea:({x:area.x,y:area.y,width:area.width,height:Math.max(1,area.height-(overflow ? 34 : 0))})
  readonly property var layout:overflow ? Geometry.layout(geometryGroups,savedPositions,drafts,layoutArea,layoutOptions) : preliminary
  readonly property var expandedGroup:expandedKey ? previewGroups.find(function(group) {return group.key===expandedKey}) || null : null
  readonly property var expandedRecords:expandedGroup ? expandedGroup.windows : []
  readonly property var expandedSourceSizes:Object.assign({},observedSizes,expandedObservedSizes)
  readonly property var expandedGeometryRecords:expandedRecords.map(function(record) {return Geometry.geometryRecord(record,previews.expandedSourceSizes)})
  readonly property var expandedAnchor:expandedKey ? cardForKey("preview:"+expandedKey) : null
  readonly property var expandedLayout:Geometry.groupGrid(expandedGeometryRecords,expandedAnchor ? {x:expandedAnchor.x,y:expandedAnchor.y,width:expandedAnchor.width,height:expandedAnchor.height} : area,
    area,config.floatingPreviewTitles==="shown",config.floatingPreviewFrame==="shown",config.floatingPreviewSizing==="preset" ? 280*Number(config.floatingPreviewScale || "100")/100 : expandedAnchor ? expandedAnchor.width : 280)
  readonly property bool present:collection.count>0 || folded.present
  readonly property bool held:folded.held || cardList().some(function(card) {return card.held || card.resizing})
  readonly property bool expanded:!!expandedGroup && expandedRecords.length>1
  readonly property string shortcutViewStamp:JSON.stringify([active,captureAllowed,blocked,layout.page,expandedKey,
    config.presentation,config.scope,config.grouping,config.floatingPreviewInteraction,config.floatingPreviewSizing,
    config.floatingPreviewLock,stash.lifecycleReady,stash.bridgeReloadBusy,stash.previewCornerResizeReady,stash.previewRightResizeReady,screenName,monitor ? [monitor.x,monitor.y] : null])
  onShortcutViewStampChanged: {
    invalidatingShortcut=true
    try {cancelBodyShortcut();finishResizeShortcut()} finally {invalidatingShortcut=false}
  }
  signal inputChanged()
  width:coordinateRoot.width;height:coordinateRoot.height
  visible:present && captureAllowed
  Shortcut {sequence:"Escape";context:Qt.WindowShortcut;enabled:previews.expanded && !previews.interacting;onActivated:previews.closeExpansion()}
  Shortcut {sequence:"Left";context:Qt.WindowShortcut;enabled:previews.expanded && !previews.interacting;onActivated:previews.selectTile(-1)}
  Shortcut {sequence:"Right";context:Qt.WindowShortcut;enabled:previews.expanded && !previews.interacting;onActivated:previews.selectTile(1)}
  Shortcut {sequence:"Up";context:Qt.WindowShortcut;enabled:previews.expanded && !previews.interacting;onActivated:previews.selectTile(-previews.expandedLayout.columns)}
  Shortcut {sequence:"Down";context:Qt.WindowShortcut;enabled:previews.expanded && !previews.interacting;onActivated:previews.selectTile(previews.expandedLayout.columns)}
  Shortcut {sequence:"Return";context:Qt.WindowShortcut;enabled:previews.expanded && !previews.interacting;onActivated:previews.restoreSelected()}

  function cardList() {var result=[];for(var i=0;i<cards.count;i++) {var card=cards.itemAt(i);if(card) result.push(card)}return result}
  function tileList() {var result=[];for(var i=0;i<tiles.count;i++) {var tile=tiles.itemAt(i);if(tile) result.push(tile)}return result}
  function cardForKey(key) {return cardList().find(function(card) {return card.key===key}) || null}
  function foldedIconList() {return folded.iconList()}
  function dropScene() {
    if(!active || !visible || !captureAllowed || blocked || ["on","always"].indexOf(config.floatingPreviewInteraction)<0 || !monitor) return []
    var scene=[],list=cardList().slice().sort(function(first,second) {return first.z-second.z})
    if(expanded) list=list.concat(tileList().filter(function(tile) {return tile.inViewport}))
    list.forEach(function(card) {var entry=card.dropSceneEntry();if(entry) scene.push(entry)})
    if(folded.visible) folded.iconList().forEach(function(icon) {
      if(!icon.visible || icon.opacity<=0) return
      var first=icon.mapToItem(previews.coordinateRoot,0,0),last=icon.mapToItem(previews.coordinateRoot,icon.width,icon.height)
      var bounds={x:monitor.x+first.x,y:monitor.y+first.y,width:last.x-first.x,height:last.y-first.y}
      if(bounds.width>0 && bounds.height>0) scene.push({monitor:screenName,viewKey:icon.groupKey,bounds:bounds,rect:bounds,excludeRects:[],eligible:false})
    })
    if(navigation.visible) {
      var bounds={x:monitor.x+navigation.x,y:monitor.y+navigation.y,width:navigation.width,height:navigation.height}
      scene.push({monitor:screenName,viewKey:"preview-navigation",bounds:bounds,rect:bounds,excludeRects:[],eligible:false})
    }
    // Active controls are reparented above every card and folded icon.
    list.forEach(function(card) {var entry=card.dropControlsBlocker();if(entry) scene.push(entry)})
    return scene.slice(-128).map(function(entry,index) {return Object.assign({},entry,{order:index})})
  }
  function prepareFold(key,origin) {
    if(typeof key!=="string" || key.indexOf("folded-preview:")!==0 || !origin) return
    var next=Object.assign({},foldOrigins);next[key]=Geometry.rectangle(origin);foldOrigins=next
  }
  function isFoldedGroup(group) {
    var records=[];groups.forEach(function(current) {records=records.concat(current.windows)})
    return !!group && group.windows.length>0 && group.windows.every(function(record) {
      return records.some(function(current) {return current.id===record.id && current.previewFolded===true})
    })
  }
  function unfoldArrival(group) {return group.windows.some(function(record) {return !!previousFoldedIds[record.id] || !!unfoldArrivals[record.id]})}
  function stageChanges() {
    var next={},arrivals=Object.assign({},unfoldArrivals),now=Date.now(),owned={},origins=Object.assign({},foldOrigins),keys={}
    groups.forEach(function(group) {group.windows.forEach(function(record) {
      owned[record.id]=true
      if(record.previewFolded===true) next[record.id]=true
      else if(previousFoldedIds[record.id]) arrivals[record.id]=now
    });keys["folded-preview:"+group.key]=true})
    Object.keys(arrivals).forEach(function(id) {if(!owned[id] || now-arrivals[id]>5000) delete arrivals[id]})
    Object.keys(origins).forEach(function(key) {if(!keys[key]) delete origins[key]})
    if(JSON.stringify(origins)!==JSON.stringify(foldOrigins)) foldOrigins=origins
    unfoldArrivals=arrivals;previousFoldedIds=next
  }
  function foldAt(x,y) {
    if(!active || !visible || !captureAllowed || blocked) return null
    if(folded.hit(x,y)) return {handled:true,ids:[]}
    var candidates=cardList().filter(function(card) {return card.visible && !card.retiring})
      .sort(function(first,second) {return first.z-second.z})
    if(expanded) candidates=candidates.concat(tileList().filter(function(tile) {return tile.inViewport}))
    for(var index=candidates.length-1;index>=0;index--) {
      var card=candidates[index]
      if(card.shortcutControlHit(x,y)) return {handled:true,ids:[]}
      if(!card.shortcutSurfaceHit(x,y)) continue
      if(!card.interactive || card.retiring || card.held || card.moving || card.resizing
          || (typeof stash.lifecycleReady==="boolean" && !stash.lifecycleReady)
          || card.group.windows.some(function(record) {return record.previewFolded===true || record.phase && record.phase!=="stashed"
            || stash.pendingCloseIds[record.id] || (stash.pendingPreviewFoldIds && stash.pendingPreviewFoldIds[record.id])})) return {handled:true,ids:[]}
      var groupKey=card.expandedTile ? expandedKey : card.group.key
      return {handled:true,ids:card.group.windows.map(function(record) {return record.id}),screenName:screenName,
        key:"folded-preview:"+groupKey,origin:card.visualRectOf(card)}
    }
    return null
  }
  function foldCard(card) {
    if(!card || card.retiring || card.held || card.resizing || !card.group) return
    const key="folded-preview:"+(card.expandedTile ? expandedKey : card.group.key)
    if(stash.foldPreviewWindows(card.group.windows,screenName,card.visualRectOf(card),key)) closeExpansion()
  }
  function updateNativeInteractions() {cardList().concat(tileList()).forEach(function(card) {if(card.interactionBusy) card.syncNativeInteraction()})}
  function shortcutAvailable() {return active && visible && captureAllowed && !blocked && ["on","always"].indexOf(config.floatingPreviewInteraction)>=0}
  function shortcutFrontAt(x,y) {
    if(!active || !visible || !captureAllowed || blocked) return null
    if(folded.hit(x,y)) return null
    var candidates=cardList().filter(function(card) {return card.visible && !card.retiring})
      .sort(function(first,second) {return first.z-second.z})
    if(expanded) candidates=candidates.concat(tileList().filter(function(tile) {return tile.inViewport}))
    // Resolve the frontmost image before checking readiness. An unavailable
    // image must not allow a shortcut to reach a different window behind it.
    for(var index=candidates.length-1;index>=0;index--) {
      var card=candidates[index]
      if(card.shortcutSurfaceHit(x,y)) return card
      if(card.shortcutControlHit(x,y)) return null
    }
    return null
  }
  function shortcutCardAt(x,y) {
    if(!shortcutAvailable()) return null
    var card=shortcutFrontAt(x,y)
    return card && card.shortcutHit(x,y) ? card : null
  }
  function handleZoom(steps,x,y) {
    var card=shortcutFrontAt(x,y)
    return !!card && !card.shortcutControlHit(x,y) && card.zoomContent(steps,x,y)
  }
  function finishResizeShortcut() {
    var pending=resizeShortcut;resizeShortcut=null
    if(!pending) return false
    if(typeof stash.previewResizeCursor==="function") stash.previewResizeCursor(pending.serial,"")
    var card=cardForKey(pending.key)
    if(card && card.resizing) card.endResizeGesture()
    return true
  }
  function handleResizeShortcut(serial,phase,x,y) {
    if(phase==="press") {
      cancelBodyShortcut();finishResizeShortcut()
      if(stash.previewRightResizeReady!==true) return false
      var front=shortcutFrontAt(x,y),corner=front ? front.shortcutRightResizeCorner(x,y) : ""
      if(!corner || !front.beginResizeGesture(corner,true,true)) return false
      resizeShortcut={serial:serial,key:front.key,identity:front.shortcutIdentity(),corner:corner,x:x,y:y,right:true}
      if(typeof stash.previewResizeCursor==="function") stash.previewResizeCursor(serial,corner)
      return true
    }
    var pending=resizeShortcut
    if(!pending || !pending.right || pending.serial!==serial) return false
    if(phase==="cancel") return finishResizeShortcut()
    var card=cardForKey(pending.key)
    if(stash.previewRightResizeReady!==true || !active || !visible || !captureAllowed || blocked || !card || !card.visible
        || !card.resizeGestureAllowed || !card.resizing || card.shortcutIdentity()!==pending.identity) {
      finishResizeShortcut();return false
    }
    if(phase!=="move" && phase!=="release" && phase!=="drag-release") return false
    card.updateResizeGesture(x-pending.x,y-pending.y,pending.corner)
    if(phase!=="move") finishResizeShortcut()
    return true
  }
  function cancelBodyShortcut() {
    var pending=activationShortcut
    activationShortcut=null
    if(!pending || !pending.dragging) return false
    world.cancel(pending.key,false)
    if(typeof stash.previewResizeCursor==="function") stash.previewResizeCursor(pending.serial,"")
    scheduleLayout()
    return true
  }
  function dragCard(card,x,y) {
    if(config.floatingPreviewSnap==="on") {
      const offset=Geometry.snapOffset({x:x,y:y,width:card.width,height:card.height},card.key,world.simulation.bodies)
      x+=offset.x || 0;y+=offset.y || 0
      card.snapped=offset.x!==null || offset.y!==null
    }
    world.drag(card.key,x,y)
  }
  function releaseCard(card) {
    // Drop a snapped card in place even with flick momentum enabled.
    if(card.snapped && config.floatingPreviewSnap==="on") world.cancel(card.key,true)
    else world.release(card.key)
    card.snapped=false
  }
  function moveShortcut(pending,x,y,release) {
    var card=cardForKey(pending.key),dx=x-pending.x,dy=y-pending.y
    if(!pending.dragging && Math.hypot(dx,dy)<=6) return false
    if(pending.tile || !card || !card.visible || !card.interactive || card.retiring || card.shortcutIdentity()!==pending.identity
        || !shortcutAvailable() || config.floatingPreviewLock==="locked") {cancelBodyShortcut();return false}
    if(!pending.dragging) {
      if(!card.shortcutMoveReady() || card.interactionGeometryRevision!==pending.revision
          || JSON.stringify(card.nativeImageRect())!==pending.rect) return false
      // The physical gesture holds the pointer until release. Moving the image
      // only changes its origin, so a manual keyboard session can stay active.
      if(expanded) closeExpansion()
      pending.dragging=true
      activationShortcut=pending
      card.shortcutMoving=true
      world.press(card.key)
      if(!card.held) {card.shortcutMoving=false;cancelBodyShortcut();return false}
      if(typeof stash.previewResizeCursor==="function") stash.previewResizeCursor(pending.serial,"move")
    }
    dragCard(card,pending.left+dx,pending.top+dy)
    if(release) {activationShortcut=null;releaseCard(card);scheduleLayout()}
    return true
  }
  function handleActivationShortcut(serial,phase,x,y) {
    if(phase==="cancel") {var moved=cancelBodyShortcut();return finishResizeShortcut() || moved}
    if(phase==="press") {
      cancelBodyShortcut();finishResizeShortcut()
      var front=shortcutFrontAt(x,y),corner=front ? front.shortcutResizeCorner(x,y) : ""
      if(corner) {
        if(stash.previewCornerResizeReady!==true || !front.beginResizeGesture(corner,true)) return false
        resizeShortcut={serial:serial,key:front.key,identity:front.shortcutIdentity(),corner:corner,x:x,y:y}
        if(typeof stash.previewResizeCursor==="function") stash.previewResizeCursor(serial,corner)
        return true
      }
      var candidate=shortcutCardAt(x,y)
      if(!candidate || (!candidate.shortcutMoveReady() && !(config.floatingPreviewInteraction==="on" && candidate.interactionReady(true)))) return false
      candidate.raiseRequested()
      activationShortcut={serial:serial,key:candidate.key,tile:candidate.expandedTile,identity:candidate.shortcutIdentity(),
        revision:candidate.interactionGeometryRevision,rect:JSON.stringify(candidate.nativeImageRect()),
        dragging:false,x:x,y:y,left:candidate.x,top:candidate.y}
      return true
    }
    if(resizeShortcut) {
      var resizing=resizeShortcut,card=cardForKey(resizing.key)
      if(resizing.serial!==serial || !active || !visible || !captureAllowed || blocked || !card || !card.visible
          || !card.canResize || !card.resizing || card.shortcutIdentity()!==resizing.identity) {
        finishResizeShortcut();return false
      }
      if(phase!=="move" && phase!=="release" && phase!=="drag-release") return false
      card.updateResizeGesture(x-resizing.x,y-resizing.y,resizing.corner)
      if(phase!=="move") finishResizeShortcut()
      return true
    }
    var pending=activationShortcut
    if(!pending || pending.serial!==serial) return false
    if(phase==="move" || phase==="drag-release") {
      var moving=moveShortcut(pending,x,y,phase==="drag-release")
      if(!moving && phase==="drag-release") cancelBodyShortcut()
      return moving || phase==="move"
    }
    cancelBodyShortcut()
    if(phase!=="release" || !shortcutAvailable() || config.floatingPreviewInteraction!=="on") return false
    var target=shortcutCardAt(x,y)
    if(!target || target.key!==pending.key || target.expandedTile!==pending.tile || target.shortcutIdentity()!==pending.identity
        || target.interactionGeometryRevision!==pending.revision || JSON.stringify(target.nativeImageRect())!==pending.rect
        || !target.interactionReady(true)) return false
    if(target.group.windows.length>1) {
      if(expandedKey!==target.group.key) activate(target)
      return true
    }
    return target.beginNativeInteraction()
  }
  function activateInteraction(id) {
    if(config.floatingPreviewInteraction!=="on" || !active || blocked) return false
    var cover=cardList().find(function(card) {return !card.retiring && card.group.windows.some(function(window) {return window.id===id})})
    if(!cover) return false
    pendingInteractionId=id;interactionAttempts=0
    var target=layout.cards[cover.key]
    if(target && target.page!==layout.page) {page=target.page;scheduleLayout()}
    if(cover.group.windows.length>1 && expandedKey!==cover.group.key) {
      clearExpandedGeometry();expandedKey=cover.group.key;keyboardSelection=false;strip.contentY=0
    }
    interactionStart.restart()
    return true
  }
  function startPendingInteraction() {
    if(!pendingInteractionId || !active || blocked || config.floatingPreviewInteraction!=="on") {pendingInteractionId="";return}
    if(++interactionAttempts>100) {
      pendingInteractionId="";stash.previewInteractionError="The preview is not ready or cannot fit completely on this screen";return
    }
    var id=pendingInteractionId
    var card=cardList().find(function(item) {return item.visible && !item.retiring && item.group.windows.length===1 && item.record && item.record.id===id})
    if(!card) {
      card=tileList().find(function(item) {return item.record && item.record.id===id})
      if(card) {
        var cell=expandedLayout.cells[id]
        if(cell && (cell.y<strip.contentY || cell.y+cell.height>strip.contentY+strip.height)) {
          strip.contentY=Geometry.clamp(cell.y,0,Math.max(0,strip.contentHeight-strip.height))
          interactionStart.restart();return
        }
      }
    }
    if(card && card.beginNativeInteraction()) {pendingInteractionId="";return}
    interactionStart.restart()
  }
  function updateRegions() {
    var next=[]
    if(active && captureAllowed && !blocked) {
      cardList().forEach(function(card) {
        if(!card.visible || card.retiring) return
        if(!card.clickThrough) next.push(card.inputRegion)
        if(card.controlsOutside || card.clickThrough) next.push(card.managementRegion)
      })
      if(expanded) tileList().forEach(function(tile) {
        if(tile.inViewport) {next.push(tile.clippedRegion);if(tile.controlsOutside) next.push(tile.managementRegion)}
      })
      if(layout.pages>1) next.push(navigationRegion)
      next=next.concat(folded.inputRegions)
    }
    inputRegions=next;inputChanged()
  }
  function scheduleRegions() {regionDelay.restart()}
  function scheduleLayout() {placementDelay.restart()}
  function observeSource(recordId,width,height) {
    var size=[width,height],previous=pendingSizes[recordId] || observedSizes[recordId]
    if(!Geometry.validSourceSize(size) || Geometry.sameAspect(previous,size)) return
    var next=Object.assign({},pendingSizes);next[recordId]=size;pendingSizes=next
    sourceGeometryDelay.restart()
  }
  function observeExpandedSource(recordId,width,height) {
    var size=[width,height],previous=expandedPendingSizes[recordId] || expandedObservedSizes[recordId]
    if(!expanded || !Geometry.validSourceSize(size) || Geometry.sameAspect(previous,size)) return
    var next=Object.assign({},expandedPendingSizes);next[recordId]=size;expandedPendingSizes=next
    sourceGeometryDelay.restart()
  }
  function applySourceGeometry() {
    var next=Object.assign({},observedSizes),pending=Object.assign({},pendingSizes),changed=false
    var owned={}
    collection.entries.forEach(function(group) {group.windows.forEach(function(record) {owned[record.id]=true})})
    Object.keys(pending).forEach(function(id) {
      if(!owned[id]) {delete pending[id];return}
      if(cardList().some(function(card) {return card.displayRecord && card.displayRecord.id===id && (card.held || card.resizing || card.moving || card.interactionBusy || card.resizeResumePending)})) return
      if(!Geometry.sameAspect(next[id],pending[id])) {next[id]=pending[id];changed=true}
      delete pending[id]
    })
    Object.keys(next).forEach(function(id) {if(!owned[id]) {delete next[id];changed=true}})
    if(changed) observedSizes=next
    if(JSON.stringify(pending)!==JSON.stringify(pendingSizes)) pendingSizes=pending
    // A Still cover and its newly opened group tile can represent different
    // captures of the same client. Their frame aspects must remain independent.
    var expandedOwned={},expandedNext=Object.assign({},expandedObservedSizes),expandedPending=Object.assign({},expandedPendingSizes),expandedChanged=false
    if(expanded) expandedRecords.forEach(function(record) {expandedOwned[record.id]=true})
    Object.keys(expandedPending).forEach(function(id) {
      if(tileList().some(function(tile) {return tile.displayRecord && tile.displayRecord.id===id && tile.interactionBusy})) return
      if(expandedOwned[id] && !Geometry.sameAspect(expandedNext[id],expandedPending[id])) {expandedNext[id]=expandedPending[id];expandedChanged=true}
      delete expandedPending[id]
    })
    Object.keys(expandedNext).forEach(function(id) {if(!expandedOwned[id]) {delete expandedNext[id];expandedChanged=true}})
    if(expandedChanged) expandedObservedSizes=expandedNext
    if(JSON.stringify(expandedPending)!==JSON.stringify(expandedPendingSizes)) expandedPendingSizes=expandedPending
  }
  function applyDrafts() {
    if(!Object.keys(pendingDrafts).length) return
    var next=Object.assign({},drafts,pendingDrafts)
    pendingDrafts={}
    drafts=next
  }
  function save(card) {
    if(!card || card.retiring || !active || !captureAllowed || !monitor) return
    var prior=pendingDrafts[card.key] || drafts[card.key] || savedPositions[card.key],savedWidth=config.floatingPreviewSizing==="preset" ? prior && prior.length>=3 ? prior[2] : 280 : card.width
    var point=[Math.round(card.x),Math.round(card.y),Math.round(savedWidth)]
    if(card.aspectOverride>0) point.push(card.aspectOverride)
    if(prior && JSON.stringify(prior)===JSON.stringify(point)) return
    pendingDrafts[card.key]=point
    // A view change can end a resize while Qt is evaluating the layout page.
    // Save the final position now and update that layout after the binding returns.
    if(invalidatingShortcut) Qt.callLater(previews.applyDrafts)
    else applyDrafts()
    stash.recordPreviewPosition(monitor,card.key,point[0],point[1],point[2],point.length>3 ? point[3] : 0)
  }
  function requestShape(card,aspect,axis,settle) {
    if(!card || !card.displayRecord || card.expandedTile || typeof stash.requestPreviewAspect!=="function") return false
    return stash.requestPreviewAspect(card.record.id,aspect,axis,settle)
  }
  function applySavedShape(card) {
    if(!card || !card.visible || card.retiring || card.resizing || card.interactionBusy || card.resizeResumePending || card.expandedTile
        || !card.record) return
    var state=card.sourceGeometryState
    if(state && state.zoomWidth) return
    if(card.deferCapture && !state) {
      if(card.openingZoom) stash.requestPreviewAspect(card.record.id,card.openingAspect || Geometry.aspect(card.record),"height",true,card.openingZoom)
      else requestShape(card,card.openingAspect,"width",true)
      return
    }
    if(!card.imageReadyForShape()) return
    var size=card.capturedSourceSize()
    if(state && state.ready && Math.abs(Number(state.aspect)-card.aspectOverride)<=Math.max(Number(state.aspect),card.aspectOverride)*.0001 && card.frameMatchesGeometry()) return
    if(card.aspectOverride>0 && !Geometry.sameAspect([card.aspectOverride,1],[size.width,size.height])) {
      if(state && Math.abs(Number(state.requestedAspect)-card.aspectOverride)<=card.aspectOverride*.0001) return
      requestShape(card,card.aspectOverride,"width",true);return
    }
    if(card.record.previewResized && !state && typeof stash.verifyPreviewGeometry==="function") stash.verifyPreviewGeometry(card.record.id)
  }
  function acceptShape(card,state) {
    if(!card || !card.record || !state || state.zoomWidth || state.id && state.id!==card.record.id || !Geometry.customAspect(state.aspect)) return
    if(card.resizing) return
    var anchor=card.shapeAnchor,ratio=Number(state.aspect),natural=Geometry.aspect(card.record)
    var verifying=!Number.isFinite(state.requestedAspect) && !anchor
    var naturalTolerance=state.size && state.size[1]>0 ? 2/state.size[1] : natural*.0001
    var custom=(verifying && card.aspectOverride<=0) || (anchor && anchor.reset && Math.abs(ratio-natural)<=naturalTolerance) ? 0 : ratio
    card.aspectOverride=custom
    if(anchor && anchor.recordId===card.record.id) {
      var c=Geometry.chrome(card.titleVisible,card.frameVisible)
      var wanted=anchor.axis==="width" ? Math.max(1,anchor.height-c.header-c.inset*2)*ratio+c.inset*2 : anchor.width
      var available=previews.layoutArea
      if(anchor.freeAspect) {
        var left=anchor.edge.indexOf("left")>=0,top=anchor.edge.indexOf("top")>=0
        var anchorX=left ? anchor.x+anchor.width : anchor.x,anchorY=top ? anchor.y+anchor.height : anchor.y
        available={x:0,y:0,width:left ? anchorX-available.x : available.x+available.width-anchorX,
          height:top ? anchorY-available.y : available.y+available.height-anchorY}
      }
      var d=Geometry.dimensions(wanted,card.geometryRecord,available,card.titleVisible,card.frameVisible,ratio)
      card.width=d.width
      card.x=anchor.edge.indexOf("left")>=0 ? anchor.x+anchor.width-d.width : anchor.x
      card.y=anchor.edge.indexOf("top")>=0 ? anchor.y+anchor.height-d.height : anchor.y
      var p=Geometry.position({x:card.x,y:card.y,width:card.width,height:card.height},previews.layoutArea)
      card.x=p.x;card.y=p.y
      card.shapeAnchor=null
    }
    world.remove(card.key);world.add(card.key,card.x,card.y,card.width,card.height);card.registered=true
    world.freeze(card.key,blocked || config.floatingPreviewLock==="locked" || card.interactionBusy || card.resizeResumePending)
    save(card);scheduleLayout()
  }
  function resetShape(card,aspect) {
    if(!card || !card.canShortcutResize || !card.record || card.expandedTile || card.interactionBusy || card.resizeResumePending) return
    card.shapeAnchor={x:card.x,y:card.y,width:card.width,height:card.height,axis:"height",edge:"bottom",recordId:card.record.id,reset:!aspect}
    card.aspectOverride=aspect || 0
    save(card);requestShape(card,aspect || Geometry.aspect(card.record),"height",true);scheduleLayout()
  }
  function clearExpandedGeometry() {expandedObservedSizes={};expandedPendingSizes={}}
  function closeExpansion() {cancelBodyShortcut();pendingInteractionId="";expandedKey="";clearExpandedGeometry();selectedIndex=0;keyboardSelection=false;strip.contentY=0;scheduleRegions()}
  function selectTile(delta) {
    if(!expandedRecords.length) return
    selectedIndex=Geometry.clamp(selectedIndex+delta,0,expandedRecords.length-1);keyboardSelection=true
    var cell=expandedLayout.cells[expandedRecords[selectedIndex].id]
    if(cell) strip.contentY=Geometry.clamp(cell.y<strip.contentY ? cell.y : cell.y+cell.height>strip.contentY+strip.height ? cell.y+cell.height-strip.height : strip.contentY,0,Math.max(0,strip.contentHeight-strip.height))
  }
  function restoreSelected() {
    var record=expandedRecords[selectedIndex]
    if(!record) return
    var id=record.id;closeExpansion();stash.restorePreviewWindow(id,screenName)
  }
  function activate(card) {
    if(stash.groupClosing(card.group)) return
    if(card.group.windows.length>1) {
      if(expandedKey===card.group.key) {closeExpansion();return}
      clearExpandedGeometry();expandedKey=card.group.key
      selectedIndex=0;keyboardSelection=false;strip.contentY=0;scheduleRegions()
    } else {closeExpansion();stash.restorePreviewWindow(card.record.id,screenName)}
  }
  function stepPage(direction) {
    if(held || layout.pages<=1) return
    closeExpansion();page=Geometry.clamp(layout.page+direction,0,layout.pages-1)
    scheduleLayout()
  }
  function arrange() {
    if(!active || !captureAllowed) {
      cardList().forEach(function(card) {world.remove(card.key);card.registered=false})
      scheduleRegions();return
    }
    cardList().forEach(function(card) {
      var target=layout.cards[card.key]
      if(!target || !target.visible || card.retiring) {world.remove(card.key);card.registered=false;return}
      if(card.held || card.resizing) return
      var body=world.body(card.key)
      if(body && body.moving) return
      if(card.interactionBusy || card.resizeResumePending) {world.freeze(card.key,true);card.syncNativeInteraction();return}
      var changed=!body || Math.abs(body.width-target.width)>.05 || Math.abs(body.height-target.height)>.05
      card.aspectOverride=target.aspectOverride || 0
      card.width=target.width
      if(!card.registered) {
        card.x=target.x;card.y=target.y
        world.add(card.key,card.x,card.y,card.width,card.height)
        card.registered=true
      } else if(changed || !stash.positionPending(card.key)) {
        var x=target.x,y=target.y
        if(!body || Math.abs(body.x-x)>.05 || Math.abs(body.y-y)>.05 || changed) {
          world.remove(card.key)
          world.add(card.key,x,y,card.width,card.height)
        }
      }
      world.freeze(card.key,blocked || config.floatingPreviewLock==="locked" || expanded)
      applySavedShape(card)
    })
    scheduleRegions()
  }
  function details() {
    return {present:present,held:held,expanded:expanded,expandedKey:expandedKey,folded:folded.details(),
      cards:cardList().filter(function(card) {return card.visible && !card.retiring}).map(function(card) {return card.details()}),
      tiles:tileList().filter(function(tile) {return tile.inViewport}).map(function(tile) {return tile.details()}),
      viewportRect:{x:strip.x,y:strip.y,width:strip.width,height:strip.height},
      overflow:{enabled:layout.pages>1,page:layout.page,pages:layout.pages,capacity:layout.capacity,previousRect:rectOf(previous),nextRect:rectOf(next)},
      groupOverflow:{enabled:expandedLayout.overflow,contentHeight:strip.contentHeight,contentY:strip.contentY},
      world:world.details()}
  }
  function rectOf(item) {var p=item.mapToItem(coordinateRoot,0,0);return {x:p.x,y:p.y,width:item.width,height:item.height}}
  onLayoutChanged: {
    if(expandedKey && (!layout.cards["preview:"+expandedKey] || !layout.cards["preview:"+expandedKey].visible)) closeExpansion()
    scheduleLayout()
  }
  onActiveChanged: {if(!active) closeExpansion();scheduleLayout()}
  onGroupsChanged: {stageChanges();scheduleLayout()}
  onCaptureAllowedChanged: {if(!captureAllowed) closeExpansion();scheduleLayout()}
  onBlockedChanged: {if(blocked) {closeExpansion();cardList().forEach(function(card) {card.cancelInteraction()})};scheduleLayout()}
  onExpandedChanged: {expansionValidation.restart();scheduleRegions();scheduleLayout()}
  onInteractingChanged: {cancelBodyShortcut();scheduleLayout();sourceGeometryDelay.restart();scheduleRegions()}
  onExpandedRecordsChanged: {expansionValidation.restart();sourceGeometryDelay.restart();scheduleRegions()}
  onSavedPositionsChanged: {
    var next=Object.assign({},drafts)
    Object.keys(next).forEach(function(key) {if(JSON.stringify(next[key])===JSON.stringify(savedPositions[key])) delete next[key]})
    if(JSON.stringify(next)!==JSON.stringify(drafts)) drafts=next
    scheduleLayout()
  }
  Connections {
    target:previews.stash
    ignoreUnknownSignals:true
    function onPointerClicked(x,y,button) {
      if(!previews.expanded || !previews.monitor) return
      var px=x-previews.monitor.x,py=y-previews.monitor.y
      if(previews.expandedAnchor && Geometry.contains(previews.expandedAnchor,px,py)) return
      if(Geometry.contains({x:strip.x,y:strip.y,width:strip.width,height:strip.height},px,py)) return
      previews.closeExpansion()
    }
    function onPreviewContentPressed(monitorName,recordId) {
      if(!previews.allowOverlap || monitorName!==previews.screenName) return
      var group=previews.previewGroups.find(function(g) {return g.windows.some(function(w) {return w.id===recordId})})
      if(group) previews.raiseGroup(group.key)
    }
    function onSnapshotChanged() {previews.scheduleLayout()}
    function onPositionsReset() {
      previews.foldOrigins={};previews.drafts={};previews.pendingDrafts={}
      previews.page=0;previews.scheduleLayout()
    }
    function onPreviewInteractionRequestChanged() {previews.scheduleLayout()}
    function onPreviewInteractionPendingRequestChanged() {previews.scheduleLayout()}
  }
  Timer {id:interactionStart;interval:50;onTriggered:previews.startPendingInteraction()}
  Timer {id:regionDelay;interval:0;onTriggered:previews.updateRegions()}
  Timer {id:placementDelay;interval:0;onTriggered:previews.arrange()}
  Timer {id:sourceGeometryDelay;interval:0;onTriggered:previews.applySourceGeometry()}
  Timer {
    id:expansionValidation;interval:0
    onTriggered: {
      if(previews.expandedKey && previews.expandedRecords.length<=1) previews.closeExpansion()
      else previews.selectedIndex=Math.max(0,Math.min(previews.selectedIndex,previews.expandedRecords.length-1))
    }
  }
  StashCollection {
    id:collection
    sourceGroups:previews.active ? previews.previewGroups : []
    animations:previews.animations;animationSpeed:previews.animationSpeed
    onReconciled: {previews.scheduleLayout();sourceGeometryDelay.restart()}
  }
  StashDragWorld {
    id:world
    area:previews.layoutArea
    snapEdges:previews.config.floatingPlacement!=="free"
    physicsEnabled:previews.config.dragMotion!=="direct"
    allowOverlap:previews.allowOverlap
    animations:previews.animations;animationSpeed:previews.animationSpeed
    onMoved:function(key,x,y) {var card=previews.cardForKey(key);if(card && !card.retiring) {card.x=x;card.y=y}}
    onActivityChanged:function(key,held,moving) {
      var card=previews.cardForKey(key)
      if(card) {card.held=held;card.moving=moving;if(!held && !moving) card.shortcutMoving=false}
      if(!held && !moving) previews.scheduleLayout()
      previews.scheduleRegions()
    }
    onSettled:function(key,x,y) {
      var card=previews.cardForKey(key)
      if(card && !card.resizing && !card.retiring) {card.x=x;card.y=y;previews.save(card)}
    }
  }
  Repeater {
    id:cards
    model:collection
    delegate:StashPreviewCard {
      id:card
      required property string groupKey
      // Fractional ranks stay below the expanded grid, navigation and folded icons.
      z:previews.allowOverlap ? (interactionRequested ? 3 : retiring ? 0 : 1-previews.stacking.indexOf(groupKey)/(previews.stacking.length+1))
        : held || resizing ? 20 : hovered ? 10 : 0
      onRaiseRequested:previews.raiseGroup(groupKey)
      required retiring
      readonly property var target:previews.layout.cards[key] || null
      property bool registered:false
      property var resizeOrigin:null
      property bool snapped:false
      sourceResizeActive:resizing && !!resizeOrigin && (resizeOrigin.freeAspect || ["left","right","top","bottom"].indexOf(resizeOrigin.edge)>=0)
      property var shapeAnchor:null
      stash:previews.stash;config:previews.config;group:collection.dataByKey[groupKey] || ({key:groupKey,windows:[]})
      sourceSizes:previews.observedSizes
      coordinateRoot:previews.coordinateRoot;screenName:previews.screenName
      managementArea:previews.area
      captureAllowed:previews.captureAllowed && previews.active && !!target && target.visible
      interactive:previews.active && previews.captureAllowed && !previews.blocked && !previews.stash.groupClosing(group)
      visible:!!target && target.visible && previews.captureAllowed
      maximumHeight:previews.layoutArea.height
      folding:retiring && previews.isFoldedGroup(group)
      unfolding:previews.unfoldArrival(group)
      stageIconSize:folded.iconSize
      stageOrigin:unfolding ? folded.originFor(group.windows) : null
      width:280
      aspectOverride:target ? target.aspectOverride || 0 : 0
      // A re-stashed window starts at its desktop size. Reflow it before the
      // first capture so the old frame never flashes inside the saved shape.
      property string preparedId:""
      readonly property real openingAspect: {
        if(!record || record.id===preparedId || !target || typeof stash.requestPreviewAspect!=="function") return 0
        // All displays share one parked source. Prefer the shape saved on
        // the display where the window was minimized, whichever card loads first.
        if(record.monitorName && record.monitorName!==screenName) {
          const origin=stash.screenMonitor(record.monitorName)
          const positions=origin && stash.snapshot.positions[Model.staticDockMonitorKey(origin)]
          const saved=positions && Geometry.savedAspect(positions[key])
          if(saved) return saved
        }
        return target.aspectOverride || 0
      }
      readonly property int openingZoom:record && record.id!==preparedId && !record.previewResized && typeof stash.savedPreviewWidth==="function"
        ? stash.savedPreviewWidth(record) : 0
      deferCapture: (openingZoom>0 || (openingAspect>0 && !Geometry.sameAspect(record.size,[openingAspect,1])))
        && (!sourceGeometryState || sourceGeometryPending)
      // An unresponsive app may never acknowledge its resize. Keep the
      // passive preview available while geometryReady continues to guard input.
      Timer {
        interval:2500;running:card.deferCapture && card.captureAllowed && !card.retiring
        onTriggered:card.preparedId=card.record.id
      }
      onInputChanged:previews.scheduleRegions()
      onSourceAspectObserved:function(recordId,width,height) {
        preparedId=recordId
        previews.observeSource(recordId,width,height)
        previews.applySavedShape(card)
      }
      onSourceGeometryAccepted:function(state) {previews.acceptShape(card,state)}
      onProportionsResetRequested:previews.resetShape(card)
      onGeometryReleased:sourceGeometryDelay.restart()
      onResizeResumePendingChanged: {previews.scheduleLayout();previews.scheduleRegions();sourceGeometryDelay.restart()}
      onMovePressed: {previews.closeExpansion();world.press(key)}
      onMoveRequested:function(x,y) {previews.dragCard(card,x,y)}
      onMoveReleased:previews.releaseCard(card)
      onMoveCanceled:world.cancel(key,false)
      onResizePressed:function(corner) {
        previews.closeExpansion();world.remove(key);registered=false
        resizeOrigin={x:x,y:y,width:width,height:height,aspect:dimensions.aspect,custom:aspectOverride,edge:corner,
          freeAspect:resizeFreeAspect,axis:corner==="left" || corner==="right" ? "width" : "height",recordId:record ? record.id : ""}
        shapeAnchor=Object.assign({},resizeOrigin)
      }
      onResizeRequested:function(dx,dy,corner) {
        if(!resizeOrigin) return
        var reshape=resizeOrigin.freeAspect || ["left","right","top","bottom"].indexOf(corner)>=0
        var rect=Geometry.resize(resizeOrigin,geometryRecord,previews.layoutArea,dx,dy,corner,titleVisible,frameVisible,
          resizeOrigin.aspect,resizeOrigin.freeAspect,config.floatingPreviewSnap==="on" ? world.simulation.bodies : null)
        aspectOverride=reshape ? rect.aspect : resizeOrigin.custom
        width=rect.width;x=rect.x;y=rect.y
        if(resizeOrigin.freeAspect) shapeAnchor=Object.assign({},resizeOrigin,rect)
        if(reshape) previews.requestShape(card,rect.aspect,resizeOrigin.axis,false)
      }
      onResizeReleased: {
        if(!resizeOrigin) return
        var origin=resizeOrigin,reshape=origin.freeAspect || ["left","right","top","bottom"].indexOf(origin.edge)>=0
        resizeOrigin=null
        if(!record || origin.recordId!==record.id) {shapeAnchor=null;previews.scheduleLayout();return}
        world.add(key,x,y,width,height);registered=true
        world.freeze(key,previews.blocked || previews.config.floatingPreviewLock==="locked" || card.interactionBusy || card.resizeResumePending)
        if(reshape) previews.requestShape(card,aspectOverride,origin.axis,true)
        else shapeAnchor=null
        previews.save(card)
        previews.scheduleLayout()
      }
      onResizeCanceled: {
        resizeOrigin=null;shapeAnchor=null
        world.remove(key);world.add(key,x,y,width,height);registered=true
        world.freeze(key,previews.blocked || previews.config.floatingPreviewLock==="locked" || card.interactionBusy || card.resizeResumePending)
        previews.scheduleLayout()
      }
      onActivated:previews.activate(card)
      onFoldRequested:previews.foldCard(card)
      onContextRequested:function(x,y) {previews.closeExpansion();previews.stash.openContext(group,previews.screenName,Qt.point(x,y))}
      onCloseRequested: {previews.closeExpansion();previews.stash.closeGroup(group,previews.screenName)}
      onScrolled:function(delta) {if(delta) previews.stepPage(delta<0 ? 1 : -1)}
      Component.onCompleted:previews.scheduleLayout()
      Component.onDestruction: {world.remove(key);previews.scheduleRegions()}
    }
  }
  StashFoldedPreviews {
    id:folded
    stash:previews.stash;config:previews.config;groups:previews.foldedGroups
    savedPositions:previews.savedPositions;area:previews.area;monitor:previews.monitor
    coordinateRoot:previews.coordinateRoot;screenName:previews.screenName;origins:previews.foldOrigins
    recordIds:previews.groups.reduce(function(ids,group) {return ids.concat(group.windows.map(function(record) {return record.id}))},[])
    active:previews.active && previews.captureAllowed;blocked:previews.blocked
    onInputChanged:previews.scheduleRegions()
  }
  // Groups unfold as a wrapping grid, never a one-window carousel. The grid
  // scrolls only when its complete set cannot fit on this monitor.
  Flickable {
    id:strip
    x:previews.expandedLayout.x;y:previews.expandedLayout.y
    width:previews.expandedLayout.width;height:previews.expandedLayout.height
    contentWidth:width;contentHeight:previews.expandedLayout.contentHeight
    clip:true;visible:previews.expanded && previews.active && previews.captureAllowed
    interactive:previews.expandedLayout.overflow && !previews.interacting
    flickableDirection:Flickable.VerticalFlick;boundsBehavior:Flickable.StopAtBounds
    z:40
    onContentYChanged: {previews.scheduleRegions();previews.updateNativeInteractions()}
    Repeater {
      id:tiles
      model:previews.expanded ? previews.expandedRecords : []
      delegate:StashPreviewCard {
        id:tile
        required property var modelData
        readonly property var cell:previews.expandedLayout.cells[modelData.id] || ({x:0,y:0,width:1,height:1})
        readonly property bool inViewport:strip.visible && y+height>strip.contentY && y<strip.contentY+strip.height
        readonly property Region clippedRegion:Region {
          x:strip.x+tile.x;y:Math.max(strip.y,strip.y+tile.y-strip.contentY)
          width:tile.width;height:Math.max(0,Math.min(strip.y+strip.height,strip.y+tile.y-strip.contentY+tile.height)-y)
          onChanged:previews.scheduleRegions()
        }
        stash:previews.stash;config:previews.config;group:({key:"window:"+modelData.id,windows:[modelData]})
        sourceSizes:previews.expandedSourceSizes
        coordinateRoot:previews.coordinateRoot;screenName:previews.screenName
        managementArea:previews.area
        x:cell.x;y:cell.y;width:cell.width
        captureAllowed:previews.captureAllowed && inViewport
        interactive:previews.expanded && !previews.blocked && !previews.stash.pendingCloseIds[modelData.id]
        movable:false;resizable:false;expandedTile:true
        maximumHeight:previews.area.height
        interactionClipRect:({x:strip.x,y:strip.y,width:strip.width,height:strip.height,offset:strip.contentY})
        keyboardSelected:!!(previews.keyboardSelection && previews.expandedRecords[previews.selectedIndex] && previews.expandedRecords[previews.selectedIndex].id===modelData.id)
        onRaiseRequested:previews.raiseGroup(previews.expandedKey)
        onInputChanged:previews.scheduleRegions()
        onSourceAspectObserved:function(recordId,width,height) {previews.observeExpandedSource(recordId,width,height)}
        onGeometryReleased:sourceGeometryDelay.restart()
        onActivated: {var id=modelData.id;previews.closeExpansion();previews.stash.restorePreviewWindow(id,previews.screenName)}
        onFoldRequested:previews.foldCard(tile)
        onContextRequested:function(x,y) {previews.closeExpansion();previews.stash.openContext(group,previews.screenName,Qt.point(x,y))}
        onCloseRequested:previews.stash.closeWindows([modelData],previews.screenName)
        onScrolled:function(delta) {strip.contentY=Geometry.clamp(strip.contentY-delta/3,0,Math.max(0,strip.contentHeight-strip.height))}
      }
    }
  }
  Item {
    id:navigation
    x:previews.area.x+previews.area.width-width-8;y:previews.area.y+previews.area.height-height-2
    width:112;height:28
    z:35
    visible:previews.active && previews.captureAllowed && previews.layout.pages>1
    enabled:!previews.blocked
    StashActionButton {
      id:previous
      size:28;iconText:"‹";tooltipText:"Previous previews";foreground:previews.popupColors.text
      enabled:previews.layout.page>0
      animations:previews.animations;animationSpeed:previews.animationSpeed
      onClicked:previews.stepPage(-1)
    }
    Text {
      x:32;width:48;height:parent.height
      text:(previews.layout.page+1)+" / "+previews.layout.pages;textFormat:Text.PlainText
      color:previews.popupColors.text;font.family:previews.fonts.family;font.pixelSize:previews.fonts.caption
      horizontalAlignment:Text.AlignHCenter;verticalAlignment:Text.AlignVCenter
    }
    StashActionButton {
      id:next
      x:84;size:28;iconText:"›";tooltipText:"Next previews";foreground:previews.popupColors.text
      enabled:previews.layout.page<previews.layout.pages-1
      animations:previews.animations;animationSpeed:previews.animationSpeed
      onClicked:previews.stepPage(1)
    }
  }
  Region {id:navigationRegion;item:navigation;onChanged:previews.scheduleRegions()}
  Component.onCompleted:scheduleLayout()
}
