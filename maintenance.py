import json, pathlib, urllib.request, urllib.parse, urllib.error, concurrent.futures, datetime, re, unicodedata, hashlib, time
ROOT = pathlib.Path(__file__).parent
GROUPS = {'france':'France','italie':'Italie','cinema':'Cinéma'}
TNT = ["TF1","France 2","France 3","France 4","France 5","M6","ARTE","LCP / Public Sénat","W9","TMC","TFX","Gulli","BFM TV","CNEWS","LCI","Franceinfo","CSTAR","T18","NOVO19","TF1 Séries Films","L'Équipe","6ter","RMC Story","RMC Découverte","RMC Life"]
UA = 'DestiTV-Maintenance/1.0'
APPROVED = {
    'france': {'tv.airconnectradio.com','live-kto.akamaized.net','figarotv-live.freecaster.com','videas.agglo-lenslievin.fr','evandis.streamakaci.tv','tebeo.streamakaci.tv','tv3v.live-kd.com','tv7.live-kd.com','vosgestv.live-kd.com','live.creacast.com'},
    'italie': {'video-ar.radioradicale.it','wzstreaming.rai.it','radioitaliatv.akamaized.net','rainews1-live.akamaized.net','tgrfriuli-live.akamaized.net','tgrbolzano-live.akamaized.net','tgrtrento-live.akamaized.net','tgrfriulibis-live.akamaized.net','stream.rdstv.radio','hls-live-tv2000.akamaized.net','antennasicilialive.cdn.netrw.it','live.antennasudwebtv.it','stream.paroledivita.org','telejato.liberotratto.com','playerssl.telemia.tv','livetr.teleromagna.it','umbriatv.stream.rubidia.it'},
}

APPROVED['france'].update({'live.france24.com','artesimulcast.akamaized.net','ott.tv5monde.com','livefrancetv.akamaized.net','streamtv.cdn.dvmr.fr','stream2.mandarine.media','africa24.vedge.infomaniak.com','dbmtv.vedge.infomaniak.com','streamer01.myvideoplace.tv'})
APPROVED['italie'].update({'iptv.peer.biz','senato-live.morescreens.com','stream6-rai-it.akamaized.net','live.ipstream.it','streaming.softwarecreation.it','live.mariatvcdn.com','stream.mariatvcdn.com','media2021.rtvweb.com','ed05.top-ix.org','sb.top-ix.org','liveac915ha.streamcloud.it'})
def key(title):
    title=re.sub(r'\s*\[.*?\]|\s*\(\d+[pi]\)','',title)
    return ''.join(c for c in unicodedata.normalize('NFKD',title.casefold()) if c.isalnum())
def valid_url(url):
    p=urllib.parse.urlsplit(url)
    return p.scheme=='https' and bool(p.hostname) and not p.username and not p.password
def read(url, limit=262144, partial=False):
    if not valid_url(url):
        raise ValueError('invalid HTTPS URL')
    headers={'User-Agent':UA}
    if partial:
        headers['Range']='bytes=0-4095'
    req=urllib.request.Request(url,headers=headers)
    with urllib.request.urlopen(req,timeout=8) as res:
        if not valid_url(res.geturl()):
            raise ValueError('invalid redirect')
        return res.read(limit),res.geturl(),res.headers.get_content_type()
def manifest(url,depth=0):
    if depth>2:
        return False
    data,base,_=read(url)
    body=data.decode('utf-8-sig',errors='replace')
    if not body.lstrip().startswith('#EXTM3U') or '#EXT-X-' not in body:
        return False
    lines=[x.strip() for x in body.splitlines() if x.strip()]
    variants=[]
    media=[]
    pending=False
    for line in lines:
        if line.startswith('#EXT-X-STREAM-INF:'):
            pending=True
        elif not line.startswith('#'):
            if pending:
                variants.append(urllib.parse.urljoin(base,line))
                pending=False
            else:
                media.append(urllib.parse.urljoin(base,line))
    if variants:
        # Try more qualities, including lower bitrates; a single failed rendition is inconclusive.
        for v in list(dict.fromkeys(variants[-2:]+variants[:4])):
            try:
                if manifest(v,depth+1):
                    return True
            except Exception:
                pass
        return False
    if not media or not any(x.startswith('#EXTINF:') for x in lines):
        return False
    for segment in media[-2:]:
        try:
            try:
                chunk,_,mime=read(segment,4096,True)
            except Exception:
                chunk,_,mime=read(segment,4096)
            # CDNs sometimes serve valid MPEG-TS or fMP4 as text/plain or octet-stream.
            ts=any(chunk[i:i+1]==b'\x47' and chunk[i+188:i+189]==b'\x47' and chunk[i+376:i+377]==b'\x47' for i in range(min(188,max(0,len(chunk)-376))))
            mp4=len(chunk)>=16 and chunk[4:8] in (b'ftyp',b'styp',b'moof',b'mdat',b'sidx')
            if ts or mp4:
                return True
            if len(chunk)>=188 and mime not in ('text/html','application/json','text/plain') and not chunk.lstrip().startswith((b'<',b'{',b'#EXTM3U')):
                return True
        except Exception:
            pass
    return False
