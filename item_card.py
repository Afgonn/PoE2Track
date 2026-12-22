"""Passive, non-activating item inspection for the gear board."""
import re
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QWidget
from catalog import label
from modifiers import russian, normalized_mod, ROLL_LIMITS
from model import EARLY
from visuals import item_name, font

GOLD="#e4c28a"
GREEN="#7ee2b0"
BLUE="#aaaaff"
MUTED="#b4b6b5"
WHITE="#f1ede4"
ORANGE="#efa66b"
TINT={"Редкий":"#ffdf78","Волшебный":"#aaaaff","Уникальный":"#e79150","Обычный":"#e4ddd0"}
FLAGS=(Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.FramelessWindowHint |
       Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.WindowTransparentForInput)


def item_lines(row,have,grade,stage,source,goal_source):
    """Structured plain text only, including untrusted imported notes."""
    goal=row.entry
    slot=label(goal.key).split(" / ")[0]
    target=item_name(goal) or slot
    rarity=grade.rarity if grade else ""
    actual=(have.display_name or have.unique or have.item) if have else ""
    title=actual or target
    detail=(have.item if have and have.item!=title else "") or slot
    lines=[]
    def add(content,color=WHITE,size=14,bold=False):
        if content:lines.append((content,color,size,bold))
    def rule():
        lines.append(("",GOLD,0,False))
    if have:
        add("  ·  ".join(filter(None,["На персонаже",rarity,detail if detail!=slot else slot])),MUTED,13)
        params=[]
        for line in have.mods:
            if re.match(r"^(?:Физический урон|Урон от \w+|Атак в секунду|Шанс крит\. попадания|Броня|Уклонение|Энергетический щит|Требуется|Physical Damage|Elemental Damage|Attacks per Second|Critical Hit Chance|Armour|Evasion Rating|Energy Shield|Requires)\s*:",line,re.I):
                params.append(re.sub(r"\s*\([a-z]+\)$","",line))
        for line in params[:5]:add(line,WHITE,13)
        rule()
    add("  ·  ".join(dict.fromkeys([slot,stage]+([target] if actual and not row.outside else []))),GOLD,13,True)
    if goal.start and not row.outside:
        add(f"По плану с уровня {goal.start}"+("   ·   пока рано" if row.state==EARLY else ""),ORANGE if row.state==EARLY else MUTED,13)
    if row.outside:add("Вне выбранного этапа",MUTED,13)
    if row.automatic:add("Ручная отметка  ·  "+row.state,MUTED,12)
    if grade and grade.score is not None:
        add(f"{grade.score} / 100   ·   {grade.verdict}",GREEN if grade.good else GOLD,16,True)
        add(grade.coverage,WHITE,13)
    elif have and grade and not row.outside:
        add(grade.progress if grade.incomplete_plan else grade.verdict,ORANGE,14,True)
    if grade and grade.affixes:
        rule()
        compare=bool(have and (not grade.blocked or grade.incomplete_plan))
        add("НА ВЕЩИ    →    ЦЕЛЬ ЭТАПА" if compare else "СВОЙСТВА ЦЕЛИ",MUTED,11,True)
        for a in grade.affixes[:7]:
            if not compare or not a.weight:add(russian(a.target),BLUE if a.weight else MUTED)
            elif a.met:add("✓  "+a.comparison,GREEN)
            elif a.found:add("◆  "+a.comparison,GOLD)
            else:add("–  "+russian(a.target),BLUE)
        if len(grade.affixes)>7:add("Ещё свойств в карточке слота  ·  "+str(len(grade.affixes)-7),MUTED,12)
    elif grade and not goal.unique and not row.outside:
        add(goal.note.splitlines()[-1] if goal.note else "",BLUE)
    if grade and not row.outside and (grade.blocked or goal.unique):add(grade.tip,MUTED,13)
    if have:
        shown={normalized_mod(a.found) for a in grade.affixes if a.found} if grade and (not grade.blocked or grade.incomplete_plan) else set()
        extras=[russian(ROLL_LIMITS.sub("",m)) for m in have.mods if m and ":" not in m and normalized_mod(m) not in shown]
        if extras:
            rule()
            add("ДРУГИЕ СВОЙСТВА ВЕЩИ",MUTED,11,True)
            for extra in extras[:8]:add(extra,BLUE,13)
            if len(extras)>8:add("Ещё свойств  ·  "+str(len(extras)-8),MUTED,12)
    rule()
    if source:add(str(source),MUTED,11)
    add("Цель  ·  "+str(goal_source),MUTED,11)
    return title,TINT.get(rarity,GOLD),lines


