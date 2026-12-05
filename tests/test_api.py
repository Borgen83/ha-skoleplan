import sys, types, json, asyncio, importlib.util
from datetime import date, datetime
sys.modules['aiohttp'] = types.ModuleType('aiohttp')
spec = importlib.util.spec_from_file_location('api', str(__import__('pathlib').Path(__file__).resolve().parents[1] / 'custom_components/skoleplan/api.py'))
api = importlib.util.module_from_spec(spec); sys.modules['api'] = api; spec.loader.exec_module(api)

def week_page(monday):
    from datetime import timedelta
    d = [monday + timedelta(days=i) for i in range(7)]
    f = lambda x, hm: x.strftime('%Y/%m/%d ') + hm
    appts = [
      {"subject":"L10:00-11:50\r\nHåndbold D A Hal 1 Peter\r\n#1001","description":"Håndbold D A Hal 1 Peter","start":f(d[0],'10:00'),"end":f(d[0],'11:50'),"attributes":{"Enhed":"Lektion","DpId":"1"+d[0].strftime('%d')}},
      {"subject":"XTur","description":"Ekskursion  til  museum.","start":f(d[2],'00:00'),"end":f(d[3],'00:00'),"attributes":{"Enhed":"XDatooplysninger","DpId":"124"}},
      {"subject":"XTur","description":"Samme dag","start":f(d[4],'00:00'),"end":f(d[4],'00:00'),"attributes":{"Enhed":"XDatooplysninger","DpId":"125"}},
      {"subject":"A","description":"Morgenmad \"2. rul\"","start":f(d[1],'07:30'),"end":f(d[1],'08:00'),"attributes":{"Enhed":"Aktivitet","DpId":"9"}},
    ]
    inner = json.dumps(appts)               # JSON-array
    outer = json.dumps(inner)[1:-1]         # escaped som streng i JS-objekt
    rng = f"{d[0]:%d-%m-%Y} - {d[6]:%d-%m-%Y}"
    return (f'<form><input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="vs&amp;{monday}" />'
            f'<input name="__EVENTVALIDATION" type="hidden" value="ev" /><input type="text" name="x" value="y"/>'
            f'<span>{rng} (uge)</span><script>$create(Telerik.Web.UI.RadScheduler, {{"appointments":"{outer}","x":1}});</script></form>')

class Resp:
    def __init__(s, url, text): s.url, s._t = url, text
    def raise_for_status(s): pass
    async def text(s): return s._t
    async def __aenter__(s): return s
    async def __aexit__(s, *a): pass

class FakeSession:
    def __init__(s, pw_ok='hemmelig'):
        from datetime import date
        s.logged = False; s.monday = date(2026,12,7)  # server husker næste uge
        s.pw_ok = pw_ok; s.posts = []
    def get(s, url, allow_redirects=True):
        if url.endswith('/Login.aspx'):
            return Resp(url, '<input type="hidden" name="__VIEWSTATE" value="login-vs" /><input type="hidden" name="__EVENTVALIDATION" value="e" /><input name="ctl00$OfflineContent1$iSprog" type="text" id="x" value="/gfx/flag-uk.png" /><input id="p" name="ctl00$OfflineContent1$tbPassword" type="password">')
        if not s.logged:
            return Resp(url.replace('FSkema.aspx','Logoff.aspx?accessDenied=1'), 'nope')
        return Resp(url, week_page(s.monday))
    def post(s, url, data=None, allow_redirects=True):
        from datetime import timedelta
        s.posts.append(dict(data))
        if url.endswith('/Login.aspx'):
            assert data['__VIEWSTATE'] == 'login-vs'
            st = json.loads(data.get(api.PASS_STATE) or '{}')
            if st.get('validationText') == s.pw_ok and data[api.USER_FIELD] == 'far' and data.get('ctl00$OfflineContent1$iSprog') == '/gfx/flag-uk.png':
                s.logged = True; return Resp(url.replace('Login.aspx','Forside.aspx'), 'ok')
            return Resp(url, 'login igen <input name="ctl00$OfflineContent1$tbPassword" type="password">')
        assert data['__EVENTTARGET'] == api.SCHEDULER
        assert data['__VIEWSTATE'] == f'vs&{s.monday}', data['__VIEWSTATE']
        cmd = json.loads(data['__EVENTARGUMENT'])['Command']
        s.monday += timedelta(days=7 if cmd=='NavigateToNextPeriod' else -7)
        return Resp(url, week_page(s.monday))

