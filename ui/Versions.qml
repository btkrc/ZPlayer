import QtQuick
import QtQuick.Layouts
import QtQuick.Controls
RowLayout {
    required property var host
    id: page
    property var ver: host.selectedVersion
    property var job: host.clientJobs[ver.build]||null
    property var maps: host.mapArchive
    property var archive: (maps.versions||{})[ver.build]||{}
    function ratio(row) {return row && row.total ? row.verified+" / "+row.total : qsTranslate("ZPlayer","待核对")}
    spacing:24
    ColumnLayout {
        Layout.fillWidth:true;Layout.fillHeight:true;spacing:10
        Text {text:qsTranslate("ZPlayer","历史版本    ")+host.countVersions;color:"white";font.bold:true;font.pixelSize:24}
        component Cells: RowLayout {
            property var v:({})
            property bool header:false
            anchors.fill:parent;anchors.leftMargin:16;anchors.rightMargin:14
            Repeater {
                model: header?[qsTranslate("ZPlayer","游戏版本"),qsTranslate("ZPlayer","录像"),qsTranslate("ZPlayer","客户端"),qsTranslate("ZPlayer","资源覆盖"),qsTranslate("ZPlayer","地图"),qsTranslate("ZPlayer","共享归档")]:[v.version,v.count,(page.host.clientJobs[v.build]||{}).running?qsTranslate("ZPlayer","处理中 ")+page.host.clientJobs[v.build].percent+"%":page.host.label(v.state),page.host.label(v.shared),page.ratio((page.maps.versions||{})[v.build]),v.disk]
                delegate:Text {
                    required property var modelData
                    required property int index
                    Layout.fillWidth:true;Layout.preferredWidth:[132,44,106,74,62,92][index]
                    font.pixelSize:14;color:header?"#9db6e8":index===2&&v.ready?"#69ebcf":"#e2ecff"
                    elide:Text.ElideRight;text:modelData
                }
            }
        }
        Rectangle {Layout.fillWidth:true;height:40;color:"#273667";Cells {header:true;v:({})}}
        ListView {
            id:builds;Layout.fillWidth:true;Layout.fillHeight:true;spacing:3;clip:true
            ScrollBar.vertical:ScrollBar{}
            model:host.versions
            currentIndex:host.versions.findIndex(v=>v.build===page.ver.build)
            delegate:Rectangle {
                id:item
                required property var modelData
                height:48;width:builds.width-10
                color:ListView.isCurrentItem?"#2c458c":m.containsMouse?"#233667":"#ce111e41"
                border.color:ListView.isCurrentItem?"#7ae2ff":"#344878"
                Cells {v:item.modelData}
                MouseArea {id:m;anchors.fill:parent;hoverEnabled:true;onClicked:host.selectedVersion=item.modelData}
            }
        }
    }
    Rectangle {
        Layout.preferredWidth:400;Layout.maximumWidth:400;Layout.fillHeight:true;color:"#dd0a1331";border.color:"#475e9d"
        ColumnLayout {
            anchors.fill:parent;anchors.margins:18;spacing:8
            Text {text:ver.version||qsTranslate("ZPlayer","未选择版本");font.pixelSize:26;font.bold:true;color:"white"}
            Text {text:(page.host.label(ver.state)||"")+"    "+(page.host.label(ver.engine)||"");color:"#85dfff";font.pixelSize:15}
            Repeater {
                model:[[qsTranslate("ZPlayer","关联录像"),(ver.count||0)],[ver.native?qsTranslate("ZPlayer","运行环境检查"):qsTranslate("ZPlayer","有效校验记录"),page.host.label(ver.integrity)],[qsTranslate("ZPlayer","游戏语言设置"),page.host.label(ver.locale).replace("%1",page.host.english?"enUS":"zhCN")],[qsTranslate("ZPlayer","本版地图原件"),page.ratio(page.archive)],[qsTranslate("ZPlayer","地图齐全的录像"),page.archive.count?page.archive.ready+" / "+page.archive.count:qsTranslate("ZPlayer","待核对")],[qsTranslate("ZPlayer","客户端资源覆盖率"),page.host.label(ver.shared)],[qsTranslate("ZPlayer","共享归档总量"),page.host.label(ver.disk)]]
                delegate:RowLayout {required property var modelData;Layout.fillWidth:true
                    Text {text:modelData[0];color:"#98add7";font.pixelSize:14;Layout.fillWidth:true}
                    Text {text:modelData[1]||qsTranslate("ZPlayer","未知");color:"white";font.pixelSize:14}
                }
            }
            Rectangle {Layout.fillWidth:true;height:1;color:"#384976"}
            Text {text:qsTranslate("ZPlayer","地图归档    ")+(page.host.label(page.maps.phase)||qsTranslate("ZPlayer","未开始"))+"    "+page.ratio(page.maps)+qsTranslate("ZPlayer","    失败 ")+(page.maps.failed||0);color:"#8edfdc";font.pixelSize:14}
            Rectangle {
                Layout.fillWidth:true;height:6;radius:3;color:"#263d69"
                Rectangle {height:parent.height;radius:3;color:"#55c9f6";width:parent.width*(page.maps.total?page.maps.verified/page.maps.total:0)}
            }
            Text {visible:!!page.job;text:page.host.jobLabel(page.job);color:"#94dbff";Layout.fillWidth:true;wrapMode:Text.Wrap;font.pixelSize:13}
            Rectangle {
                visible:!!page.job;Layout.fillWidth:true;height:6;radius:3;color:"#263d69"
                Rectangle {height:parent.height;radius:3;color:"#65e1bd";width:parent.width*(page.job?page.job.percent/100:0)}
            }
            Text {visible:!!text;text:page.job?page.host.label(page.job.error):"";Layout.fillWidth:true;wrapMode:Text.WrapAnywhere;maximumLineCount:2;elide:Text.ElideRight;color:"#ff929e";font.pixelSize:13
                MouseArea {anchors.fill:parent;onClicked:page.host.ask(qsTranslate("ZPlayer","失败原因"),page.host.label(page.job.error),"","")}
            }
            Text {visible:!page.job;text:page.host.label(host.unionStatus);Layout.fillWidth:true;wrapMode:Text.Wrap;font.pixelSize:13;color:"#8edfdc"}
            Text {visible:!page.job;text:ver.checking?qsTranslate("ZPlayer","核对本地"):ver.canReactivate?qsTranslate("ZPlayer","重新登记后，可核算缺失资源并下载组装。"):ver.native?qsTranslate("ZPlayer","使用已组装客户端和本地地图播放。"):qsTranslate("ZPlayer","首次播放将自动组装并从本地地图库部署依赖。");Layout.fillWidth:true;wrapMode:Text.Wrap;color:"#a0b3d8";font.pixelSize:13}
            Item {Layout.fillHeight:true}
            RowLayout {
                Layout.fillWidth:true
                ActionBox {text:qsTranslate("ZPlayer","查看关联录像");Layout.fillWidth:true;enabled:!!ver.count;onClicked:host.filterVersion(ver.build)}
                ActionBox {
                    objectName:"reactivateVersionButton"
                    visible:!!ver.canReactivate
                    text:qsTranslate("ZPlayer","重新登记")
                    Layout.fillWidth:true
                    enabled:visible&&!host.busy&&!host.unionBusy&&!host.activeJob
                    onClicked:backend.restore(ver.build,"reactivate")
                }
                ActionBox {text:qsTranslate("ZPlayer","登记本地增量");visible:!!ver.canRegister;Layout.fillWidth:true;enabled:visible&&!host.busy&&!host.unionBusy&&!host.activeJob
                    onClicked:host.ask(text,qsTranslate("ZPlayer","校验并登记本地资源，只从暴雪下载缺少的地图依赖。"),"register",ver.build)}
                ActionBox {text:qsTranslate("ZPlayer","核算增量并复核");visible:!!ver.build&&!ver.checking&&!ver.native&&!ver.canRegister&&ver.state!=="未登记";Layout.fillWidth:true;enabled:!!ver.build&&!host.busy&&!host.unionBusy&&!host.activeJob
                    onClicked:backend.restore(ver.build,"check")}
            }
            RowLayout {
                Layout.fillWidth:true
                visible:!!ver.installed || ver.state==="待组装" || !!ver.managed || !!ver.canClean || !!ver.canUnregister
                ActionBox {
                    objectName:"verifyClientButton"
                    visible:!!ver.installed
                    text:ver.ready?qsTranslate("ZPlayer","取消验证标记"):qsTranslate("ZPlayer","标记为已验证")
                    enabled:!!ver.installed&&!host.busy&&!host.activeJob
                    accent:true;Layout.fillWidth:true
                    ToolTip.visible:hovered
                    ToolTip.text:qsTranslate("ZPlayer","仅确认当前版本客户端能播放，不代表已观看该版本的每份录像。重新组装后需重新确认。")
                    onClicked:backend.verifyClient(ver.build,ver.instance,!ver.ready)
                }
                ActionBox {
                    objectName:"uninstallClientButton"
                    visible:!!ver.installed && !!ver.native
                    text:qsTranslate("ZPlayer","卸载版本")
                    enabled:visible&&!host.busy&&!host.unionBusy&&!host.activeJob
                    Layout.fillWidth:true
                    onClicked:backend.restore(ver.build,"estimate")
                }
                ActionBox {
                    objectName:"clearResourcesButton"
                    visible:!ver.native&&!ver.installed&&!!ver.canClean
                    text:qsTranslate("ZPlayer","清理资源")
                    enabled:visible&&!host.busy&&!host.unionBusy&&!host.activeJob
                    Layout.fillWidth:true
                    onClicked:backend.restore(ver.build,"estimate-resources")
                }
                ActionBox {
                    objectName:"unregisterVersionButton"
                    visible:!!ver.canUnregister&&!ver.installed&&!ver.native&&!ver.canClean
                    text:qsTranslate("ZPlayer","注销版本")
                    Layout.fillWidth:true
                    enabled:visible&&!host.busy&&!host.unionBusy&&!host.activeJob
                    onClicked:backend.restore(ver.build,"estimate-unregister")
                }
                ActionBox {
                    objectName:"assembleClientButton"
                    visible:ver.state==="待组装"
                    text:qsTranslate("ZPlayer","增量组装")
                    accent:true;Layout.fillWidth:true;enabled:visible&&!host.busy&&!host.unionBusy&&!host.activeJob
                    onClicked:host.ask(qsTranslate("ZPlayer","增量组装"),qsTranslate("ZPlayer","将从本机资源库补入 ")+ver.version+qsTranslate("ZPlayer"," 缺少的对象，并更新共享索引。已有分卷保持不变。"),"assemble",ver.build)
                }
            }
        }
    }
}