def check(entry):
    selected=None
    checks=[]
    for url in dict.fromkeys(entry['urls']):
        state='unavailable'
        try:
            if manifest(url):
                state='segment_ok'
                if selected is None:
                    selected=url
            else:
                state='invalid_manifest_or_segment'
        except urllib.error.HTTPError as exc:
            state='http_'+str(exc.code)
        except Exception as exc:
            state=type(exc).__name__
        if state in ('URLError','TimeoutError','ConnectionResetError','http_408','http_429','http_500','http_502','http_503','http_504'):
            time.sleep(0.5)
            try:
                if manifest(url):
                    state='segment_ok'
                    if selected is None:
                        selected=url
                else:
                    state='invalid_manifest_or_segment'
            except Exception:
                pass
        checks.append({'host':urllib.parse.urlsplit(url).hostname,'state':state})
    return entry['name'],selected,checks
def refresh_candidates(entries,country):
    code={'france':'fr','italie':'it','cinema':'fr'}[country]
    try:
        data,_,_=read('https://iptv-org.github.io/iptv/countries/'+code+'.m3u',4000000)
        lines=data.decode('utf-8-sig').splitlines()
        byname={key(e['name']):e for e in entries}
        title=''
        for line in lines:
            if line.startswith('#EXTINF:'):
                title=re.sub(r'\s*\[.*?\]|\s*\(\d+[pi]\)','',line.split(',',1)[-1]).strip()
                continue
            if line.startswith('#') or not title or not valid_url(line):
                continue
            url=urllib.parse.urlsplit(line)
            entry=byname.get(key(title))
            known_hosts={urllib.parse.urlsplit(u).hostname for u in entry['urls']} if entry else set()
            if url.query or not url.path.endswith('.m3u8'):
                continue
            if url.hostname not in APPROVED.get(country,set()) and url.hostname not in known_hosts:
                continue
            if entry is None:
                entry={'name':title,'urls':[]}
                entries.append(entry)
                byname[key(title)]=entry
            if line not in entry['urls']:
                entry['urls'].append(line)
        return True
    except Exception as exc:
        print('Index unavailable:',country,type(exc).__name__)
        return False
def refresh_fast(entries,country):
    # Public ad-supported platform indexes; only direct HTTPS delivery URLs.
    files={'france':['fr_pluto','fr_rakuten','fr_samsung','fr_plex'],'italie':['it_pluto','it_rakuten','it_samsung','it_plex'],'cinema':['fr_pluto','fr_rakuten','fr_samsung','fr_plex']}[country]
    byname={key(e['name']):e for e in entries}
    for file in files:
        try:
            data,_,_=read('https://raw.githubusercontent.com/iptv-org/iptv/master/streams/'+file+'.m3u',4000000)
            title=''
            for line in data.decode('utf-8-sig').splitlines():
                if line.startswith('#EXTINF:'):
                    title=re.sub(r'\s*\[.*?\]|\s*\(\d+[pi]\)','',line.split(',',1)[-1]).strip()
                    continue
                if not title or not valid_url(line):
                    continue
                p=urllib.parse.urlsplit(line)
                if p.query or not p.path.endswith('.m3u8') or not any(p.hostname.endswith('.'+h) for h in ('amagi.tv','wurl.tv','wurl.com','pluto.tv','rakuten.tv','plex.tv','cloudfront.net','akamaized.net')):
                    continue
                film=bool(re.search(r'cin[eé]|film|movie|action|thriller|western|romance|com[eé]die|horreur',title,re.I))
                if country=='cinema' and not film or country=='france' and film:
                    continue
                k=key(title)
                e=byname.get(k)
                if e is None:
                    e={'name':title,'urls':[]}
                    entries.append(e)
                    byname[k]=e
                if line not in e['urls']:
                    e['urls'].append(line)
        except Exception as exc:
            print('FAST index unavailable',file,type(exc).__name__)
