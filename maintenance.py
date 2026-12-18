import json, pathlib, urllib.request, urllib.parse, concurrent.futures, datetime
ROOT=pathlib.Path(__file__).parent
def read(url):
    if urllib.parse.urlsplit(url).scheme != 'https':
        raise ValueError('HTTPS required')
    req=urllib.request.Request(url,headers={'User-Agent':'DestiTV-Maintenance/1.0'})
    with urllib.request.urlopen(req,timeout=12) as res:
        if urllib.parse.urlsplit(res.geturl()).scheme != 'https':
            raise ValueError('HTTPS required')
        return res.read(131072)
def check(entry):
    for url in entry['urls']:
        try:
            raw=read(url)
            if raw.lstrip().startswith(b'#EXTM3U') and b'#EXT-X-' in raw:
                return entry['name'],url
        except Exception:
            pass
    return entry['name'],None
# Refresh candidates from a maintained public index, restricted to reviewed
# broadcaster endpoints. Never import arbitrary third-party stream hosts.
APPROVED = {
    'france': {'tv.airconnectradio.com','live-kto.akamaized.net','figarotv-live.freecaster.com','videas.agglo-lenslievin.fr','evandis.streamakaci.tv','tebeo.streamakaci.tv','tv3v.live-kd.com','tv7.live-kd.com','vosgestv.live-kd.com','live.creacast.com'},
    'italie': {'video-ar.radioradicale.it','wzstreaming.rai.it','radioitaliatv.akamaized.net','rainews1-live.akamaized.net','tgrfriuli-live.akamaized.net','tgrbolzano-live.akamaized.net','tgrtrento-live.akamaized.net','tgrfriulibis-live.akamaized.net','stream.rdstv.radio','hls-live-tv2000.akamaized.net','antennasicilialive.cdn.netrw.it','live.antennasudwebtv.it','stream.paroledivita.org','telejato.liberotratto.com','playerssl.telemia.tv','livetr.teleromagna.it','umbriatv.stream.rubidia.it'},
}
def refresh_candidates(entries, country):
    import re
    code={'france':'fr','italie':'it'}[country]
    try:
        index='https://iptv-org.github.io/iptv/countries/'+code+'.m3u'
        with urllib.request.urlopen(index,timeout=20) as res:
            lines=res.read(4000000).decode('utf-8-sig').splitlines()
        byname={e['name'].casefold():e for e in entries}
        title=''
        for line in lines:
            if line.startswith('#EXTINF:'):
                title=re.sub(r'\s*\[.*?\]|\s*\(\d+[pi]\)','',line.split(',',1)[-1]).strip()
                continue
            if not title or not line.startswith('https://'):
                continue
            url=urllib.parse.urlsplit(line)
            if url.hostname not in APPROVED[country] or url.query or url.username or not url.path.endswith('.m3u8'):
                continue
            entry=byname.get(title.casefold())
            if entry is None:
                entry={'name':title,'urls':[]}
                entries.append(entry)
                byname[title.casefold()]=entry
            if line not in entry['urls']:
                entry['urls'].append(line)
        return entries
    except Exception as exc:
        print('Index unavailable:',country,type(exc).__name__)
        return entries

def main():
    sources=json.loads((ROOT/'sources.json').read_text())
    report={}
    for name in ('france','italie','cinema'):
        entries=sources.get(name,[])
        if name in APPROVED:
            entries=refresh_candidates(entries,name)
        path=ROOT/(name+'.m3u')
        old={}
        if path.exists():
            lines=path.read_text().splitlines()
            for i,line in enumerate(lines[:-1]):
                if line.startswith('#EXTINF:') and lines[i+1].startswith('https://'):
                    old[line.split(',',1)[-1]]=lines[i+1]
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(check,entries))
        output=['#EXTM3U']
        for title,url in results:
            selected=url or old.get(title)
            if selected:
                output.extend(['#EXTINF:-1,'+title.replace('\n',' '),selected])
        if len(output)>1:
            path.write_text('\n'.join(output)+'\n')
        report[name]={'configured':len(entries),'manifest_ok':sum(bool(u) for _,u in results),'published':(len(output)-1)//2}
    report['checked_at']=datetime.datetime.now(datetime.timezone.utc).isoformat()
    (ROOT/'status.json').write_text(json.dumps(report,indent=2)+'\n')
if __name__=='__main__':
    main()
