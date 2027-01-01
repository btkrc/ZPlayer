import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Popup {
    id: menu
    objectName:"favoriteMenu"
    required property var host
    property var items:[]
    property var links:({})
    property string path:""
    property int filterId:0
    readonly property int rowHeight:42
    property real belowY:0
    property real buttonTop:0
    readonly property real bottomEdge:host.height-bottomMargin
    readonly property real aboveY:Math.min(buttonTop-5,bottomEdge)
    readonly property real spaceBelow:bottomEdge-belowY
    // 列表底部的星标也共用此菜单。下方放不下且上方更宽裕时才向上展开。
    readonly property bool openAbove:implicitHeight>spaceBelow && aboveY-topMargin>spaceBelow
    onClosed:grip.cancelMove()
    readonly property string filterName:titleFor(filterId>0 ? items.find(f=>f.id===filterId) : {id:filterId})
    function titleFor(f) {
        if (!f) return ""
        if (f.id===0) return qsTranslate("ZPlayer","全部录像")
        if (f.id===-1) return qsTranslate("ZPlayer","全部收藏")
        return f.id===1 && f.name==="默认收藏" ? qsTranslate("ZPlayer","默认收藏") : f.name
    }
    function has(p) {return (links[p] || []).length>0}
    function contains(p,id) {return (links[p] || []).includes(id)}
    function matches(p) {return filterId===0 || (filterId===-1 ? has(p) : contains(p,filterId))}
    function countFor(id) {
        if (id===0) return host.allGames.length
        return host.allGames.filter(g=>id===-1 ? has(g.path) : contains(g.path,id)).length
    }
    function selectFolder(id) {
        filterId=id
        host.refilter()
        close()
    }
    function showAt(button,replay) {
        path=replay
        let pos=button.mapToItem(parent,0,0)
        x=Math.max(8,Math.min(parent.width-width-8,pos.x+button.width-width))
        belowY=pos.y+button.height+5
        buttonTop=pos.y
        open()
        rows.forceLayout()
        if (path || filterId<=0) rows.positionViewAtBeginning()
        else rows.positionViewAtIndex(rows.model.findIndex(f=>f.id===filterId),ListView.Contain)
    }
    function edit(action,folder) {
        editor.action=action
        editor.folder=folder || {id:0,name:""}
        nameInput.text=titleFor(folder)
        editor.open()
    }
    Connections {
        target:backend
        function onCollectionsChanged(data,members) {
            grip.cancelMove()
            let offset=rows.contentY-rows.originY
            menu.items=data
            menu.links=members
            if (menu.visible) {
                rows.forceLayout()
                rows.contentY=rows.originY+Math.max(0,Math.min(offset,rows.contentHeight-rows.height))
            }
            if (menu.filterId!==0) {
                if (menu.filterId>0 && !data.some(f=>f.id===menu.filterId)) {
                    menu.filterId=0
                    menu.close()
                }
                menu.host.refilter()
            }
        }
    }
    width:path?304:344
    height:Math.min(implicitHeight,openAbove ? aboveY-topMargin : spaceBelow)
    y:openAbove ? aboveY-height : belowY
    margins:8;padding:12;focus:true
    background:Rectangle {color:"#101939";border.color:"#728fea";radius:4}
    contentItem:ColumnLayout {
        spacing:8
        Text {visible:!!menu.path;text:qsTranslate("ZPlayer","管理收藏");color:"#9bdfff";font.pixelSize:15;font.bold:true}
        ListView {
            id:rows;clip:true;Layout.fillWidth:true;Layout.fillHeight:true
            Layout.minimumHeight:0;Layout.preferredHeight:count*menu.rowHeight
            objectName:"favoriteRows"
            model:menu.path ? menu.items : [{id:-1}].concat(menu.items)
            ScrollBar.vertical:ScrollBar {width:6}
            // 手柄的鼠标捕获区固定在视口，自动滚动时不依赖被回收的行。
            MouseArea {
                id:grip;parent:rows;z:3
                visible:!menu.path && menu.items.length>1
                width:24;height:rows.height;hoverEnabled:true;preventStealing:true
                property int sourceId:0
                property real startY:0
                property bool moving:false
                readonly property real offset:rows.contentY-rows.originY
                readonly property int hoveredIndex:containsMouse ? Math.floor((mouseY+offset)/menu.rowHeight) : -1
                readonly property int boundary:Math.max(1,Math.min(rows.count,Math.round((mouseY+offset)/menu.rowHeight)))
                cursorShape:moving?Qt.ClosedHandCursor:hoveredIndex>0?Qt.OpenHandCursor:Qt.ArrowCursor
                ToolTip.visible:hoveredIndex>0 && !pressed
                ToolTip.delay:500
                ToolTip.text:qsTranslate("ZPlayer","拖动调整收藏夹顺序")
                function cancelMove() {moving=false;sourceId=0}
                onPressed:mouse=>{
                    const index=Math.floor((mouse.y+offset)/menu.rowHeight)
                    if(index<1 || index>=rows.count){mouse.accepted=false;return}
                    sourceId=rows.model[index].id
                    startY=mouse.y
                }
                onPositionChanged:mouse=>{
                    if(pressed && sourceId && Math.abs(mouse.y-startY)>=Qt.styleHints.startDragDistance)
                        moving=true
                }
                onCanceled:cancelMove()
                onReleased:mouse=>{
                    const from=rows.model.findIndex(f=>f.id===sourceId)
                    if(moving && from>0 && boundary!==from && boundary!==from+1
                            && mouse.x>=0 && mouse.x<rows.width && mouse.y>=0 && mouse.y<=height)
                        backend.moveCollection(sourceId,boundary===rows.count?0:rows.model[boundary].id)
                    cancelMove()
                }
                Timer {
                    interval:30;repeat:true
                    running:grip.moving && (grip.mouseY<24 || grip.mouseY>rows.height-24)
                    onTriggered:rows.contentY=rows.originY+Math.max(0,Math.min(rows.contentHeight-rows.height,
                        grip.offset+(grip.mouseY<24?-8:8)))
                }
                Rectangle {
                    visible:grip.moving
                    width:rows.width-8;height:3;radius:1;color:"#75efff"
                    y:Math.max(0,Math.min(rows.height-height,grip.boundary*menu.rowHeight-grip.offset-height/2))
                }
            }
            delegate:RowLayout {
                id:row
                required property var modelData
                readonly property int folderId:modelData.id
                width:rows.width-8;height:menu.rowHeight;spacing:5
                Item {
                    visible:grip.visible && row.folderId>0
                    implicitWidth:grip.width;implicitHeight:30
                    Grid {
                        anchors.centerIn:parent;columns:2;spacing:3
                        Repeater {
                            model:6
                            Rectangle {width:3;height:3;radius:1.5;color:grip.sourceId===row.folderId?"#75efff":"#88a6d8"}
                        }
                    }
                }
                CheckBox {
                    id:check;visible:!!menu.path
                    palette.base:"#243978";palette.text:"#99eaff";palette.mid:"#648fcb"
                    checked:menu.contains(menu.path,row.folderId)
                    nextCheckState:function(){return check.checkState}
                    onClicked:row.toggle()
                    Accessible.name:menu.titleFor(row.modelData)
                }
                function toggle() {
                    backend.editCollection(menu.contains(menu.path,folderId)?"remove":"add",folderId,"",menu.path)
                }
                ItemDelegate {
                    id:entry;Layout.fillWidth:true;Layout.minimumWidth:0;implicitHeight:36
                    objectName:"favoriteEntry"+row.folderId
                    Accessible.name:menu.titleFor(row.modelData)
                    Accessible.selected:highlighted
                    highlighted:!menu.path && menu.filterId===row.folderId
                    background:Rectangle {radius:3;color:grip.moving && grip.sourceId===row.folderId?"#265481":entry.hovered?"#314785":entry.highlighted?"#243978":"transparent"}
                    contentItem:RowLayout {
                        Item {
                            visible:!menu.path;implicitWidth:18;implicitHeight:18
                            Canvas {
                                anchors.fill:parent;visible:entry.highlighted
                                onVisibleChanged:if(visible)requestPaint()
                                onPaint:{
                                    const ctx=getContext("2d")
                                    ctx.reset();ctx.strokeStyle="#86efff";ctx.lineWidth=2
                                    ctx.beginPath();ctx.moveTo(2,9);ctx.lineTo(7,14);ctx.lineTo(16,4);ctx.stroke()
                                }
                            }
                        }
                        Text {Layout.fillWidth:true;Layout.minimumWidth:0;elide:Text.ElideRight;textFormat:Text.PlainText
                            renderType:Text.NativeRendering;text:menu.titleFor(row.modelData);color:entry.highlighted?"#affaff":"#e2efff";font.pixelSize:14}
                        Text {Layout.rightMargin:row.folderId<=0?70:0;text:menu.countFor(row.folderId);color:"#99c9ff";font.pixelSize:13}
                    }
                    ToolTip.visible:hovered
                    ToolTip.text:menu.titleFor(row.modelData)
                    onClicked:if(menu.path) row.toggle();else menu.selectFolder(row.folderId)
                }
                FavoriteAction {visible:!menu.path && row.folderId>0;glyph:"edit";text:qsTranslate("ZPlayer","重命名");onClicked:menu.edit("rename",row.modelData)}
                FavoriteAction {visible:!menu.path && row.folderId>0;glyph:"delete";text:qsTranslate("ZPlayer","删除");onClicked:menu.edit("delete",row.modelData)}
            }
        }
        ActionBox {Layout.fillWidth:true;text:qsTranslate("ZPlayer","新建收藏夹");onClicked:menu.edit("create")}
    }
    Popup {
        id:editor;parent:Overlay.overlay;anchors.centerIn:parent
        property string action
        property var folder:({})
        readonly property bool deleting:action==="delete"
        width:400;modal:true;focus:true;padding:20
        background:Rectangle {color:"#101939";border.color:"#728fea";radius:4}
        onOpened:if(!deleting){nameInput.forceActiveFocus();nameInput.selectAll()}
        function submit() {
            if(!deleting && !nameInput.text.trim()) return
            backend.editCollection(action,folder.id,nameInput.text,menu.path)
            close()
        }
        contentItem:ColumnLayout {
            spacing:15
            Text {color:"white";font.pixelSize:18;text:editor.deleting?qsTranslate("ZPlayer","删除收藏夹"):editor.action==="create"?qsTranslate("ZPlayer","新建收藏夹"):qsTranslate("ZPlayer","重命名")}
            Text {visible:editor.deleting;Layout.fillWidth:true;textFormat:Text.PlainText;wrapMode:Text.Wrap;color:"#c0d8ff"
                text:qsTranslate("ZPlayer","删除“%1”？仅解除该收藏夹内的关联，录像文件不受影响。").arg(menu.titleFor(editor.folder))}
            TextField {
                id:nameInput;visible:!editor.deleting;Layout.fillWidth:true;maximumLength:40
                color:"white";placeholderText:qsTranslate("ZPlayer","收藏夹名称");placeholderTextColor:"#8b9ec5"
                background:Rectangle {color:"#090e28";border.color:"#6cceff";radius:2}
                onAccepted:editor.submit()
            }
            RowLayout {
                Item {Layout.fillWidth:true}
                ActionBox {text:qsTranslate("ZPlayer","取消");onClicked:editor.close()}
                ActionBox {text:editor.deleting?qsTranslate("ZPlayer","删除"):qsTranslate("ZPlayer","保存")
                    accent:true;enabled:editor.deleting || !!nameInput.text.trim();onClicked:editor.submit()}
            }
        }
    }
}
