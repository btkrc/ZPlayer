import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
ColumnLayout {
    id: team
    required property var players
    property bool english:false
    required property bool red
    signal inspect(var player)
    property color tint: red?"#ff859b":"#6bd8ff"
    // 每方五人最多组成两个多人小队，两边共用同一套编号。
    readonly property var partyColors: ["#ffcf63", "#56e3dc", "#cc99ff", "#ff9472"]
    spacing:3
    Rectangle {
        Layout.fillWidth:true;Layout.preferredHeight:37
        color:team.red?"#54213f":"#152f67"
        Rectangle { width:3;height:parent.height;color:team.tint }
        RowLayout {
            anchors.fill: parent; anchors.leftMargin:13;anchors.rightMargin:10
            Text {text:team.red?qsTranslate("ZPlayer","红方"):qsTranslate("ZPlayer","蓝方");font.bold:true;color:team.tint;font.pixelSize:16 }
            Text {text:team.players.some(p=>p.won)?qsTranslate("ZPlayer","获胜"):"";color:"#ffe196";font.pixelSize:14;font.bold:true}
            Item {Layout.fillWidth:true}
            Text {text:qsTranslate("ZPlayer","击杀  /  阵亡  /  助攻");color:"#cad6f5";font.pixelSize:12 }
        }
    }
    Repeater {
        // 只在阵容人数变化时增减行，切换录像只更新对应位置的数据。
        model:team.players.length
        delegate:Rectangle {
            id:entry
            required property int index
            readonly property var modelData:team.players[index] || {}
            Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumHeight:43
            color:area.containsMouse?(team.red?"#54203f":"#183e75"):(team.red?"#d22d1736":"#d20c2041")
            border.width:1;border.color:area.containsMouse?team.tint:team.red?"#513052":"#203661"
            Rectangle {
                x:1; y:2; width:3; height:parent.height-4
                visible:!!entry.modelData.party
                color:team.partyColors[entry.modelData.party-1] || "transparent"
            }
            RowLayout {
                anchors.fill:parent;anchors.leftMargin:5;anchors.rightMargin:10;spacing:9
                Rectangle {
                    Layout.preferredHeight:Math.min(62,entry.height-6);Layout.preferredWidth:height
                    color:team.red?"#60243d":"#1d447c";clip:true
                    Image {anchors.fill:parent;source:entry.modelData.portrait || "";fillMode: Image.PreserveAspectCrop; asynchronous:true;mipmap:true;sourceSize.width:128}
                    Rectangle {anchors.fill:parent;color:"transparent";border.color:team.tint}
                }
                ColumnLayout {
                    Layout.fillWidth:true;spacing:1
                    // 大量不同昵称会触发距离场字形上传，阻塞渲染线程。静态标题保留默认抗锯齿。
                    RowLayout {
                        Layout.fillWidth:true;spacing:5
                        Rectangle {
                            visible:!!entry.modelData.isOwner
                            implicitWidth:ownerLabel.implicitWidth+8;implicitHeight:17;radius:3
                            color:"#183d39";border.color:"#40866c"
                            Text {
                                id:ownerLabel
                                anchors.centerIn:parent
                                text:qsTranslate("ZPlayer","创建者")
                                color:"#87efbc";font.pixelSize:11
                            }
                        }
                        Text {renderType:Text.NativeRendering;Layout.fillWidth:true;elide:Text.ElideRight;textFormat:Text.PlainText;text:entry.modelData.name;color:"white";font.pixelSize:15;font.bold:true}
                    }
                    Item {
                        Layout.fillWidth:true;implicitHeight:heroName.implicitHeight;clip:true
                        Text {
                            id:heroName
                            renderType:Text.NativeRendering
                            width:Math.min(implicitWidth,Math.max(0,parent.width-(level.visible?level.width+6:0)))
                            elide:Text.ElideRight;textFormat:Text.PlainText
                            text:(team.english?entry.modelData.heroEn:entry.modelData.heroZh) || entry.modelData.hero || qsTranslate("ZPlayer","未知英雄")
                            color:team.tint;font.pixelSize:13
                        }
                        Text {
                            id:level
                            anchors.left:heroName.right;anchors.leftMargin:6;anchors.baseline:heroName.baseline
                            visible:!!entry.modelData.accountLevel
                            text:visible?"Lv."+entry.modelData.accountLevel:""
                            color:team.tint;opacity:0.78;font.pixelSize:11;font.family:"Segoe UI"
                        }
                    }
                }
                Row {
                    Repeater {
                        model:3
                        delegate: Text {
                            required property int index
                            readonly property var score:entry.modelData[["k","d","a"][index]]
                            text:score==null?"—":score;width:34;horizontalAlignment:Text.AlignHCenter;color:"#e4edff";font.pixelSize:15;font.family:"Consolas"
                        }
                    }
                }
            }
            MouseArea {id:area;anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.PointingHandCursor;onClicked:team.inspect(entry.modelData)}
            ToolTip.visible:area.containsMouse
            ToolTip.delay:500
            ToolTip.text:(entry.modelData.party?qsTranslate("ZPlayer","同色竖线表示预组队")+"\n":"")
                +qsTranslate("ZPlayer","查看账号与天赋")
        }
    }
}
