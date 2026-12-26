"""Native Qt painting. Decode a sprite only on its first appearance."""
import json
import re
from html import escape
from functools import lru_cache
from collections import defaultdict
from math import hypot, sin, cos, pi
from PySide6.QtCore import Qt, QRectF, QPointF, Signal, QSize, QEasingCurve, QVariantAnimation
from PySide6.QtGui import (QPainter, QColor, QPen, QPixmap, QFont, QFontMetrics,
                           QRadialGradient, QLinearGradient, QPainterPath)
from PySide6.QtWidgets import QWidget, QToolTip
from catalog import ROOT, TREE as NODES, HASH, label, NAMES, RU
from model import SKILL,GEAR,TREE,OK,NEED,EXTRA,EARLY,UNKNOWN,ABSENT,FIT
from guide import PLAN,NEW,REVISED
from ru_catalog import PASSIVES,from_en
from modifiers import russian

GOLD="#e4c28a"
MINT="#9dc8a5"
WHITE="#f1ede4"
GRAY="#b4b6b5"
DIM="#aca89e"
COLORS={OK:MINT,NEED:"#ff9985",EARLY:"#dcae67",EXTRA:"#c5afd9",UNKNOWN:GRAY}
SYMBOL={OK:"✓",NEED:"＋",EARLY:"◷",EXTRA:"◇",UNKNOWN:"?"}
COLORS.update({PLAN:"#d7c7af",NEW:"#f6b071",REVISED:GOLD,ABSENT:GRAY})
COLORS[FIT]=MINT
SYMBOL[FIT]="✓"
SYMBOL.update({PLAN:"◇",NEW:"＋",REVISED:"↻",ABSENT:"−"})
ART=ROOT/"data/art"
ALIASES={"UniqueSkillGemRendingDash":"SkillGemRendingDash","SkillGemParrySword":"SkillGemParry"}


def font(size,bold=False):
    f=QFont("Segoe UI")
    f.setPixelSize(size)
    f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return f


def write(p,x,y,w,h,value,color=WHITE,size=14,bold=False,center=False):
    if w<1:
        return
    f=font(size,bold)
    p.setFont(f)
    p.setPen(QColor(color))
    align=Qt.AlignmentFlag.AlignCenter if center else Qt.AlignmentFlag.AlignVCenter|Qt.AlignmentFlag.AlignLeft
    p.drawText(QRectF(x,y,w,h),align,QFontMetrics(f).elidedText(str(value),Qt.TextElideMode.ElideRight,int(w)))


def box(p,rect,bg,line="#48382d",radius=7):
    p.setBrush(QColor(bg))
    p.setPen(QPen(QColor(line),1))
    p.drawRoundedRect(rect,radius,radius)


def sprite(p,pix,x,y,size):
    if pix.isNull():
        write(p,x-size/2,y-size/2,size,size,"?",GRAY,16,True,True)
        return
    ratio=size/max(pix.width(),pix.height())
    w,h=pix.width()*ratio,pix.height()*ratio
    p.drawPixmap(QRectF(x-w/2,y-h/2,w,h),pix,QRectF(pix.rect()))


def halo(p,x,y,r,color,alpha=46):
    g=QRadialGradient(x,y,r)
    c=QColor(color)
    c.setAlpha(alpha)
    g.setColorAt(0,c)
    c.setAlpha(0)
    g.setColorAt(1,c)
    p.setBrush(g)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(QPointF(x,y),r,r)


def item_name(e):
    return e.unique or e.item or (e.note.splitlines() or [""])[0]


def names(e):
    if e.kind==GEAR:
        return label(e.key).split(" / ")[0],item_name(e)
    if e.kind==TREE:
        en=NODES.get(HASH.get(e.key),{}).get("name",e.key)
        if en in PASSIVES:return PASSIVES[en],en
    else:
        en=NAMES.get(ALIASES.get(e.key,e.key),e.key)
    return (RU[en],en) if en in RU else (en,"")


class Art:
    def __init__(self):
        self.data=json.loads((ART/"index.json").read_text("utf8"))
        self.offsets={}
        self.sheets={}
        for name in ("skills","frame"):
            self.sheets[name]=QPixmap(str(ART/(name+".webp")))
            index=json.loads((ART/(name+".json")).read_text("utf8"))["frames"]
            self.offsets[name]={key.split(":")[-1].lower():v["frame"] for key,v in index.items()}
        for key,value in self.data["names"].items():
            NAMES.setdefault(key,value)

    @lru_cache(maxsize=600)
    def atlas(self,sheet,key):
        rect=self.offsets[sheet].get(key.lower())
        if not rect:
            return QPixmap()
        return self.sheets[sheet].copy(*(rect[k] for k in ("x","y","w","h")))

    @lru_cache(maxsize=400)
    def packed(self,group,key):
        pix=QPixmap()
        loc=self.data[group].get(key)
        if loc:
            with (ART/"items.bin").open("rb") as f:
                f.seek(loc[0])
                pix.loadFromData(f.read(loc[1]),"WEBP")
        return pix

    def icon(self,e):
        if e.kind==TREE:
            return self.node(HASH.get(e.key))
        if e.kind==GEAR:
            if e.partial and e.variants:
                return self.packed("items",e.variants[0].casefold())
            return self.packed("items",item_name(e).casefold())
        return self.packed("gems",ALIASES.get(e.key,e.key))

    def node(self,key):
        return self.round_node(NODES.get(key,{}).get("icon",""))

    @lru_cache(maxsize=600)
    def round_node(self,key):
        image=self.atlas("skills",key)
        if image.isNull():
            return image
        out=QPixmap(image.size())
        out.fill(Qt.GlobalColor.transparent)
        path=QPainterPath()
        path.addEllipse(QRectF(image.rect()))
        paint=QPainter(out)
        paint.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint.setClipPath(path)
        paint.drawPixmap(0,0,image)
        paint.end()
        return out


