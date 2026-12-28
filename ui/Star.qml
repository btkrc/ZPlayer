import QtQuick
import QtQuick.Controls
Item {
    id: control
    property bool on: false
    signal toggle()
    implicitWidth:32; implicitHeight:32
    Canvas {
        anchors.centerIn:parent;width:22;height:22
        onPaint: {
            let ctx=getContext("2d")
            ctx.clearRect(0,0,width,height)
            ctx.beginPath()
            for(let i=0;i<10;i++){
                let a=Math.PI*i/5-Math.PI/2,r=i%2?4.7:9.4
                ctx.lineTo(11+Math.cos(a)*r,11+Math.sin(a)*r)
            }
            ctx.closePath()
            ctx.lineWidth=1.4
            ctx.strokeStyle=control.on || mouse.containsMouse ? "#ffe295":"#889cca"
            ctx.fillStyle=control.on ? "#ffbd4d":"transparent"
            ctx.fill();ctx.stroke()
        }
        id: canvas
    }
    onOnChanged:canvas.requestPaint()
    MouseArea { id:mouse;anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.PointingHandCursor;onContainsMouseChanged:canvas.requestPaint();onClicked:control.toggle() }
    ToolTip.visible: mouse.containsMouse
    ToolTip.text:on?qsTranslate("ZPlayer","取消收藏"):qsTranslate("ZPlayer","收藏录像")
    Accessible.name: ToolTip.text
}
