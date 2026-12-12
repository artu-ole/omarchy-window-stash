.pragma library

// Thumbnail geometry is independent of the client window's real geometry.
// All coordinates are logical pixels in one monitor's usable area.
function finite(value, fallback) { value=Number(value);return isFinite(value) ? value : fallback }
function clamp(value, low, high) { return Math.max(low,Math.min(high,value)) }
function rectangle(value) {
  value=value || {}
  return {x:finite(value.x,0),y:finite(value.y,0),width:Math.max(1,finite(value.width,1)),height:Math.max(1,finite(value.height,1))}
}
function aspect(record) {
  var size=record && record.size
  return size && finite(size[0],0)>0 && finite(size[1],0)>0 ? clamp(Number(size[0])/Number(size[1]),.02,50) : 1.6
}
function customAspect(value) {
  value=Number(value)
  return isFinite(value) && value>=.02 && value<=50 ? value : 0
}
function savedAspect(point) {return point && point.length>=4 ? customAspect(point[3]) : 0}
function validSourceSize(size) {return !!size && finite(size[0],0)>0 && finite(size[1],0)>0}
function sameAspect(first, second) {
  if(!validSourceSize(first) || !validSourceSize(second)) return false
  var a=Number(first[0])/Number(first[1]),b=Number(second[0])/Number(second[1])
  return Math.abs(a-b)<=Math.max(a,b)*.0001
}
function geometryRecord(record, sizes) {
  var size=record && sizes && sizes[record.id]
  return validSourceSize(size) ? Object.assign({},record,{size:[size[0],size[1]]}) : record
}
function geometryGroups(groups, sizes) {
  return groups.map(function(group) {return Object.assign({},group,{windows:group.windows.map(function(record) {return geometryRecord(record,sizes)})})})
}
function chrome(titles, frame) { return {header:titles ? 32 : 0,inset:frame ? 2 : 0} }
function dimensions(requested, record, area, titles, frame, aspectOverride) {
  area=rectangle(area)
  var chosen=customAspect(aspectOverride),c=chrome(titles,frame),ratio=chosen || aspect(record)
  c.header=Math.min(c.header,Math.max(0,area.height-1))
  c.inset=Math.min(c.inset,Math.max(0,(area.width-1)/2),Math.max(0,(area.height-c.header-1)/2))
  var maximum=Math.max(1,Math.min(area.width,(area.height-c.header-c.inset*2)*ratio+c.inset*2))
  var minimum=Math.min(120,maximum)
  var width=clamp(finite(requested,280),minimum,maximum)
  return {width:width,height:(width-c.inset*2)/ratio+c.header+c.inset*2,header:c.header,inset:c.inset,aspect:ratio,aspectOverride:chosen,minimum:minimum,maximum:maximum}
}
function position(rect, area) {
  area=rectangle(area)
  return {x:clamp(finite(rect.x,area.x),area.x,area.x+area.width-rect.width),
    y:clamp(finite(rect.y,area.y),area.y,area.y+area.height-rect.height)}
}
// The drag world already contains just the visible cards on this output.
// Measure from the raw pointer target on every motion so leaving the small
// attraction zone releases the edge immediately. Use the same gap as placement.
function snapOffset(rect, key, bodies, edge) {
  var x=null,y=null
  function closer(best,delta) {
    return Math.abs(delta)<=10 && (best===null || Math.abs(delta)<Math.abs(best)) ? delta : best
  }
  function axis(best,start,size,other,length,low,high) {
    if(!edge || low) {
      best=closer(best,other-start)
      best=closer(best,Math.ceil(other+length+8)-start)
    }
    if(!edge || high) {
      best=closer(best,other+length-start-size)
      best=closer(best,Math.floor(other-8)-start-size)
    }
    if(edge && (low || high)) best=closer(best,low ? size-length : length-size)
    return best
  }
  for(var name in bodies) {
    var peer=bodies[name]
    if(name===key || peer.moving || peer.held) continue
    if(rect.x>peer.x+peer.width+32 || peer.x>rect.x+rect.width+32
        || rect.y>peer.y+peer.height+32 || peer.y>rect.y+rect.height+32) continue
    x=axis(x,rect.x,rect.width,peer.x,peer.width,edge && edge.includes("left"),edge && edge.includes("right"))
    y=axis(y,rect.y,rect.height,peer.y,peer.height,edge && edge.includes("top"),edge && edge.includes("bottom"))
  }
  return {x:x,y:y}
}
function resize(rect, record, area, dx, dy, corner, titles, frame, aspectOverride, freeAspect, peers) {
  var result=resizeBounds(rect,record,area,dx,dy,corner,titles,frame,aspectOverride,freeAspect)
  if(!peers) return result
  var offset=snapOffset(result,"",peers,corner)
  if(offset.x===null && offset.y===null) return result
  var x=(result.width-rect.width)*(corner.includes("left") ? -1 : 1)+(offset.x || 0)
  var y=(result.height-rect.height)*(corner.includes("top") ? -1 : 1)+(offset.y || 0)
  // A proportional corner has only one degree of freedom.
  if(!freeAspect && corner.includes("-")) {
    if(offset.y===null || (offset.x!==null && Math.abs(offset.x)<=Math.abs(offset.y))) y=0
    else x=0
  }
  return resizeBounds(rect,record,area,x,y,corner,titles,frame,aspectOverride,freeAspect)
}
function resizeBounds(rect, record, area, dx, dy, corner, titles, frame, aspectOverride, freeAspect) {
  area=rectangle(area)
  if(corner==="left" || corner==="right" || corner==="top" || corner==="bottom")
    return reshape(rect,area,dx,dy,corner,titles,frame)
  if(freeAspect) return reshapeCorner(rect,area,dx,dy,corner,titles,frame)
  var sx=corner.indexOf("left")>=0 ? -1 : 1,sy=corner.indexOf("top")>=0 ? -1 : 1
  var ratio=customAspect(aspectOverride) || aspect(record),anchorX=sx<0 ? rect.x+rect.width : rect.x,anchorY=sy<0 ? rect.y+rect.height : rect.y
  var widthDelta=Math.abs(dx)>=Math.abs(dy)*ratio ? sx*dx : sy*dy*ratio
  var available={x:0,y:0,width:sx<0 ? anchorX-area.x : area.x+area.width-anchorX,
    height:sy<0 ? anchorY-area.y : area.y+area.height-anchorY}
  var d=dimensions(rect.width+widthDelta,record,available,titles,frame,aspectOverride)
  var result={x:sx<0 ? anchorX-d.width : anchorX,y:sy<0 ? anchorY-d.height : anchorY,width:d.width,height:d.height,aspect:ratio}
  var point=position(result,area);result.x=point.x;result.y=point.y
  return result
}
function reshapeCorner(rect, area, dx, dy, corner, titles, frame) {
  area=rectangle(area)
  var left=corner.indexOf("left")>=0,top=corner.indexOf("top")>=0
  var anchorX=left ? rect.x+rect.width : rect.x,anchorY=top ? rect.y+rect.height : rect.y
  var maxWidth=Math.max(1,left ? anchorX-area.x : area.x+area.width-anchorX)
  var maxHeight=Math.max(1,top ? anchorY-area.y : area.y+area.height-anchorY)
  var c=chrome(titles,frame)
  c.header=Math.min(c.header,Math.max(0,Math.min(rect.height,maxHeight)-1))
  c.inset=Math.min(c.inset,Math.max(0,(Math.min(rect.width,maxWidth)-1)/2),Math.max(0,(Math.min(rect.height,maxHeight)-c.header-1)/2))
  var decoration=c.header+c.inset*2,minWidth=Math.min(120,rect.width,maxWidth),minHeight=Math.min(80,rect.height,maxHeight)
  // Limit the two independent dimensions to the supported content aspect
  // range before deriving the ratio used by card sizing and native reflow.
  minWidth=Math.max(minWidth,Math.max(1,minHeight-decoration)*.02+c.inset*2)
  maxWidth=Math.min(maxWidth,Math.max(1,maxHeight-decoration)*50+c.inset*2)
  var width=clamp(rect.width+(left ? -dx : dx),minWidth,maxWidth)
  minHeight=Math.max(minHeight,(width-c.inset*2)/50+decoration)
  maxHeight=Math.min(maxHeight,(width-c.inset*2)/.02+decoration)
  var height=clamp(rect.height+(top ? -dy : dy),minHeight,maxHeight)
  return {x:left ? anchorX-width : anchorX,y:top ? anchorY-height : anchorY,width:width,height:height,
    aspect:clamp((width-c.inset*2)/Math.max(1,height-decoration),.02,50)}
}
function reshape(rect, area, dx, dy, edge, titles, frame) {
  area=rectangle(area)
  var c=chrome(titles,frame),result={x:rect.x,y:rect.y,width:rect.width,height:rect.height}
  c.header=Math.min(c.header,Math.max(0,rect.height-1))
  c.inset=Math.min(c.inset,Math.max(0,(rect.width-1)/2),Math.max(0,(rect.height-c.header-1)/2))
  if(edge==="left" || edge==="right") {
    var left=edge==="left",anchor=left ? rect.x+rect.width : rect.x
    var maximum=Math.max(1,left ? anchor-area.x : area.x+area.width-anchor)
    var contentHeight=Math.max(1,rect.height-c.header-c.inset*2)
    maximum=Math.min(maximum,contentHeight*50+c.inset*2)
    var minimum=Math.min(maximum,Math.max(Math.min(120,rect.width,maximum),contentHeight*.02+c.inset*2))
    result.width=clamp(rect.width+(left ? -dx : dx),minimum,maximum)
    result.x=left ? anchor-result.width : anchor
  } else {
    var top=edge==="top",anchorY=top ? rect.y+rect.height : rect.y
    var maximumHeight=Math.max(1,top ? anchorY-area.y : area.y+area.height-anchorY)
    var contentWidth=Math.max(1,rect.width-c.inset*2),decoration=c.header+c.inset*2
    maximumHeight=Math.min(maximumHeight,contentWidth/.02+decoration)
    var minimumHeight=Math.min(maximumHeight,Math.max(Math.min(80,rect.height,maximumHeight),contentWidth/50+decoration))
    result.height=clamp(rect.height+(top ? -dy : dy),minimumHeight,maximumHeight)
    result.y=top ? anchorY-result.height : anchorY
  }
  result.aspect=clamp((result.width-c.inset*2)/Math.max(1,result.height-c.header-c.inset*2),.02,50)
  return result
}
function contains(rect, x, y) { return !!rect && x>=rect.x && y>=rect.y && x<=rect.x+rect.width && y<=rect.y+rect.height }
function intersects(a,b) { return a.x<b.x+b.width && a.x+a.width>b.x && a.y<b.y+b.height && a.y+a.height>b.y }
function placement(preferred, dimensions, occupied, area, candidates, edges) {
  var probe={x:preferred.x,y:preferred.y,width:dimensions.width,height:dimensions.height}
  var mx=Math.min(8,Math.max(0,(area.width-dimensions.width)/2)),my=Math.min(8,Math.max(0,(area.height-dimensions.height)/2))
  var left=area.x+mx,right=area.x+area.width-mx-dimensions.width,top=area.y+my,bottom=area.y+area.height-my-dimensions.height
  function bounded(point) {
    var result={x:clamp(point.x,left,right),y:clamp(point.y,top,bottom)}
    if(!edges) return result
    var choices=[{x:right,y:result.y},{x:left,y:result.y},{x:result.x,y:top},{x:result.x,y:bottom}]
    choices.sort(function(a,b) {return Math.pow(a.x-result.x,2)+Math.pow(a.y-result.y,2)-Math.pow(b.x-result.x,2)-Math.pow(b.y-result.y,2)})
    return choices[0]
  }
  function free(point) {
    probe.x=point.x;probe.y=point.y
    return !occupied.some(function(rect) {
      return probe.x<rect.x+rect.width+8 && probe.x+probe.width+8>rect.x && probe.y<rect.y+rect.height+8 && probe.y+probe.height+8>rect.y
    })
  }
  preferred=bounded(preferred)
  if(free(preferred)) return preferred
  var choices=candidates.slice(),xs=[preferred.x,area.x,area.x+area.width-dimensions.width],ys=[preferred.y,area.y,area.y+area.height-dimensions.height]
  occupied.forEach(function(rect) {xs.push(rect.x-dimensions.width-8,rect.x+rect.width+8);ys.push(rect.y-dimensions.height-8,rect.y+rect.height+8)})
  xs.forEach(function(x) {ys.forEach(function(y) {choices.push(position({x:x,y:y,width:dimensions.width,height:dimensions.height},area))})})
  choices=choices.map(bounded)
  choices.sort(function(a,b) {return Math.pow(a.x-preferred.x,2)+Math.pow(a.y-preferred.y,2)-Math.pow(b.x-preferred.x,2)-Math.pow(b.y-preferred.y,2)})
  for(var i=0;i<choices.length;i++) if(free(choices[i])) return choices[i]
  return null
}
function slots(area, width, height, edges, needPositions) {
  area=rectangle(area)
  var margin=Math.min(8,Math.max(0,(area.width-width)/2),Math.max(0,(area.height-height)/2)),gap=8
  var columns=Math.max(1,Math.floor((area.width-margin*2+gap)/(width+gap))),rows=Math.max(1,Math.floor((area.height-margin*2+gap)/(height+gap)))
  // With no cards the nominal cell is 1×1. Keep the reported capacity
  // without allocating thousands of unused coordinates on every output.
  if (!needPositions) return {positions:[],capacity:edges && columns>2 ? 2*rows+(columns-2)*Math.min(2,rows) : columns*rows}
  var left=area.x+margin,right=area.x+area.width-margin-width,top=area.y+margin,bottom=area.y+area.height-margin-height
  var ys=[];for(var row=0;row<rows;row++) ys.push(rows===1 ? (top+bottom)/2 : top+(bottom-top)*row/(rows-1))
  ys.sort(function(a,b) { return Math.abs(a-(top+bottom)/2)-Math.abs(b-(top+bottom)/2) })
  var result=[]
  for(var column=0;column<columns;column++) {
    if(edges && column>0 && column<columns-1) continue
    var x=columns===1 ? right : right-(right-left)*column/(columns-1)
    ys.forEach(function(y) { result.push({x:x,y:y}) })
  }
  if(edges && columns>2) for(var c=1;c<columns-1;c++) {
    var px=right-(right-left)*c/(columns-1)
    result.push({x:px,y:top});if(rows>1) result.push({x:px,y:bottom})
  }
  return {positions:result,capacity:result.length}
}
function layout(groups, saved, drafts, area, options) {
  options=options || {};area=rectangle(area);saved=saved || {};drafts=drafts || {}
  var titles=options.titles===true,frame=options.frame===true,scale=finite(options.scale,100),sizes={},width=1,height=1
  groups.forEach(function(group) {
    var key="preview:"+group.key,value=drafts[key] || saved[key]
    var requested=options.sizing==="preset" ? 280*scale/100 : value && value.length>=3 ? finite(value[2],280) : 280
    var d=dimensions(requested,group.windows[0],area,titles,frame,savedAspect(value))
    sizes[key]=d;width=Math.max(width,d.width);height=Math.max(height,d.height)
  })
  var grid=slots(area,width,height,options.edges!==false,groups.length>0),available=grid.positions,capacity=grid.capacity,packed=[[]],result={}
  // Honour existing placements before assigning slots to new cards. An
  // arbitrarily placed saved card can consume several regular grid slots;
  // add an overflow page rather than overlap an inaccessible thumbnail.
  var order=groups.map(function(group,index) {
    var key="preview:"+group.key,value=drafts[key] || saved[key]
    return {group:group,index:index,saved:!!value && Number.isFinite(value[0]) && Number.isFinite(value[1])}
  })
  order.sort(function(a,b) {return Number(b.saved)-Number(a.saved) || a.index-b.index})
  order.forEach(function(entry) {
    var group=entry.group,key="preview:"+group.key,d=sizes[key],value=drafts[key] || saved[key],slot=available[entry.index%capacity]
    var preferred=position({x:entry.saved ? value[0] : slot.x,y:entry.saved ? value[1] : slot.y,width:d.width,height:d.height},area),p=null,pageIndex=0
    for(;pageIndex<packed.length;pageIndex++) {
      if(options.overlap!==true && packed[pageIndex].length>=capacity) continue
      // Only a user-positioned card may cover another. A new card still
      // finds a visible free slot, or gets its own page if none fits.
      var occupied=options.overlap===true && entry.saved ? [] : packed[pageIndex]
      p=placement(preferred,d,occupied,area,available,options.edges!==false);if(p) break
    }
    if(!p) {packed.push([]);pageIndex=packed.length-1;p=placement(preferred,d,[],area,available,options.edges!==false)}
    var rect={x:p.x,y:p.y,width:d.width,height:d.height,aspectOverride:d.aspectOverride,page:pageIndex,index:entry.index}
    packed[pageIndex].push(rect);result[key]=rect
  })
  var pages=Math.max(1,packed.length),page=clamp(Math.floor(finite(options.page,0)),0,pages-1)
  Object.keys(result).forEach(function(key) {result[key].visible=result[key].page===page})
  return {cards:result,capacity:capacity,pages:pages,page:page}
}
function groupGrid(records, anchor, area, titles, frame, requestedWidth) {
  area=rectangle(area)
  var gap=8,width=Math.min(finite(requestedWidth,280),area.width),columns=Math.max(1,Math.min(records.length,Math.floor((area.width+gap)/(Math.min(width,160)+gap))))
  width=Math.min(width,(area.width-gap*(columns-1))/columns)
  var rowY=0,rowHeight=0,cells={}
  records.forEach(function(record,index) {
    if(index>0 && index%columns===0) {rowY+=rowHeight+gap;rowHeight=0}
    var d=dimensions(width,record,area,titles,frame)
    cells[record.id]={x:(index%columns)*(width+gap),y:rowY,width:d.width,height:d.height}
    rowHeight=Math.max(rowHeight,d.height)
  })
  var contentHeight=rowY+rowHeight,totalWidth=columns*width+Math.max(0,columns-1)*gap
  var height=Math.min(area.height,contentHeight),x=anchor.x-totalWidth-gap
  if(x<area.x) x=anchor.x+anchor.width+gap
  var p=position({x:x,y:anchor.y,width:totalWidth,height:height},area)
  return {x:p.x,y:p.y,width:totalWidth,height:height,contentHeight:contentHeight,columns:columns,cells:cells,overflow:contentHeight>height+.01}
}
