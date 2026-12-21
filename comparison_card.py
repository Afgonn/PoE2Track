"""Passive loot comparison. The recommendation and the plan score are separate."""
from dataclasses import dataclass
import re
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QFontMetrics, QLinearGradient, QPainter, QPen
from catalog import label
from item_card import ItemCard, GOLD, GREEN, MUTED, WHITE, TINT
from modifiers import russian, normalized_mod
from visuals import font, item_name
from model import Entry, Source, Row
from equipment import Rating
from upgrade import Advice

RED="#ff968b"
PALETTE={
    "better":(GREEN,"#144535","↑"),
    "worse":(RED,"#592326","↓"),
    "caution":("#ffce78","#52351c","!"),
    "neutral":("#b6cfee","#24334a","·"),
}


@dataclass(frozen=True)
class Comparison:
    row: Row
    candidate: Entry
    report: Rating
    stage: str
    source: Source
    goal_source: Source
    equipped: Entry | None
    decision: Advice


def _name(item):
    return item.display_name or item.unique or item.item or "Без названия"


class ComparisonCard(ItemCard):
    def fill(self,content,area):
        self.content=c=content
        self.title=_name(c.candidate)
        self.tint, self.bg, self.symbol=PALETTE[c.decision.tone]
        row=c.row
        self.old=row.rating.score if c.equipped and row.rating and not row.outside else None
        self.new=c.report.score if not row.outside else None
        w=min(490,area.width()-24)
        limit=area.height()-36
        self.reason=" ".join(c.decision.reason.split())
        fm=QFontMetrics(font(14))
        height=fm.boundingRect(0,0,w-38,1000,Qt.TextFlag.TextWordWrap,self.reason).height()
        self.banner=64+max(fm.height(),height)
        self.lines=list(c.decision.changes)
        self.goal_lines=[]
        if not row.outside and (not c.report.blocked or c.report.incomplete_plan):
            for a in c.report.affixes:
                if a.weight:
                    value="—"
                    if a.found:
                        actual=russian(normalized_mod(a.found))
                        roll=re.match(r"^(?:Добавляет от )?([+-]?\d+(?:[.,]\d+)?%?)(?: до (\d+))? ",actual)
                        value=(roll[1]+("–"+roll[2] if roll[2] else "")) if roll else ("Есть" if a.met else "Частично")
                        if " + " in actual:value="Есть" if a.met else "Частично"
                    sign,color=("✓",GREEN) if a.met else ("◆",GOLD) if a.found else ("–",MUTED)
                    self.goal_lines.append((sign+"  "+russian(a.target),value,color))
        self.footers=[]
        if c.equipped:
            origin=c.equipped.source or (row.automatic or row).origin
            self.footers.append("Надето   ·   "+(str(origin) if origin else "источник неизвестен"))
        self.footers.append("Находка   ·   "+str(c.source))
        if not row.outside:self.footers.append("Цель   ·   "+str(c.goal_source))
        # Reserve the verdict, item names and provenance before optional details.
        h=self.banner+122+len(self.footers)*16+20
        self.lines=self.lines[:max(0,(limit-h-26)//25)]
        if self.lines:h+=26+25*len(self.lines)
        self.goal_lines=self.goal_lines[:max(0,min(3 if self.lines else 5,(limit-h-28)//22))]
        if self.goal_lines:h+=28+22*len(self.goal_lines)
        self.setFixedSize(w,min(h,limit))
        self.update()

    def paintEvent(self,event):
        if not hasattr(self,"content"):return
        c=self.content
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w,h=self.width(),self.height()
        mid=w//2
        left=Qt.AlignmentFlag.AlignLeft
        right=Qt.AlignmentFlag.AlignRight
        center=Qt.AlignmentFlag.AlignHCenter
        def put(x,y,width,height,s,size=14,color=WHITE,bold=False,align=left,wrap=False):
            f=font(size,bold)
            p.setFont(f)
            p.setPen(QColor(color))
            if not wrap:s=QFontMetrics(f).elidedText(s,Qt.TextElideMode.ElideRight,int(width))
            flags=align|Qt.AlignmentFlag.AlignVCenter
            if wrap:flags=flags|Qt.TextFlag.TextWordWrap
            p.drawText(QRectF(x,y,width,height),flags,s)
        def rect(x,y,width,height,color):
            p.fillRect(QRectF(x,y,width,height),QColor(color))
        rect(0,0,w,h,"#110f11")
        g=QLinearGradient(0,0,w,self.banner)
        g.setColorAt(0,QColor(self.bg))
        g.setColorAt(1,QColor("#191517"))
        p.fillRect(1,1,w-2,self.banner,g)
        p.setPen(QPen(QColor(self.tint),1.5))
        p.save()
        p.translate(37,31)
        p.rotate(45)
        p.drawRect(QRectF(-13,-13,26,26))
        p.restore()
        symbol=self.symbol
        if symbol=="·":symbol="=" if c.equipped and not self.lines and self.new==self.old and self.new is not None else "i"
        put(19,12,36,36,symbol,22,self.tint,True,center)
        title=c.decision.title.upper()
        size=22
        while size>14 and QFontMetrics(font(size,True)).horizontalAdvance(title)>w-85:size-=1
        put(67,9,w-84,42,title,size,self.tint,True)
        put(19,53,w-38,self.banner-63,self.reason,14,WHITE,False,left,True)
        y=self.banner
        rect(1,y,w-2,1,self.tint)
        slot=label(c.row.entry.key).split(" / ")[0]
        goal=item_name(c.row.entry)
        plan="Вне плана" if c.row.outside else "Цель  ·  "+(goal or "этап")
        put(18,y+3,mid-22,27,slot+"   /   "+c.stage,13,GOLD,True)
        put(mid+4,y+3,mid-22,27,plan,13,MUTED,False,right)
        y+=33
        for x,item,name,score,grade in ((15,c.equipped,"НАДЕТО",self.old,c.row.rating),
                                        (mid+8,c.candidate,"НАХОДКА",self.new,c.report)):
            width=mid-23
            rect(x,y,width,80,"#252022")
            put(x+10,y+3,width-20,21,name,11,MUTED,True)
            tint=TINT.get(grade.rarity,WHITE) if grade else WHITE
            put(x+10,y+22,width-20,24,_name(item) if item else "Вещь не указана",15,tint,True)
            if score is not None:
                put(x+10,y+46,width-20,24,f"{score} / 100  по плану",14,WHITE,True)
                rect(x+10,y+71,width-20,3,"#514644")
                rect(x+10,y+71,(width-20)*score/100,3,GOLD)
            else:
                hint="Без оценки по плану" if item else "Откройте слот экипировки"
                if grade and grade.incomplete_plan:hint=grade.progress
                put(x+10,y+46,width-20,24,hint,13,MUTED)
        put(mid-10,y+23,20,30,"→",15,GOLD,True,center)
        y+=89
        if self.lines:
            put(18,y,w-36,26,"ПРИ ЗАМЕНЕ",11,GOLD,True)
            put(w-185,y,66,26,"Сейчас",12,MUTED,False,right)
            put(w-100,y,66,26,"Станет",12,MUTED,False,right)
            y+=26
            for i,line in enumerate(self.lines):
                if i%2==0:rect(14,y,w-28,25,"#1e1a1b")
                match=re.match(r"^([↑↓↕])\s*(\S+)\s*→\s*(\S+)\s+(.+)$",line)
                if match:
                    sign,a,b,stat=match.groups()
                    shade={"↑":GREEN,"↓":RED,"↕":GOLD}[sign]
                    put(19,y,w-222,25,stat[:1].upper()+stat[1:])
                    put(w-200,y,81,25,a,14,MUTED,False,right)
                    put(w-119,y,23,25,"→",13,MUTED,False,center)
                    put(w-102,y,68,25,b,14,shade,True,right)
                    put(w-34,y,20,25,sign,14,shade,True,center)
                else:put(19,y,w-38,25,line)
                y+=25
        if self.goal_lines:
            put(18,y+3,w-156,25,"РАСПОЗНАННЫЕ ЦЕЛИ" if c.report.incomplete_plan else "ЦЕЛИ ЭТАПА",11,GOLD,True)
            put(w-140,y+3,106,25,"На находке",12,MUTED,False,right)
            y+=28
            for line,value,color in self.goal_lines:
                put(18,y,w-138,22,line,14,color)
                put(w-116,y,82,22,value,14,color,True,right)
                y+=22
        rect(15,y+7,w-30,1,"#544235")
        for i,line in enumerate(self.footers):
            put(18,y+12+i*16,w-36,16,line,11,MUTED)
        p.setPen(QPen(QColor("#997749"),1))
        p.drawRect(0,0,w-1,h-1)
        p.end()
