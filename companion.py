"""Read-only, event-driven game overlay. Never receives game input."""
import re
from hotkeys import hud_hints
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QPainter,QPen,QColor,QLinearGradient,QFontMetrics
from PySide6.QtWidgets import QApplication,QWidget
from catalog import TREE as NODES,HASH,label,in_set
from model import KINDS,GEAR,SKILL,TREE,NEED,EARLY,OK,UNKNOWN,FIT,compare_item
from guide import NEW,REVISED,PLAN
from modifiers import russian
from ru_catalog import from_en
from visuals import write,sprite,halo,font,box,names,GOLD,WHITE,MINT,GRAY,COLORS,Transition

SECTIONS=("Сейчас","Камни","Экипировка","Дерево")
DEFAULTS=dict(section=0,compact=0,scale=100,opacity=94,x=1,y=12,screen=0)
LIMITS=dict(section=(0,3),compact=(0,1),scale=(75,150),opacity=(45,100),x=(0,100),y=(0,100),screen=(0,99))
WIDTH=386

def settings(raw):
    result=DEFAULTS.copy()
    for key,(low,high) in LIMITS.items():
        value=raw.get(key)
        if isinstance(value,int):result[key]=min(high,max(low,value))
    return result

def candidates(s,section):
    """Confirmed needs first. Unchecked plan entries are never called missing."""
    rows=[r for r in s.rows if not r.outside and in_set(r.entry.key,s.weapon_set) and r.state not in (OK,FIT) and
          (not section or r.entry.kind==KINDS[section-1])]
    def order(r):
        e=r.entry
        # The planner lists passives in build order, not necessarily allocation order.
        return (r.state==EARLY, r.state!=NEED, r.state not in (NEW,REVISED),
                e.start if r.state==EARLY else 0)
    rows.sort(key=order)
    return rows

def context(row):
    e=row.entry
    if e.kind==GEAR:return names(e)[0]
    if e.kind==TREE:return "Пассивка  ·  "+e.context
    return "Поддержка" if e.parent else "Навык"

def title(row):
    e=row.entry
    return (e.unique or e.item or names(e)[0]) if e.kind==GEAR else names(e)[0]

def caption(row):
    e=row.entry
    if e.parent:return "Для «"+label(e.parent).split(" / ")[0]+"»"
    if e.kind==GEAR:return e.note.splitlines()[0] if not (e.item or e.unique) and e.note else names(e)[0]
    if e.kind==TREE:return e.context
    return names(e)[1] or "Основной навык"

def status(r):
    if r.state==EARLY:return f"С уровня {r.entry.start}"
    return {PLAN:"В плане",UNKNOWN:"Проверить",NEED:"Нужно",OK:"Есть"}.get(r.state,r.state)

def level_progress(s,e):
    if s.current.level and e.start>s.current.level:
        return f"Ещё {e.start-s.current.level} ур.   ·   сейчас {s.current.level}"
    if e.start:return f"Доступно с {e.start} ур." if s.current.level else f"С {e.start} ур. по плану"
    return "Приоритет свойств" if e.mods else "Цель этапа"

def plain_stat(value):
    return re.sub(r"\[(?:[^\]|]+\|)?([^\]]+)\]",r"\1",value)

def passive_effects(entry):
    node=NODES.get(HASH.get(entry.key),{})
    stats=node.get("stats") or [entry.note or entry.key]
    return [from_en(x) or russian(x) for x in map(plain_stat,stats)]


def node_positions(rows):
    # Number each weapon set in plan order, before applying search or status filters.
    counts={}
    positions={}
    for row in rows:
        if row.entry.kind!=TREE or row.outside:continue
        group=row.entry.weapon
        counts[group]=counts.get(group,0)+1
        positions[row.requirement]=counts[group]
    return positions,counts


def short_source(source):
    if not source:return "не проверено"
    return source.name.replace("Скриншот • клавиша","Скриншот").replace("Скриншот • импорт","Импорт")+"  "+source.time

