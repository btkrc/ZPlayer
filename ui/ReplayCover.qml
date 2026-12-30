import QtQuick

// 文字、阵容和天赋已由索引线程准备好。这里只缓存按 URL 共享的图片，
// 队列不持有录像对象，也不从异步完成回调修改大厅的当前选择。
Item {
    id: pool
    required property var game
    readonly property string picture:game.picture || ""
    required property var list
    required property bool paused
    property var covers:[]
    property var active:null
    readonly property int status:active ? active.status : Image.Null
    property var pending:[]
    property var warming:null
    // 与 Roster 使用相同参数。头像较小，逐张加温 Qt 自带缓存，不再建第二份头像库。
    Image {
        id:portrait
        visible:false
        asynchronous:true
        mipmap:true
        fillMode:Image.PreserveAspectCrop
        sourceSize.width:128
    }

    Component {
        id: component
        Image {
            id:page
            required property string key
            required property int pixels
            anchors.fill:parent
            source:key
            sourceSize.width:pixels
            fillMode:Image.PreserveAspectCrop
            asynchronous:true
            mipmap:true
            visible:pool.active===page && key===pool.picture
        }
    }

    // 保留实际封面控件，避免大图被 Qt 的通用图片缓存淘汰后重复解码。
    function acquire(url,pixels) {
        const i=covers.findIndex(image=>image.key===url)
        const image=i<0 ? component.createObject(pool,{key:url,pixels:pixels || 1024}) : covers.splice(i,1)[0]
        covers.push(image)
        if(covers.length>18) {
            const oldest=covers[0]===active ? 1 : 0
            covers.splice(oldest,1)[0].destroy()
        }
        return image
    }
    function schedule() {
        idle.stop()
        step.stop()
        pending=[]
        portrait.source=""
        if(warming && warming!==active && warming.status===Image.Loading) {
            covers.splice(covers.indexOf(warming),1)
            warming.destroy()
        }
        warming=null
        if(!paused && picture) idle.restart()
    }
    function select() {
        active=picture ? acquire(picture,game.coverWidth) : null
        // 快速导航时丢弃尚未完成的旧请求，防止积压在当前图片前面。
        for(let i=covers.length-1;i>=0;--i) {
            const image=covers[i]
            if(image!==active && image!==warming && image.status===Image.Loading) {
                covers.splice(i,1)
                image.destroy()
            }
        }
        schedule()
    }
    onPictureChanged:select()
    onPausedChanged:schedule()
    Connections {
        target:pool.list
        // 等选中项绑定先更新，避免取消刚好即将成为当前封面的预载。
        function onCurrentIndexChanged() {Qt.callLater(pool.schedule)}
        function onGamesChanged() {Qt.callLater(pool.schedule)}
    }
    Timer {
        id:idle;interval:180
        onTriggered:{
            const urls=[],faces=new Set()
            for(const delta of [1,-1,2,-2]) {
                const game=pool.list.games[pool.list.currentIndex+delta]
                if(game && game.picture && game.picture!==pool.picture && !urls.some(u=>u.key===game.picture))
                    urls.push({key:game.picture,pixels:game.coverWidth})
                if(game)for(const p of game.players || [])if(p.portrait)faces.add(p.portrait)
            }
            for(const p of pool.game.players || [])faces.delete(p.portrait)
            for(const url of faces)urls.push({face:url})
            pool.pending=urls
            step.start()
        }
    }
    Timer {
        id:step;interval:32;repeat:true
        onTriggered:{
            if(pool.status===Image.Loading || portrait.status===Image.Loading
                    || (pool.warming && pool.warming.status===Image.Loading))return
            if(!pool.pending.length){stop();return}
            const next=pool.pending.shift()
            if(next.face)portrait.source=next.face
            else pool.warming=pool.acquire(next.key,next.pixels)
        }
    }
}
