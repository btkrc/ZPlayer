import QtQuick
import QtQuick.Controls

Button {
    id: btn
    property bool accent: false
    property bool active: false
    property string picture: ""
    implicitHeight: 36
    implicitWidth: Math.max(72,label.implicitWidth+32+(picture ? 24:0))
    hoverEnabled: true
    opacity: enabled ? 1 : .46
    contentItem: Item {
        Row {
            anchors.centerIn: parent
            spacing: 8
            Image { source: btn.picture; visible: btn.picture!==""; width: 18; height: 18; fillMode: Image.PreserveAspectFit; anchors.verticalCenter: parent.verticalCenter }
            Text { id: label; text: btn.text; color: btn.hovered || btn.active || btn.accent ? "white" : "#c4d6ff"; font.pixelSize: 14; font.weight: 600 }
        }
    }
    background: Rectangle {
        radius: 3
        border.color: btn.activeFocus || btn.hovered ? "#affaff" : btn.accent ? "#73eaff" : btn.active ? "#688fff":"#485488"
        gradient: Gradient {
            GradientStop { position: 0; color: btn.down ? "#162457" : btn.accent ? "#237dd4" : btn.active || btn.hovered ? "#374899" : "#212e5b" }
            GradientStop { position: 1; color: btn.accent ? "#3544ad" : "#10183c" }
        }
        Rectangle { anchors.horizontalCenter: parent.horizontalCenter; anchors.bottom: parent.bottom; width: parent.width*.76; height: 2; color:"#77e4ff";visible:btn.active || btn.accent }
    }
}