class Hud(QWidget):
    def __init__(self,art,options):
        f=Qt.WindowType
        super().__init__(None,f.Tool|f.WindowStaysOnTopHint|f.FramelessWindowHint|
                         f.WindowDoesNotAcceptFocus|f.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.art=art
        self.options=settings(options)
        self.index=0
        self.pin=None
        self.scope=None
        self.available=set()
        self.row=None
        self.queue=[]
        self.page=0
        self.pages=1
        self.s=None
        self.reveal=Transition(self,185)
        self.last_target=None

    def set_motion(self,enabled):
        self.reveal.set_enabled(enabled)

    def showEvent(self,event):
        super().showEvent(event)
        self.reveal.play()

    def hideEvent(self,event):
        self.reveal.reset()
        super().hideEvent(event)

    def area(self):
        screens=QApplication.screens()
        i=self.options["screen"]
        return (screens[i] if i<len(screens) else QApplication.primaryScreen()).availableGeometry()

    def refresh(self,s):
        if self.scope!=(s.scope,s.weapon_set):
            self.index=self.page=0
            self.pin=None
        old=self.row
        self.s=s
        self.scope=(s.scope,s.weapon_set)
        self.queue=candidates(s,self.options["section"])
        if self.pin:
            self.row=next((r for r in s.rows if r.requirement==self.pin),None)
            if self.row is None:self.pin=None
        if not self.pin:
            self.index=min(self.index,max(0,len(self.queue)-1))
            self.row=self.queue[self.index] if self.queue else None
        if not old or not self.row or self.row.requirement!=old.requirement:self.page=0
        self.content()
        self.position()
        target=(self.scope,self.options["section"],self.options["compact"],self.pin,self.page,
                self.row.requirement if self.row else None)
        if self.last_target!=target:self.reveal.play()
        self.last_target=target

    def advance(self):
        if self.page+1<self.pages and not self.options["compact"]:
            self.page+=1
        else:
            self.page=0
            if self.pin:
                self.index=next((i for i,r in enumerate(self.queue) if r.requirement==self.pin),-1)
            self.index=(self.index+1)%max(1,len(self.queue))
            self.pin=None
        self.refresh(self.s)

    def category(self,section):
        self.options["section"]=section
        self.pin=None
        self.index=self.page=0
        self.refresh(self.s)

    def focus(self,row):
        self.pin=row.requirement if row else None
        self.page=0
        self.refresh(self.s)

    def content(self):
        self.lines=[]
        self.first_effect=""
        self.bullets=[]
        self.related=[]
        self.pages=1
        self.body_height=0
        if not self.row:return
        e=self.row.entry
        if e.kind==SKILL:
            root=e.parent or e.key
            self.related=[r for r in self.s.rows if not r.outside and r.entry.kind==SKILL and
                          (r.entry.key==root or r.entry.parent==root) and r is not self.row]
            # Show four other sockets per page with their independent statuses.
            self.pages=max(1,(len(self.related)+3)//4)
            self.page=min(self.page,self.pages-1)
            self.related=self.related[self.page*4:self.page*4+4]
            self.body_height=30*len(self.related)
        else:
            if e.kind==GEAR:
                goals=self.row.rating.affixes if self.row.rating else []
                lines=[a.comparison for a in goals] or [v for v in e.note.splitlines() if v not in (e.item,e.unique)]
                hits=[a.met for a in goals]
                limit=340
            else:
                lines=passive_effects(e)
                limit=205
            self.first_effect=next((x for x in lines if x.strip()),"")
            fm=QFontMetrics(font(14))
            for idx,line in enumerate(lines):
                if e.kind==GEAR and line.strip():
                    self.bullets.append("✓" if hits and hits[idx] else "◆" if goals and goals[idx].weight==4 else "•")
                part=""
                for word in line.split():
                    if part and fm.horizontalAdvance(part+" "+word)>limit:
                        self.lines.append(part)
                        if e.kind==GEAR:self.bullets.append("")
                        part=""
                    part=(part+" "+word).strip()
                if part:self.lines.append(part)
            self.pages=max(1,(len(self.lines)+4)//5)
            self.page=min(self.page,self.pages-1)
            self.lines=self.lines[self.page*5:self.page*5+5]
            self.bullets=self.bullets[self.page*5:self.page*5+5]
            self.body_height=max(105 if e.kind==TREE else 0,len(self.lines)*21)

    def mini_effect(self):
        # The full map uses a narrower column. Keep both the value and the qualifier.
        return QFontMetrics(font(13)).elidedText(self.first_effect,Qt.TextElideMode.ElideMiddle,289)

    def position(self):
        opts=self.options
        area=self.area()
        self.key_lines=[]
        metrics=QFontMetrics(font(12,True))
        for hint in hud_hints(self.s.hotkeys,self.available):
            if self.key_lines and metrics.horizontalAdvance(self.key_lines[-1]+"    "+hint)<=360:
                self.key_lines[-1]+="    "+hint
            else:self.key_lines.append(hint)
        if not self.key_lines:self.key_lines=["Управление в окне PoE2Track"]
        height=102 if opts["compact"] else 232+self.body_height+20*(len(self.key_lines)-1)
        self.factor=min(opts["scale"]/100,(area.width()-16)/WIDTH,(area.height()-16)/height)
        self.setFixedSize(round(WIDTH*self.factor),round(height*self.factor))
        self.setWindowOpacity(opts["opacity"]/100)
        self.move(area.x()+8+round((area.width()-self.width()-16)*opts["x"]/100),
                  area.y()+8+round((area.height()-self.height()-16)*opts["y"]/100))
        self.update()

    def draw_tree(self,p,y):
        key=HASH.get(self.row.entry.key)
        root=NODES.get(key,{})
        if "x" not in root:return
        center=QPointF(83,y+52)
        p.save()
        p.setClipRect(QRectF(13,y,140,104))
        p.fillRect(QRectF(13,y,140,104),QColor("#0d090a"))
        nodes={key}
        for _ in range(4):
            nodes.update({str(v) for k in nodes for d in ("in","out") for v in NODES[k].get(d,[])
                          if "x" in NODES.get(str(v),{}) and not NODES[str(v)].get("isMastery")})
        goals={HASH.get(r.entry.key):r for r in self.s.rows if r.entry.kind==TREE and r.entry.weapon in (0,self.row.entry.weapon)}
        def pos(k):
            n=NODES[k]
            return center+QPointF(n["x"]-root["x"],n["y"]-root["y"])*.109
        for k in nodes:
            for v in NODES[k].get("out",[]):
                v=str(v)
                if v not in nodes:continue
                p.setPen(QPen(QColor("#c79a5b" if k in goals and v in goals else "#4a3e34"),1.4))
                p.drawLine(pos(k),pos(v))
        for k in sorted(nodes,key=lambda k:k==key):
            point=pos(k)
            r=12 if k==key else 6
            tint=GOLD if k==key else MINT if k in goals and goals[k].state==OK else "#bca47c" if k in goals else "#665849"
            if k==key:halo(p,point.x(),point.y(),28,GOLD,100)
            p.setBrush(QColor("#171b1e"))
            p.setPen(QPen(QColor(tint),2 if k==key else 1))
            p.drawEllipse(point,r,r)
            sprite(p,self.art.node(k),point.x(),point.y(),r*1.65)
        p.restore()

    def paintEvent(self,event):
        if not self.s:return
        p=QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing|QPainter.RenderHint.SmoothPixmapTransform)
        p.scale(self.factor,self.factor)
        h=self.height()/self.factor
        bg=QLinearGradient(0,0,WIDTH,h)
        bg.setColorAt(0,QColor("#24272a"))
        bg.setColorAt(.55,QColor("#191c1f"))
        bg.setColorAt(1,QColor("#111417"))
        p.setBrush(bg)
        p.setPen(QPen(QColor("#b08b54"),1))
        p.drawRect(QRectF(1,1,WIDTH-2,h-2))
        phase=self.reveal.remaining
        p.fillRect(QRectF(17,1,67-48*phase,2),QColor(GOLD))
        r=self.row
        s=self.s
        mini=self.options["compact"]
        tag="Закреплено" if self.pin else SECTIONS[self.options["section"]]+(f"   {self.index+1}/{len(self.queue)}" if self.queue else "")
        if self.pages>1 and not mini:tag+=f"   ·   стр. {self.page+1}/{self.pages}"
        stage=s.stage_label(s.stage)
        level=f"Ур. {s.current.level}" if s.current.level else "Ур. —"
        if not mini:
            sprite(p,QApplication.windowIcon().pixmap(68,68),32,30,31)
            write(p,55,8,244,24,s.title,WHITE,16,True)
            box(p,QRectF(304,13,65,28),"#403323","#95603c",0)
            write(p,304,13,65,28,level,MINT,14,True,True)
            write(p,55,32,245,18,stage+"   /   "+tag,GOLD,12,True)
            for i,k in enumerate(KINDS):
                x=16+i*121
                active=[t for t in s.rows if t.entry.kind==k and not t.outside and in_set(t.entry.key,s.weapon_set)]
                total=len(active)
                done=sum(t.state in (OK,FIT) for t in active)
                tint=MINT if r and r.entry.kind==k else GRAY
                known=any(t.origin for t in active)
                count=f"{done}/{total}" if known else f"—/{total}" if total else "—"
                write(p,x,55,115,19,f"{('Камни','Вещи','Узлы')[i]}   {count}",tint,12,True)
                p.fillRect(QRectF(x,77,111,3),QColor("#514034"))
                if total:p.fillRect(QRectF(x,77,111*done/total,3),QColor(MINT))
        y=6 if mini else 92
        # Only the target moves. The window, header and shortcut hints stay fixed.
        p.save()
        p.translate(7*phase,0)
        p.setOpacity(1-.38*phase)
        if r:
            e=r.entry
            color=COLORS[r.state]
            if e.kind==GEAR:
                box(p,QRectF(13,y+4,58,60),"#101214","#715130",0)
            else:
                p.setPen(QPen(QColor("#715130"),1.4))
                p.setBrush(QColor("#110d0d"))
                p.drawEllipse(QPointF(43,y+34),29,29)
            halo(p,43,y+34,39,GOLD,55+round(95*phase))
            sprite(p,self.art.icon(e),43,y+34,52)
            marker=status(r)+("  ·  вручную" if r.automatic else "")
            write(p,82,y+1,289,19,marker+"   /   "+context(r),color,13,True)
            write(p,82,y+20,289,26,title(r),WHITE,18,True)
            detail=caption(r)
            if e.kind==GEAR:
                detail=self.mini_effect() if mini and self.first_effect else level_progress(s,e)
                if not mini and r.rating and r.rating.score is not None:
                    detail=f"{r.rating.score}/100   ·   {r.rating.verdict}"
                elif not mini and r.state!=EARLY and r.rating and any(a.weight==4 for a in r.rating.affixes):
                    detail="◆  Главное для этого слота"
                elif e.unique:detail="Проверьте особый эффект"
            elif e.kind==TREE:
                detail=self.mini_effect() if self.first_effect else e.context
            elif not e.parent and self.related:
                supports=[v for v in s.rows if v.entry.parent==e.key and not v.outside]
                detail=f"Поддержки   {sum(v.state==OK for v in supports)} из {len(supports)}" if any(v.origin for v in supports) else f"Поддержки по плану   ·   {len(supports)}"
                if mini:detail=next((names(v.entry)[0] for v in supports if v.state not in (EARLY,OK)),detail)
            if not mini and e.kind==TREE:
                positions,counts=node_positions(s.rows)
                n=positions.get(r.requirement)
                detail=f"Узел {n} из {counts[e.weapon]}  ·  центр схемы" if n else "Центр схемы"
            write(p,82,y+46,289,19,detail,GOLD,13)
            if not mini:
                y+=78
                if e.kind==SKILL:
                    for rel in self.related:
                        sprite(p,self.art.icon(rel.entry),30,y+14,26)
                        write(p,54,y,215,28,names(rel.entry)[0],WHITE,14)
                        write(p,267,y,105,28,status(rel),COLORS[rel.state],12,True,True)
                        y+=30
                else:
                    if e.kind==TREE:self.draw_tree(p,y)
                    x=164 if e.kind==TREE else 30
                    for i,line in enumerate(self.lines):
                        if e.kind==GEAR:
                            bullet=self.bullets[i]
                            write(p,11,y,16,21,bullet,MINT if bullet=="✓" else GOLD,15,True,True)
                        write(p,x,y,371-x,21,line,WHITE,14)
                        y+=21
        else:
            write(p,15,y+9,355,25,"Нет открытых целей",MINT,17,True)
            write(p,15,y+36,355,21,"Выберите другой раздел или этап билда",GRAY,13)
        p.restore()
        lines=[stage+"   ·   "+tag] if mini else self.key_lines
        footer=h-20*(len(lines)-1)
        p.fillRect(QRectF(15,footer-26,355,1),QColor("#544b3f"))
        if not mini:
            src=r.origin if r and r.origin else s.build.source
            text=short_source(src)
            if not r or not r.origin:text="Цель  ·  "+text
            write(p,16,footer-50,355,19,text,GRAY,11)
        for i,line in enumerate(lines):
            write(p,12,footer-24+i*20,362,20,line,GRAY,12,True,True)
        p.end()
