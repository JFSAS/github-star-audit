"""Optional local PNGs. Only aggregate dates, counts and repository names leave the report."""
from datetime import date, timedelta
from functools import lru_cache
from math import ceil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

INK = '#152b43'
MUTED = '#526981'
GRID = '#dce5ee'
BLUE = '#3875bd'
TEAL = '#007f78'
GOLD = '#c65a15'
WIDTH = 1280


class Charts:
    def __init__(self, out, name):
        self.out = out
        self.name = name
        self.face = next((p for p in (
            '/System/Library/Fonts/Hiragino Sans GB.ttc', 'C:/Windows/Fonts/msyh.ttc',
            '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
        ) if Path(p).is_file()), None)

    @lru_cache(maxsize=12)
    def font(self, size):
        if self.face:
            return ImageFont.truetype(self.face, size)
        return ImageFont.load_default(size=size)

    def text(self, zh, en):
        return zh if self.face else en

    def canvas(self, title, subtitle, height):
        self.image = Image.new('RGB', (WIDTH, height), 'white')
        self.draw = ImageDraw.Draw(self.image)
        self.draw.rectangle((0, 0, WIDTH, 7), fill=TEAL)
        self.draw.text((46, 30), title, font=self.font(34), fill=INK)
        self.draw.text((46, 88), subtitle, font=self.font(22), fill=MUTED)
        self.draw.text((46, height-39), self.name, font=self.font(18), fill=MUTED)
        self.draw.text((WIDTH-46, height-39), 'github-star-audit   /   UTC', anchor='ra', font=self.font(18), fill=MUTED)

    def save(self, file, alt):
        self.image.save(self.out / file)
        return f'![{alt}]({file})'

    def timeline(self, metric, daily):
        days = [date.fromisoformat(day) for day, d in daily.items() if d.get(metric)]
        first, last = min(days), max(days)
        span = (last-first).days + 1
        step = ceil(span/90)
        totals = [0] * ceil(span/step)
        linked = [0] * len(totals)
        for day, d in daily.items():
            if d.get(metric):
                i = (date.fromisoformat(day)-first).days // step
                totals[i] += d[metric]
                if metric == 'sample':
                    linked[i] += d.get('linked', 0)
        is_star = metric == 'sample'
        color = BLUE if is_star else TEAL
        label = 'Star' if is_star else 'Fork'
        title = self.text(f'{label} 时间分布', f'{label} activity')
        subtitle = self.text(f'{first} 至 {last}    /    每柱 {step} 天    /    共 {sum(totals):,} 个可见样本',
                             f'{first} to {last}    /    {step} day(s) per bar    /    {sum(totals):,} observed')
        self.canvas(title, subtitle, 540)
        if any(linked):
            self.draw.text((1230, 88), self.text('橙色部分为关联候选', 'Orange: matched accounts'),
                           font=self.font(21), fill=GOLD, anchor='ra')
        left, right, bottom = 94, 1210, 425
        pitch = (right-left) / len(totals)
        width = min(70, pitch*.72)
        tick = max(1, ceil(max(totals)/4))
        height = 252 / (4*tick)
        for k in range(5):
            y = bottom - k*63
            self.draw.line((left, y, right, y), fill=GRID, width=2)
            self.draw.text((left-13, y), str(k*tick), font=self.font(19), fill=MUTED, anchor='rm')
        peak = totals.index(max(totals))
        for i, value in enumerate(totals):
            x = left + pitch*(i+.5)
            for v, fill in ((value, color), (linked[i], GOLD)):
                if v:
                    self.draw.rectangle((x-width/2, bottom-max(2, v*height), x+width/2, bottom), fill=fill)
            if i == peak or (pitch > 46 and value):
                self.draw.text((x, bottom-value*height-7), str(value), anchor='mb', font=self.font(21), fill=INK)
        ticks = min(7,len(totals))
        for j in range(ticks):
            i = round(j*(len(totals)-1)/max(1,ticks-1))
            day = first+timedelta(days=i*step)
            self.draw.text((left+pitch*(i+.5), bottom+17), day.strftime('%m-%d' if span<365 else '%Y-%m'),
                           font=self.font(19), fill=MUTED, anchor='ma')
        return self.save('stars.png' if is_star else 'forks.png', f'{label} 时间分布，每柱 {step} 天，最高 {totals[peak]}')

    def ranking(self, rows, scope):
        rows = rows[:10]
        total = rows[0]['observed']
        title = self.text('共同点星项目', 'Shared Star targets')
        subtitle = self.text(f'{scope}   /   可查 {total} 人   /   按共同账号数排序，已排除目标项目',
                             f'{total} accounts observed   /   distinct accounts per repository, excluding the target')
        self.canvas(title, subtitle, 199 + 54*len(rows))
        font = self.font(21)
        for i, r in enumerate(rows):
            y = 163 + i*54
            name = r['project']
            if font.getlength(name)>490:
                name = name[:15] + '...' + name[-17:]
            self.draw.text((46,y),name,anchor='lm',font=font,fill=INK)
            self.draw.rounded_rectangle((550,y-10,1020,y+10),6,fill=GRID)
            end = 550 + 470*r['accounts']/rows[0]['accounts']
            self.draw.rounded_rectangle((550,y-10,end,y+10),min(6,(end-550)/2),fill=TEAL)
            self.draw.text((1230,y), f"{r['accounts']}   /   {r['share']:.1%}",anchor='rm',font=font,fill=INK)
        return self.save('shared-stars.png', f'{scope}共同点星项目，前 {len(rows)} 名')