class ItemCard(QWidget):
    def __init__(self):
        super().__init__(None,FLAGS)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.lines=[]
        self.title=""
        self.tint=GOLD

    def fill(self,content,area):
        self.content=content
        self.title,self.tint,lines=content
        width=min(448,area.width()-24)
        self.lines=[]
        y=60
        for line,color,size,bold in lines:
            if not size:
                self.lines.append((y,10,None,"",""))
                y+=10
                continue
            f=font(size,bold)
            metrics=QFontMetrics(f)
            line=" ".join(line.split())
            rect=metrics.boundingRect(0,0,width-38,1000,Qt.TextFlag.TextWordWrap,line)
            if rect.height()>metrics.height()*2+3 or metrics.horizontalAdvance(max(line.split(),key=len,default=""))>width-38:
                line=metrics.elidedText(line,Qt.TextElideMode.ElideRight,width-38)
                h=metrics.height()+4
            else:h=max(metrics.height(),rect.height())+4
            self.lines.append((y,h,f,color,line))
            y+=h
        limit=area.height()-36
        if y+12>limit:
            footer=self.lines[-2:]
            self.lines=[row for row in self.lines[:-len(footer)] if row[0]+row[1]<limit-34-sum(r[1] for r in footer)]
            y=self.lines[-1][0]+self.lines[-1][1]+4 if self.lines else 62
            self.lines.append((y,20,font(12),MUTED,"…   Подробности в карточке слота"))
            y+=22
            for _,h,f,c,line in footer:
                self.lines.append((y,h,f,c,line))
                y+=h
        self.setFixedSize(width,min(limit,y+12))
        self.update()

    def near(self,point,area):
        x=point.x()+24
        if x+self.width()>area.right()-5:x=point.x()-self.width()-24
        x=max(area.left()+5,min(x,area.right()-self.width()-5))
        y=max(area.top()+5,min(point.y()-90,area.bottom()-self.height()-5))
        self.move(x,y)
        self.show()

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w,h=self.width(),self.height()
        p.fillRect(self.rect(),QColor("#0e1114"))
        tint=QColor(self.tint)
        faded=QColor(self.tint)
        faded.setAlpha(96)
        p.setPen(QPen(faded,1))
        p.drawRect(3,3,w-7,h-7)
        g=QLinearGradient(0,0,0,53)
        g.setColorAt(0,tint.darker(320))
        g.setColorAt(1,QColor("#14171a"))
        p.fillRect(4,4,w-8,47,g)
        p.setPen(QPen(tint,1))
        p.drawRect(0,0,w-1,h-1)
        p.drawLine(1,51,w-2,51)
        for x in (22,w-22):
            p.save()
            p.translate(x,27)
            p.rotate(45)
            p.drawRect(QRectF(-5,-5,10,10))
            p.fillRect(-2,-2,4,4,tint)
            p.restore()
        title=QFont("Georgia")
        title.setPixelSize(18)
        title.setBold(True)
        p.setFont(title)
        p.drawText(QRectF(37,3,w-74,47),Qt.AlignmentFlag.AlignCenter,QFontMetrics(title).elidedText(self.title,Qt.TextElideMode.ElideRight,w-76))
        for y,height,f,color,line in self.lines:
            if not f:
                p.setPen(QPen(faded,1))
                p.drawLine(56,y+5,w//2-9,y+5)
                p.drawLine(w//2+9,y+5,w-56,y+5)
                p.fillRect(w//2-2,y+3,4,4,faded)
                continue
            p.setFont(f)
            p.setPen(QColor(color))
            p.drawText(QRectF(15,y,w-30,height),Qt.AlignmentFlag.AlignCenter|Qt.TextFlag.TextWordWrap,line)
        p.end()
