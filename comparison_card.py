"""Click-through body of the loot comparison. The recommendation and the plan score are separate."""
from dataclasses import dataclass
import re
from PySide6.QtCore import Qt, QRectF, QSizeF
from PySide6.QtGui import QColor, QFontMetrics, QLinearGradient, QPainter, QPen, QTextDocument, QAbstractTextDocumentLayout, QPalette
from catalog import label
from item_card import ItemCard, GOLD, GREEN, MUTED, WHITE, TINT
from modifiers import russian, normalized_mod
from visuals import font, item_name
from model import Entry, Source, Row
from equipment import Rating
from upgrade import Advice, read_item_stats, ITEM_HEADERS
from loot_actions import BASE, WIDTH, RIM, RULE, PAD
from gear_details import _split
from trade_clipboard import Listing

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
    saved: bool = False
    listing: Listing | None = None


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
        w=min(WIDTH,area.width()-24)
        self.reason=" ".join(c.decision.reason.split())
        fm=QFontMetrics(font(14))
        height=fm.boundingRect(0,0,w-38,1000,Qt.TextFlag.TextWordWrap,self.reason).height()
        self.banner=64+max(fm.height(),height)
        self.lines=list(c.decision.changes)
        if c.listing:
            stats,_,req=read_item_stats(c.candidate)
            before=read_item_stats(c.equipped)[0] if c.equipped else {}
            def value(k,values):
                if k not in values:return "—"
                suffix="%" if k in ("шанс крит. попадания","шанс блока") else ""
                return "–".join(f"{n:g}" for n in values[k])+suffix
            for key in dict.fromkeys(ITEM_HEADERS.values()):
                if key not in stats:continue
                # Numeric headers are observations. Only Advice supplies a direction.
                if any(line.endswith(" "+key) for line in self.lines):continue
                self.lines.append(f"· {value(key,before)} → {value(key,stats)} {key}")
            self.requirements="   ".join(f"{caption} {req[k]}" for k,caption in (
                ("level","Ур."),("str","Сил."),("dex","Ловк."),("int","Инт.")) if k in req)
        self.goal_lines=[]
        previous={a.target:a for a in row.rating.affixes} if row.rating else {}
        if not row.outside and (not c.report.blocked or c.report.incomplete_plan):
            for a in c.report.affixes:
                if a.weight:
                    if c.listing:
                        name,goal=_split(a.target)
                        def amount(affix):
                            if not affix or not affix.found:return "—"
                            title,val=_split(affix.found)
                            if title==name and " + " not in affix.found and val:return val
                            return "Есть" if affix.met else "Часть"
                        old=previous.get(a.target)
                        self.goal_lines.append((name,amount(old),amount(a),goal or "см. цель",
                                                GREEN if a.met else GOLD if a.found else MUTED))
                        continue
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
            self.footers.append(("Было   ·   " if c.saved else "Надето   ·   ")+(str(origin) if origin else "источник неизвестен"))
        if c.listing:
            price=c.listing.price or "не скопирована"
            self.footers.insert(0,"Цена   ·   "+price+"      "+self.requirements)
            self.footers.append(str(c.source)+("   ·   без данных о редкости" if c.listing.inferred and not c.candidate.unique else ""))
        else:
            self.footers.append(("Надето   ·   " if c.saved else "Находка   ·   ")+str(c.source))
        if not row.outside:self.footers.append("Цель   ·   "+str(c.goal_source))
        self.page=0
        self.all_changes=self.lines[:]
        self.all_goals=self.goal_lines[:]
        self.goal_count=len(self.all_goals)
        self.full_sources=self.footers[:]
        # Prioritise the first change in the supplied order over wrapping and provenance.
        limit=area.height()-8
        self.change_header=True
        first=51 if self.lines else 50 if self.goal_lines else 0
        if self.banner+122+first+5>limit and self.lines:
            self.change_header=False
            first=25
        if self.banner+122+first+5>limit:
            self.reason=fm.elidedText(self.reason,Qt.TextElideMode.ElideRight,w-38)
            self.banner=64+fm.height()
        h=self.banner+122
        if h+first+20+16*len(self.footers)>limit:
            self.footers=[]
        h+=20+16*len(self.footers) if self.footers else 5
        # Both columns share a baseline even when only one name wraps.
        names=QFontMetrics(font(15,True))
        self.name_lines=[]
        available=w//2-PAD-8-20
        for item in (c.equipped,c.candidate):
            name=_name(item) if item else "Вещь не указана"
            parts=[name]
            if h+first+names.height()<=limit and names.horizontalAdvance(name)>available:
                split=max((i for i,ch in enumerate(name) if ch==" " and
                           names.horizontalAdvance(name[:i])<=available),default=0)
                if split:parts=[name[:split],name[split+1:]]
            self.name_lines.append(parts)
        self.extra=names.height() if any(len(x)>1 for x in self.name_lines) else 0
        h+=self.extra
        reserve=28+22*min(len(self.goal_lines),5) if c.listing and self.goal_lines else 0
        header=26 if self.change_header else 0
        space=max(first,limit-h-reserve)
        self.lines=self.lines[:max(0,(space-header)//25)]
        if self.lines:h+=header+25*len(self.lines)
        self.goal_lines=self.goal_lines[:max(0,min(8 if c.listing else 3 if self.lines else 5,(limit-h-28)//22))]
        if self.goal_lines:h+=28+22*len(self.goal_lines)
        self.hidden=len(self.all_changes)-len(self.lines)+self.goal_count-len(self.goal_lines)
        self.setFixedSize(w,min(h,limit))
        if not hasattr(self,"details"):self.details=QTextDocument(self)
        self.details.setDefaultFont(font(14))
        self.details.setDocumentMargin(0)
        self.details.setPageSize(QSizeF(w-2*PAD,self.height()-32))
        self.details.setPlainText(self.full_text())
        self.setAccessibleName(c.decision.title)
        self.setAccessibleDescription(self.details.toPlainText())
        self.update()

    def full_text(self):
        c=self.content
        lines=[c.decision.title,c.decision.reason,label(c.row.entry.key)+"  ·  "+c.stage]
        for title,item,score in (("До замены" if c.saved else "Надето",c.equipped,self.old),
                                 ("Теперь надето" if c.saved else "Лот" if c.listing else "Находка",c.candidate,self.new)):
            if item:
                value=f"{score}/100" if score is not None else "без оценки"
                lines.append(f"{title}  ·  {_name(item)}  ·  {value}")
        if self.all_changes:lines.extend(["","Изменения",*self.all_changes])
        if self.all_goals:
            lines+=["","Свойство  /  Надето  /  Лот  /  Цель" if c.listing else "Цели этапа  /  Значение"]
            lines+=["  ·  ".join(row[:-1]) for row in self.all_goals]
        lines+=["","Источники",*self.full_sources]
        for heading,item in (("До замены" if c.saved else "Надето",c.equipped),
                             ("Лот" if c.listing else "Теперь надето" if c.saved else "Находка",c.candidate),
                             ("Цель",c.row.entry)):
            if item and item.mods:lines+=["",heading+"  ·  "+_name(item),*item.mods]
        return "\n".join(lines)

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
        rect(0,0,w,h,BASE)
        if self.page:
            top=(self.page-1)*self.details.pageSize().height()
            p.save()
            p.translate(PAD,16-top)
            context=QAbstractTextDocumentLayout.PaintContext()
            context.palette.setColor(QPalette.ColorRole.Text,QColor(WHITE))
            context.clip=QRectF(0,top,w-2*PAD,h-32)
            p.setClipRect(context.clip)
            self.details.documentLayout().draw(p,context)
            p.restore()
            p.setPen(QColor(RIM))
            p.drawRect(0,0,w-1,h-1)
            p.end()
            return
        g=QLinearGradient(0,0,w,self.banner)
        g.setColorAt(0,QColor(self.bg))
        g.setColorAt(1,QColor("#191c1f"))
        p.fillRect(1,1,w-2,self.banner,g)
        p.setPen(QPen(QColor(self.tint),1.5))
        p.save()
        p.translate(37,31)
        p.rotate(45)
        p.drawRect(QRectF(-13,-13,26,26))
        p.restore()
        symbol="✓" if c.saved and c.decision.tone=="better" else self.symbol
        if c.decision.title.startswith("Не удалось"):symbol="!"
        if symbol=="·":symbol="=" if c.equipped and not self.lines and self.new==self.old and self.new is not None else "i"
        put(19,12,36,36,symbol,22,self.tint,True,center)
        title=c.decision.title
        size=22
        while size>14 and QFontMetrics(font(size,True)).horizontalAdvance(title)>w-85:size-=1
        put(67,9,w-84,42,title,size,self.tint,True)
        put(19,53,w-38,self.banner-63,self.reason,14,WHITE,False,left,True)
        y=self.banner
        rect(1,y,w-2,1,self.tint)
        slot=label(c.row.entry.key).split(" / ")[0]
        goal=item_name(c.row.entry)
        plan="Вне плана" if c.row.outside else "Цель  ·  "+(goal or "этап")
        put(PAD,y+3,mid-PAD-4,27,slot+"   /   "+c.stage,13,GOLD,True)
        put(mid+4,y+3,mid-PAD-4,27,plan,13,MUTED,False,right)
        y+=33
        for x,item,name,score,grade in ((PAD,c.equipped,"До замены" if c.saved else "Надето",self.old,c.row.rating),
                                        (mid+8,c.candidate,"Теперь надето" if c.saved else "Лот Trade" if c.listing else "Находка",self.new,c.report)):
            width=mid-PAD-8
            rect(x,y,width,80+self.extra,"#212427")
            put(x+10,y+3,width-20,21,name,13,MUTED,True)
            tint=TINT.get(grade.rarity,WHITE) if grade else WHITE
            for n,line in enumerate(self.name_lines[int(x>mid)]):
                put(x+10,y+22+n*self.extra,width-20,24,line,15,tint,True)
            if not item:continue
            if score is not None:
                delta=""
                if c.listing and x>mid and self.old is not None:
                    delta=f"   ({score-self.old:+d})"
                put(x+10,y+46+self.extra,width-20,24,f"{score} / 100  по плану"+delta,14,WHITE,True)
                rect(x+10,y+71+self.extra,width-20,3,"#514644")
                rect(x+10,y+71+self.extra,(width-20)*score/100,3,GOLD)
            else:
                hint="Без оценки по плану"
                if grade and grade.incomplete_plan:hint=grade.progress
                put(x+10,y+46+self.extra,width-20,24,hint,13,MUTED)
        put(mid-10,y+23+self.extra//2,20,30,"→",15,GOLD,True,center)
        y+=89+self.extra
        if self.lines and self.change_header:
            put(18,y,w-36,26,"Характеристики и потери" if c.listing else "Изменения" if c.saved else "При замене",13,GOLD,True)
            put(w-185,y,66,26,"Было" if c.saved else "Сейчас",12,MUTED,False,right)
            put(w-100,y,66,26,"Стало" if c.saved else "Станет",12,MUTED,False,right)
            y+=26
        if self.lines:
            for i,line in enumerate(self.lines):
                if i%2==0:rect(14,y,w-28,25,"#191d20")
                match=re.match(r"^([↑↓↕·])\s*(\S+)\s*→\s*(\S+)\s+(.+)$",line)
                if match:
                    sign,a,b,stat=match.groups()
                    shade={"↑":GREEN,"↓":RED,"↕":GOLD,"·":WHITE}[sign]
                    put(19,y,w-222,25,stat[:1].upper()+stat[1:])
                    put(w-200,y,81,25,a,14,MUTED,False,right)
                    put(w-119,y,23,25,"→",13,MUTED,False,center)
                    put(w-102,y,68,25,b,14,shade,True,right)
                    put(w-34,y,20,25,sign,14,shade,True,center)
                else:put(19,y,w-38,25,line)
                y+=25
        if self.goal_lines and c.listing:
            count=f" · {len(self.goal_lines)}/{self.goal_count}" if len(self.goal_lines)<self.goal_count else ""
            put(18,y+3,w-232,25,"Свойства этапа"+count,13,GOLD,True)
            for col,title in enumerate(("Надето","Лот","Цель")):
                put(w-219+col*68,y+3,64,25,title,13,MUTED,True,right)
            y+=28
            for i,(name,old,new,goal,color) in enumerate(self.goal_lines):
                if i%2==0:rect(14,y,w-28,22,"#191d20")
                put(18,y,w-240,22,name,13)
                for col,(value,tone) in enumerate(((old,MUTED),(new,color),(goal,WHITE))):
                    put(w-219+col*68,y,64,22,value,13,tone,col==1,right)
                y+=22
        elif self.goal_lines:
            put(18,y+3,w-156,25,"Распознанные цели" if c.report.incomplete_plan else "Цели этапа",13,GOLD,True)
            put(w-140,y+3,106,25,"На вещи" if c.saved else "На находке",12,MUTED,False,right)
            y+=28
            for line,value,color in self.goal_lines:
                put(18,y,w-138,22,line,14,color)
                put(w-116,y,82,22,value,14,color,True,right)
                y+=22
        if self.footers:rect(PAD,y+7,w-2*PAD,1,RULE)
        for i,line in enumerate(self.footers):
            put(PAD,y+12+i*16,w-2*PAD,16,line,12,GOLD if c.listing and i==0 else MUTED)
        p.setPen(QPen(QColor(RIM),1))
        p.drawRect(0,0,w-1,h-1)
        p.end()
