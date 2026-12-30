import QtQuick
import QtQuick.Controls

ToolButton {
    id: button
    required property string glyph
    implicitWidth:30;implicitHeight:30;padding:5
    hoverEnabled:true
    Accessible.name:text
    ToolTip.visible:hovered || visualFocus
    ToolTip.text:text
    opacity:enabled?1:.32
    background:Rectangle {
        radius:4
        color:button.down?"#162457":button.hovered || button.visualFocus?"#314785":"transparent"
        border.color:button.visualFocus?"#affaff":"transparent"
    }
    contentItem:Canvas {
        property color ink:button.hovered ? (button.glyph==="delete"?"#ff9ba6":"#affaff") : "#bcd9ff"
        onInkChanged:requestPaint()
        onPaint:{
            const ctx=getContext("2d")
            ctx.reset()
            ctx.strokeStyle=ink
            ctx.lineWidth=1.7
            ctx.lineCap="round"
            ctx.lineJoin="round"
            ctx.beginPath()
            if(button.glyph==="back"){
                ctx.moveTo(10,3);ctx.lineTo(3,10);ctx.lineTo(10,17)
                ctx.moveTo(3,10);ctx.lineTo(18,10)
            } else if(button.glyph==="edit"){
                ctx.moveTo(3,17);ctx.lineTo(4,13);ctx.lineTo(14,3);ctx.lineTo(17,6)
                ctx.lineTo(7,16);ctx.closePath()
                ctx.moveTo(12,5);ctx.lineTo(15,8)
            } else {
                ctx.moveTo(3,5);ctx.lineTo(17,5)
                ctx.moveTo(8,2);ctx.lineTo(12,2)
                ctx.moveTo(5,5);ctx.lineTo(6,17);ctx.lineTo(14,17);ctx.lineTo(15,5)
                ctx.moveTo(9,8);ctx.lineTo(9,14);ctx.moveTo(11,8);ctx.lineTo(11,14)
            }
            ctx.stroke()
        }
    }
}
