import datetime as dt
import gzip, json, pathlib, re, unicodedata, urllib.request, xml.etree.ElementTree as ET
from collections import defaultdict
ROOT=pathlib.Path(__file__).parent
SOURCES={
 'FR':'https://epgshare01.online/epgshare01/epg_ripper_FR1.xml.gz',
 'IT':'https://epgshare01.online/epgshare01/epg_ripper_IT1.xml.gz',
 'FR2':'https://epg.pw/xmltv/epg_FR.xml.gz',
 'RAKUTEN':'https://epgshare01.online/epgshare01/epg_ripper_RAKUTEN1.xml.gz',
 'PLEX':'https://epgshare01.online/epgshare01/epg_ripper_PLEX1.xml.gz',
 'FRSAMSUNG':'https://i.mjh.nz/SamsungTVPlus/fr.xml.gz',
 'ITSAMSUNG':'https://i.mjh.nz/SamsungTVPlus/it.xml.gz',
 'FRFAST':'https://i.mjh.nz/PlutoTV/fr.xml.gz',
 'ITFAST':'https://i.mjh.nz/PlutoTV/it.xml.gz',
}
def key(s):
    s=re.sub(r'\s*\(\d+[pi]\)|\s*\[[^]]*\]','',s)
    s=re.sub(r'\s+(?:HD|SD|UHD|4K)(?:\s+\d{2,5})?$','',s,flags=re.I)
    return ''.join(c for c in unicodedata.normalize('NFKD',s.casefold()) if c.isalnum())
ALIASES={
 'lcppublicsenat':['LCP-AN-PS','LCP','Public Sénat'],
 'france24francais':['France 24','France 24 Français'],
 'france24arabic':['France 24 Arabe','France 24 Arabic'],
 'france24english':['France 24 English','France 24 Anglais'],
 'france24espanol':['France 24 Español'],
 'euronewsfrancais':['Euronews French','Euronews Français','Euronews'],
 'bfmcotedazur':["BFM Nice Côte d'Azur"],
 'bfmvar':['BFM Toulon Var'],
 'rai1':['Rai1','Rai 1 HD 101'],
 'rai2':['Rai2','Rai 2 HD 102'],
 'rai3':['Rai3','Rai 3 HD 103'],
 'rainews24':['Rai News 24 508'],
 'qvcitalia':['QVC Italia','QVC'],
 'sophiatvitalia':['Sophia TV Italia','Sophia TV'],
 'bfmmarseille':['BFM Marseille Provence'],
 'bfmtechco':['TECH and CO'],
 'tgcom24':['TGCom'],
 'bbctopgearfrance':['Top Gear'],
 'bbctopgearitaly':['Top Gear'],
 'zylofrequencenovelas':['Fréquence Novelas'],
 'zylointocrime':['Into Crime'],
 'zyloscreamin':['ScreamIN'],
 'mytimemovienetworkfrance':['MyTime Movie Network'],
 'zylocinenanar':['Ciné Nanar'],
 'zylocinewestern':['Ciné Western'],
}
def attr(line,n):
    m=re.search(r'\b'+n+r'="([^"]*)"',line)
    return m.group(1) if m else ''
def load(url):
    req=urllib.request.Request(url,headers={'User-Agent':'DestiTV-Guide/1.0'})
    with urllib.request.urlopen(req,timeout=25) as r:
        raw=r.read(30_000_001)
    if len(raw)>30_000_000: raise ValueError('guide too large')
    return ET.fromstring(gzip.decompress(raw) if raw[:2]==b'\x1f\x8b' else raw)
def parse_time(s):
    try:return dt.datetime.strptime(s.strip(),'%Y%m%d%H%M%S %z').timestamp()
    except Exception:return 0
