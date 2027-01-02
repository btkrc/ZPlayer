import QtQuick
import QtQuick.Layouts
import QtQuick.Controls
import QtQuick.Dialogs

ApplicationWindow {
    id: win
    visible:true; width:Math.min(1480,Screen.desktopAvailableWidth*.94);height:Math.min(910,Screen.desktopAvailableHeight*.93)
    minimumWidth:1080; minimumHeight:710
    title:qsTranslate("ZPlayer","ZPlayer    风暴英雄录像馆")
    color:"#070b23"
    function label(value) {
        return backend.localized(value || "", backend.language)
    }
    property var allGames:[]
    property var versions:[]
    property int countGames:allGames.length
    property int countVersions:versions.length
    property var current:({})
    readonly property string selectedPath:current.path || ""
    property string restorePath:""
    property bool changing:false
    property var selectedVersion:({})
    property int parseDone:0
    property int parseTotal:0
    property bool english:backend.language==="en"
    function mapName(g) {return (english?g.titleEn:g.titleZh)||g.title||""}
    function heroName(p) {return (english?p.heroEn:p.heroZh)||p.hero||""}
    property var player:({})
    property bool versionPage:false
    FavoriteMenu {id:folders;host:win}
    property bool onlyReady:false
    property bool checkingClients:false
    property bool busy:false
    property bool desc:true
    property string directory:""
    property string message:qsTranslate("ZPlayer","正在读取本地录像…")
    property var filtered:[]
    property string op:""
    property string token:""
    property string body:""
    property var mapArchive:({})
    property var clientJobs:({})
    property var activeJob:Object.values(clientJobs).find(j=>j.running)||null
    function durationLabel(seconds) {
        return Math.floor(seconds/60)+qsTranslate("ZPlayer"," 分 ")+(seconds%60)+qsTranslate("ZPlayer"," 秒")
    }
    function jobLabel(job) {
        return job ? job.build+"   "+label(job.phase)+"   "+job.percent+"%   "+durationLabel(job.elapsed) : ""
    }
    property bool unionBusy:false
    property string unionStatus:""
    function filterVersion(b) {
        search.text=b;folders.filterId=0;onlyReady=false;refilter();versionPage=false
    }
    function pick(g) {
        current=g || {}
        note.text=current.note || ""
    }
    function matchesTerm(game, term) {
        if (game.query.includes(term)) return true
        if (term !== "古加尔" && term !== "cho'gall") return false
        const players = game.players || []
        return players.some(cho => cho.code === "Cho" && (cho.side === 0 || cho.side === 1)
            && players.some(gall => gall.code === "Gall" && gall.side === cho.side))
    }
    function refilter() { applyFilter(false) }
    function applyFilter(freshData, keepView=false) {
        let terms=search.text.trim().toLowerCase().split(/\s+/)
        let key=["date","duration","build"][sort.currentIndex] || "date"
        let f=allGames.filter(g=>folders.matches(g.path) && (!onlyReady || g.ready) && terms.every(t=>matchesTerm(g,t)))
        f.sort((a,b)=>((a[key]||0)>(b[key]||0)?1:(a[key]||0)<(b[key]||0)?-1:0)*(desc?-1:1))
        // 后台重扫可能只更新同一路径的版本状态或备注，不能按路径跳过这类刷新。
        if(!freshData && f.length===filtered.length && f.every((g,i)=>g.path===filtered[i].path))return
        let savedPath=current.path
        let i=f.findIndex(g=>g.path===savedPath)
        if(i<0)i=f.length?0:-1
        changing=true
        // ListView 只管理行位置，数据由 filtered 提供，排序不重置模型。
        const delta=f.length-positions.count
        if(delta<0)positions.remove(f.length,-delta)
        if(delta>0)positions.append(Array(delta).fill({slot:true}))
        filtered=f
        // 先提交行数变化再判断可见范围，避免依据上一轮的行位置滚动。
        if(delta)list.forceLayout()
        if(list.currentIndex!==i)list.currentIndex=i
        // 首次核对完成时只更新状态，保留编辑框（含光标）和用户已经滚到的位置。
        const sameSelection=keepView && savedPath && f[i] && f[i].path===savedPath
        if(sameSelection)current=f[i]
        else if(freshData || !savedPath || !f[i] || f[i].path!==savedPath)pick(f[i])
        if(i>=0 && !sameSelection){
            const item=list.itemAtIndex(i)
            if(!item || item.y<list.contentY || item.y+item.height>list.contentY+list.height)
                list.positionViewAtIndex(i,ListView.Contain)
        }
        changing=false
    }
    function showVersion(b) {
        selectedVersion=versions.find(v=>v.build===String(b)) || versions[0] || {}
        versionPage=true
    }
    Timer {id:playThrottle;interval:1000;repeat:false}
    function play(g) {
        if(!g || g.error || checkingClients || playThrottle.running)return
        playThrottle.start()
        if (busy || activeJob) {
            ask(qsTranslate("ZPlayer","暂时无法播放"),activeJob && activeJob.action==="play"
                ? qsTranslate("ZPlayer","风暴英雄正在启动、切换版本或运行中，请先退出游戏并稍候。")
                : qsTranslate("ZPlayer","请等待当前任务结束后再播放。"),"","")
            return
        }
        if(g.canLaunch) {
            backend.play(g.path)
            if(!g.installed)showVersion(g.build)
        }
        else showVersion(g.build)
    }
    function ask(t,s,o,b) {prompt.title=label(t);body=s;op=o;token=b;prompt.open()}
    Connections {
        target:backend
        function onLibraryReady(games,vs,folder,suggested) {
            checkingClients=true
            allGames=games;versions=vs;directory=folder
            selectedVersion=vs[0]||{}
            current=(restorePath && games.find(g=>g.path===restorePath))
                || games.find(g=>g.path===suggested) || {}
            restorePath=""
            message="核对本地"
            applyFilter(true)
        }
        function onLoaded(games,vs,folder) {
            const keepView=checkingClients
            const build=checkingClients && !versionPage ? "" : selectedVersion.build
            checkingClients=false
            allGames=games;versions=vs;directory=folder
            selectedVersion=vs.find(v=>v.build===build)||vs.find(v=>v.ready)||vs.find(v=>v.installed)||vs[0]||{}
            if(!current.path) current=(restorePath && games.find(g=>g.path===restorePath))
                || games.find(g=>g.installed && g.title==="天空殿") || games.find(g=>g.installed) || {}
            restorePath=""
            applyFilter(true,keepView)
        }
        function onParsing(done,total) {win.parseDone=done;win.parseTotal=total}
        function onClientInfo(data) {win.clientJobs=data}
        function onMapInfo(data) {win.mapArchive=data}
        function onUnionInfo(s,running) {win.unionStatus=s;win.unionBusy=running}
        function onBusy(flag) {win.busy=flag}
        function onStatus(s) {message=s}
        function onFailure(s) {message=s;ask(qsTranslate("ZPlayer","操作未完成"),s,"","")}
        function onConfirm(t,s,o,b) {ask(t,s,o,b)}
    }
    FolderDialog {id:folderChooser;title:qsTranslate("ZPlayer","选择录像目录");onAccepted:backend.choose(selectedFolder)}
    Image {anchors.fill:parent;source:art+"storm_ui_backdrop_galaxy2.png";fillMode:Image.PreserveAspectCrop;opacity:.43}
    Rectangle {anchors.fill:parent;gradient: Gradient {GradientStop{position:0;color:"#42162969"}GradientStop{position:1;color:"#c805081d"}}}
    ColumnLayout {
        anchors.fill:parent;spacing:0
        Rectangle {
            Layout.fillWidth:true;Layout.preferredHeight:74;color:"#d00b1232"
            Rectangle {anchors.bottom:parent.bottom;width:parent.width;height:1;color:"#444f90"}
            RowLayout {
                anchors.fill:parent;anchors.leftMargin:26;anchors.rightMargin:26;spacing:12
                Image {source:art+"storm_ui_loading_nexusicon.png";Layout.preferredWidth:45;Layout.preferredHeight:45;fillMode:Image.PreserveAspectFit}
                Text {text:"ZPLAYER";font.family:"Segoe UI";font.italic:true;font.weight:900;font.pixelSize:26;font.letterSpacing:1.5;color:"#eff7ff";Layout.rightMargin:30}
                Repeater {
                    model:[qsTranslate("ZPlayer","录像大厅"),qsTranslate("ZPlayer","历史版本")]
                    delegate: Item {
                        id:tab
                        required property int index
                        required property string modelData
                        property bool chosen:win.versionPage===(index===1)
                        Layout.preferredWidth:124;Layout.fillHeight:true
                        Rectangle {anchors.fill:parent; visible:tab.chosen||tabMouse.containsMouse
                            gradient:Gradient {GradientStop {position:0;color:"#00274089"}GradientStop {position:1;color:"#773249a1"}}}
                        Text {anchors.centerIn:parent;text:tab.modelData;color:tab.chosen?"#ffffff":"#adc1ec";font.pixelSize:17;font.bold:true}
                        Rectangle {anchors.bottom:parent.bottom;height:3;width:parent.width;visible:tab.chosen;color:"#63d6ff"}
                        MouseArea {id:tabMouse;anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.PointingHandCursor;onClicked:win.versionPage=tab.index===1}
                    }
                }
                Item{Layout.fillWidth:true}
                ActionBox {
                    objectName:"languageToggle"
                    text:backend.language==="zh" ? "English" : "简体中文"
                    onClicked:languagePrompt.open()
                }
                ActionBox {text:qsTranslate("ZPlayer","选择目录");picture:art+"storm_ui_glues_replaypanel_icon_folder.png";onClicked:folderChooser.open()}
                ActionBox {text:qsTranslate("ZPlayer","重新扫描");onClicked:backend.scan(true)}
            }
        }
        RowLayout {
            visible: !versionPage
            Layout.fillWidth:true; Layout.fillHeight:true; Layout.margins:20;spacing:18
            ColumnLayout {
                Layout.preferredWidth:Math.max(355,Math.min(478,win.width*.345));Layout.maximumWidth:Math.max(355,Math.min(478,win.width*.345));Layout.fillHeight:true;spacing:10
                RowLayout {
                    Layout.fillWidth:true
                    FavoriteAction {
                        objectName:"backToReplays";glyph:"back";visible:folders.filterId!==0
                        text:qsTranslate("ZPlayer","返回全部录像")
                        onClicked:folders.selectFolder(0)
                    }
                    GridLayout {
                        id:heading
                        Layout.fillWidth:true;Layout.minimumWidth:0
                        columns:width<210?1:3;rowSpacing:0;columnSpacing:8
                        Text {
                            objectName:"replayHeading";Layout.minimumWidth:0;Layout.fillWidth:true
                            renderType:folders.filterId>0?Text.NativeRendering:Text.QtRendering
                            Layout.maximumWidth:heading.columns===1?Infinity:implicitWidth
                            fontSizeMode:Text.HorizontalFit;minimumPixelSize:13
                            text:folders.filterName;textFormat:Text.PlainText;elide:Text.ElideRight
                            color:"white";font.pixelSize:heading.columns===1?16:21;font.bold:true
                            HoverHandler {id:titleHover}
                            ToolTip.visible:titleHover.hovered && truncated
                            ToolTip.text:text
                        }
                        Text {id:tally;text:filtered.length+" / "+countGames;color:"#91b5ed";font.pixelSize:heading.columns===1?12:14}
                        Item {visible:heading.columns===3;Layout.fillWidth:true}
                    }
                    ActionBox {
                        objectName:"favoritesButton"
                        text:qsTranslate("ZPlayer","收藏管理")
                        active:folders.filterId!==0
                        onClicked:folders.showAt(this,"")
                    }
                    ActionBox{text:qsTranslate("ZPlayer","可播放");enabled:!checkingClients;active:onlyReady;onClicked:{onlyReady=!onlyReady;refilter()}}
                }
                ColumnLayout {
                    objectName:"parseProgress"
                    visible:win.parseTotal>0
                    Layout.fillWidth:true;spacing:5
                    Text {
                        objectName:"parseCount"
                        text:qsTranslate("ZPlayer","正在解析  %1 / %2").arg(win.parseDone).arg(win.parseTotal)
                        color:"#bceaff";font.pixelSize:14;font.bold:true
                    }
                    ProgressBar {
                        Layout.fillWidth:true;from:0;to:Math.max(1,win.parseTotal);value:win.parseDone
                        background:Rectangle {implicitHeight:6;color:"#243862";radius:3}
                        contentItem:Item {
                            implicitHeight:6
                            Rectangle {width:parent.width*win.parseDone/Math.max(1,win.parseTotal);height:parent.height;color:"#55d9ff";radius:3}
                        }
                    }
                }
                TextField {
                    id: search; Layout.fillWidth:true;Layout.preferredHeight:39;color:"white";leftPadding:14
                    rightPadding:clearSearch.visible?clearSearch.width+10:padding
                    placeholderText:qsTranslate("ZPlayer","搜索地图、英雄、玩家、账号或版本");placeholderTextColor:"#879cc6";selectByMouse:true
                    background: Rectangle {color:"#a2030b24";border.color:search.activeFocus?"#69dfff":"#4c5d96";radius:3}
                    onTextEdited:win.refilter()
                    ToolButton {
                        id:clearSearch;objectName:"clearSearch"
                        anchors.right:parent.right;anchors.rightMargin:5;anchors.verticalCenter:parent.verticalCenter
                        width:29;height:29;padding:0;visible:search.text.length>0
                        focusPolicy:Qt.NoFocus;hoverEnabled:true;text:"×"
                        background:Rectangle {radius:3;color:clearSearch.down?"#162457":clearSearch.hovered?"#314785":"transparent"}
                        contentItem:Text {
                            text:clearSearch.text;font.pixelSize:21;color:clearSearch.hovered?"#affaff":"#9aadd4"
                            horizontalAlignment:Text.AlignHCenter;verticalAlignment:Text.AlignVCenter
                        }
                        onClicked:{
                            search.text=""
                            win.refilter()
                            search.forceActiveFocus()
                        }
                    }
                }
                RowLayout {
                    Layout.fillWidth:true
                    Text {text:qsTranslate("ZPlayer","排序方式");color:"#9aadd4";font.pixelSize:13}
                    ComboBox {
                        id:sort;objectName:"replaySort";model:["对战日期","对战时长","游戏版本"]
                        displayText:win.label(currentText)
                        // 保留 Basic 主题的默认控件，只调整切换排序时变化的文本。
                        Binding {target:sort.contentItem;property:"renderType";value:Text.NativeRendering}
                        delegate:ItemDelegate {
                            required property string modelData
                            required property int index
                            width:sort.width
                            text:win.label(modelData)
                            highlighted:sort.highlightedIndex===index
                        }
                        Layout.fillWidth:true;implicitHeight:31
                        palette.buttonText:"#dfedff";palette.button:"#1a2652";palette.text:"#e7efff";palette.base:"#121c3c";palette.window:"#121c3c";palette.windowText:"white";palette.highlight:"#344995"
                        onActivated:win.refilter()
                    }
                    ActionBox {text:desc?qsTranslate("ZPlayer","降序"):qsTranslate("ZPlayer","升序");implicitHeight:31;onClicked:{desc=!desc;refilter()}}
                }
                ListModel {id:positions}
                ListView {
                    id:list;objectName:"replayList";Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumHeight:100;clip:true
                    readonly property var games:win.filtered
                    model:positions;reuseItems:true;spacing:5;cacheBuffer:182;boundsBehavior:Flickable.StopAtBounds
                    ScrollBar.vertical:ScrollBar {width:7}
                    onCurrentIndexChanged:if(!win.changing && currentIndex>=0 && filtered[currentIndex] && filtered[currentIndex].path!==win.current.path)win.pick(filtered[currentIndex])
                    delegate:Rectangle {
                        id:row
                        required property int index
                        // 复用时索引可短暂为 -1。仅在筛选与定位均结束后绑定最终录像，
                        // 避免回收池和中间位置的卡片重复更新文字、缩略图及收藏状态。
                        property bool pooled:false
                        property var modelData:({picture:"",time:""})
                        visible:index>=0 && !pooled
                        function bindRow() {
                            if(!win.changing && !pooled && index>=0 && index<win.filtered.length)
                                modelData=win.filtered[index]
                        }
                        ListView.onPooled:pooled=true
                        ListView.onReused:{pooled=false;bindRow()}
                        Component.onCompleted:bindRow()
                        onIndexChanged:bindRow()
                        Connections {
                            target:win
                            function onChangingChanged() {if(!win.changing)row.bindRow()}
                        }
                        width:list.width-8;height:86
                        property bool chosen:win.current.path===modelData.path
                        color:chosen?"#283979":hit.containsMouse?"#202e60":"#db101a3e"
                        border.color:chosen?"#73ddff":hit.containsMouse?"#697de5":"#35457a";radius:2
                        Image {anchors.fill:parent;source:art+"storm_ui_glues_replaypanel_listitem_selected.png";opacity:.08;visible:row.chosen}
                        Rectangle {height:parent.height-2;y:1;x:1;width:3;color:"#60dcff";visible:row.chosen}
                        RowLayout {
                            anchors.fill:parent;anchors.margins:8;spacing:11
                            // 缩略图和详情使用相同解码尺寸，Qt 才能合并同一张大图的并发请求。
                            Image {Layout.preferredWidth:Math.min(112,row.width*.26);Layout.fillHeight:true;source:row.modelData.picture;fillMode:Image.PreserveAspectCrop;clip:true;asynchronous:true;sourceSize.width:row.modelData.coverWidth || 1024;mipmap:true}
                            ColumnLayout {
                                Layout.fillWidth:true;spacing:5
                                RowLayout {
                                    Text {renderType:Text.NativeRendering;text:win.mapName(row.modelData)||qsTranslate("ZPlayer","无法解析");Layout.fillWidth:true;elide:Text.ElideRight;color:"white";font.bold:true;font.pixelSize:16}
                                    Text {text:row.modelData.time;color:"#d7e7ff";font.family:"Consolas";font.pixelSize:14}
                                }
                                Text {renderType:Text.NativeRendering;text:(row.modelData.date||qsTranslate("ZPlayer","未知"))+"   "+(win.label(row.modelData.mode));color:"#b7c9ed";font.pixelSize:12}
                                RowLayout {
                                    Text {text:row.modelData.version||qsTranslate("ZPlayer","未知");color:"#8ca9db";font.pixelSize:12}
                                    Text {text:row.modelData.error?qsTranslate("ZPlayer","读取失败"):win.label(row.modelData.state)||qsTranslate("ZPlayer","待校验");color:row.modelData.ready?"#67e2cb":"#c8b0ea";font.pixelSize:12}
                                }
                            }
                            Item {Layout.preferredWidth:24}
                        }
                        MouseArea {id:hit;anchors.fill:parent;hoverEnabled:true;onClicked:{list.currentIndex=row.index;list.forceActiveFocus()}}
                        Star {anchors.right:parent.right;anchors.verticalCenter:parent.verticalCenter;on:folders.has(row.modelData.path);onToggle:folders.showAt(this,row.modelData.path)}
                    }
                    Text {anchors.centerIn:parent;visible:!list.count;text:qsTranslate("ZPlayer","没有匹配的录像");color:"#c0caee"}
                }
            }
            ColumnLayout {
                Layout.fillWidth:true;Layout.preferredWidth:800;Layout.minimumWidth:0;Layout.fillHeight:true;spacing:10
                visible:!!win.current.path && !win.current.error
                Rectangle {
                    Layout.fillWidth:true;Layout.preferredHeight:Math.max(134,Math.min(224,win.height*.242))
                    color:"#0a1230";clip:true
                    ReplayCover {id:cover;anchors.fill:parent;game:win.current;list:list;paused:win.versionPage || !win.visible}
                    Rectangle {anchors.fill:parent;gradient:Gradient {orientation:Gradient.Horizontal;GradientStop{position:0;color:"#ef060b2b"}GradientStop{position:.72;color:"#190d0c35"}}}
                    Rectangle {anchors.fill:parent;color:"transparent";border.color:"#7181cd"}
                    Column {
                        anchors.left:parent.left;anchors.leftMargin:26;anchors.verticalCenter:parent.verticalCenter;spacing:8
                        Text {renderType:Text.NativeRendering;text:(win.label(win.current.region))+"    "+(win.label(win.current.mode));font.pixelSize:15;color:"#88e0ff";font.bold:true}
                        Text {objectName:"mapTitle";renderType:Text.NativeRendering;text:win.mapName(win.current);width:parent.parent.width-52;elide:Text.ElideRight;fontSizeMode:Text.Fit;minimumPixelSize:22;font.pixelSize:34;font.bold:true;color:"white"}
                        Text {text:(win.current.date||"")+"     "+(win.current.time||"")+"     "+(win.current.version||"");color:"#d7e6ff";font.pixelSize:14}
                        ListView {
                            id:tags;objectName:"favoriteTags"
                            width:parent.parent.width-210;height:24;visible:count>0;clip:true
                            orientation:ListView.Horizontal;spacing:6;boundsBehavior:Flickable.StopAtBounds
                            model:folders.items.filter(f=>folders.contains(win.selectedPath,f.id))
                            onModelChanged:positionViewAtBeginning()
                            ScrollBar.horizontal:ScrollBar {height:3}
                            WheelHandler {target:null;onWheel:event=>{
                                tags.contentX=Math.max(0,Math.min(tags.contentWidth-tags.width,tags.contentX-event.angleDelta.y/2))
                            }}
                            delegate:Rectangle {
                                required property var modelData
                                height:22;width:Math.min(178,caption.implicitWidth+18)
                                color:"#da1a3260";border.color:"#648fcb";radius:4
                                Text {id:caption;anchors.centerIn:parent;width:parent.width-14;elide:Text.ElideRight
                                    renderType:Text.NativeRendering;textFormat:Text.PlainText;text:folders.titleFor(modelData);color:"#bcefff";font.pixelSize:12}
                                HoverHandler {id:tagHover}
                                ToolTip.visible:tagHover.hovered && caption.truncated
                                ToolTip.text:caption.text
                            }
                        }
                    }
                    ActionBox {anchors.right:parent.right;anchors.bottom:parent.bottom;anchors.margins:18;accent:true;implicitHeight:45;implicitWidth:146
                        objectName:"playReplayButton";enabled:!checkingClients;text:qsTranslate("ZPlayer","播放录像");picture:art+"storm_ui_ingame_replaypanel_icon_play.png"
                        ToolTip.visible:hovered && checkingClients
                        ToolTip.text:qsTranslate("ZPlayer","核对本地")
                        onClicked:win.play(win.current)}
                }
                RowLayout {
                    Layout.fillHeight:true;Layout.fillWidth:true;spacing:10
                    Roster {Layout.fillHeight:true;Layout.fillWidth:true;Layout.preferredWidth:1;english:win.english;red:false;players:(win.current.players||[]).filter(p=>p.side===0);onInspect:p=>{win.player=p;stats.open()}}
                    Roster {Layout.fillHeight:true;Layout.fillWidth:true;Layout.preferredWidth:1;english:win.english;red:true;players:(win.current.players||[]).filter(p=>p.side===1);onInspect:p=>{win.player=p;stats.open()}}
                }
                RowLayout {
                    Text {renderType:Text.NativeRendering;text:win.current.file||"";textFormat:Text.PlainText;Layout.fillWidth:true;elide:Text.ElideMiddle;color:"#b4c8ed";font.pixelSize:13}
                    ActionBox {text:qsTranslate("ZPlayer","详细信息");onClicked:info.open()}
                    ActionBox {text:qsTranslate("ZPlayer","所在目录");picture:art+"storm_ui_glues_replaypanel_icon_showinfolder.png";onClicked:backend.locate(win.current.path)}
                }
                RowLayout {
                    TextField {id:note;Layout.fillWidth:true;implicitHeight:36;placeholderText:qsTranslate("ZPlayer","添加个人备注");placeholderTextColor:"#8b9ec5";leftPadding:12;color:"white";selectByMouse:true
                        background:Rectangle {color:"#aa090e28";border.color:note.activeFocus?"#6cceff":"#364770";radius:2}
                        onAccepted:saveNote.clicked()}
                    ActionBox {id:saveNote;text:qsTranslate("ZPlayer","保存备注");enabled:!!win.current.path&&note.text!==win.current.note
                        onClicked:{backend.save(win.current.path,"note",note.text);win.current.note=note.text;win.current=Object.assign({},win.current);win.message=qsTranslate("ZPlayer","已提交备注")}}
                }
            }
            Text {visible:!win.current.path||!!win.current.error;Layout.fillWidth:true;Layout.maximumWidth:win.width*.58;horizontalAlignment:Text.AlignHCenter;color:"#b6c6eb";textFormat:Text.PlainText;wrapMode:Text.Wrap;text:win.current.error?win.current.file+"\n"+win.label(win.current.error):qsTranslate("ZPlayer","选择左侧录像查看对战详情")}
        }
        Versions { Layout.preferredWidth:1000;Layout.preferredHeight:600;Layout.fillWidth:true;Layout.fillHeight:true;Layout.margins:24;visible:versionPage;host:win }
        Rectangle {
            Layout.fillWidth:true;Layout.preferredHeight:34;color:"#c908102d"
            RowLayout {anchors.fill:parent;anchors.leftMargin:22;anchors.rightMargin:22;spacing:18
                Text {text:win.directory;Layout.fillWidth:true;elide:Text.ElideMiddle;color:"#94a7cf";font.pixelSize:12}
                Text {text:win.activeJob?win.jobLabel(win.activeJob):win.label(win.message);Layout.maximumWidth:win.width*.63;elide:Text.ElideRight;color:"#a5caff";font.pixelSize:12}
                Text {text:win.countVersions+qsTranslate("ZPlayer"," 个版本");color:"#849fdd";font.pixelSize:12}
            }
        }
    }
    component Panel: Popup {
        id: popup
        property string title
        property string details
        property string accept:""
        signal agreed()
        anchors.centerIn:parent;width:560;modal:true;padding:24;focus:true
        background:Rectangle {color:"#101939";border.color:"#728fea";radius:4}
        contentItem:ColumnLayout {
            spacing:18
            Text {text:popup.title;textFormat:Text.PlainText;font.pixelSize:22;font.bold:true;color:"white"}
            TextEdit {text:popup.details;readOnly:true;selectByMouse:true;textFormat:TextEdit.PlainText;Layout.fillWidth:true;wrapMode:TextEdit.Wrap;color:"#c0d8ff";font.pixelSize:15}
            RowLayout {Item{Layout.fillWidth:true}
                ActionBox {objectName:popup===languagePrompt?"cancelLanguage":"";text:popup.accept?qsTranslate("ZPlayer","取消"):qsTranslate("ZPlayer","关闭");onClicked:popup.close()}
                ActionBox {objectName:popup===languagePrompt?'confirmLanguage':popup.accept?'confirmOperation':'';visible:!!popup.accept;text:popup.accept;accent:true;onClicked:{popup.close();popup.agreed()}}}
        }
    }
    Panel {id:stats;objectName:"playerDetails";title:win.heroName(win.player)+"    "+(win.player.name||"")
        details:"BattleTag    "+(win.player.tag||qsTranslate("ZPlayer","无法确认"))+qsTranslate("ZPlayer","\n账号标识    ")+(win.player.account||qsTranslate("ZPlayer","未知"))+(win.player.accountLevel?"\n"+qsTranslate("ZPlayer","账号等级")+"    Lv."+win.player.accountLevel:"")+qsTranslate("ZPlayer","\n\n天赋选择（无法匹配名称时显示原始标识）\n")+(((win.english?win.player.skillsEn:win.player.skills)||[]).join("\n")||qsTranslate("ZPlayer","未记录"))}
    Panel {id:info;title:qsTranslate("ZPlayer","录像信息");details:[current.path,"",qsTranslate("ZPlayer","游戏版本    ")+current.version,qsTranslate("ZPlayer","基础版本    ")+current.base+qsTranslate("ZPlayer","    数据版本    ")+current.data,"Root    "+current.root,qsTranslate("ZPlayer","地图依赖    ")+(current.handles||[]).length,(current.warnings||[]).map(w=>win.label(w)).join("\n")].join("\n")}
    Panel {
        id:languagePrompt;objectName:"languagePrompt"
        title:qsTranslate("ZPlayer","切换语言")
        details:qsTranslate("ZPlayer","切换语言将同时更改 ZPlayer 界面、游戏文本和游戏语音。是否继续？")
        accept:qsTranslate("ZPlayer","确认继续")
        onAgreed:backend.switchLanguage()
    }
    Panel {id:prompt;details:win.label(win.body);accept:win.op?qsTranslate("ZPlayer","确认继续"):"";onAgreed:backend.restore(win.token,win.op)}
}

