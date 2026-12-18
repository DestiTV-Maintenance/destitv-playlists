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
def main():
    sources=json.loads((ROOT/'sources.json').read_text())
    report={}
    for name in ('france','italie','cinema'):
        entries=sources.get(name,[])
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