async def main():
    fs = FakeSession()
    c = api.SkolePlanClient(fs, 'https://x.skoleplan.skoleit.dk/', 'far', 'hemmelig')
    items, first, last = await c.fetch(3, date(2026,12,5))
    print('periode', first, last, 'antal', len(items), 'server slutter på', fs.monday)
    assert first == date(2026,11,30) and last == date(2026,12,20)
    assert fs.monday == date(2026,11,30)
    les = [i for i in items if i.enhed=='Lektion']; assert len(les)==3
    trip = [i for i in items if i.all_day]
    assert trip[0].start == date(2026,12,2) and trip[0].end == date(2026,12,3)
    same = [i for i in trip if i.summary=='Samme dag'][0]; assert (same.end - same.start).days == 1
    assert trip[0].summary == 'Ekskursion til museum.'
    assert any(i.summary=='Morgenmad "2. rul"' for i in items)
    assert isinstance(les[0].start, datetime)
    # forkert kode
    fs2 = FakeSession()
    try:
        await api.SkolePlanClient(fs2, 'https://x', 'far', 'forkert').fetch(1, date(2026,12,5)); raise SystemExit('burde fejle')
    except api.SkolePlanAuthError as e: print('auth fejl OK:', e)
    # dubletter: samme uid fjernes
    assert len({i.uid for i in items}) == len(items)
    print('ALT OK')
asyncio.run(main())

# Inddeling testet mod rigtige titler fra et efterskoleskema
REAL = [
 ("Lektion","Dansk 9A Lokale 2 Mette","lektion"),
 ("Lektion","Håndbold D A Hal 1 AB CD","lektion"),
 ("Lektion","Valgfag Yoga Salen Mette","lektion"),
 ("Lektion","Musikteater - Scene - Ole Hansen","lektion"),
 ("Lektion","Fællestime Hal 1 AB CD EF GH","moede"),
 ("Datooplysninger","Ekskursion. Afg. aften","begivenhed"),
 ("Aktivitet","Skitur Hal 2 EF GH","begivenhed"),
 ("Aktivitet","Værelsesrengøring og tjek AB CD EF","rengoering"),
 ("Aktivitet","Basismøde AB CD EF GH","moede"),
 ("Aktivitet","Morgenmad Spisesalen vik","maaltid"),
 ("Aktivitet","Mokost Spisesalen vik","maaltid"),
 ("Aktivitet","Aftensmad vik","maaltid"),
 ("Dagsprogram","Frokost - 1. spiserul","maaltid"),
 ("Dagsprogram","Aftensservering","maaltid"),
 ("Dagsprogram","Områderengøring","rengoering"),
 ("Dagsprogram","Stilletid","stilletid"),
 ("Dagsprogram","Fællesområder forlades","aften"),
 ("Dagsprogram","På egen gang","aften"),
 ("Dagsprogram","På eget værelse","aften"),
 ("Dagsprogram","Lyset er slukket/nattero","aften"),
]
bad = [(e,s,want,api.classify(e,s)) for e,s,want in REAL if api.classify(e,s)!=want]
assert not bad, bad
L = lambda g,s: api.Lesson('u',s,'Lektion',None,None,False,'lektion',g)
lab = api.group_labels([L('Lektion:1002','Engelsk 9A Lokale 2 AB'), L('Lektion:1002','Engelsk 9A Lokale 2 Hanne Jensen'), L('Lektion:1003','Musikteater - Scene')])
assert lab == {'Lektion:1002':'Engelsk 9A Lokale 2','Lektion:1003':'Musikteater - Scene'}, lab
print('INDDELING OK:', len(REAL), 'titler')

# ---------------- Årsplan
WD = ["mandag","tirsdag","onsdag","torsdag","fredag","lørdag","søndag"]
MN = ["januar","februar","marts","april","maj","juni","juli","august","september","oktober","november","december"]
def grid(year, months, texts):
    th = '<tr><th scope="col" class="rgHeader"></th>' + ''.join(f'<th class="RadGridHeaderH rgHeader">{MN[m-1]}</th><th class="RadGridHeaderH rgHeader"></th><th class="rgHeader"></th>' for m in months)[len('<th class="RadGridHeaderH rgHeader">'):] 
    th = '<tr>' + ''.join(f'<th scope="col" class="rgHeader"></th><th scope="col" class="RadGridHeaderH rgHeader">{MN[m-1]}</th><th scope="col" class="RadGridHeaderH rgHeader"></th>' for m in months) + '</tr>'
    rows = []
    for day in range(1, 32):
        tds = ''
        for m in months:
            try: d = date(year if m >= 7 or year_second is None else year_second, m, day)
            except ValueError: tds += '<td>&nbsp;</td><td>&nbsp;</td><td>&nbsp;</td>'; continue
            w = d.isocalendar()[1]
            tds += f'<td title="Uge {w} {WD[d.weekday()]}" align="right">{day}</td><td align="left" style="width:14.3%;">{texts.get(d, "&nbsp;")}</td><td class="RadGridItem">{w if d.weekday()==0 else "&nbsp;"}</td>'
        rows.append(f'<tr class="rgRow" id="x__{day}">{tds}</tr>')
    return f'<a id="ctl00_FSiteContentHeader_BtnHalvaar" title="Skift">x</a><input type="hidden" name="__VIEWSTATE" value="h{months[0]}" /><table id="ctl00_FSiteContent_ElevAarsplan_RadGrid1_ctl00">{th}{"".join(rows)}</table>'