def refresh_extra(entries,country):
    if country=='cinema':
        return
    indexes={'france':['https://nexonic-technologies.github.io/nexonic-iptv/playlists/countries/fr.m3u','https://nexonic-technologies.github.io/nexonic-iptv/playlists/languages/fra.m3u','https://biskyt.github.io/legalFreeIPTVplaylist/languages/fra.m3u','https://raw.githubusercontent.com/Free-TV/IPTV/master/playlists/playlist_france.m3u8','https://raw.githubusercontent.com/ZeroxarZ/iptv-fr/main/playlist_fr.m3u8','https://iptv-org.github.io/iptv/languages/fra.m3u','https://iptv-org.github.io/iptv/countries/be.m3u','https://iptv-org.github.io/iptv/countries/ch.m3u','https://iptv-org.github.io/iptv/countries/ca.m3u','https://iptv-org.github.io/iptv/countries/mc.m3u'],'italie':['https://raw.githubusercontent.com/xN1ckuz/OpenIPTVItaly/refs/heads/main/OpenIPTVItaly.m3u','https://nexonic-technologies.github.io/nexonic-iptv/playlists/countries/it.m3u','https://nexonic-technologies.github.io/nexonic-iptv/playlists/languages/ita.m3u','https://biskyt.github.io/legalFreeIPTVplaylist/languages/ita.m3u','https://nanobuo.github.io/iptv-italia/italia.m3u','https://nanobuo.github.io/iptv-italia/nazionali.m3u','https://raw.githubusercontent.com/sfiorini/IPTV-Italy/main/iptvitaly.m3u','https://iptv-org.github.io/iptv/languages/ita.m3u']}[country]
    known={key(e['name']):e for e in entries}
    for index in indexes:
        try:
            data,_,_=read(index,4000000)
            title=''
            for line in data.decode('utf-8-sig',errors='replace').splitlines():
                line=line.strip()
                if line.startswith('#EXTINF:'):
                    title=re.sub(r'\s*\[.*?\]|\s*\(\d+[pi]\)','',line.split(',',1)[-1]).strip()
                    continue
                if not title or not valid_url(line):
                    continue
                p=urllib.parse.urlsplit(line)
                if p.query or not p.path.endswith('.m3u8') or p.hostname not in APPROVED.get(country,set()):
                    continue
                k=key(title)
                if k not in known:
                    known[k]={'name':title,'urls':[]}
                    entries.append(known[k])
                if line not in known[k]['urls']:
                    known[k]['urls'].append(line)
        except Exception as exc:
            print('Extra index unavailable',index,type(exc).__name__)
def load_previous(path):
    result={}
    if path.exists():
        lines=path.read_text().splitlines()
        for i,line in enumerate(lines[:-1]):
            if line.startswith('#EXTINF:') and valid_url(lines[i+1]):
                title=line.split(',',1)[-1]
                result[key(title)]=(title,lines[i+1])
    return result
def row(title,url,group):
    title=title.replace('\n',' ').replace('\r',' ').replace('"',"'")
    ident='destitv-'+hashlib.sha256(key(title).encode()).hexdigest()[:14]
    return ['#EXTINF:-1 tvg-id="'+ident+'" group-title="'+group+'",'+title,url]
def main():
    sources=json.loads((ROOT/'sources.json').read_text())
    report={}
    combined=['#EXTM3U']
    for name,group in GROUPS.items():
        path=ROOT/(name+'.m3u')
        previous=load_previous(path)
        entries=[{'name':e['name'],'urls':list(e['urls'])} for e in sources.get(name,[])]
        index_ok=refresh_candidates(entries,name)
        refresh_fast(entries,name)
        refresh_extra(entries,name)
        known={key(e['name']):e for e in entries}
        # Preserve yesterday's approved stream if the external index is temporarily unavailable.
        for k,(title,url) in previous.items():
            if k not in known:
                entry={'name':title,'urls':[url]}
                entries.append(entry)
                known[k]=entry
            elif url not in known[k]['urls']:
                known[k]['urls'].append(url)
        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
            results=list(pool.map(check,entries))
        output=['#EXTM3U']
        passed=0
        retained=0
        details=[]
        seen=set()
        if name=='france':
            results.sort(key=lambda r: next((i for i,n in enumerate(TNT) if key(n)==key(r[0])),999))
        for title,url,checks in results:
            k=key(title)
            if k in seen:
                continue
            seen.add(k)
            selected=url
            if url:
                passed+=1
                state='segment_ok'
            elif name=='france' and k==key('ARTE') and any(t['state']=='http_403' and t['host']=='artesimulcast.akamaized.net' for t in checks):
                selected='https://artesimulcast.akamaized.net/hls/live/2031003/artelive_fr/index.m3u8'
                retained+=1
                state='france_local_unverified'
            elif k in previous:
                selected=previous[k][1]
                retained+=1
                state='last_known'
            else:
                # A cloud probe is not a definitive test of home playback.
                state='needs_local_validation'
            if selected:
                output.extend(row(title,selected,'TNT française' if name=='france' and any(key(n)==k for n in TNT) else group))
            details.append({'name':title,'state':state,'tests':checks})
        # Never overwrite a non-empty playlist with an empty result.
        if len(output)>1 or not path.exists():
            path.write_text('\n'.join(output)+'\n')
        if len(output)>1:
            combined.extend(output[1:])
        elif previous:
            for title,old_url in previous.values():
                combined.extend(row(title,old_url,'TNT française' if name=='france' and any(key(n)==key(title) for n in TNT) else group))
        report[name]={'configured':len(seen),'segment_ok':passed,'retained':retained,'published':(len(output)-1)//2,'index_ok':index_ok,'urls_tested':sum(len(x[2]) for x in results),'urls_ok':sum(sum(t['state']=='segment_ok' for t in x[2]) for x in results),'channels':details}
    if len(combined)>1:
        (ROOT/'destitv.m3u').write_text('\n'.join(combined)+'\n')
    report['checked_at']=datetime.datetime.now(datetime.timezone.utc).isoformat()
    (ROOT/'status.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps({k:{a:b for a,b in v.items() if a!='channels'} for k,v in report.items() if isinstance(v,dict)},ensure_ascii=False))
if __name__=='__main__':
    main()
