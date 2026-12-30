"""Render the remaining five handbook-ordered history sections using the approved Azure voices."""
import hashlib,json,os,pathlib,re,subprocess,tempfile,time,urllib.request,urllib.error
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape
ROOT=pathlib.Path('.')
ZH='zh-CN-XiaoxiaoMultilingualNeural'
EN='en-GB-SoniaNeural'
def ssml(text):
    chunks=text.split('|')
    assert len(chunks)%2==1 and len(chunks)<=50
    body=''.join(f'<voice name="{EN if i%2 else ZH}"><prosody rate="-8%">{escape(s.strip())}</prosody></voice>' for i,s in enumerate(chunks) if s.strip())
    doc='<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="zh-CN">'+body+'</speak>'
    ET.fromstring(doc)
    assert len(doc.encode())<64000
    return doc.encode()
def probe(path):
    info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))
    assert len(info['streams'])==1 and info['streams'][0]['codec_name']=='mp3'
    dur=float(info['format']['duration'])
    assert dur>3
    subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(path),'-f','null','-'],check=True)
    return dur
def render(part,path):
    key=os.environ['SPEECH_KEY'];region=os.environ['SPEECH_REGION'].strip().lower()
    assert key and re.fullmatch('[a-z0-9]+',region)
    for attempt in range(4):
        time.sleep(3.5)
        req=urllib.request.Request(f'https://{region}.tts.speech.microsoft.com/cognitiveservices/v1',data=ssml(part['text']),headers={'Ocp-Apim-Subscription-Key':key,'Content-Type':'application/ssml+xml','X-Microsoft-OutputFormat':'audio-24khz-96kbitrate-mono-mp3','User-Agent':'I-Can-History-Narrative'},method='POST')
        try:
            with urllib.request.urlopen(req,timeout=120) as r: data=r.read()
            assert len(data)>1000 and (data.startswith(b'ID3') or (data[0]==255 and data[1]&224==224))
            path.write_bytes(data)
            return probe(path)
        except urllib.error.HTTPError as exc:
            if exc.code not in (429,500,502,503,504) or attempt==3:raise RuntimeError(f'Azure HTTP {exc.code}') from None
            time.sleep(15*(attempt+1))
        except (TimeoutError,urllib.error.URLError):
            if attempt==3:raise RuntimeError('Azure connection failed') from None
            time.sleep(10*(attempt+1))
def const(html,name):
    pos=html.index('const '+name+'=')+len('const '+name+'=')
    val,n=json.JSONDecoder().raw_decode(html[pos:])
    return val,pos,pos+n
manifest=json.loads((ROOT/'scripts/history-handbook-narrations-v1.json').read_text())
chapters=manifest['chapters']
ids=[c['id'] for c in chapters]
assert ids==['3.5','3.6','3.3','3.4','3.2']
for c in chapters:
    for p in c['parts']:
        ssml(p['text'])
        assert len(p['text'])<1200
out=ROOT/'audio/azure-story-v1';out.mkdir(parents=True,exist_ok=True)
htmlpath=ROOT/'index.html';html=htmlpath.read_text(encoding='utf-8')
tracks,start,end=const(html,'LISTENING_TRACKS')
early=[t for t in tracks if t.get('id')=='story-3.7']
assert len(early)==1 and early[0]['handbookTopics']==['3.7']
assert all(any(t.get('handbookTopics')==[i] for t in tracks) for i in ids)
fmt=lambda s:f'{round(s)//60}:{round(s)%60:02d}'
newtracks=[]; reports=[]
for c in chapters:
    target=out/(c['slug']+'.mp3')
    parts=c['parts']
    with tempfile.TemporaryDirectory() as tmp:
        tmp=pathlib.Path(tmp);durations=[]
        for i,p in enumerate(parts):
            d=render(p,tmp/f'part-{i}.mp3')
            durations.append(d)
            print(f'PASS {c["id"]} {p["en"]}: {d:.1f}s',flush=True)
        listing=tmp/'concat.txt'
        listing.write_text(''.join(f"file 'part-{i}.mp3'\n" for i in range(len(parts))))
        subprocess.run(['ffmpeg','-v','error','-xerror','-y','-f','concat','-safe','1','-i',str(listing),'-c','copy',str(target)],check=True)
    seconds=probe(target)
    assert abs(seconds-sum(durations))<max(3,len(parts)*.2)
    assert target.stat().st_size<35_000_000 and seconds>120
    track={'id':'story-'+c['id'],'zh':c['zh']+' · 教材连贯讲解','en':c['en']+' · handbook narration','section':'History','handbookTopics':[c['id']],'file':target.name,'src':'./audio/azure-story-v1/'+target.name,'duration':fmt(seconds),'seconds':round(seconds,3),'handbookNarration':True,'sourcePages':c['pages'],'voice':'Azure Xiaoxiao Multilingual + Sonia (UK)','transcript':[line for p in parts for line in [p['zh']+' · '+p['en'],*p['text'].replace('|','').splitlines()]]}
    report={'track':track,'source':manifest['source'],'parts':[{'title':p['en'],'startSeconds':round(sum(durations[:i]),2),'durationSeconds':round(durations[i],2)} for i,p in enumerate(parts)],'bytes':target.stat().st_size,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'speechReview':'Approved voice; new narration awaits native listener review'}
    (out/(c['slug']+'.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    reports.append({'id':c['id'],'slug':c['slug'],'duration':fmt(seconds),'seconds':round(seconds,3),'bytes':report['bytes'],'parts':len(parts)})
    newtracks.append(track)
# Replace only the primary tracks for these five chapter IDs. Keep earlier pilot and other topics.
keep=[]
for t in tracks:
    if t['id']=='story-3.7':continue
    topics=t.get('handbookTopics',[])
    if set(topics)&set(ids):
        remaining=[i for i in topics if i not in ids]
        if remaining:keep.append({**t,'handbookTopics':remaining})
    else:keep.append(t)
updated=early+newtracks+keep
for i in ['3.7']+ids:
    assert sum(i in t.get('handbookTopics',[]) for t in updated)==1
assert all(t in updated for t in tracks if not set(t.get('handbookTopics',[]))&set(ids))
new=html[:start]+json.dumps(updated,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')+html[end:]
for name in ['COURSE','KNOWLEDGE','LESSON_AUDIO']:
    assert const(new,name)[0]==const(html,name)[0]
for k in ['woxing_learning_v1','woxing_courses_v2','lazycow_handbook_beta_v1','woxing_english_voice_v1']:assert new.count(k)==html.count(k)
for n,s in enumerate(re.findall(r'<script\b[^>]*>(.*?)</script>',new,re.S|re.I)):
    if s.strip():
        with tempfile.NamedTemporaryFile(suffix='.js',mode='w',encoding='utf-8') as f:
            f.write(s);f.flush();subprocess.run(['node','--check',f.name],check=True)
htmlpath.write_text(new,encoding='utf-8')
(out/'history-narrations-validation.json').write_text(json.dumps(reports,ensure_ascii=False,indent=2)+'\n')
print('PASS all five primary chapter narrations; Early Britain, revision lessons and progress unchanged',flush=True)