year_second = 2027
T1 = {
 date(2026,10,12): "Efterårsferie", date(2026,10,13): "Efterårsferie",
 date(2026,10,14): "Efterårsferie<br> Studietur gymnastik, Oslo", date(2026,10,15): "Efterårsferie<br> Studietur gymnastik, Oslo",
 date(2026,10,18): "Ankomstdag<br>kl.19-21",
 date(2026,9,24): "Forældredag kl.17-20.30",
 date(2026,12,20): "Juleafslutning<br>Juleafslutningsdag - Obligatorisk",
 date(2026,11,10): "Ekskursion. Afg. aften", date(2026,11,11): "Ekskursion. ", date(2026,11,12): "Ekskursion. ",
 date(2026,12,24): "juleaften",
}
T2 = {
 date(2027,2,20): "Skitur<br>Afrejse ca. kl 15.", date(2027,2,21): "Skitur", date(2027,2,26): "Skitur<br>Hjemkomst - kl. ca. 10",
 date(2027,3,29): "2. påskedag<br>Ankomst kl.19-21",
 date(2027,6,3): "Mundtlige prøver<br> Håndboldtur Hamborg afg. aften",
 date(2027,5,5): "Skriftlige prøver<br>Skriftlig prøve - Engelsk",
 date(2027,1,13): "Trivselssamtaler kl.13.00- 16.45",
}
for dd in range(22,26): T2[date(2027,2,dd)] = "Skitur"
P1 = grid(2026, [7,8,9,10,11,12], T1); P2 = grid(2026, [1,2,3,4,5,6], T2)
today = date(2026,12,5)
days = api.parse_aarsplan(P1, today) + api.parse_aarsplan(P2, today)
ev = api.aarsplan_events(days)
by = {}
for e in ev: by.setdefault(e.summary, []).append(e)
def one(t): assert len(by[t])==1, (t, by.get(t)); return by[t][0]
e = one("Efterårsferie"); assert (e.start, e.end, e.kategori) == (date(2026,10,12), date(2026,10,16), "ferie"), e
e = one("Studietur gymnastik, Oslo"); assert (e.start, e.end) == (date(2026,10,14), date(2026,10,16)), e
e = one("Ankomstdag"); assert e.detail == "kl.19-21" and e.all_day
e = one("Forældredag kl.17-20.30"); assert not e.all_day and e.start == datetime(2026,9,24,17,0) and e.end == datetime(2026,9,24,20,30)
e = one("Trivselssamtaler kl.13.00- 16.45"); assert e.start == datetime(2027,1,13,13,0) and e.end == datetime(2027,1,13,16,45)
e = one("Juleafslutning"); assert e.detail == "Juleafslutningsdag - Obligatorisk"
e = one("Skitur"); assert (e.start, e.end) == (date(2027,2,20), date(2027,2,27)) and e.detail == "Afrejse ca. kl 15. · Hjemkomst - kl. ca. 10", e
assert "Ankomst kl.19-21" in by and by["Ankomst kl.19-21"][0].start == datetime(2027,3,29,19,0)
assert one("2. påskedag").kategori == "ferie"
assert "Håndboldtur Hamborg afg. aften" in by and "Mundtlige prøver" in by
e = one("Skriftlige prøver"); assert e.detail == "Skriftlig prøve - Engelsk"
e = one("Ekskursion."); assert (e.start, e.end) == (date(2026,11,11), date(2026,11,13)), e
assert one("juleaften").kategori == "ferie" and one("Ekskursion. Afg. aften").kategori == "aarsplan"
print("ÅRSPLAN OK:", len(ev), "begivenheder")

# Hentning af begge halvår via falsk server
class AarSession(FakeSession):
    def __init__(s):
        super().__init__(); s.half = 1; s.toggles = 0
    def get(s, url, allow_redirects=True):
        if url.endswith('/FAarsplan.aspx'):
            if not s.logged: return Resp(url.replace('FAarsplan.aspx','Logoff.aspx'), 'nope')
            return Resp(url, P1 if s.half == 1 else P2)
        return super().get(url, allow_redirects)
    def post(s, url, data=None, allow_redirects=True):
        if url.endswith('/FAarsplan.aspx'):
            assert data['__EVENTTARGET'] == api.HALVAAR_BTN
            s.toggles += 1; s.half = 2 if s.half == 1 else 1
            return Resp(url, P1 if s.half == 1 else P2)
        return super().post(url, data, allow_redirects)
async def aar():
    fs = AarSession()
    ev2 = await api.SkolePlanClient(fs, 'https://x', 'far', 'hemmelig').fetch_aarsplan(today)
    assert len(ev2) == len(ev) and fs.half == 1 and fs.toggles == 2, (len(ev2), fs.half, fs.toggles)
    print("ÅRSPLAN-HENTNING OK, siden sat tilbage til 1. halvår")
asyncio.run(aar())