def main():
    now=dt.datetime.now(dt.timezone.utc).timestamp()
    index={}; states={}
    for label,url in SOURCES.items():
        try:
            root=load(url); by=defaultdict(list); names=defaultdict(set)
            for c in root.findall('channel'):
                ident=c.get('id','')
                for n in c.findall('display-name'):
                    if not n.text:continue
                    if label in ('RAKUTEN','PLEX'):
                        # Only use explicitly identified regional feeds, never another country's schedule.
                        m=re.match(r'^(FR|IT)\s*:\s*(.+)
            for p in root.findall('programme'):
                if parse_time(p.get('stop',''))>now and parse_time(p.get('start',''))<now+7*86400 and p.findtext('title'):
                    by[p.get('channel','')].append(p)
            index[label]=(names,by)
            states[label]={'channels':len(by),'programmes':sum(map(len,by.values()))}
        except Exception as e:states[label]={'error':type(e).__name__}
    if not index:raise RuntimeError('No live EPG sources; preserve previous guide')
    tv=ET.Element('tv',{'generator-info-name':'DestiTV Guide'})
    used=set(); report=[]
    for line in (ROOT/'destitv.m3u').read_text(encoding='utf-8-sig').splitlines():
        if not line.startswith('#EXTINF:'):continue
        # The generated playlist has a quoted group-title followed by the display name.
        m=re.search(r'group-title="[^"]*",(.+)$',line)
        name=m.group(1) if m else line.rsplit(',',1)[-1]
        ident=attr(line,'tvg-id') or name
        group=attr(line,'group-title')
        k=key(name)
        prefs=['IT','ITFAST','ITSAMSUNG','RAKUTEN','PLEX'] if group=='Italie' else ['FR','FR2','FRFAST','FRSAMSUNG','RAKUTEN','PLEX']
        options=[k]+[key(a) for a in ALIASES.get(k,[])]
        if ident in used:continue
        used.add(ident); match=None
        for label in prefs:
            if label not in index:continue
            names,by=index[label]
            for option in options:
                lookup=(('IT' if group=='Italie' else 'FR')+':'+option) if label in ('RAKUTEN','PLEX') else option
                candidates=[i for i in names.get(lookup,set()) if by.get(i)]
                if candidates:
                    i=sorted(candidates,key=lambda i:(-len(by[i]),i))[0]
                    match=(label,i,by[i]);break
            if match:break
        if not match:
            report.append({'name':name,'id':ident,'group':group,'state':'unmatched'});continue
        label,i,programmes=match
        c=ET.SubElement(tv,'channel',{'id':ident});ET.SubElement(c,'display-name').text=name
        seen=set()
        for p in programmes:
            start=p.get('start');stop=p.get('stop');title=p.findtext('title')
            if not start or not stop or (start,stop) in seen:continue
            seen.add((start,stop))
            q=ET.SubElement(tv,'programme',{'channel':ident,'start':start,'stop':stop})
            ET.SubElement(q,'title').text=title
        report.append({'name':name,'id':ident,'group':group,'state':'matched','source':label,'source_id':i,'programmes':len(seen)})
    matched=sum(r['state']=='matched' for r in report)
    if matched<10:raise RuntimeError('Guide coverage too low; preserve previous guide')
    ET.ElementTree(tv).write(ROOT/'epg.xml',encoding='utf-8',xml_declaration=True)
    (ROOT/'epg-status.json').write_text(json.dumps({'updated_at':dt.datetime.now(dt.timezone.utc).isoformat(),'matched':matched,'total':len(report),'sources':states,'channels':report},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('EPG matched',matched,'of',len(report),'programmes',len(tv.findall('programme')))
if __name__=='__main__':main()
,n.text,re.I)
                        if m:names[m.group(1).upper()+':'+key(m.group(2))].add(ident)
                    else:names[key(n.text)].add(ident)
            for p in root.findall('programme'):
                if parse_time(p.get('stop',''))>now and parse_time(p.get('start',''))<now+7*86400 and p.findtext('title'):
                    by[p.get('channel','')].append(p)
            index[label]=(names,by)
            states[label]={'channels':len(by),'programmes':sum(map(len,by.values()))}
        except Exception as e:states[label]={'error':type(e).__name__}
    if not index:raise RuntimeError('No live EPG sources; preserve previous guide')
    tv=ET.Element('tv',{'generator-info-name':'DestiTV Guide'})
    used=set(); report=[]
    for line in (ROOT/'destitv.m3u').read_text(encoding='utf-8-sig').splitlines():
        if not line.startswith('#EXTINF:'):continue
        # The generated playlist has a quoted group-title followed by the display name.
        m=re.search(r'group-title="[^"]*",(.+)$',line)
        name=m.group(1) if m else line.rsplit(',',1)[-1]
        ident=attr(line,'tvg-id') or name
        group=attr(line,'group-title')
        k=key(name)
        prefs=['IT','IT2','ITFAST'] if group=='Italie' else ['FR','FR2','FRFAST']
        options=[k]+[key(a) for a in ALIASES.get(k,[])]
        if ident in used:continue
        used.add(ident); match=None
        for label in prefs:
            if label not in index:continue
            names,by=index[label]
            for option in options:
                candidates=[i for i in names.get(option,set()) if by.get(i)]
                if candidates:
                    i=sorted(candidates,key=lambda i:(-len(by[i]),i))[0]
                    match=(label,i,by[i]);break
            if match:break
        if not match:
            report.append({'name':name,'id':ident,'group':group,'state':'unmatched'});continue
        label,i,programmes=match
        c=ET.SubElement(tv,'channel',{'id':ident});ET.SubElement(c,'display-name').text=name
        seen=set()
        for p in programmes:
            start=p.get('start');stop=p.get('stop');title=p.findtext('title')
            if not start or not stop or (start,stop) in seen:continue
            seen.add((start,stop))
            q=ET.SubElement(tv,'programme',{'channel':ident,'start':start,'stop':stop})
            ET.SubElement(q,'title').text=title
        report.append({'name':name,'id':ident,'group':group,'state':'matched','source':label,'source_id':i,'programmes':len(seen)})
    matched=sum(r['state']=='matched' for r in report)
    if matched<10:raise RuntimeError('Guide coverage too low; preserve previous guide')
    ET.ElementTree(tv).write(ROOT/'epg.xml',encoding='utf-8',xml_declaration=True)
    (ROOT/'epg-status.json').write_text(json.dumps({'updated_at':dt.datetime.now(dt.timezone.utc).isoformat(),'matched':matched,'total':len(report),'sources':states,'channels':report},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('EPG matched',matched,'of',len(report),'programmes',len(tv.findall('programme')))
if __name__=='__main__':main()