class Transition(QVariantAnimation):
    """Finite paint-only effect. No layout changes, snapshots or idle ticks."""
    def __init__(self,owner,duration):
        super().__init__(owner)
        self.setDuration(duration)
        self.setStartValue(1.)
        self.setEndValue(0.)
        self.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.remaining=0.
        self.enabled=True
        self.region=None
        self.valueChanged.connect(self.frame)

    def frame(self,value):
        self.remaining=value
        if self.region is None:self.parent().update()
        else:self.parent().update(self.region)

    def reset(self):
        self.stop()
        if self.remaining:self.frame(0.)

    def play(self,rect=None):
        if not self.enabled or not self.parent().isVisible():return
        self.reset()
        # A skill's radial glow reaches five pixels beyond its hit rectangle.
        self.region=rect.adjusted(-6,-6,6,6).toAlignedRect() if rect is not None else None
        self.frame(1.)
        self.start()

    def set_enabled(self,enabled):
        self.enabled=enabled
        if not enabled:self.reset()


class Board(QWidget):
    selected=Signal(object)
    trade=Signal(object)
    hovered=Signal(object,object)
    empty_hand=Signal(str)
    def __init__(self,art):
        super().__init__()
        self.art=art
        self.filtered=False
        self.weapon_set=1
        self.ledger=False
        self.setMouseTracking(True)
        self.rows=[]
        self.hot=None
        self.pick=None
        self.hit=[]
        self.kind=SKILL
        self.groups={}
        self.reveal=Transition(self,175)
        self.highlight=Transition(self,135)
        self.pulse=Transition(self,215)
        self.effects=(self.reveal,self.highlight,self.pulse)
        self.page=None
        self.setMinimumWidth(380)

    def set_motion(self,enabled):
        for effect in self.effects:effect.set_enabled(enabled)

    def showEvent(self,event):
        super().showEvent(event)
        self.reveal.play()

    def set_rows(self,kind,rows,selected):
        if self.kind==GEAR:
            self.hovered.emit(None,None)
        self.setToolTip("")
        self.kind,self.rows,self.pick=kind,rows,selected
        self.groups=defaultdict(list)
        for r in rows:
            self.groups[r.entry.parent or r.entry.key].append(r)
        self.hot=None
        self.highlight.reset()
        self.pulse.reset()
        self.arrange()
        page=(kind,self.ledger,self.weapon_set,tuple(r.requirement for r in rows) if not self.filtered else None)
        if self.page!=page and not self.filtered:self.reveal.play()
        self.page=page

    def resizeEvent(self,event):
        self.highlight.reset()
        self.pulse.reset()
        self.arrange()

    def arrange(self):
        w=self.width()-4
        self.hit=[]
        self.bands=[]
        if self.kind==GEAR:
            height=self.arrange_list(w) if self.ledger else self.arrange_gear(w)
        else:
            y=2
            left=max(215,min(300,int(w*.36)))
            largest=max((sum(bool(r.entry.parent) for r in group) for group in self.groups.values()),default=1)
            cols=max(1,min(4,largest,int((w-left)/175)))
            span=(w-left-12)/cols
            for key,group in self.groups.items():
                parents=[r for r in group if not r.entry.parent]
                supports=[r for r in group if r.entry.parent]
                height=max(1,(len(supports)+cols-1)//cols,len(parents))*88+14
                self.bands.append((QRectF(2,y,w,height),key,left,parents,supports))
                for i,r in enumerate(parents):
                    self.hit.append((QRectF(9,y+7+i*88,left-12,height-14 if len(parents)==1 else 84),r))
                for i,r in enumerate(supports):
                    self.hit.append((QRectF(left+10+(i%cols)*span,y+9+i//cols*88,span-6,82),r))
                y+=height+10
            height=y
        self.setMinimumHeight(max(height,140))
        self.update()

    def arrange_gear(self,w):
        # A compact grid is easier to scan than a nearly empty inventory when filtering.
        self.divider=None
        self.empty_weapons=[]
        minimum=136
        rows={key:group[0] for key,group in self.groups.items() if group}
        hands=("Weapon"+str(self.weapon_set),"Offhand"+str(self.weapon_set))
        core=("Helm1","BodyArmour1","Belt1","Gloves1","Boots1","Ring1","Ring2","Amulet1")
        potions=("Flask1","Charm1","Charm2","Charm3","Flask2")
        gap=max(5,min(12,w//90))
        y=2
        if len(set(rows).intersection(core+hands))>=5:
            bottom=any(k in rows for k in potions)
            extra=any(len(v)>1 or k not in hands+core+potions for k,v in self.groups.items())
            minimum=310+(116 if bottom else 0)
            height=max(minimum,min(self.height()-4,round(w*.8),710)) if not extra else minimum
            if not extra:y+=max(0,(self.height()-height-4)//2)
            width=min(w,round(height*1.82),1100)
            x=(self.width()-width)//2
            unit=(width-4*gap)/5
            lower=max(100,round(height*.234)) if bottom else 0
            body=height-lower-(16 if bottom else 0)
            def slot(key,col,top,h):
                small=key.startswith(("Ring","Amulet","Charm","Flask"))
                width=min(unit*.74,h) if small else unit
                size=min(width,h) if key.startswith(("Ring","Amulet","Charm")) else h
                dx=(unit-width)*(1 if key=="Ring1" else 0 if key in ("Ring2","Amulet1") else .5)
                rect=QRectF(x+col*(unit+gap)+dx,y+top+h-size,width,size)
                if key in rows:
                    self.hit.append((rect,rows[key]))
                return rect
            for col,k in zip((0,4),hands):
                rect=slot(k,col,0,body)
                if k not in rows:self.empty_weapons.append((rect,k))
            span=body-2*gap
            cap=round(span*.30)
            belt=round(span*.27)
            slot("Helm1",2,0,cap)
            slot("BodyArmour1",2,cap+gap,span-cap-belt)
            slot("Belt1",2,body-belt,belt)
            slot("Amulet1",3,0,cap)
            for col,index,base in ((1,"1","Gloves1"),(3,"2","Boots1")):
                slot("Ring"+index,col,cap+gap,cap)
                slot(base,col,2*(cap+gap),span-2*cap)
            if bottom:
                self.divider=(x,y+body+8,width)
                slot("Flask1",.60 if "Charm3" not in rows else .16,body+16,lower)
                slot("Flask2",3.40 if "Charm3" not in rows else 3.84,body+16,lower)
                charms=[k for k in potions[1:-1] if k in rows]
                for i,k in enumerate(charms):
                    slot(k,i+(5-len(charms))/2,body+16,lower)
            y+=height+gap
        # Extra requirements, e.g. a second item for a later level in the same slot.
        placed={row.entry.key for _,row in self.hit}
        rest=[]
        for r in self.rows:
            if r.entry.key in placed:
                placed.remove(r.entry.key)
            else:
                rest.append(r)
        if rest:
            columns=max(2,min(6,w//145))
            width=min(205,(w+gap)/columns-gap)
            for i,row in enumerate(rest):
                line,col=divmod(i,columns)
                n=min(columns,len(rest)-line*columns)
                x=(self.width()-n*(width+gap)+gap)/2
                self.hit.append((QRectF(x+col*(width+gap),y+line*(159+gap),width,159),row))
            y+=((len(rest)-1)//columns+1)*(159+gap)
        return y if rest else minimum+4

    def at(self,pos):
        return next((row for rect,row in self.hit if rect.contains(pos)),None)

    def accent(self,row,effect):
        for rect,target in self.hit:
            if row is target:
                effect.play(rect)
                return
        effect.reset()

    def brightness(self,row):
        hover=1-self.highlight.remaining if row is self.hot else 0
        pulse=self.pulse.remaining if row is self.pick else 0
        return round(44*hover+95*pulse)

    def mouseMoveEvent(self,event):
        row=self.at(event.position())
        if self.kind==GEAR:
            self.hovered.emit(row,event.globalPosition().toPoint() if row else None)
            if row is None and not self.filtered:
                self.setCursor(Qt.CursorShape.PointingHandCursor if any(r.contains(event.position()) for r,_ in self.empty_weapons) else Qt.CursorShape.ArrowCursor)
        if row is not self.hot:
            self.hot=row
            self.accent(row,self.highlight)
            self.setCursor(Qt.CursorShape.PointingHandCursor if row else Qt.CursorShape.ArrowCursor)
            if self.kind!=GEAR:
                self.setToolTip(("  /  ".join(filter(None,names(row.entry)))+"\n"+row.state+"  ·  "+row.target) if row else "")
            self.update()

    def leaveEvent(self,event):
        if self.kind==GEAR:
            self.hovered.emit(None,None)
        self.hot=None
        self.highlight.reset()
        self.update()

    def hideEvent(self,event):
        for effect in self.effects:effect.reset()
        self.hot=None
        if self.kind==GEAR:
            self.hovered.emit(None,None)
        super().hideEvent(event)

    def wheelEvent(self,event):
        if self.kind==GEAR:
            self.hot=None
            self.highlight.reset()
            self.hovered.emit(None,None)
            self.update()
        super().wheelEvent(event)

    def mousePressEvent(self,event):
        if self.kind==GEAR:
            self.hovered.emit(None,None)
            if not self.filtered and event.button()==Qt.MouseButton.LeftButton:
                for rect,key in self.empty_weapons:
                    if rect.contains(event.position()):
                        self.empty_hand.emit(key)
                        return
        row=self.at(event.position())
        if row:
            self.pick=row
            self.accent(row,self.pulse)
            self.selected.emit(row)
            self.update()

    def mouseDoubleClickEvent(self,event):
        if self.kind==GEAR and event.button()==Qt.MouseButton.LeftButton:
            row=self.at(event.position())
            if row and not row.outside:
                self.hovered.emit(None,None)
                self.trade.emit(row)
            return
        super().mouseDoubleClickEvent(event)

    def arrange_list(self,w):
        self.divider=None
        self.empty_weapons=[]
        height=max(44,min(56,(self.height()-34)//max(1,len(self.rows))))
        for i,row in enumerate(self.rows):
            self.hit.append((QRectF(2,32+i*height,w,height),row))
        return 34+44*len(self.rows)

    def paint_line(self,p,rect,row=None):
        x,y,w,h=rect.getRect()
        focus=row is not None and row is self.pick
        if row and (focus or row is self.hot):
            p.fillRect(rect,QColor("#3b3124" if focus else "#232729"))
        p.fillRect(QRectF(x,y+h-1,w,1),QColor("#846844" if focus else "#333638"))
        wide=w>=575
        start=40 if wide else 34
        col=int(w*.275)
        state=int(w*.61)
        size=14 if wide else 13
        if not row:
            for a,b,title in ((0,col,"Слот"),(col,state,"Цель этапа"),(state,w-48,"Статус"),(w-42,w,"Балл")):
                write(p,x+a,y,b-a,h,title,GRAY,13)
            return
        name,sub=names(row.entry)
        tone=GOLD if focus else WHITE
        sprite(p,self.art.icon(row.entry),x+start*.45,y+h/2,start-4)
        write(p,x+start,y,col-start-4,h,name,tone,size,focus)
        write(p,x+col,y,state-col-8,h,sub or "—",GOLD if focus else GRAY,size)
        score=row.rating.score if row.rating and not row.automatic else None
        status=row.state
        if row.state==EARLY:status=f"С ур. {row.entry.start}"
        elif row.state==NEED and score is not None:status="Улучшить"
        elif row.state==UNKNOWN and score is not None:status="Уточнить"
        if row.automatic:status+=" ✎"
        color=COLORS[row.state]
        write(p,x+state,y,w-state-(118 if wide else 44),h,SYMBOL[row.state]+"  "+status,color,13)
        if wide and score is not None:
            p.fillRect(QRectF(x+w-110,y+h/2,58,3),QColor("#44403a"))
            p.fillRect(QRectF(x+w-110,y+h/2,58*score/100,3),QColor(color))
        write(p,x+w-42,y,40,h,str(score) if score is not None else "—",tone,size,True,True)

    def paint_gear(self,p,rect,row):
        if self.ledger:
            self.paint_line(p,rect,row)
            return
        x,y,w,h=rect.getRect()
        cx,cy=rect.center().toTuple()
        focus=row is self.pick
        hover=row is self.hot
        edge=GOLD if focus else "#b69669" if hover else "#63533f"
        name,sub=names(row.entry)
        p.save()
        p.setClipRect(rect.adjusted(-1,-1,1,1))
        fill=QRadialGradient(cx,cy,max(w,h)*.69)
        fill.setColorAt(0,QColor("#483526" if focus else "#342e26" if hover else "#2b2926"))
        fill.setColorAt(1,QColor("#211916" if focus else "#0c0d0f"))
        p.setBrush(fill)
        p.setPen(QPen(QColor(edge),1.5 if focus else 1))
        p.drawRect(rect)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#9c7640" if focus else "#090909"),1))
        p.drawRect(rect.adjusted(3,3,-3,-3))
        if focus:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(GOLD))
            for a,b in ((1,1),(1,-1),(-1,1),(-1,-1)):
                u,v=cx-a*w/2,cy-b*h/2
                p.drawPolygon([QPointF(u,v),QPointF(u+11*a,v),QPointF(u,v+11*b)])
        icon=self.art.icon(row.entry)
        caption=h>=145 and (focus or hover or self.filtered)
        avail=h-18-(33 if caption else 0)
        if not icon.isNull():
            size=min(avail/icon.height(),(w-16)/icon.width(),1.7)*max(icon.width(),icon.height())
            halo(p,cx,y+9+avail/2,min(w,avail)*.57,GOLD,14+self.brightness(row))
            sprite(p,icon,cx,y+9+avail/2,size)
        else:
            write(p,x+6,y+6,w-12,avail,sub or name,GOLD,13,False,True)
        if caption:
            write(p,x+5,y+h-40,w-10,30,name,GOLD,14,True,True)
        bx=x+w-15
        by=y+15 if caption else y+h-15
        p.setBrush(QColor("#111417"))
        p.setPen(QPen(QColor("#887456"),1))
        p.drawEllipse(QPointF(bx,by),10,10)
        write(p,bx-10,by-11,20,20,SYMBOL[row.state],COLORS[row.state],14,True,True)
        p.restore()

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing|QPainter.RenderHint.SmoothPixmapTransform)
        p.setOpacity(1-.32*self.reveal.remaining)
        if not self.rows:
            write(p,0,45,self.width(),34,"Нет результатов. Измените поиск или фильтр.",GRAY,15,False,True)
        if self.kind==GEAR:
            if self.ledger and self.rows:self.paint_line(p,QRectF(2,0,self.width()-4,32))
            for rect,key in self.empty_weapons:
                p.fillRect(rect,QColor("#0e1012"))
                p.setPen(QPen(QColor("#433326"),1,Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(rect)
                name=label(key).split(" / ")[0]
                write(p,rect.left()+4,rect.top()+4,rect.width()-8,21,name,DIM,12,True,True)
                write(p,rect.left(),rect.center().y()-35,rect.width(),27,"＋",GOLD,20,False,True)
                write(p,rect.left(),rect.center().y()-4,rect.width(),22,"Указать вещь",GOLD,12,True,True)
                write(p,rect.left(),rect.center().y()+18,rect.width(),20,"Нет цели в плане" if not self.filtered else "Скрыто фильтром",DIM,11,False,True)
            if self.divider:
                x,y,width=self.divider
                cx=x+width/2
                p.setPen(QPen(QColor("#785735"),1))
                p.drawLine(QPointF(x+16,y),QPointF(cx-9,y))
                p.drawLine(QPointF(cx+9,y),QPointF(x+width-16,y))
                p.setBrush(QColor("#b4844e"))
                p.drawPolygon([QPointF(cx-5,y),QPointF(cx,y-4),QPointF(cx+5,y),QPointF(cx,y+4)])
        for rect,key,left,parents,supports in self.bands:
            if not rect.intersects(QRectF(event.rect())):
                continue
            p.fillRect(rect,QColor("#191d20"))
            p.fillRect(QRectF(rect.x(),rect.bottom()-1,rect.width(),1),QColor("#3b3d3f"))
            x=rect.x()+left
            y=rect.center().y()
            p.setPen(QPen(QColor("#635042"),1))
            p.drawLine(QPointF(x,rect.top()+15),QPointF(x,rect.bottom()-15))
            p.setBrush(QColor("#cba972"))
            p.drawPolygon([QPointF(x-5,y),QPointF(x,y-5),QPointF(x+5,y),QPointF(x,y+5)])
            if not parents:
                write(p,18,y-23,left-32,22,label(key).split(" / ")[0],WHITE,14,True)
                write(p,18,y+3,left-32,18,"Основной навык",GRAY,12)
            if not supports:
                write(p,x+24,y-12,rect.width()-left-40,24,"Нет поддержек в выборке",DIM,13)
        for rect,row in self.hit:
            if not rect.intersects(QRectF(event.rect())):
                continue
            e=row.entry
            if e.kind==GEAR:
                self.paint_gear(p,rect,row)
                continue
            color=COLORS[row.state]
            focus=row is self.pick
            hover=row is self.hot
            x,y,w,h=rect.getRect()
            name,sub=names(e)
            bg="#393125" if focus else "#292b2c" if hover else "#191d20"
            line=GOLD if focus else "#a98154" if hover else bg
            box(p,rect,bg,line,0)
            state=SYMBOL[row.state]+"  "+row.state+("  ✎" if row.automatic else "")
            if row.state==PLAN and e.start:
                state=f"С ур. {e.start}"
            if row.state==EARLY:
                state=f"С ур. {e.start}"
            if e.kind==SKILL:
                center=y+h/2
                if e.parent:
                    cx=x+25
                    halo(p,cx,center,26,color,46+self.brightness(row))
                    sprite(p,self.art.icon(e),cx,center,39)
                    dx=48
                else:
                    cx=x+38
                    halo(p,cx,center,43,GOLD,58+self.brightness(row))
                    p.setPen(QPen(QColor("#ab7945"),1))
                    p.setBrush(QColor("#110d0d"))
                    p.drawEllipse(QPointF(cx,center),30,30)
                    sprite(p,self.art.icon(e),cx,center,52)
                    dx=78
                size=13 if e.parent else 15
                available=w-dx-5
                metrics=QFontMetrics(font(size,True))
                if metrics.horizontalAdvance(name)>available and " " in name:
                    lines=name.split()
                    first=lines.pop(0)
                    while len(lines)>1 and metrics.horizontalAdvance(first+" "+lines[0])<=available:
                        first+=" "+lines.pop(0)
                    write(p,x+dx,center-33,available,21,first,WHITE,size,True)
                    write(p,x+dx,center-12,available,21," ".join(lines),WHITE,size,True)
                else:
                    write(p,x+dx,center-32,available,23,name,WHITE,size,True)
                    write(p,x+dx,center-9,available,18,sub or ("Поддержка" if e.parent else "Навык"),GRAY,12)
                write(p,x+dx,center+12,w-dx-5,19,state,color,12,True)
        p.end()


class PageTransition(QWidget):
    """Fade the outgoing page without blocking input or grabbing it on every frame."""
    def __init__(self,parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.fx=Transition(self,245)
        self.fx.finished.connect(self.clear)
        self.clear()

    def clear(self):
        self.hide()
        self.frame=None
        self.fx.reset()

    def capture(self,direction):
        self.clear()
        if not self.fx.enabled or not self.parent().isVisible():return
        self.direction=direction
        self.setGeometry(self.parent().rect())
        self.frame=self.parent().grab()
        self.show()
        self.raise_()
        self.fx.play()

    def paintEvent(self,event):
        if not self.frame:return
        p=QPainter(self)
        t=self.fx.remaining
        p.setOpacity(t)
        p.drawPixmap(int(-24*self.direction*(1-t)),0,self.frame)
        p.end()


class TreeProgress(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(35)
        self.setMinimumWidth(210)
        self.fill=Transition(self,310)
        self.n=self.total=0
        self.start=self.end=0.

    def value(self):
        return self.end+(self.start-self.end)*self.fill.remaining

    def set_counts(self,n,total):
        if (n,total)==(self.n,self.total):return
        self.start=self.value()
        self.n,self.total=n,total
        self.end=n/total if total else 0
        self.fill.play()
        self.update()

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w=self.width()
        write(p,1,0,w-55,20,f"Узлы этапа    {self.n} / {self.total}",WHITE,13,True)
        write(p,w-48,0,48,20,f"{self.end:.0%}",MINT if self.n else GOLD,13,True,True)
        x=6+(w-12)*self.value()
        box(p,QRectF(5,24,w-10,6),"#282726","#654c34",0)
        if self.end or self.fill.remaining:
            g=QLinearGradient(6,0,w-6,0)
            g.setColorAt(0,QColor("#5f9b72"))
            g.setColorAt(1,QColor("#e4d391"))
            p.fillRect(QRectF(6,25,x-6,4),g)
            halo(p,x,27,17,MINT,140)
        for at in (6,w-6,x):
            p.save()
            p.translate(at,27)
            p.rotate(45)
            p.setPen(QPen(QColor(GOLD),1))
            p.setBrush(QColor(MINT if at==x and self.n else "#622825"))
            p.drawRect(QRectF(-3,-3,6,6))
            p.restore()
        p.end()


class PassiveMap(QWidget):
    selected=Signal(object)
    painted=Signal(object,bool)
    ambiguous=Signal(object)
    def __init__(self,art):
        super().__init__()
        self.art=art
        self.setMinimumSize(380,260)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.scale=1
        self.shift=QPointF()
        self.keys={}
        self.pick=self.hot=self.drag=None
        self.spots=[]
        self.auto=True
        self.back=None
        self.duelist=False
        self.initial_branch=False
        self.grid=defaultdict(list)
        self.namespace=None
        self.editing=False
        self.stroke={}
        self.drawing=False
        self.pulsed=set()
        self.burst=Transition(self,470)
        self.camera=Transition(self,260)
        self.camera.valueChanged.connect(self.move_view)
        self.target=None
        self.arrival=Transition(self,260)
        self.moved=False

    def set_motion(self,enabled):
        for effect in (self.burst,self.camera,self.arrival):effect.set_enabled(enabled)
        if not enabled:self.move_view(0.)

    def set_edit(self,enabled):
        self.editing=enabled
        self.cancel()

    def cancel(self):
        self.stroke.clear()
        self.drag=None
        self.drawing=False
        self.setCursor(Qt.CursorShape.CrossCursor if self.editing else Qt.CursorShape.OpenHandCursor)
        self.update()

    def hideEvent(self,event):
        self.cancel()
        self.burst.reset()
        self.camera.reset()
        self.arrival.reset()

    def showEvent(self,event):
        self.arrival.play()

    def leaveEvent(self,event):
        self.hot=None
        self.update()

    def move_view(self,left):
        if self.target is None:return
        start,offset,scale,shift=self.target
        self.scale=start*left+scale*(1-left)
        self.shift=offset*left+shift*(1-left)
        if left==0:self.target=None
        self.update()

    def glide(self,scale,shift):
        self.target=None
        self.camera.reset()
        self.target=(self.scale,self.shift,scale,shift)
        if self.camera.enabled and self.isVisible():self.camera.play()
        else:self.move_view(0.)

    def set_grid(self,namespace):
        if namespace==self.namespace:return
        self.namespace=namespace
        self.grid.clear()
        for key,node in NODES.items():
            if key.rpartition(":")[0]!=namespace:continue
            if "x" in node and "y" in node and node.get("icon") and not node.get("isMastery"):
                self.grid[int(node["x"]//1500),int(node["y"]//1500)].append(key)

    def set_rows(self,rows,pick,duelist):
        self.cancel()
        keys=defaultdict(list)
        for row in rows:
            key=HASH.get(row.entry.key)
            if "x" in NODES.get(key,{}):
                keys[key].append(row)
        self.set_grid(next(iter(keys),"").rpartition(":")[0])
        changed=set(keys)!=set(self.keys)
        self.keys=keys
        if changed:self.spots=[]
        self.duelist=duelist
        self.pick=pick
        self.hot=None
        self.near=set(keys)
        for k in keys:
            v=NODES[k]
            self.near.update(str(n) for n in v.get("in",[])+v.get("out",[]) if "x" in NODES.get(str(n),{}))
        if changed and (not self.editing or self.auto):
            self.fit(initial=True)
        self.update()

    def fit(self,initial=False):
        self.initial_branch=initial
        self.target=None
        self.camera.reset()
        self.auto=True
        if not self.keys:
            return
        xs=[NODES[k]["x"] for k in self.keys]
        ys=[NODES[k]["y"] for k in self.keys]
        self.scale=min(.42,(self.width()-80)/(max(xs)-min(xs)+1),(self.height()-76)/(max(ys)-min(ys)+1))
        self.shift=QPointF(self.width()/2,self.height()/2)-QPointF((max(xs)+min(xs))/2,(max(ys)+min(ys))/2)*self.scale
        # Small windows open on a readable branch. Explicit overview always fits all nodes.
        if initial and self.height()<400 and self.scale<.14 and not self.editing and self.pick:
            key=HASH.get(self.pick.entry.key)
            if key in self.keys:
                self.scale=.14
                node=NODES[key]
                self.shift=QPointF(self.width()/2,self.height()/2)-QPointF(node["x"],node["y"])*self.scale
        self.update()

    def resizeEvent(self,event):
        if self.auto:
            self.fit(initial=self.initial_branch)

    def pos(self,k):
        v=NODES[k]
        return QPointF(v["x"],v["y"])*self.scale+self.shift

    def zoom(self,amount,anchor=None):
        if self.drawing:return
        self.target=None
        self.camera.reset()
        anchor=anchor or QPointF(self.width()/2,self.height()/2)
        new=max(.004,min(.85,self.scale*amount))
        self.shift=anchor+(self.shift-anchor)*(new/self.scale)
        self.scale=new
        self.auto=False
        self.update()

    def focus(self,row):
        self.pick=row
        key=HASH.get(row.entry.key)
        if key in self.keys:
            self.auto=False
            scale=max(.27,self.scale)
            node=NODES[key]
            self.glide(scale,QPointF(self.width()/2,self.height()/2)-QPointF(node["x"],node["y"])*scale)
        self.update()

    def wheelEvent(self,event):
        self.zoom(1.22 if event.angleDelta().y()>0 else 1/1.22,event.position())

    def mouseDoubleClickEvent(self,event):
        if not self.editing:self.fit()
        elif self.hit(event.position()):self.mousePressEvent(event)

    def hit(self,point):
        return min(((hypot((point-pos).x(),(point-pos).y()),k) for pos,r,k in self.spots
                    if k in self.keys and (point-pos).manhattanLength()<max(8,r*1.4)),default=(0,None))[1]

    def paint_to(self,point):
        # Intersect segments so rapid mouse motion cannot skip small intermediate nodes.
        delta=point-self.drag
        length=QPointF.dotProduct(delta,delta)
        if length:
            for pos,r,k in self.spots:
                if k not in self.keys or k in self.stroke:continue
                t=max(0.,min(1.,QPointF.dotProduct(pos-self.drag,delta)/length))
                d=pos-(self.drag+delta*t)
                if hypot(d.x(),d.y())>max(3,r*.8):continue
                candidates=[v for v in self.keys[k] if not v.outside]
                if len(candidates)==1:self.stroke[k]=candidates[0]
        self.drag=point
        self.update()

    def mousePressEvent(self,event):
        if event.button()!=Qt.MouseButton.LeftButton:return
        self.target=None
        self.camera.reset()
        self.moved=False
        self.drag=event.position()
        self.start=self.drag
        key=self.hit(self.drag)
        if self.editing and key:
            options=[r for r in self.keys[key] if not r.outside]
            if len(options)>1:
                self.cancel()
                self.ambiguous.emit(options)
                return
            if options:
                self.drawing=True
                self.adding=options[0].state!=OK
                self.stroke[key]=options[0]
                self.update()
                return
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseReleaseEvent(self,event):
        if event.button()!=Qt.MouseButton.LeftButton or self.drag is None:return
        if self.drawing:
            self.paint_to(event.position())
            batch=list(self.stroke.values())
            self.cancel()
            self.painted.emit(batch,self.adding)
            return
        self.drag=None
        self.setCursor(Qt.CursorShape.CrossCursor if self.editing else Qt.CursorShape.OpenHandCursor)
        key=self.hit(event.position())
        if key and not self.moved and (event.position()-self.start).manhattanLength()<5:
            options=self.keys[key]
            self.pick=options[(options.index(self.pick)+1)%len(options)] if self.pick in options else options[0]
            self.selected.emit(self.pick)
            self.update()

    def mouseMoveEvent(self,event):
        if self.drawing:
            self.paint_to(event.position())
        elif self.drag is not None:
            if not self.moved and (event.position()-self.start).manhattanLength()<5:return
            self.moved=True
            self.auto=False
            self.shift+=event.position()-self.drag
            self.drag=event.position()
            self.update()
        else:
            key=self.hit(event.position())
            if key!=self.hot:
                self.hot=key
                tip=[]
                if key:
                    title,en=names(self.keys[key][0].entry)
                    tip.append('<b style="color:#ffda8b;font-size:16px">'+escape(title)+'</b>')
                    if en:tip.append('<span style="color:#cdb59a">'+escape(en)+'</span>')
                    for line in NODES[key].get("stats",[])[:5]:
                        raw=re.sub(r"\[(?:[^\]|]+\|)?([^\]]+)\]",r"\1",line)
                        tip.append('<span style="color:#bfc7ff">'+escape(from_en(raw) or russian(raw))+'</span>')
                    for r in self.keys[key]:
                        tip.append(f'<b style="color:{COLORS[r.state]}">'+escape(r.entry.context+"  ·  "+r.state)+'</b>')
                self.setToolTip("<br>".join(tip))
                self.update()

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing|QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(self.rect(),QColor("#0d1116"))
        halo(p,self.width()*.5,self.height()*.48,max(self.width(),self.height())*.6,"#27333c",80)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if self.duelist:
            if self.back is None:
                self.back=QPixmap(str(ART/"background-duelist.webp")).copy(0,0,1500,1500)
            p.setOpacity(.10)
            sprite(p,self.back,self.width()/2,self.height()/2,max(self.width(),self.height()))
            p.setOpacity(1)
        if not self.keys:
            write(p,0,50,self.width(),20,"Нет узлов для выбранного фильтра",GRAY,14,False,True)
        self.spots=[]
        if self.keys and self.scale>.022:
            corner=(QPointF(-120,-120)-self.shift)/self.scale
            end=(QPointF(self.width()+120,self.height()+120)-self.shift)/self.scale
            context=set()
            for col in range(int(corner.x()//1500),int(end.x()//1500)+1):
                for line in range(int(corner.y()//1500),int(end.y()//1500)+1):
                    context.update(self.grid[col,line])
            context-=self.near
            p.setOpacity(.22)
            p.setPen(QPen(QColor("#806b59"),1))
            for k in context:
                a=self.pos(k)
                for other in NODES[k].get("out",[]):
                    if str(other) in context or str(other) in self.near:
                        p.drawLine(a,self.pos(str(other)))
            p.setOpacity(.18)
            for k in context:
                pos=self.pos(k)
                if self.rect().adjusted(-25,-25,25,25).contains(pos.toPoint()):
                    size=max(5,min(38,self.scale*116))*(1.55 if NODES[k].get("isNotable") else 1)
                    sprite(p,self.art.node(k),pos.x(),pos.y(),size)
            p.setOpacity(1)
        def marked(k):
            return self.adding if k in self.stroke else any(r.state==OK for r in self.keys[k])
        for key in self.near:
            for n in NODES[key].get("out",[]):
                n=str(n)
                if n not in self.near:
                    continue
                a,b=self.pos(key),self.pos(n)
                current=key in self.keys and n in self.keys
                owned=current and marked(key) and marked(n)
                path=QPainterPath(a)
                link=next((x for x in NODES[key].get("connections",[]) if str(x["to"])==n),{})
                if link.get("orbit") and "orbitX" in link:
                    center=QPointF(link["orbitX"],link["orbitY"])*self.scale+self.shift
                    mid=(a+b)/2
                    d=mid-center
                    length=hypot(d.x(),d.y())
                    radius=hypot((a-center).x(),(a-center).y())
                    if length>1 and radius/length<1.6:
                        path.quadTo(center+d*(2*radius/length-1),b)
                    else:
                        path.lineTo(b)
                else:
                    path.lineTo(b)
                if owned:
                    p.setPen(QPen(QColor(132,232,158,56),8))
                    p.drawPath(path)
                p.setPen(QPen(QColor("#c1f3ab" if owned else "#b69965" if current else "#4c3b31"),3 if owned else 2 if current else 1))
                p.drawPath(path)
        key_order=sorted(self.near,key=lambda k:(k in self.keys,k==self.hot or bool(self.pick and HASH.get(self.pick.entry.key)==k)))
        for k in key_order:
            pos=self.pos(k)
            if not self.rect().adjusted(-50,-50,50,50).contains(pos.toPoint()):
                continue
            x,y=pos.x(),pos.y()
            node=NODES[k]
            major=node.get("isNotable") or node.get("isKeystone")
            r=max(3.2,min(22,self.scale*67))*(1.35 if major else 1)
            if k not in self.keys:
                p.setOpacity(.24)
                sprite(p,self.art.node(k),x,y,r*1.6)
                p.setOpacity(1)
                continue
            group=self.keys[k]
            chosen=any(row is self.pick for row in group)
            row=self.pick if chosen else group[0]
            tone=COLORS[row.state]
            if k in self.stroke:tone=MINT if self.adding else "#f88969"
            lit=marked(k)
            if lit:halo(p,x,y,r*2.35,"#80ec9b",155)
            if k in self.pulsed and self.burst.remaining:
                t=self.burst.remaining
                p.save()
                p.setOpacity(t)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(MINT if lit else GOLD),1.6))
                ring=r+3+24*(1-t)
                p.drawEllipse(pos,ring,ring)
                for i in range(8):
                    v=QPointF(cos(pi*i/4),sin(pi*i/4))
                    p.drawLine(pos+v*(ring+3),pos+v*(ring+3+7*t))
                p.restore()
            if chosen or k==self.hot:
                halo(p,x,y,r*2.7,GOLD,140)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(WHITE),1.6))
                p.drawEllipse(pos,r+5,r+5)
            p.setPen(QPen(QColor(tone),1.2 if r<8 else 2))
            p.setBrush(QColor("#17191b"))
            p.drawEllipse(pos,r,r)
            if r>=3:
                clip=QPainterPath()
                clip.addEllipse(pos,r-1,r-1)
                p.save()
                p.setClipPath(clip)
                sprite(p,self.art.node(k),x,y,r*2)
                p.restore()
                if major:
                    prefix="Keystone" if node.get("isKeystone") else "Notable"
                    sprite(p,self.art.atlas("frame",prefix+"FrameAllocated"),x,y,r*1.95)
            else:
                p.setBrush(QColor(tone))
                p.drawEllipse(pos,r-2,r-2)
            if lit and r>=6:
                badge=pos+QPointF(-.7*r,.7*r)
                b=min(8.,max(4.,r*.48))
                p.setBrush(QColor("#213d30"))
                p.setPen(QPen(QColor("#b4efaa"),1.4))
                p.drawEllipse(badge,b,b)
                mid=badge+QPointF(-.12*b,.32*b)
                p.drawLine(badge-QPointF(.46*b,0),mid)
                p.drawLine(mid,badge+QPointF(.5*b,-.38*b))
            if len(group)>1 and r>7:
                write(p,x+r-4,y-r-10,15,16,len(group),WHITE,11,True,True)
            self.spots.append((pos,r,k))
        if self.arrival.remaining:
            p.fillRect(self.rect(),QColor(18,12,10,int(165*self.arrival.remaining)))
        p.end()
